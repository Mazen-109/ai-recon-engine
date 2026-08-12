"""T036 — creating a target under an explicit authorization claim (FR-001 to FR-008).

The division of labour is the same one `services/projects.py` argues for, with sharper
consequences. The duplicate check here is **advisory**: two concurrent requests can both
pass it, and `ux_targets_project_value` is what actually arbitrates. So every write also
catches `IntegrityError` and converts it to the same 409 — checking without catching would
surface a raw integrity error as a 500 on a request the user was told would succeed.

**The attestation and the target are one transaction, deliberately.** FR-002 makes the
claim a precondition of the row existing, and a target that outlived a failed attestation
write would be exactly the state SC-003 measures for: a row nobody claimed responsibility
for. `TenantSession` opens the transaction and commits it, so both rows share one fate
without this module managing it.

**A stale statement version is refused.** The client sends the version its form displayed;
if the wording in force has moved on, the user affirmed a statement this service is no
longer offering, and storing today's text against yesterday's affirmation would make the
record say something the user never read. The refusal reuses `attestation_not_affirmed` —
the rule enum has no separate category, and the shortest true statement is that the
current statement has not been affirmed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, ValidationFailedError
from src.core.config import get_settings
from src.core.ids import new_id
from src.models.audit_entry import AuditAction
from src.models.authorization_grant import AuthorizationGrant
from src.models.target import Target, TargetAttestation, TargetKind, TargetStatus
from src.repositories.base import OrganizationContext
from src.repositories.project import ProjectRepository
from src.repositories.target import TargetRepository, canonical_value
from src.services.audit import AuditService
from src.services.targets.validation import NormalizedTarget, TargetRefusedError, validate_target

log = structlog.get_logger(__name__)

#: FR-036. Enforced here so the refusal can name its category, and again by
#: `ck_targets_label_count` and the `varchar(32)[]` column type, which is what makes the
#: bound the database's rather than the form's (T017a).
MAX_LABELS = 16
MAX_LABEL_LENGTH = 32

_DUPLICATE = "A target in this project already holds that value."


def scan_eligible(target: Target, grant: AuthorizationGrant | None = None) -> bool:
    """The FR-027 answer for the row, denormalized for the list (contract `Target`).

    **Still false for anything *creation* can produce**, which is FR-046 rather than a
    stub: a claim is never a basis. What changed at T073 is that a target can acquire
    one, and at T089 that there are two ways to — an ownership proof that is current, or
    a grant that is live.

    Both are spelled as a question asked *now* rather than as a status column, and for
    one reason said twice: `has_current_verification` and `AuthorizationGrant.is_live`
    both compare a stored expiry against the clock, because nothing acts when either one
    lapses. Written the obvious way — `status in {verified, authorized}` — this function
    would keep reporting a target as scannable for the whole interval between its basis
    expiring and something happening to touch the row.

    **The grant is a parameter rather than a lookup.** This function is called once per
    row of a list, and a version that fetched its own grant would be an N+1 inside a
    renderer. The caller batches; `api/v1/targets.py` is where that happens.

    Authoritative per-host answers come from `eligibility.py`. This is the row's summary,
    and the two are different questions — a target can be broadly eligible while a
    specific host inside it is excluded.
    """
    if target.is_retired:
        return False
    if target.has_current_verification:
        return True
    return grant is not None and grant.is_live


class TargetService:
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
        self._repo = TargetRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._audit = AuditService(session)
        self._organization_id = context.organization_id
        self._actor = actor_user_id
        self._ip = ip_address
        self._ua = user_agent

    async def create(
        self,
        *,
        project_id: UUID,
        kind: str,
        raw_value: str,
        attestation_affirmed: bool,
        attestation_statement_version: str | None,
        note: str | None = None,
        labels: list[str] | None = None,
    ) -> Target:
        """Validate, normalize, attest, and write — in that order, for that reason.

        The project is resolved first so a target under another organization's project is
        *not found* rather than forbidden (FR-012): a 403 would confirm the id is real.
        """
        project = await self._projects.get(project_id)
        if project is None:
            raise NotFoundError("That project does not exist.")

        self._require_affirmed(attestation_affirmed, attestation_statement_version)
        normalized = self._validate(kind, raw_value)
        cleaned_labels = self._clean_labels(labels or [])

        target_kind = TargetKind(normalized.kind)
        value = canonical_value(
            target_kind,
            normalized=normalized.normalized_value,
            address=str(normalized.address) if normalized.address is not None else None,
            network=str(normalized.network) if normalized.network is not None else None,
        )
        if (
            await self._repo.find_duplicate(project_id=project_id, kind=target_kind, value=value)
            is not None
        ):
            raise ConflictError(_DUPLICATE, rule="duplicate_target")

        settings = get_settings()
        target = Target(
            id=new_id(),
            organization_id=self._organization_id,
            project_id=project_id,
            kind=target_kind,
            raw_value=normalized.raw_value,
            normalized_value=normalized.normalized_value,
            address=str(normalized.address) if normalized.address is not None else None,
            network=str(normalized.network) if normalized.network is not None else None,
            status=TargetStatus.UNVERIFIED,
            note=note,
            labels=cleaned_labels,
            version=1,
            created_by_user_id=self._actor,
        )
        self._repo.add(target)
        self._db.add(
            TargetAttestation(
                id=new_id(),
                organization_id=self._organization_id,
                target_id=target.id,
                attested_by_user_id=self._actor,
                # Stored verbatim, as shown — not a pointer to whatever this setting says
                # later. The claim is the artifact (ruling D5).
                statement_text=settings.attestation_statement_text,
                statement_version=settings.attestation_statement_version,
            )
        )
        await self._flush_or_conflict(target)

        await self._audit.record(
            action=AuditAction.TARGET_CREATED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={
                "target_kind": target.kind.value,
                "statement_version": settings.attestation_statement_version,
                "attested_by_user_id": str(self._actor),
            },
        )
        return target

    async def list_page(
        self,
        *,
        project_id: UUID,
        statuses: list[str] | None,
        kind: str | None,
        label: str | None,
        sort: str,
        order: str,
        limit: int,
        cursor_key: str | datetime | None,
        cursor_id: UUID | None,
    ) -> list[Target]:
        """T054 — one page of a project's targets.

        The project is resolved first, for the reason `create` gives: a project belonging
        to another organization must be *not found*, and a list that answered with an empty
        page instead would confirm the id is real while looking harmless.
        """
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")

        return await self._repo.list_page(
            project_id=project_id,
            statuses=[TargetStatus(value) for value in statuses] if statuses else None,
            kind=TargetKind(kind) if kind is not None else None,
            label=label,
            sort=sort,
            order=order,
            limit=limit,
            cursor_key=cursor_key,
            cursor_id=cursor_id,
        )

    async def get_detail(self, *, project_id: UUID, target_id: UUID) -> tuple[Target, Any]:
        """T056 — one target and its attestation (FR-018).

        **Retired targets are readable here.** `get_live` exists for the operations that
        act on live rows; retirement is reversible and hiding the row would leave a user
        unable to look at the thing they are deciding whether to restore.

        The project segment is checked rather than decorative: a real target id under the
        wrong project id is a miss, not a redirect.
        """
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")

        target = await self._repo.get(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError("That target does not exist.")

        attestation = (
            await self._db.execute(
                select(TargetAttestation).where(TargetAttestation.target_id == target_id)
            )
        ).scalar_one_or_none()
        if attestation is None:
            # SC-003's invariant, broken. Not a 404 — the target exists, and answering
            # "not found" would hide a data defect behind a routine response. There is no
            # honest detail view to render without the claim, so this fails loudly and
            # says which row to look at.
            log.error("target_attestation_missing", target_id=str(target_id))
            msg = f"target {target_id} has no attestation"
            raise RuntimeError(msg)

        return target, attestation

    # ── internals ─────────────────────────────────────────────────────────────

    def _require_affirmed(self, affirmed: bool, submitted_version: str | None) -> None:
        """FR-002 — NON-NEGOTIABLE, and the one refusal that must precede validation.

        Ordered before the value rules on purpose. A user who submits an unaffirmed form
        with a malformed domain has two problems, and the one worth reporting is the
        claim: fixing the typo would otherwise walk them straight into the same refusal.
        """
        current = get_settings().attestation_statement_version
        if not affirmed:
            raise ValidationFailedError(
                "Affirm the authorization statement before adding a target.",
                rule="attestation_not_affirmed",
                field="attestation.affirmed",
            )
        if submitted_version != current:
            log.info(
                "attestation_statement_version_stale",
                submitted=submitted_version,
                current=current,
            )
            raise ValidationFailedError(
                "The authorization statement has changed since this form was opened. "
                "Reload and read the current wording before affirming it.",
                rule="attestation_not_affirmed",
                field="attestation.statement_version",
            )

    def _validate(self, kind: str, raw_value: str) -> NormalizedTarget:
        try:
            return validate_target(kind, raw_value)  # type: ignore[arg-type]
        except TargetRefusedError as exc:
            raise ValidationFailedError(
                exc.message, rule=exc.rule, field="value", **exc.detail
            ) from exc

    def _clean_labels(self, labels: list[str]) -> list[str]:
        """Trim, drop blanks, de-duplicate, then measure (FR-036).

        Blanks are dropped rather than refused because a trailing empty chip is a UI
        artifact and not something a user meant; `ck_targets_label_non_empty` would turn
        one into a 500. Duplicates are collapsed for the same reason — asking for `prod`
        twice is the same request, not a mistake worth a refusal. **The count is measured
        after both**, so a user is never told they have seventeen labels when they typed
        sixteen and a stray comma.
        """
        seen: dict[str, None] = {}
        for label in labels:
            trimmed = label.strip()
            if not trimmed:
                continue
            if len(trimmed) > MAX_LABEL_LENGTH:
                raise ValidationFailedError(
                    f"Labels can be at most {MAX_LABEL_LENGTH} characters — `{trimmed[:40]}` "
                    f"is {len(trimmed)}.",
                    rule="label_too_long",
                    field="labels",
                )
            seen[trimmed] = None

        if len(seen) > MAX_LABELS:
            raise ValidationFailedError(
                f"A target can carry at most {MAX_LABELS} labels; this one has {len(seen)}.",
                rule="label_count_exceeded",
                field="labels",
            )
        return list(seen)

    async def _flush_or_conflict(self, target: Target) -> None:
        """The database's verdict on uniqueness, converted to the advisory check's answer.

        `ux_targets_project_value` is a partial unique index over a COALESCE expression,
        so the constraint name is the only reliable way to tell it from any other
        integrity failure — matching on the message text would quietly swallow a
        constraint this code has no answer for.
        """
        try:
            await self._db.flush()
            # `created_at`/`updated_at` are server defaults and are expired after flush;
            # reading them to render the response would lazy-load, and a lazy load inside
            # async is a MissingGreenlet crash rather than a slow query.
            await self._db.refresh(target)
        except IntegrityError as exc:
            cause = getattr(exc.orig, "__cause__", None)
            constraint = getattr(cause, "constraint_name", None)
            if constraint == "ux_targets_project_value" or (
                "ux_targets_project_value" in str(exc.orig)
            ):
                log.info("target_value_conflict_at_database")
                raise ConflictError(_DUPLICATE, rule="duplicate_target") from exc
            raise
