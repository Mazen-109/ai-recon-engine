"""T099-T102 — narrowing a scope, at both levels one can be granted from (US5).

**An exclusion is the only thing in this system that can overrule a yes**, so two
properties matter more than the CRUD around them.

*It is absolute and organization-wide* (FR-013). The resolver reads exclusions at step 2,
before every inclusion path, and it reads them across the organization rather than under
the target that would otherwise include the candidate. Neither of those is decided here —
`eligibility.py` owns them — but they are why this module writes rows that carry an
`organization_id` and an owner, and nothing that resembles a precedence.

*It must fall inside what it narrows* (FR-014). An exclusion attached to a target it has
no relationship to would narrow the whole organization from a row nobody would think to
look at, which is the opposite of the auditability the feature exists for. So both levels
share **one containment path** — :func:`_contains` — and the only difference between them
is how many things the candidate is allowed to be inside: a target is one scope, a grant
is the set of scope entries it declares.

**Grant-level exclusions are not a convenience.** A bug bounty program's out-of-scope list
belongs to the program (FR-043): one grant commonly covers targets in several projects,
and a list transcribed onto each of them drifts the moment the program edits it. The two
levels are stored in one table and read by one query for the same reason.

**The value goes into the audit entry**, which is a deliberate departure from
`target.created` — that entry records the kind and not the value, because the target row
survives to be read. An exclusion does not: `target.exclusion_removed` naming only an id
would be an audit trail that cannot say what stopped being excluded, and FR-015 exists to
make exactly that reviewable.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_network
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, ValidationFailedError
from src.core.ids import new_id
from src.models.audit_entry import AuditAction
from src.models.authorization_grant import AuthorizationGrant, GrantScopeEntry
from src.models.target import Target, TargetKind
from src.models.target_exclusion import TargetExclusion
from src.repositories.base import OrganizationContext
from src.repositories.exclusion import ExclusionRepository
from src.repositories.grant import GrantRepository
from src.repositories.project import ProjectRepository
from src.repositories.target import TargetRepository
from src.services.audit import AuditService
from src.services.targets.denylist import IPNetwork
from src.services.targets.validation import (
    NormalizedTarget,
    TargetRefusedError,
    ancestor_domains,
    infer_kind,
    unfold_network,
    validate_target,
)

log = structlog.get_logger(__name__)

_NO_TARGET = "That target does not exist."
_NO_GRANT = "That authorization grant does not exist."
_NO_EXCLUSION = "That exclusion does not exist."
_DUPLICATE = "That value is already excluded here."


@dataclass(frozen=True, slots=True)
class Scope:
    """One region an exclusion is allowed to be inside.

    A target contributes exactly one; a grant contributes one per declared scope entry.
    Flattening both onto this shape is what lets FR-014 and FR-043 be one function
    instead of two that have to be kept agreeing.
    """

    kind: TargetKind
    normalized_value: str | None = None
    network: IPNetwork | None = None


def exclusion_value(exclusion: TargetExclusion) -> str:
    """The canonical string one exclusion holds, as the user entered it.

    The same shape `grants.scope_value` has, over the same fold — both defer to
    `validation.unfold_network` rather than each spelling the prefix check, because it is
    one fact about the column and not two.
    """
    if exclusion.normalized_value is not None:
        return exclusion.normalized_value
    return unfold_network(str(exclusion.network))


class ExclusionService:
    def __init__(
        self,
        session: AsyncSession,
        context: OrganizationContext,
        *,
        actor_user_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self._db = session
        self._repo = ExclusionRepository(session, context)
        self._targets = TargetRepository(session, context)
        self._grants = GrantRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._audit = AuditService(session)
        self._organization_id = context.organization_id
        self._actor = actor_user_id
        self._ip = ip_address
        self._ua = user_agent

    # ── target level (FR-012 to FR-015) ───────────────────────────────────────

    async def list_for_target(self, *, project_id: UUID, target_id: UUID) -> list[TargetExclusion]:
        """**Readable on a retired target**, unlike the writes below.

        The same split `TargetRepository.get_live` exists for: retirement is reversible,
        and a user deciding whether to restore a target needs to see what was carved out
        of it. Adding to one, on the other hand, is a narrowing of something that is not
        currently in scope at all.
        """
        target = await self._read_target(project_id=project_id, target_id=target_id)
        return await self._repo.for_target(target.id)

    async def add_to_target(
        self, *, project_id: UUID, target_id: UUID, value: str
    ) -> TargetExclusion:
        target = await self._write_target(project_id=project_id, target_id=target_id)
        normalized = self._validate(value)
        self._require_inside(
            normalized,
            [_target_scope(target)],
            rule="exclusion_outside_target",
            subject="the target it is attached to",
        )
        return await self._create(
            normalized,
            target_id=target.id,
            grant_id=None,
            resource_type="target",
            resource_id=target.id,
        )

    async def remove_from_target(
        self, *, project_id: UUID, target_id: UUID, exclusion_id: UUID
    ) -> None:
        target = await self._write_target(project_id=project_id, target_id=target_id)
        exclusion = await self._require_exclusion(exclusion_id, target_id=target.id, grant_id=None)
        await self._destroy(exclusion, resource_type="target", resource_id=target.id)

    # ── grant level (FR-043) ──────────────────────────────────────────────────

    async def list_for_grant(self, grant_id: UUID) -> list[TargetExclusion]:
        grant = await self._require_grant(grant_id)
        return await self._repo.for_grant(grant.id)

    async def add_to_grant(self, grant_id: UUID, value: str) -> TargetExclusion:
        """The program's published out-of-scope list, on the grant that carries its scope.

        **A revoked or expired grant still accepts one**, which is the one place this path
        deliberately does not mirror `GrantService.attach`. Attaching a target to a dead
        grant would claim an authorization that does not exist; recording what a program
        put out of scope only ever removes reach, and a grant that is renewed later would
        otherwise come back with its exclusions silently absent.
        """
        grant = await self._require_grant(grant_id)
        normalized = self._validate(value)
        entries = await self._grants.scope_entries(grant.id)
        self._require_inside(
            normalized,
            [_entry_scope(entry) for entry in entries],
            rule="exclusion_outside_grant_scope",
            subject="the scope this grant declares",
        )
        return await self._create(
            normalized,
            target_id=None,
            grant_id=grant.id,
            resource_type="authorization_grant",
            resource_id=grant.id,
        )

    async def remove_from_grant(self, grant_id: UUID, exclusion_id: UUID) -> None:
        grant = await self._require_grant(grant_id)
        exclusion = await self._require_exclusion(exclusion_id, target_id=None, grant_id=grant.id)
        await self._destroy(exclusion, resource_type="authorization_grant", resource_id=grant.id)

    # ── internals ─────────────────────────────────────────────────────────────

    async def _create(
        self,
        normalized: NormalizedTarget,
        *,
        target_id: UUID | None,
        grant_id: UUID | None,
        resource_type: str,
        resource_id: UUID,
    ) -> TargetExclusion:
        kind = TargetKind(normalized.kind)
        stored = _stored_value(normalized)
        if (
            await self._repo.find_duplicate(
                target_id=target_id, grant_id=grant_id, kind=kind, value=stored
            )
            is not None
        ):
            raise ConflictError(_DUPLICATE)

        exclusion = TargetExclusion(
            id=new_id(),
            organization_id=self._organization_id,
            target_id=target_id,
            grant_id=grant_id,
            kind=kind,
            normalized_value=normalized.normalized_value,
            network=None if kind is TargetKind.DOMAIN else stored,
            created_by_user_id=self._actor,
        )
        self._repo.add(exclusion)
        await self._flush_or_conflict(exclusion)

        await self._audit.record(
            action=AuditAction.TARGET_EXCLUSION_ADDED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata=self._entry_metadata(exclusion),
        )
        return exclusion

    async def _destroy(
        self, exclusion: TargetExclusion, *, resource_type: str, resource_id: UUID
    ) -> None:
        """Remove the narrowing, having first recorded what it was.

        The metadata is built **before** the delete, because after it the row is gone and
        the only honest thing the entry could say is an id that resolves to nothing.
        """
        metadata = self._entry_metadata(exclusion)
        await self._repo.delete(exclusion)
        await self._db.flush()

        await self._audit.record(
            action=AuditAction.TARGET_EXCLUSION_REMOVED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata=metadata,
        )

    def _entry_metadata(self, exclusion: TargetExclusion) -> dict[str, object]:
        return {
            "exclusion_id": str(exclusion.id),
            "exclusion_kind": exclusion.kind.value,
            "value": exclusion_value(exclusion),
            "level": "grant" if exclusion.is_grant_level else "target",
        }

    def _validate(self, value: str) -> NormalizedTarget:
        """FR-014's first half — **the same rules a target goes through** (FR-003 to FR-005).

        The kind is inferred rather than asked for, exactly as it is for a grant's scope
        entries and for the same reason: an out-of-scope list is pasted out of a program
        page, and a form demanding a kind per line is one nobody fills in correctly. The
        shapes are unambiguous.

        Running the denylist over an exclusion looks redundant — reserved space is already
        ineligible — and is kept because the refusal it produces is the more useful one. A
        user who types `127.0.0.1` here is told what is wrong with the value, rather than
        that it is not inside their target, which is true and unhelpful.
        """
        try:
            return validate_target(infer_kind(value), value)
        except TargetRefusedError as exc:
            raise ValidationFailedError(
                exc.message, rule=exc.rule, field="value", **exc.detail
            ) from exc

    def _require_inside(
        self,
        normalized: NormalizedTarget,
        scopes: list[Scope],
        *,
        rule: str,
        subject: str,
    ) -> None:
        """FR-014's second half, for whichever level asked.

        One function, two rules and two messages. The rules are named apart in the
        contract because a user fixes them differently — one moves the exclusion to
        another target, the other amends the grant's scope — and a shared
        `exclusion_outside` would have made the UI guess which.
        """
        if any(_contains(scope, normalized) for scope in scopes):
            return
        raise ValidationFailedError(
            f"`{normalized.raw_value}` is not inside {subject}. An exclusion narrows "
            f"what it is attached to; one that falls outside would quietly narrow the whole "
            f"organization from a row nobody would think to look at.",
            rule=rule,
            field="value",
        )

    async def _read_target(self, *, project_id: UUID, target_id: UUID) -> Target:
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")
        target = await self._targets.get(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError(_NO_TARGET)
        return target

    async def _write_target(self, *, project_id: UUID, target_id: UUID) -> Target:
        target = await self._read_target(project_id=project_id, target_id=target_id)
        if target.is_retired:
            raise NotFoundError(_NO_TARGET)
        return target

    async def _require_grant(self, grant_id: UUID) -> AuthorizationGrant:
        grant = await self._grants.get(grant_id)
        if grant is None:
            raise NotFoundError(_NO_GRANT)
        return grant

    async def _require_exclusion(
        self, exclusion_id: UUID, *, target_id: UUID | None, grant_id: UUID | None
    ) -> TargetExclusion:
        """Resolve an exclusion **under the owner named in the path**.

        The owner check is not decorative: an exclusion id belonging to a different target
        of the same organization must be a miss, or the two `DELETE` routes become one
        route with a misleading URL — and the audit entry would name a resource the
        exclusion never hung off.
        """
        exclusion = await self._repo.get(exclusion_id)
        if exclusion is None:
            raise NotFoundError(_NO_EXCLUSION)
        if exclusion.target_id != target_id or exclusion.grant_id != grant_id:
            raise NotFoundError(_NO_EXCLUSION)
        return exclusion

    async def _flush_or_conflict(self, exclusion: TargetExclusion) -> None:
        """The database's verdict on uniqueness, as the advisory check's answer.

        `ux_exclusions_target_value` and `ux_exclusions_grant_value` are expression
        indexes over `COALESCE(normalized_value, text(network))`, so the constraint name
        is the only reliable way to tell either of them from an integrity failure this
        code has no answer for.
        """
        try:
            await self._db.flush()
            await self._db.refresh(exclusion)
        except IntegrityError as exc:
            cause = getattr(exc.orig, "__cause__", None)
            constraint = getattr(cause, "constraint_name", None)
            names = ("ux_exclusions_target_value", "ux_exclusions_grant_value")
            if constraint in names or any(name in str(exc.orig) for name in names):
                log.info("exclusion_value_conflict_at_database")
                raise ConflictError(_DUPLICATE) from exc
            raise


def _target_scope(target: Target) -> Scope:
    if target.kind is TargetKind.DOMAIN:
        return Scope(kind=TargetKind.DOMAIN, normalized_value=target.normalized_value)
    stored = target.address if target.kind is TargetKind.ADDRESS else target.network
    return Scope(kind=target.kind, network=ip_network(str(stored)))


def _entry_scope(entry: GrantScopeEntry) -> Scope:
    if entry.kind is TargetKind.DOMAIN:
        return Scope(kind=TargetKind.DOMAIN, normalized_value=entry.normalized_value)
    return Scope(kind=entry.kind, network=ip_network(str(entry.network)))


def _contains(scope: Scope, normalized: NormalizedTarget) -> bool:
    """Is this exclusion inside that scope? The one containment path both levels share.

    Two shapes, and **a domain and an address never contain one another**. A name has no
    address until something resolves it, and resolution is dispatch time (Spec 004) — so
    accepting `10.0.0.5` under the target `example.com` would be recording a containment
    nothing here established, on the strength of a lookup whose answer changes hourly.

    A domain is answered by ancestry, so `legacy.example.com` is inside the target
    `example.com` exactly as it inherits from it. Equality is included on purpose: a
    target excluding its own value is the spec's edge case, permitted and left visible
    rather than refused.

    Addresses and ranges are answered by `subnet_of`, with an address held as a
    single-host network — the same folding the columns do, so the comparison here and the
    `>>=` the resolver runs cannot disagree.
    """
    if scope.kind is TargetKind.DOMAIN:
        if normalized.kind != "domain" or normalized.normalized_value is None:
            return False
        return scope.normalized_value in ancestor_domains(normalized.normalized_value)

    if normalized.kind == "domain" or scope.network is None:
        return False
    candidate = _exclusion_network(normalized)
    return candidate.version == scope.network.version and candidate.subnet_of(scope.network)  # type: ignore[arg-type]


def _exclusion_network(normalized: NormalizedTarget) -> IPNetwork:
    if normalized.network is not None:
        return normalized.network
    address = normalized.address
    return ip_network(f"{address}/{address.max_prefixlen}")  # type: ignore[union-attr]


def _stored_value(normalized: NormalizedTarget) -> str:
    """What lands in the column, which is also what the duplicate check compares."""
    if normalized.normalized_value is not None:
        return normalized.normalized_value
    return str(_exclusion_network(normalized))
