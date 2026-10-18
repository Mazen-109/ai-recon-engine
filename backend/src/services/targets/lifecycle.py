"""T036, T109 to T111 — a target's whole life: created under a claim, corrected, retired,
restored, removed (FR-001 to FR-008, FR-025, FR-030 to FR-034).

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

**T109 adds the four mutations, and one rule runs through all of them: an operation that
changes nothing does not increment `version`.** The counter is what every other reader's
`If-Match` is compared against, so bumping it for a no-op would invalidate their
preconditions on behalf of a request that asked for nothing — a conflict manufactured
rather than detected, which is the opposite of what FR-034 is for.
"""

from __future__ import annotations

from datetime import datetime
from ipaddress import IPv6Network, ip_network
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, ValidationFailedError
from src.core.config import get_settings
from src.core.ids import new_id
from src.core.security import utcnow
from src.models.audit_entry import AuditAction
from src.models.authorization_grant import AuthorizationGrant
from src.models.target import Target, TargetAttestation, TargetKind, TargetStatus
from src.repositories.base import OrganizationContext
from src.repositories.grant import GrantRepository
from src.repositories.project import ProjectRepository
from src.repositories.target import TargetRepository, canonical_value
from src.services.audit import AuditService
from src.services.scans.dispatch import stop_for_deletion
from src.services.targets.levels import publish_inventory
from src.services.targets.validation import NormalizedTarget, TargetRefusedError, validate_target

log = structlog.get_logger(__name__)

#: FR-036. Enforced here so the refusal can name its category, and again by
#: `ck_targets_label_count` and the `varchar(32)[]` column type, which is what makes the
#: bound the database's rather than the form's (T017a).
MAX_LABELS = 16
MAX_LABEL_LENGTH = 32

_DUPLICATE = "A target in this project already holds that value."
_NO_TARGET = "That target does not exist."


def require_version(target: Target, expected: int) -> None:
    """FR-034 — the precondition, compared against the row the caller means.

    Module-level and imported by `services/targets/grants.py`, because the contract puts
    `If-Match` on **all six** target mutations and two of them live over there. A second
    copy would be a second chance to disagree about what a conflict is, on a guard whose
    whole value is that it behaves identically everywhere — a client that learned the
    `409` shape from one route has to be right about the other five.

    Called **after** the target resolves, without exception. A `409` for an identifier
    that exists in another organization would confirm it is real, which is the whole of
    FR-012; the header check in `api/dependencies.py` runs earlier still and is safe there
    precisely because it reads no tenant data.
    """
    if target.version == expected:
        return
    log.info("target_version_conflict", target_id=str(target.id), supplied=expected)
    raise ConflictError(
        "This target changed since you loaded it. Reload to see the current state, then try again.",
        rule="version_conflict",
    )


def _value_of(target: Target) -> str:
    """The canonical value of a stored row, in the one spelling everything compares.

    A shorthand for `canonical_value` over the three columns, because four call sites
    below unpack the same row the same way and a fourth spelling of it is a fourth chance
    to compare a domain against an address column.
    """
    return canonical_value(
        target.kind,
        normalized=target.normalized_value,
        address=target.address,
        network=target.network,
    )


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


def address_count(target: Target) -> int | None:
    """T119 — how many addresses a range covers, for the list (US7 scenario 1).

    **Derived on read, not stored**, which is the opposite of what T119's task text asks
    for. There is nowhere to store it that would not be a denormalization of `network`:
    the count is a total function of the CIDR, so a column would be a second copy of a
    fact the row already holds, kept correct by nothing. It is also the cheapest kind of
    derived field there is: `exclusion_count` beside it costs a query per render, which is
    why `_render` takes it as a parameter — this one costs a parse.

    **Null for IPv6, and that is research R8 reaching the wire rather than a gap.** The
    cap is asymmetric for a measured reason — IPv4 by address count, IPv6 by prefix
    length — because an IPv6 range is a containment test and nothing will ever enumerate
    one. A `/48` holds 1.2e24 addresses: the number is true, does not fit the integer
    every JSON client assumes, and printing it beside an IPv4 `/24`'s `256` invites a
    comparison between a work queue and a set-membership question. This function is
    therefore the same rule `_check_size` enforces, spelled the same way, so the two
    cannot drift into disagreeing about what a count is for.

    Null for the other two kinds as well, and the two nulls mean the same thing — *this
    question does not apply*. An address is genuinely one address and a domain's host
    count is unknown rather than zero, so no single number is true of both; a field that
    meant "exactly one" in one row and "we have no idea" in the next would be worse than
    absent.
    """
    if target.kind is not TargetKind.RANGE or target.network is None:
        return None
    network = ip_network(target.network)
    if isinstance(network, IPv6Network):
        return None
    return int(network.num_addresses)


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
        # Read-only here, and only on the restore path: `basis_still_live` is the one fact
        # worth recording about a restore and it cannot be read off the target row. The
        # repository rather than `GrantService`, for the reason `api/v1/targets.py` gives
        # about keeping a record/revoke surface away from a path that only reads.
        self._grants = GrantRepository(session, context)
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
        await publish_inventory(self._repo)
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
            raise NotFoundError(_NO_TARGET)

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

    # ── T109 to T111 — maintaining the inventory over time ────────────────────

    async def edit(
        self,
        *,
        project_id: UUID,
        target_id: UUID,
        expected_version: int,
        value: str | None = None,
        note: str | None = None,
        note_set: bool = False,
        labels: list[str] | None = None,
    ) -> Target:
        """FR-030 — the same validation and duplicate rules as creation, and FR-025.

        **A submitted value is only an edit if it normalizes to something different.**
        That follows from FR-006 rather than being a convenience: casing, a trailing dot
        and an IDN spelling are one value, which is the premise the duplicate rule stands
        on. A form posts every field it displays, so treating a re-typed spelling as a
        change would cost the user a DNS round trip and a wait for touching a label.

        **The kind is the stored one and is not editable**; see `schemas/target.py`.

        Two bases are bound to the value and both go with it. The verification is FR-025
        and says so. The grant is the same argument one step further: FR-042 makes scope
        containment a *precondition* of the attachment, and it was checked against a value
        that no longer exists — so keeping the column would leave a row reporting
        `scan_eligible: true` and naming a basis while the resolver, which asks the grant
        about the candidate rather than about the row, refuses it. Detaching is recorded
        rather than silent: `grant.target_detached` carries `reason`, which is what makes
        this different from the silent clearing `GrantService.amend` refuses to do.
        """
        target = await self._require_target(project_id, target_id)
        require_version(target, expected_version)

        changed: list[str] = []
        detached: UUID | None = None
        if value is not None:
            moved, detached = self._apply_value(target, value)
            if moved:
                changed.append("value")
        if note_set:
            target.note = note
            changed.append("note")
        if labels is not None:
            target.labels = self._clean_labels(labels)
            changed.append("labels")

        if not changed:
            # Every submitted field already held the value it was given. Incrementing
            # here would invalidate every other reader's precondition on behalf of a
            # request that changed nothing — a conflict manufactured rather than detected.
            return target

        target.version += 1
        await self._flush_or_conflict(target)

        await self._audit.record(
            action=AuditAction.TARGET_UPDATED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"changed_fields": sorted(changed), "version": target.version},
        )
        if detached is not None:
            # A second entry rather than a field on the first, because it is a fact about
            # the *grant* and a reviewer asking "what happened to this engagement's
            # attachments" reads `grant.target_detached` — an edit buried inside a
            # `target.updated` entry would not appear in that answer at all.
            await self._audit.record(
                action=AuditAction.GRANT_TARGET_DETACHED,
                organization_id=self._organization_id,
                actor_user_id=self._actor,
                resource_type="target",
                resource_id=target.id,
                ip_address=self._ip,
                user_agent=self._ua,
                metadata={
                    "grant_id": str(detached),
                    "target_id": str(target.id),
                    "reason": "value_changed",
                },
            )
        await publish_inventory(self._repo)
        return target

    async def retire(self, *, project_id: UUID, target_id: UUID, expected_version: int) -> Target:
        """FR-031, FR-033 — out of the list and out of eligibility, and the value is free.

        `retired_from_status` is what makes this reversible rather than merely
        re-enterable: without it a restore would land on `unverified`, so retiring a
        verified domain for a week would cost a proof to undo and the cheapest way to keep
        one would be to never retire anything.

        Idempotent, and therefore not a version bump — see `edit` for why a no-op must not
        invalidate anyone's precondition.
        """
        target = await self._require_target(project_id, target_id)
        require_version(target, expected_version)
        if target.is_retired:
            return target

        target.retired_from_status = target.status
        target.status = TargetStatus.RETIRED
        target.retired_at = utcnow()
        target.version += 1
        await self._flush_or_conflict(target)

        await self._audit.record(
            action=AuditAction.TARGET_RETIRED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"retired_from_status": target.retired_from_status.value},
        )
        await publish_inventory(self._repo)
        return target

    async def restore(self, *, project_id: UUID, target_id: UUID, expected_version: int) -> Target:
        """Back to the state retirement interrupted — or as close as is still true.

        **The expiry kept running.** A proof that lapsed while the row was out of the list
        does not come back with it: `has_current_verification` compares a stored expiry
        against the clock, and writing `verified` back would be the one place a status
        column got to overrule it. `verified_at` is cleared with the status, because
        `ck_targets_verified_at_consistent` ties the two together and would refuse the
        half-written row anyway.

        **Retiring freed the value, so somebody may have taken it.** Refused rather than
        renamed on the user's behalf: there are two reasonable resolutions and only they
        can choose, which is the same call `services/projects.py` makes for a project name.
        """
        target = await self._require_target(project_id, target_id)
        require_version(target, expected_version)
        if not target.is_retired:
            return target

        if (
            await self._repo.find_duplicate(
                project_id=target.project_id,
                kind=target.kind,
                value=_value_of(target),
                exclude_id=target.id,
            )
            is not None
        ):
            raise ConflictError(
                "Another target in this project now holds that value. Remove or retire it, "
                "then restore this one.",
                rule="duplicate_target",
            )

        restored = target.retired_from_status or TargetStatus.UNVERIFIED
        if restored is TargetStatus.VERIFIED and not target.has_current_verification:
            self._discard_verification(target)
            restored = TargetStatus.UNVERIFIED

        target.status = restored
        target.retired_at = None
        target.retired_from_status = None
        target.version += 1
        await self._flush_or_conflict(target)

        grant = await self._attached_grant(target)
        await self._audit.record(
            action=AuditAction.TARGET_RESTORED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={
                "restored_to_status": target.status.value,
                # The one fact a reviewer wants about a restore: did it come back
                # scannable? Asked of the clock and the grant rather than read off the
                # status column, for the reason `scan_eligible` gives.
                "basis_still_live": scan_eligible(target, grant),
            },
        )
        await publish_inventory(self._repo)
        return target

    async def delete(self, *, project_id: UUID, target_id: UUID, expected_version: int) -> None:
        """FR-032 — the row goes, the audit entries stay.

        The entry is written **after** the delete is known to have happened and describes
        the row it removed, because it is the only remaining evidence the target existed.

        A conditional delete, so the database decides who won: two tabs both pass the
        lookup above, and an ORM delete of an already-removed row succeeds silently, which
        would tell both callers they destroyed a target.

        **T111 asks this to refuse when a grant attachment would be orphaned by
        `ON DELETE RESTRICT`, and that constraint runs the other way.** It is on
        `targets.authorization_grant_id` and protects the *grant* from disappearing under
        a target that stands on it; `repositories/target.py` recorded the direction at
        T026. Every foreign key pointing *at* `targets` cascades, so no orphan of the kind
        the task describes is reachable in this schema. What is kept is the backstop the
        task was reaching for: an integrity failure on this path becomes a refusal naming
        the obstruction rather than a 500, so the day a `RESTRICT` does arrive it is a
        message rather than a stack trace.
        """
        target = await self._require_target(project_id, target_id)
        require_version(target, expected_version)

        kind, value = target.kind.value, _value_of(target)
        # Spec 004, FR-034: active scans stop through FR-010 edges before the cascade
        # removes them, so their audit entries record how each one ended.
        await stop_for_deletion(
            self._db, OrganizationContext(self._organization_id), target_id=target.id
        )
        try:
            removed = await self._repo.delete_if_present(target.id)
        except IntegrityError as exc:
            log.info("target_delete_restricted", target_id=str(target.id))
            raise ConflictError(
                "Something still depends on this target, so it was not deleted.",
            ) from exc
        if not removed:
            raise NotFoundError(_NO_TARGET)

        await self._audit.record(
            action=AuditAction.TARGET_DELETED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="target",
            resource_id=target.id,
            ip_address=self._ip,
            user_agent=self._ua,
            # The value, because the row is gone and an entry saying only "a target was
            # deleted" is unreviewable. The **normalized** form: a confusable is worth
            # showing beside the original in the UI and is not worth preserving forever in
            # a record an incident responder reads under pressure (T025).
            metadata={"target_kind": kind, "normalized_value": value},
        )
        await self._db.flush()
        await publish_inventory(self._repo)

    # ── internals ─────────────────────────────────────────────────────────────

    async def _require_target(self, project_id: UUID, target_id: UUID) -> Target:
        """Resolve a target under a project this organization owns — **retired included**.

        `GrantService` reaches for `get_live` and is right to: attaching a grant to a
        retired target would record a basis for something out of scope. These four
        operations are the ones retirement does not remove — a retired target is restored,
        deleted, and corrected before either, and a lookup that hid it would leave a user
        unable to act on the row they are looking at.
        """
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")
        target = await self._repo.get(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError(_NO_TARGET)
        return target

    def _apply_value(self, target: Target, submitted: str) -> tuple[bool, UUID | None]:
        """Validate a submitted value and write it.

        Returns whether the value moved, and the grant that stopped being its basis if
        one did — the caller audits that separately, because it is a fact about the grant.

        Uniqueness is left to `_flush_or_conflict` and the index behind it, rather than
        pre-checked here. That is the division `create` already makes and the reason is
        sharper on this path: the row being edited is itself in the table, so a pre-check
        would need `exclude_id` to avoid reporting the target as a collision with itself,
        and the partial unique index gets that right without being told.
        """
        normalized = self._validate(target.kind.value, submitted)
        candidate = canonical_value(
            target.kind,
            normalized=normalized.normalized_value,
            address=str(normalized.address) if normalized.address is not None else None,
            network=str(normalized.network) if normalized.network is not None else None,
        )
        if candidate == _value_of(target):
            return False, None

        target.raw_value = normalized.raw_value
        target.normalized_value = normalized.normalized_value
        target.address = str(normalized.address) if normalized.address is not None else None
        target.network = str(normalized.network) if normalized.network is not None else None
        self._discard_verification(target)
        return True, self._drop_grant(target)

    def _discard_verification(self, target: Target) -> None:
        """FR-025 — a proof is bound to the value that was proven.

        Both columns move together and so does `retired_from_status`, because
        `ck_targets_verified_at_consistent` reads them as one fact: on a retired row the
        proof is recorded in the status retirement interrupted, and clearing `verified_at`
        without it would leave the constraint refusing a write the user was told succeeded.
        """
        target.verified_at = None
        target.verification_expires_at = None
        if target.status in {TargetStatus.VERIFIED, TargetStatus.VERIFICATION_FAILED}:
            target.status = TargetStatus.UNVERIFIED
        if target.retired_from_status in {
            TargetStatus.VERIFIED,
            TargetStatus.VERIFICATION_FAILED,
        }:
            target.retired_from_status = TargetStatus.UNVERIFIED

    def _drop_grant(self, target: Target) -> UUID | None:
        """Detach on a value change, and demote whichever status column named it.

        Both columns are cleared because `ck_targets_authorized_has_grant` covers both: a
        retired row that was `authorized` when it was retired still requires the
        attachment, so a detach that only looked at `status` would be refused by the
        database on exactly the rows a user is most likely to be tidying up.

        `unverified` rather than `_demote`'s "verified if a proof was ever recorded":
        `_discard_verification` has already run, so there is no proof to fall back to.
        """
        previous = target.authorization_grant_id
        if previous is None:
            return None

        target.authorization_grant_id = None
        if target.status is TargetStatus.AUTHORIZED:
            target.status = TargetStatus.UNVERIFIED
        if target.retired_from_status is TargetStatus.AUTHORIZED:
            target.retired_from_status = TargetStatus.UNVERIFIED
        return previous

    async def _attached_grant(self, target: Target) -> AuthorizationGrant | None:
        if target.authorization_grant_id is None:
            return None
        return await self._grants.get(target.authorization_grant_id)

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
