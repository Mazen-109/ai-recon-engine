"""T037, T038, T055 — creating a scan, in the API process (FR-002 to FR-008).

**Eligibility first, and nothing exists until it says yes.** `create_scan` asks Spec 003's
resolver about the target's current value before it writes a row. A *no* writes no scan
and no instruction: it raises, and the refusal is audited in a transaction of its own,
because the request's transaction is about to roll back and would take the evidence with
it (the pattern `durable_tenant_transaction` was written for in Spec 001). A *yes* names
its basis, and the basis is copied onto the scan as a snapshot (research R6).

**One transaction holds the scan, its creation transition, its `scan.run` instruction and
its `scan.created` audit entry** (FR-004). Commit, and all four exist; roll back, and none
does. Nothing is published from here — the relay publishes after commit (research R1).

**FR-007 and FR-008 are decided by the database.** A check-then-insert would race, so the
insert happens inside a savepoint and the unique indexes give the verdict: an
`Idempotency-Key` already used within 24 hours returns the scan it named, and a target
that already has an active scan is refused with that scan's id.

**Stopping a scan is here too** (T061, T063): a user's cancellation, and the stop that
target and project deletion perform before the cascade (FR-034). Both lock the scan row
first, the lock the worker takes before it records an outcome, so a cancellation racing
a success is decided by whichever commits first and the loser reads the winner's state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import ConflictError, NotFoundError, UnprocessableError
from src.core.correlation import get_correlation_id
from src.core.db import durable_tenant_transaction
from src.core.ids import new_id
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.outbox import InstructionKind
from src.models.scan import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    Scan,
    ScanBasis,
    ScanReason,
    ScanState,
)
from src.models.target import Target
from src.repositories.base import OrganizationContext
from src.repositories.outbox import OutboxRepository
from src.repositories.project import ProjectRepository
from src.repositories.scan import IdempotencyKeyTakenError, ScanAlreadyActiveError, ScanRepository
from src.repositories.target import TargetRepository, canonical_value
from src.services.audit import AuditService
from src.services.scans.backends.hexstrike.profiles import ScanProfile
from src.services.scans.lifecycle import apply_transition, record_creation, record_scan_audit
from src.services.targets.eligibility import EligibilityResolver

log = structlog.get_logger(__name__)

#: FR-026 — a user may retry a scan that was not allowed to run, or could not finish.
RETRYABLE_STATES = frozenset({ScanState.FAILED, ScanState.BLOCKED})

#: FR-007 — how long an `Idempotency-Key` names the scan it created.
IDEMPOTENCY_WINDOW = timedelta(hours=24)

_NO_TARGET = "That target does not exist."


def _validated_profile(profile: str | None) -> str | None:
    """Reject a profile string the backend does not define before it reaches a scan row.

    None is the pre-006 preflight-only path and stays None. Anything else must be a member
    of `ScanProfile`, so a typo is a `422` at creation rather than a worker crash later.
    """
    if profile is None:
        return None
    try:
        return ScanProfile(profile).value
    except ValueError as exc:
        raise UnprocessableError(
            "Unknown scan profile.",
            error_code="scan_profile_unknown",
            rule="scan_profile_unknown",
        ) from exc


def target_value(target: Target) -> str:
    """The value a scan records and every later step compares (FR-003, FR-018)."""
    return canonical_value(
        target.kind,
        normalized=target.normalized_value,
        address=target.address,
        network=target.network,
    )


@dataclass(frozen=True, slots=True)
class Created:
    scan: Scan
    #: False when an `Idempotency-Key` matched and an earlier scan was returned.
    created: bool


@dataclass(frozen=True, slots=True)
class Cancellation:
    scan: Scan
    #: True when the scan is Cancelled now; False when a worker still has to stop it.
    finished: bool


class ScanDispatcher:
    """Scan creation for one organization and one acting user."""

    def __init__(
        self, session: AsyncSession, context: OrganizationContext, *, actor_user_id: UUID
    ) -> None:
        self._session = session
        self._context = context
        self._actor = actor_user_id
        self._scans = ScanRepository(session, context)
        self._targets = TargetRepository(session, context)
        self._projects = ProjectRepository(session, context)
        self._outbox = OutboxRepository(session, context)

    async def create_scan(
        self,
        *,
        project_id: UUID,
        target_id: UUID,
        idempotency_key: str | None = None,
        retry_of_scan_id: UUID | None = None,
        profile: str | None = None,
    ) -> Created:
        if idempotency_key is not None:
            earlier = await self._earlier(idempotency_key)
            if earlier is not None:
                return Created(earlier, created=False)

        target = await self._require_target(project_id, target_id)
        value = target_value(target)
        decision = await EligibilityResolver(self._session, self._context).resolve(value)
        if not decision.eligible:
            await self._refuse(target, eligibility_reason=decision.reason.value)
            raise UnprocessableError(
                "This target is not eligible for scanning.",
                error_code="scan_target_ineligible",
                rule="scan_target_ineligible",
                eligibility_reason=decision.reason.value,
            )
        # `Decision.allow` cannot be built without a basis, so this is an invariant, not
        # a branch: the assert documents it for the type checker and fails closed.
        assert decision.basis is not None

        scan = Scan(
            id=new_id(),
            project_id=target.project_id,
            target_id=target.id,
            target_value=value,
            target_kind=target.kind,
            profile=_validated_profile(profile),
            state=ScanState.QUEUED.value,
            basis=ScanBasis(decision.basis.value).value,
            basis_grant_id=decision.basis_grant_id,
            basis_target_id=decision.matched_target_id,
            created_by_user_id=self._actor,
            retry_of_scan_id=retry_of_scan_id,
            correlation_id=_request_correlation_id(),
            idempotency_key=idempotency_key,
        )
        try:
            await self._scans.insert(scan)
        except IdempotencyKeyTakenError:
            # A concurrent request with this key committed first; its scan is the answer.
            winner = await self._scans.find_by_idempotency_key(idempotency_key or "")
            if winner is None:  # pragma: no cover - the index said it exists
                raise
            return Created(winner, created=False)
        except ScanAlreadyActiveError as exc:
            if idempotency_key is not None:
                winner = await self._scans.find_by_idempotency_key(idempotency_key)
                if winner is not None:
                    return Created(winner, created=False)
            await self._refuse(target, reason="scan_already_active")
            raise ConflictError(
                "This target already has a scan in progress.",
                error_code="scan_already_active",
                rule="scan_already_active",
                active_scan_id=str(exc.active_scan_id) if exc.active_scan_id else None,
            ) from exc

        await record_creation(self._session, scan)
        self._outbox.enqueue(InstructionKind.SCAN_RUN, scan.id, correlation_id=scan.correlation_id)
        await record_scan_audit(
            self._session, scan, AuditAction.SCAN_CREATED, actor_user_id=self._actor
        )
        log.info("scan_created", scan_id=str(scan.id), target_id=str(target.id), basis=scan.basis)
        return Created(scan, created=True)

    async def retry_scan(self, scan_id: UUID, *, idempotency_key: str | None = None) -> Created:
        """T070, FR-026 — a Failed or Blocked scan, tried again as a **new** scan.

        It goes through `create_scan`, so eligibility is asked afresh (a lapsed basis is
        `422`, not a resumption) and FR-008 still holds (`409 scan_already_active`). The
        retried scan is not touched; the new one names it in `retry_of_scan_id`, and
        `scan.retried` records the link.
        """
        original = await self._scans.get(scan_id)
        if original is None:
            raise NotFoundError("That scan does not exist.")
        if ScanState(original.state) not in RETRYABLE_STATES:
            raise ConflictError(
                "Only a failed or blocked scan can be retried.",
                error_code="scan_not_retryable",
                rule="scan_not_retryable",
            )
        result = await self.create_scan(
            project_id=original.project_id,
            target_id=original.target_id,
            idempotency_key=idempotency_key,
            retry_of_scan_id=original.id,
            profile=original.profile,
        )
        if result.created:
            await record_scan_audit(
                self._session, result.scan, AuditAction.SCAN_RETRIED, actor_user_id=self._actor
            )
        return result

    async def cancel_scan(self, scan_id: UUID) -> Cancellation:
        """FR-023 — Queued ends at once; Running asks the worker to stop.

        A scan already Cancelling is answered as accepted with no effect and no second
        audit entry (US3 AS4). A terminal scan is `409 scan_terminal` naming the state it
        actually reached, which is how the loser of a race with success learns the result.
        """
        scan = await self._scans.get_for_update(scan_id)
        if scan is None:
            raise NotFoundError("That scan does not exist.")
        state = ScanState(scan.state)
        if state in TERMINAL_STATES:
            raise ConflictError(
                f"This scan has already ended ({state.value}).",
                error_code="scan_terminal",
                rule="scan_terminal",
                state=state.value,
            )
        if state is ScanState.CANCELLING:
            return Cancellation(scan, finished=False)
        to_state = ScanState.CANCELLED if state is ScanState.QUEUED else ScanState.CANCELLING
        await apply_transition(
            self._session,
            scan,
            to_state,
            ScanReason.CANCELLED_BY_USER,
            actor_user_id=self._actor,
            values={"cancelled_by_user_id": self._actor},
        )
        log.info("scan_cancel_requested", scan_id=str(scan.id), to_state=to_state.value)
        return Cancellation(scan, finished=to_state is ScanState.CANCELLED)

    async def _earlier(self, key: str) -> Scan | None:
        scan = await self._scans.find_by_idempotency_key(key)
        if scan is None:
            return None
        if datetime.now(UTC) - scan.created_at < IDEMPOTENCY_WINDOW:
            return scan
        await self._scans.release_idempotency_key(scan.id)
        return None

    async def _require_target(self, project_id: UUID, target_id: UUID) -> Target:
        """A target under a project this organization owns, or `404` (FR-012)."""
        if await self._projects.get(project_id) is None:
            raise NotFoundError("That project does not exist.")
        target = await self._targets.get(target_id)
        if target is None or target.project_id != project_id:
            raise NotFoundError(_NO_TARGET)
        return target

    async def _refuse(
        self, target: Target, *, eligibility_reason: str | None = None, reason: str | None = None
    ) -> None:
        """`scan.refused`, committed even though the request is about to fail (FR-006).

        Its own transaction, bound to the same tenant: the caller raises next, which rolls
        the request back, and a refusal that left no record would be the one decision an
        incident responder most needs and could not find. `resource_id` is null because no
        scan exists; the target is named in metadata instead.
        """
        metadata: dict[str, str] = {
            "target_id": str(target.id),
            "project_id": str(target.project_id),
        }
        if eligibility_reason is not None:
            metadata["eligibility_reason"] = eligibility_reason
        if reason is not None:
            metadata["reason"] = reason
        async with durable_tenant_transaction(self._context.organization_id) as audit_db:
            await AuditService(audit_db).record(
                action=AuditAction.SCAN_REFUSED,
                organization_id=self._context.organization_id,
                actor_user_id=self._actor,
                outcome=AuditOutcome.FAILURE,
                resource_type="scan",
                resource_id=None,
                metadata=metadata,
            )
        log.info(
            "scan_refused",
            target_id=str(target.id),
            eligibility_reason=eligibility_reason,
            reason=reason,
        )


async def stop_for_deletion(
    session: AsyncSession,
    context: OrganizationContext,
    *,
    target_id: UUID | None = None,
    project_id: UUID | None = None,
) -> int:
    """T063, FR-034 — stop every active scan a deletion is about to cascade away.

    Only FR-010 edges, each with reason `target_deleted`: Queued → Cancelled, Running →
    Cancelling → Cancelled, Cancelling → Cancelled. Every one ends terminal inside the
    deleting transaction, so `apply_transition` writes `scan.cancelled` with the basis in
    its metadata — the record that says which basis authorized a scan whose row is about
    to disappear. A worker still holding one finds it gone and does nothing.
    """
    scope = Scan.target_id == target_id if target_id is not None else Scan.project_id == project_id
    rows = await session.execute(
        select(Scan)
        .where(
            Scan.organization_id == context.organization_id,
            scope,
            Scan.state.in_([s.value for s in ACTIVE_STATES]),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    stopped = 0
    for scan in rows.scalars():
        if scan.state == ScanState.RUNNING.value:
            await apply_transition(session, scan, ScanState.CANCELLING, ScanReason.TARGET_DELETED)
        await apply_transition(session, scan, ScanState.CANCELLED, ScanReason.TARGET_DELETED)
        stopped += 1
    return stopped


def _request_correlation_id() -> UUID:
    raw = get_correlation_id()
    try:
        return UUID(raw) if raw else new_id()
    except ValueError:
        return new_id()
