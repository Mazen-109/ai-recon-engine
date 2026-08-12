"""T084-T090 — the second authorization basis (constitution v1.1.0, ruling D4).

**This phase exists because of the amendment.** Under v1.0.0 the only basis was an
ownership proof, so a bug bounty hunter could not add a bounty *domain* at all — they
cannot publish DNS for a name they do not own, and the product refused the one thing its
second persona was for. A grant records the external right instead: a program, an
engagement, a customer's written authorization, with a scope, an artifact, and a date it
stops being true.

**Three fields are what separate a grant from the checkbox it replaced**, and each one
missing is its own named refusal rather than a generic 400:

* a **declared scope**, because FR-042 cannot be enforced against a sentence — the free
  text goes in `scope_statement` and authorizes nothing;
* a **retained evidence artifact** (FR-040), so the claim can be produced later by
  somebody who was not in the room;
* an **expiry** (FR-041), because a grant without one authorizes traffic forever, which
  is the state this basis degrades into first.

`expires_at NOT NULL` and `ck_grants_evidence_present` hold the last two in the schema as
well. The refusals here exist so the *user* is told which of the three is missing; the
constraints exist so no other writer can skip them.

**State is derived, never stored** — see :class:`GrantState`. The consequence for this
module is that revocation writes one timestamp and expiry writes nothing at all, so the
two paths differ in how much they can keep in step: revocation is an event this service
observes and can act on, and expiry is time passing with nothing to observe it. Attached
targets are moved off `authorized` on revoke and on detach; an expired grant leaves the
status column lagging exactly as a lapsed ownership proof does, and the paths that
authorize traffic consult :meth:`AuthorizationGrant.is_live` rather than the column.

**Attachment is refused outside the declared scope** (FR-042) and that check is the
reason `authorization_grant_id` is worth anything. Without it a grant is a checkbox with
a date on it: attach the program to whatever you like, and the scope becomes decoration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from ipaddress import ip_address, ip_network
from uuid import UUID

import structlog
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import NotFoundError, ValidationFailedError
from src.core.ids import new_id
from src.core.security import utcnow
from src.models.audit_entry import AuditAction
from src.models.authorization_grant import (
    AuthorizationGrant,
    EvidenceKind,
    GrantKind,
    GrantScopeEntry,
    GrantState,
)
from src.models.target import Target, TargetKind, TargetStatus
from src.repositories.base import OrganizationContext
from src.repositories.grant import GrantRepository
from src.repositories.project import ProjectRepository
from src.repositories.resolution import ResolutionRepository
from src.repositories.target import TargetRepository
from src.services.audit import AuditService
from src.services.targets.validation import (
    NormalizedTarget,
    TargetRefusedError,
    ancestor_domains,
    validate_target,
)

log = structlog.get_logger(__name__)

_NO_GRANT = "That authorization grant does not exist."
_NO_TARGET = "That target does not exist."

#: FR-041's refusals, keyed by the state that produced them. Kept as a table so the two
#: are impossible to collapse: a revoked grant and an expired one are different facts and
#: a user fixes them differently — one needs the engagement reinstated, the other needs it
#: renewed — and the eligibility contract names them separately for the same reason.
_NOT_LIVE_RULES: dict[GrantState, tuple[str, str]] = {
    GrantState.REVOKED: (
        "grant_revoked",
        "That authorization grant has been revoked and no longer authorizes anything.",
    ),
    GrantState.EXPIRED: (
        "grant_expired",
        "That authorization grant is outside its effective window.",
    ),
}


@dataclass(frozen=True, slots=True)
class ScopeEntryView:
    """One declared scope entry, as the caller renders it (contract `GrantDetail.scope`)."""

    id: UUID
    kind: TargetKind
    value: str


@dataclass(frozen=True, slots=True)
class GrantView:
    """A grant and the two counts the contract puts beside it.

    Assembled here rather than at the route because both counts are queries, and a route
    that reached for them itself would be a route holding a session — which is the shape
    that grows an N+1 the first time somebody renders a list with it.
    """

    grant: AuthorizationGrant
    scope: list[ScopeEntryView]
    attached_target_count: int
    #: Populated only by :meth:`GrantService.amend`. Targets that were attached under the
    #: previous scope and fall outside the new one (T088).
    orphaned_target_ids: list[UUID] = field(default_factory=list)

    @property
    def scope_count(self) -> int:
        return len(self.scope)


def scope_value(entry: GrantScopeEntry) -> str:
    """The canonical string one scope entry holds.

    Addresses fold into `network` as a `/32` or `/128` so containment is one operator
    against one index, which means the stored form of an address entry is `1.0.0.1/32`
    and the form the user typed is `1.0.0.1`. This renders the stored form back to the
    entered one, because a scope list that answers `/32` to everything reads as though
    the tenant declared a hundred single-host ranges rather than a hundred hosts.
    """
    if entry.normalized_value is not None:
        return entry.normalized_value
    network = ip_network(str(entry.network))
    if network.prefixlen == network.max_prefixlen:
        return str(network.network_address)
    return str(network)


class GrantService:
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
        self._repo = GrantRepository(session, context)
        self._targets = TargetRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._resolution = ResolutionRepository(session, context)
        self._audit = AuditService(session)
        self._organization_id = context.organization_id
        self._actor = actor_user_id
        self._ip = ip_address
        self._ua = user_agent

    # ── record (T084, T085) ───────────────────────────────────────────────────

    async def record(
        self,
        *,
        kind: str,
        name: str,
        evidence_kind: str,
        evidence_ref: str,
        scope: list[str],
        scope_statement: str | None = None,
        effective_from: datetime | None = None,
        expires_at: datetime | None = None,
    ) -> GrantView:
        """Record an external right to test what the tenant does not control (FR-038).

        The three preconditions are checked **before** the scope is validated, and in the
        order a user would fix them. A request missing its evidence *and* carrying a
        malformed scope entry has two problems; reporting the entry first would walk the
        user through correcting a hostname only to be refused again for the field they
        never filled in.
        """
        self._require_evidence(evidence_ref)
        self._require_scope(scope)
        window_start, window_end = self._require_window(effective_from, expires_at)

        grant = AuthorizationGrant(
            id=new_id(),
            organization_id=self._organization_id,
            kind=GrantKind(kind),
            name=name.strip(),
            evidence_kind=EvidenceKind(evidence_kind),
            evidence_ref=evidence_ref.strip(),
            scope_statement=scope_statement,
            effective_from=window_start,
            expires_at=window_end,
            recorded_by_user_id=self._actor,
        )
        self._repo.add(grant)
        entries = self._add_scope_entries(grant.id, scope)
        await self._db.flush()
        await self._db.refresh(grant)

        await self._audit.record(
            action=AuditAction.GRANT_RECORDED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="authorization_grant",
            resource_id=grant.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={
                "grant_kind": grant.kind.value,
                "evidence_kind": grant.evidence_kind.value,
                "scope_entries": len(entries),
            },
        )
        return GrantView(grant=grant, scope=_views(entries), attached_target_count=0)

    # ── read ──────────────────────────────────────────────────────────────────

    async def list_page(
        self, *, state: str, limit: int, cursor_key: datetime | None, cursor_id: UUID | None
    ) -> tuple[list[GrantView], dict[UUID, int]]:
        """One page of grants, with the counts each row displays.

        Returns the scope counts separately from the views because a list row does not
        carry the entries themselves — a page of 25 grants with a hundred scope entries
        each is a payload nobody reads, and `scope_count` is what the row actually shows.
        """
        rows = await self._repo.list_page(
            state=state, limit=limit, cursor_key=cursor_key, cursor_id=cursor_id
        )
        ids = [row.id for row in rows]
        scope_counts = await self._repo.scope_counts(ids)
        attached = await self._repo.attached_target_counts(ids)
        views = [
            GrantView(grant=row, scope=[], attached_target_count=attached.get(row.id, 0))
            for row in rows
        ]
        return views, scope_counts

    async def get_detail(self, grant_id: UUID) -> GrantView:
        grant = await self._require_grant(grant_id)
        return await self._view(grant)

    # ── amend (T084, T088) ────────────────────────────────────────────────────

    async def amend(
        self,
        grant_id: UUID,
        *,
        name: str | None = None,
        scope: list[str] | None = None,
        scope_statement: str | None = None,
        scope_statement_set: bool = False,
        expires_at: datetime | None = None,
    ) -> GrantView:
        """Amend a grant, and **say what the amendment cost** (T088).

        Narrowing the scope takes effect immediately, because eligibility is computed
        rather than stored — no target row changes and every host that fell outside the
        new scope stops being scannable at the instant this transaction commits.

        The targets that fall outside are **reported, not detached**. Silently clearing
        their `authorization_grant_id` would destroy the record of what authorized the
        traffic already sent under the previous scope, which is the one thing the column
        exists for; and a user who narrowed a scope by one entry in error would have no
        way to discover which attachments they had just lost. So the attachment stays,
        eligibility goes, and `orphaned_target_ids` names the rows to look at.
        """
        grant = await self._require_grant(grant_id)
        changed: list[str] = []

        if name is not None:
            grant.name = name.strip()
            changed.append("name")
        if scope_statement_set:
            grant.scope_statement = scope_statement
            changed.append("scope_statement")
        if expires_at is not None:
            _, grant.expires_at = self._require_window(grant.effective_from, expires_at)
            changed.append("expires_at")

        entries = await self._repo.scope_entries(grant_id)
        if scope is not None:
            self._require_scope(scope)
            # Replaced wholesale rather than diffed. A scope is a set the program
            # publishes, and an amendment restates it — computing an add/remove delta
            # would give the same answer through more code, and would silently keep an
            # entry the user removed if the diff ever disagreed with the input.
            await self._db.execute(
                delete(GrantScopeEntry).where(GrantScopeEntry.grant_id == grant_id)
            )
            entries = self._add_scope_entries(grant_id, scope)
            changed.append("scope")

        await self._db.flush()

        orphaned = await self._orphaned_targets(grant) if scope is not None else []
        await self._audit.record(
            action=AuditAction.GRANT_AMENDED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="authorization_grant",
            resource_id=grant.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"changed_fields": sorted(changed), "scope_entries": len(entries)},
        )
        view = await self._view(grant)
        return GrantView(
            grant=view.grant,
            scope=view.scope,
            attached_target_count=view.attached_target_count,
            orphaned_target_ids=orphaned,
        )

    # ── revoke (T084) ─────────────────────────────────────────────────────────

    async def revoke(self, grant_id: UUID) -> GrantView:
        """Withdraw a grant. **Revocation, not deletion** (FR-041).

        The row survives, and so does every scope entry and every attachment, because the
        question "what authorized this scan we ran in March" has to stay answerable after
        the engagement ends. `ON DELETE RESTRICT` on `targets.authorization_grant_id`
        makes that structural rather than a promise: a grant with attachments cannot be
        hard-deleted at all.

        **No grace period**, per FR-041 and SC-014. The timestamp is written and every
        attached target is ineligible from that instant — nothing schedules, nothing
        drains, and a scan already dispatched is Spec 004's problem rather than a reason
        to soften this one.

        Revoking twice is not an error. The second call finds a revoked grant and returns
        it unchanged rather than moving the timestamp, because the moment authorization
        was withdrawn is a fact about the first call.
        """
        grant = await self._require_grant(grant_id)
        if grant.is_revoked:
            return await self._view(grant)

        attached = await self._repo.attached_targets(grant_id)
        grant.revoked_at = utcnow()
        for target in attached:
            self._demote(target)
        await self._db.flush()

        await self._audit.record(
            action=AuditAction.GRANT_REVOKED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="authorization_grant",
            resource_id=grant.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"grant_kind": grant.kind.value, "attached_targets": len(attached)},
        )
        return await self._view(grant)

    # ── attach and detach (T087) ──────────────────────────────────────────────

    async def attach(self, *, project_id: UUID, target_id: UUID, grant_id: UUID) -> Target:
        """Make a grant the basis of record for one target (FR-042).

        Three refusals, in the order that tells the user the most:

        1. the grant is not live — `grant_revoked` or `grant_expired`, named apart;
        2. the target falls outside the declared scope — `outside_grant_scope`;
        3. otherwise it attaches, and the status becomes `authorized`.

        **Unless the target already holds an ownership proof**, in which case the status
        stays `verified` and the grant is recorded beside it. That is not a preference:
        `ck_targets_verified_at_consistent` ties `verified_at` to `status = 'verified'`,
        so a verified target *cannot* be written as `authorized` without clearing the
        proof. The constraint decided the precedence, and the precedence it decided is
        the right one — an ownership proof is the stronger claim, and it does not expire
        when somebody else's engagement does.
        """
        target = await self._require_target(project_id=project_id, target_id=target_id)
        grant = await self._require_grant(grant_id)
        self._require_live(grant)

        if not await self._scope_covers(grant, target):
            raise ValidationFailedError(
                f"`{_target_value(target)}` is not inside the scope this grant declares. "
                f"Amend the grant's scope, or attach a target the program actually covers.",
                rule="outside_grant_scope",
                field="grant_id",
            )

        target.authorization_grant_id = grant.id
        if target.verified_at is None:
            target.status = TargetStatus.AUTHORIZED
        target.version += 1
        await self._db.flush()

        await self._audit.record(
            action=AuditAction.GRANT_TARGET_ATTACHED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"grant_id": str(grant.id), "target_id": str(target.id)},
        )
        return target

    async def detach(self, *, project_id: UUID, target_id: UUID) -> Target:
        """Remove the grant basis. The target loses eligibility immediately.

        Detaching a target that carries no grant is not an error: the caller asked for a
        state, the state already holds, and a 404 here would make an idempotent operation
        answer as though the target were missing.
        """
        target = await self._require_target(project_id=project_id, target_id=target_id)
        previous = target.authorization_grant_id
        if previous is None:
            return target

        target.authorization_grant_id = None
        self._demote(target)
        target.version += 1
        await self._db.flush()

        await self._audit.record(
            action=AuditAction.GRANT_TARGET_DETACHED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={
                "grant_id": str(previous),
                "target_id": str(target.id),
                "reason": "detached",
            },
        )
        return target

    # ── internals ─────────────────────────────────────────────────────────────

    def _require_evidence(self, evidence_ref: str) -> None:
        """FR-040 — the artifact, checked against the characters the CHECK trims.

        `ck_grants_evidence_present` names `space, tab, CR, LF` explicitly because
        single-argument `btrim` trims spaces only, so a tab satisfies the obvious
        spelling. The same set is stripped here, so the service and the constraint refuse
        the same strings — otherwise a value the user was told was fine would come back
        as a 500 from the database.
        """
        if not evidence_ref.strip(" \t\r\n"):
            raise ValidationFailedError(
                "Record where this authorization is retained — a program URL, or the "
                "reference of an uploaded document. A grant without an artifact is an "
                "assertion nobody can check later.",
                rule="grant_evidence_missing",
                field="evidence.ref",
            )

    def _require_scope(self, scope: list[str]) -> None:
        if not [entry for entry in scope if entry.strip()]:
            raise ValidationFailedError(
                "Declare what this grant covers. The scope statement is human context; "
                "the entries here are what actually authorizes a target.",
                rule="grant_scope_empty",
                field="scope",
            )

    def _require_window(
        self, effective_from: datetime | None, expires_at: datetime | None
    ) -> tuple[datetime, datetime]:
        """FR-041 — a grant has to stop.

        `effective_from` defaults to now and `expires_at` has no default at all, which is
        the asymmetry the model's `NOT NULL` already encodes: an engagement that started
        when it was recorded is the ordinary case, and an expiry the caller did not
        choose is an expiry nobody agreed to.
        """
        if expires_at is None:
            raise ValidationFailedError(
                "Give this grant an expiry. An authorization without one authorizes "
                "traffic forever, which is the thing this record exists to prevent.",
                rule="grant_expiry_missing",
                field="expires_at",
            )
        start = effective_from or utcnow()
        if expires_at <= start:
            raise ValidationFailedError(
                "The expiry has to be after the date this grant takes effect — a window "
                "that closes as it opens authorizes nothing.",
                rule="grant_window_invalid",
                field="expires_at",
            )
        return start, expires_at

    def _add_scope_entries(self, grant_id: UUID, scope: list[str]) -> list[GrantScopeEntry]:
        """T085 — every entry through the same validation a target goes through (FR-039).

        **This is what stops a published scope unlocking reserved space.** A program that
        lists `127.0.0.1` — or a tenant that types it — is refused by exactly the rules
        that refuse it as a target, because the denylist is a property of the address and
        not of the basis. A second, laxer validator on this path would be a way to
        declare the loopback in scope and then attach a target to it.

        Duplicates within one request are collapsed rather than refused: repeating a
        domain in a pasted scope list is a transcription artifact, and `ux_grant_scope_
        value` would answer it as an integrity error the user cannot act on.
        """
        seen: dict[tuple[str, str], NormalizedTarget] = {}
        for raw in scope:
            value = raw.strip()
            if not value:
                continue
            normalized = self._validate_entry(value)
            seen[(normalized.kind, _normalized_key(normalized))] = normalized

        entries = [
            GrantScopeEntry(
                id=new_id(),
                organization_id=self._organization_id,
                grant_id=grant_id,
                kind=TargetKind(normalized.kind),
                normalized_value=normalized.normalized_value,
                # An address is stored as a single-host network, which is what lets one
                # `>>=` against one index answer for both address and range entries.
                network=(
                    None
                    if normalized.kind == "domain"
                    else str(
                        normalized.network
                        if normalized.network is not None
                        else ip_network(f"{normalized.address}/{normalized.address.max_prefixlen}")  # type: ignore[union-attr]
                    )
                ),
            )
            for normalized in seen.values()
        ]
        for entry in entries:
            self._db.add(entry)
        return entries

    def _validate_entry(self, value: str) -> NormalizedTarget:
        """Classify a scope entry by its shape, then validate it as a target would be.

        The kind is **inferred here and not asked for**, which is the one place this
        differs from `POST /targets`. A target's kind decides the column, the CHECK and
        the uniqueness scope, so guessing it there would let one value land in two
        different columns; a scope is a list a user pastes out of a program page, where
        requiring a kind per line would be a form nobody would fill in correctly. The
        shapes are unambiguous — a `/` is a prefix, an all-numeric dotted quad is an
        address — and every one of them still goes through `validate_target`.
        """
        kind = _infer_kind(value)
        try:
            return validate_target(kind, value)  # type: ignore[arg-type]
        except TargetRefusedError as exc:
            raise ValidationFailedError(
                exc.message, rule=exc.rule, field="scope", **exc.detail
            ) from exc

    async def _require_grant(self, grant_id: UUID) -> AuthorizationGrant:
        grant = await self._repo.get(grant_id)
        if grant is None:
            raise NotFoundError(_NO_GRANT)
        return grant

    async def _require_target(self, *, project_id: UUID, target_id: UUID) -> Target:
        """Resolve a live target under a project this organization owns.

        The project is resolved first for the reason every other target operation gives:
        a project belonging to another organization must be *not found*, because a 403
        would confirm the identifier is real (FR-012).
        """
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")
        target = await self._targets.get_live(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError(_NO_TARGET)
        return target

    def _require_live(self, grant: AuthorizationGrant) -> None:
        entry = _NOT_LIVE_RULES.get(grant.state)
        if entry is None:
            return
        rule, message = entry
        raise ValidationFailedError(message, rule=rule, field="grant_id")

    async def _scope_covers(self, grant: AuthorizationGrant, target: Target) -> bool:
        """Is this target inside what the grant declares? (FR-042)

        Two lookups because there are two shapes of scope entry, and each has one right
        way to be asked. A domain is answered by ancestry over an indexed equality — the
        same `IN` the resolver uses, so a scope entry of `acme.com` covers
        `api.acme.com` — and an address or range is answered by containment through the
        D7 boundary, which is the only place `>>=` is written.
        """
        if target.kind is TargetKind.DOMAIN and target.normalized_value is not None:
            entry = await self._repo.domain_scope_covers(
                grant.id, ancestor_domains(target.normalized_value)
            )
            return entry is not None

        candidate = (
            ip_address(str(target.address))
            if target.kind is TargetKind.ADDRESS
            else ip_network(str(target.network))
        )
        matches = await self._resolution.grant_scope_containing(candidate)
        return any(match.grant_id == grant.id for match in matches)

    async def _orphaned_targets(self, grant: AuthorizationGrant) -> list[UUID]:
        attached = await self._repo.attached_targets(grant.id)
        orphaned = [target.id for target in attached if not await self._scope_covers(grant, target)]
        if orphaned:
            log.info(
                "grant_amendment_orphaned_targets",
                grant_id=str(grant.id),
                orphaned=len(orphaned),
            )
        return orphaned

    def _demote(self, target: Target) -> None:
        """Move a target off `authorized` once its grant stops being the basis.

        `verified` when an ownership proof was ever recorded, `unverified` otherwise, and
        the branch is `ck_targets_verified_at_consistent`'s rather than a choice: that
        constraint makes `verified_at IS NOT NULL` equivalent to `status = 'verified'`,
        so a row carrying a proof has exactly one status it is allowed to hold.

        A target that had reached `verification_failed` before being attached comes back
        as `unverified`, which loses the distinction between "tried and failed" and
        "never tried". The attempt history is still on the detail view, and the
        alternative — a second column recording the status attachment interrupted — is
        the shape `retired_from_status` already has, for a transition that is genuinely
        reversible. This one is not: the grant is gone.
        """
        if target.status is not TargetStatus.AUTHORIZED:
            return
        target.status = (
            TargetStatus.VERIFIED if target.verified_at is not None else TargetStatus.UNVERIFIED
        )

    async def _view(self, grant: AuthorizationGrant) -> GrantView:
        entries = await self._repo.scope_entries(grant.id)
        counts = await self._repo.attached_target_counts([grant.id])
        return GrantView(
            grant=grant,
            scope=_views(entries),
            attached_target_count=counts.get(grant.id, 0),
        )


def _views(entries: list[GrantScopeEntry]) -> list[ScopeEntryView]:
    return [
        ScopeEntryView(id=entry.id, kind=entry.kind, value=scope_value(entry)) for entry in entries
    ]


def _normalized_key(normalized: NormalizedTarget) -> str:
    if normalized.normalized_value is not None:
        return normalized.normalized_value
    return str(normalized.address if normalized.address is not None else normalized.network)


def _infer_kind(value: str) -> str:
    if "/" in value:
        return "range"
    try:
        ip_address(value)
    except ValueError:
        return "domain"
    return "address"


def _target_value(target: Target) -> str:
    if target.normalized_value is not None:
        return target.normalized_value
    return str(target.address if target.address is not None else target.network)
