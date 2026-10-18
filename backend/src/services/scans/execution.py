"""T040 to T043, T056 — running a scan, in the worker (FR-012 to FR-022).

Three things happen to a `scan.run` instruction, each in its own transaction:

1. **The take.** Under a transaction-scoped advisory lock on the organization, the scan
   row is locked and read. If it is Queued, the **per-step guard** runs first — a scan
   whose authority lapsed while it waited is Blocked here with no attempt (SC-004). Then
   FR-019's count: at or above the organization's limit, the scan stays Queued and a
   deferred `scan.run` is written for a few seconds later (research R9). Otherwise one
   conditional update takes it Queued → Running, sets the lease and the deadline, opens
   attempt *n*, and arms a `scan.lease_check` for just after the lease would lapse.

   A Running scan whose lease has already lapsed is taken over as **two transitions in
   one transaction**, Running → Queued `worker_lost` then Queued → Running, so every
   recorded change is an FR-010 edge (research R3). One whose lease is current belongs
   to another worker, and this delivery is a duplicate: it does nothing (FR-016).

2. **The step, after the guard again.** Immediately before each step the guard asks
   Spec 003's resolver about the scan's value and compares that value with the target's
   current one (FR-018). Any *no* is `apply_transition(→ blocked)`, and the step does not
   run. **Nothing added to the step list may run before the guard** — it is the loop's
   first statement, not a step of its own. While the step runs, the lease is renewed
   every few seconds; a renewal that finds the lease gone abandons the step.

3. **The outcome**, guarded on the lease. A late result from an attempt whose lease was
   taken over finds `lease_owner` changed and is discarded (FR-012).

The instruction that caused all this is marked done when the attempt ends, or dead when
retries are exhausted (FR-025) — not at the take, so a worker that dies mid-step leaves
it dispatched rather than claiming it finished.
"""

from __future__ import annotations

import asyncio
import os
import socket
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.db import get_sessionmaker, set_org_context
from src.models.outbox import InstructionKind, OutboxInstruction
from src.models.scan import AttemptOutcome, Scan, ScanAttempt, ScanReason, ScanState
from src.models.target import TargetKind
from src.repositories.base import OrganizationContext
from src.repositories.outbox import OutboxRepository
from src.repositories.scan import ScanRepository
from src.repositories.target import TargetRepository
from src.services.scans.dispatch import target_value
from src.services.scans.lifecycle import Lost, apply_transition, resolve_stop
from src.services.scans.preflight import (
    Clear,
    Denied,
    NoAddresses,
    PreflightResult,
    TryAgain,
    preflight,
)
from src.services.scans.resolver import PreflightResolver, get_resolver
from src.services.targets.eligibility import EligibilityResolver

log = structlog.get_logger(__name__)

#: How long after a lease's expiry its `scan.lease_check` fires.
LEASE_CHECK_GRACE = timedelta(seconds=5)

#: How often a running step looks for a cancellation (T062). SC-005 allows 10 s from the
#: request to Cancelled; this plus one transaction leaves most of it unspent.
CANCEL_CHECK_SECONDS = 2.0

_PROCESS_WORKER: str | None = None


def worker_identity() -> str:
    """This process's name on a lease: host, pid, and a nonce so a reused pid differs."""
    global _PROCESS_WORKER
    if _PROCESS_WORKER is None or f":{os.getpid()}:" not in _PROCESS_WORKER:
        _PROCESS_WORKER = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
    return _PROCESS_WORKER


@asynccontextmanager
async def tenant_transaction(context: OrganizationContext) -> AsyncIterator[AsyncSession]:
    """One transaction, bound to `context` before its first statement (research R4).

    The binding is transaction-local, so every transaction a worker opens binds again.
    `tests/integration/test_worker_tenancy.py` fails any tenant statement that runs first.
    """
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, context.organization_id)
        yield session


# ── The per-step guard (T056) ──────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Stop:
    """Why the guard refused the next step."""

    reason: ScanReason
    eligibility_reason: str | None = None


async def guard(session: AsyncSession, context: OrganizationContext, scan: Scan) -> Stop | None:
    """FR-018 — may this scan take its next step, right now?

    Two questions, value first. A target whose value changed is not the target the scan
    was authorized against, whatever the resolver would say about the new value. Then
    the resolver, about the value the scan was created for. It never raises and fails
    closed as `resolution_failed`, which is Blocked like any other *no* and never retried
    (research R6): retrying an authorization check that could not be read is how a
    failure becomes permission.
    """
    target = await TargetRepository(session, context).get(scan.target_id)
    if target is None:
        return Stop(ScanReason.TARGET_NO_LONGER_ELIGIBLE, "no_matching_target")
    if target_value(target) != scan.target_value:
        return Stop(ScanReason.TARGET_CHANGED)
    decision = await EligibilityResolver(session, context).resolve(scan.target_value)
    if not decision.eligible:
        return Stop(ScanReason.TARGET_NO_LONGER_ELIGIBLE, decision.reason.value)
    return None


async def _block(session: AsyncSession, scan: Scan, stop: Stop, *, lease_owner: str | None) -> None:
    """Apply a guard's *no*, through T008's precedence: Cancelling ends Cancelled."""
    current = ScanState(scan.state)
    intended = resolve_stop(
        current,
        ScanState.BLOCKED,
        stop.reason,
        pending_cancel_reason=ScanReason(scan.reason) if scan.reason else None,
    )
    await apply_transition(
        session,
        scan,
        intended.to_state,
        intended.reason,
        lease_owner=lease_owner,
        attempt=scan.attempt_count or None,
        eligibility_reason=(
            stop.eligibility_reason if intended.to_state is ScanState.BLOCKED else None
        ),
    )
    log.info(
        "scan_blocked",
        scan_id=str(scan.id),
        reason=stop.reason.value,
        eligibility_reason=stop.eligibility_reason,
    )


# ── Helpers on one transaction ─────────────────────────────────────────────────


async def _now(session: AsyncSession) -> datetime:
    """The database's clock. Leases are compared against it, never the worker's."""
    return (await session.execute(select(func.now()))).scalar_one()


async def _lock_organization(session: AsyncSession, context: OrganizationContext) -> None:
    """Serialize takes within one organization only (research R9)."""
    await session.execute(
        select(
            func.pg_advisory_xact_lock(
                func.hashtextextended(f"scan_take:{context.organization_id}", 0)
            )
        )
    )


async def _end_attempt(
    scans: ScanRepository,
    scan: Scan,
    now: datetime,
    outcome: AttemptOutcome,
    *,
    error_code: str | None = None,
    addresses: tuple[str, ...] | None = None,
) -> None:
    attempt = await scans.current_attempt(scan)
    if attempt is None or attempt.outcome is not None:
        return
    attempt.outcome = outcome.value
    attempt.ended_at = now
    attempt.error_code = error_code
    if addresses is not None:
        attempt.resolved_addresses = list(addresses)


def retry_delay(attempt: int) -> timedelta:
    """FR-024's backoff: base * 3^(n-1), capped."""
    settings = get_settings()
    seconds = min(
        settings.scan_retry_base_seconds * 3 ** (attempt - 1), settings.scan_retry_cap_seconds
    )
    return timedelta(seconds=seconds)


# ── 1. The take (T040, T041a) ──────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Taken:
    scan_id: UUID
    attempt: int


async def _take(
    session: AsyncSession,
    context: OrganizationContext,
    instruction: OutboxInstruction,
    worker: str,
) -> Taken | None:
    settings = get_settings()
    scans = ScanRepository(session, context)
    outbox = OutboxRepository(session, context)

    await _lock_organization(session, context)
    now = await _now(session)
    scan = await scans.get_for_update(instruction.subject_id)
    if scan is None:
        # Deleted while the instruction was in flight (FR-034). Nothing to do.
        await outbox.finish(instruction.id)
        return None

    state = ScanState(scan.state)
    if state is ScanState.RUNNING:
        if scan.lease_expires_at is not None and scan.lease_expires_at > now:
            # Another worker holds it: this delivery is a duplicate (FR-016).
            await outbox.finish(instruction.id)
            return None
        if not await _recover(session, scans, scan, now):
            await outbox.finish(instruction.id)
            return None
        state = ScanState.QUEUED
    if state is ScanState.CANCELLING:
        await _complete_cancel(session, scans, scan, now, lease_owner=None)
        await outbox.finish(instruction.id)
        return None
    if state is not ScanState.QUEUED:
        await outbox.finish(instruction.id)
        return None

    stop = await guard(session, context, scan)
    if stop is not None:
        await _block(session, scan, stop, lease_owner=None)
        await outbox.finish(instruction.id)
        return None

    if await scans.count_running() >= settings.scan_max_running_per_org:
        outbox.enqueue(
            InstructionKind.SCAN_RUN,
            scan.id,
            available_at=now + timedelta(seconds=settings.scan_capacity_wait_seconds),
            correlation_id=scan.correlation_id,
        )
        await outbox.finish(instruction.id)
        log.info("scan_waiting_for_capacity", scan_id=str(scan.id))
        return None

    number = scan.attempt_count + 1
    lease_until = now + timedelta(seconds=settings.scan_lease_seconds)
    taken = await apply_transition(
        session,
        scan,
        ScanState.RUNNING,
        attempt=number,
        values={
            "lease_owner": worker,
            "lease_expires_at": lease_until,
            "attempt_count": number,
            "started_at": func.coalesce(Scan.started_at, now),
            "deadline_at": func.coalesce(
                Scan.deadline_at, now + timedelta(seconds=settings.scan_max_duration_seconds)
            ),
        },
    )
    if isinstance(taken, Lost):  # pragma: no cover - the row is locked by this transaction
        await outbox.finish(instruction.id)
        return None
    session.add(
        ScanAttempt(
            organization_id=scan.organization_id,
            scan_id=scan.id,
            number=number,
            worker=worker,
            started_at=now,
        )
    )
    outbox.enqueue(
        InstructionKind.SCAN_LEASE_CHECK,
        scan.id,
        available_at=lease_until + LEASE_CHECK_GRACE,
        correlation_id=scan.correlation_id,
    )
    if number == 1 and scan.deadline_at is not None:
        # T068. Armed once: the deadline is set at the first take and kept across retries
        # and takeovers, so later takes would only add duplicates of the same instruction.
        outbox.enqueue(
            InstructionKind.SCAN_DEADLINE,
            scan.id,
            available_at=scan.deadline_at,
            correlation_id=scan.correlation_id,
        )
    await session.flush()
    log.info("scan_taken", scan_id=str(scan.id), attempt=number)
    return Taken(scan.id, number)


async def _recover(session: AsyncSession, scans: ScanRepository, scan: Scan, now: datetime) -> bool:
    """A lapsed lease: Running → Queued `worker_lost`, guarded on the old owner."""
    await _end_attempt(scans, scan, now, AttemptOutcome.LEASE_LOST, error_code="lease_lost")
    result = await apply_transition(
        session,
        scan,
        ScanState.QUEUED,
        ScanReason.WORKER_LOST,
        lease_owner=scan.lease_owner,
        attempt=scan.attempt_count or None,
    )
    if isinstance(result, Lost):
        return False
    log.warning("scan_worker_lost", scan_id=str(scan.id), attempt=scan.attempt_count)
    return True


async def _complete_cancel(
    session: AsyncSession,
    scans: ScanRepository,
    scan: Scan,
    now: datetime,
    *,
    lease_owner: str | None,
) -> None:
    """Cancelling → Cancelled, with the reason it entered Cancelling with."""
    await _end_attempt(scans, scan, now, AttemptOutcome.CANCELLED)
    reason = ScanReason(scan.reason) if scan.reason else ScanReason.CANCELLED_BY_USER
    # The person who asked is the actor of `scan.cancelled`, not the worker that finished
    # the job; a deletion has no such person, and the system records it (data-model).
    await apply_transition(
        session,
        scan,
        ScanState.CANCELLED,
        reason,
        lease_owner=lease_owner,
        attempt=scan.attempt_count or None,
        actor_user_id=scan.cancelled_by_user_id,
    )


# ── 2. The step, with the lease renewed (T041) ─────────────────────────────────


class _LeaseGone:
    """The lease was not renewed: another worker has the scan, or it was cancelled."""


async def _with_lease(
    context: OrganizationContext,
    scan_id: UUID,
    worker: str,
    step: Coroutine[Any, Any, PreflightResult],
) -> PreflightResult | _LeaseGone:
    """Run `step`, renewing the lease on every tick until it ends.

    The tick is the shorter of the renewal interval and `CANCEL_CHECK_SECONDS`, because
    a renewal is also the cancellation check: it only succeeds while the scan is Running,
    so a scan moved to Cancelling stops at the next tick. Renewing every 15 s would let a
    held step outlive SC-005's 10 s; renewing more often than configured costs one
    conditional `UPDATE` and is never wrong.
    """
    task = asyncio.ensure_future(step)
    interval = min(get_settings().scan_lease_renew_seconds, CANCEL_CHECK_SECONDS)
    lease = get_settings().scan_lease_seconds
    while True:
        done, _ = await asyncio.wait({task}, timeout=interval)
        if task in done:
            return task.result()
        async with tenant_transaction(context) as session:
            held = await ScanRepository(session, context).renew_lease(scan_id, worker, lease)
        if not held:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            log.info("scan_step_abandoned", scan_id=str(scan_id))
            return _LeaseGone()


# ── 3. The outcome ──────────────────────────────────────────────────────────────


async def _record(
    session: AsyncSession,
    context: OrganizationContext,
    instruction: OutboxInstruction,
    scan_id: UUID,
    worker: str,
    result: PreflightResult | _LeaseGone,
) -> None:
    settings = get_settings()
    scans = ScanRepository(session, context)
    outbox = OutboxRepository(session, context)
    now = await _now(session)
    scan = await scans.get_for_update(scan_id)
    if scan is None:
        await outbox.finish(instruction.id)
        return
    if scan.lease_owner != worker:
        # Taken over while this attempt ran: its result is discarded (FR-012).
        log.info("scan_late_result_discarded", scan_id=str(scan_id))
        await outbox.finish(instruction.id)
        return
    if scan.state == ScanState.CANCELLING.value:
        await _complete_cancel(session, scans, scan, now, lease_owner=worker)
        await outbox.finish(instruction.id)
        return
    if isinstance(result, _LeaseGone) or scan.state != ScanState.RUNNING.value:
        await outbox.finish(instruction.id)
        return

    dead = False
    if isinstance(result, Clear):
        await _end_attempt(scans, scan, now, AttemptOutcome.SUCCEEDED, addresses=result.addresses)
        await apply_transition(
            session, scan, ScanState.SUCCEEDED, lease_owner=worker, attempt=scan.attempt_count
        )
    elif isinstance(result, Denied):
        await _end_attempt(
            scans,
            scan,
            now,
            AttemptOutcome.BLOCKED,
            error_code=ScanReason.DENIED_BY_DENYLIST.value,
            addresses=result.addresses,
        )
        await apply_transition(
            session,
            scan,
            ScanState.BLOCKED,
            ScanReason.DENIED_BY_DENYLIST,
            lease_owner=worker,
            attempt=scan.attempt_count,
        )
        log.info("scan_denylisted", scan_id=str(scan.id), rule=result.rule)
    elif isinstance(result, NoAddresses):
        await _end_attempt(
            scans, scan, now, AttemptOutcome.FAILED, error_code=ScanReason.UNRESOLVABLE.value
        )
        await apply_transition(
            session,
            scan,
            ScanState.FAILED,
            ScanReason.UNRESOLVABLE,
            lease_owner=worker,
            attempt=scan.attempt_count,
        )
    else:
        assert isinstance(result, TryAgain)
        await _end_attempt(scans, scan, now, AttemptOutcome.TRANSIENT_ERROR, error_code=result.code)
        if scan.attempt_count <= settings.scan_max_retries:
            attempt = scan.attempt_count
            await apply_transition(
                session,
                scan,
                ScanState.QUEUED,
                ScanReason.RETRY_SCHEDULED,
                lease_owner=worker,
                attempt=attempt,
            )
            outbox.enqueue(
                InstructionKind.SCAN_RUN,
                scan.id,
                available_at=now + retry_delay(attempt),
                correlation_id=scan.correlation_id,
            )
        else:
            await apply_transition(
                session,
                scan,
                ScanState.FAILED,
                ScanReason.RETRIES_EXHAUSTED,
                lease_owner=worker,
                attempt=scan.attempt_count,
            )
            dead = True
    error = result.code if dead and isinstance(result, TryAgain) else None
    await outbox.finish(instruction.id, dead=dead, error=error)


# ── The handlers ────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _StepInput:
    kind: TargetKind
    value: str


async def handle_run(
    context: OrganizationContext,
    instruction: OutboxInstruction,
    *,
    worker: str | None = None,
    resolver: PreflightResolver | None = None,
) -> None:
    """The `scan.run` task body (T043)."""
    me = worker or worker_identity()
    async with tenant_transaction(context) as session:
        taken = await _take(session, context, instruction, me)
    if taken is None:
        return

    # The guard, immediately before the step, in its own transaction: authority can
    # lapse between the take and the step, and the step must not run if it did.
    async with tenant_transaction(context) as session:
        scan = await ScanRepository(session, context).get_for_update(taken.scan_id)
        step_input: _StepInput | None = None
        if scan is not None and scan.state == ScanState.CANCELLING.value and scan.lease_owner == me:
            # Cancellation is checked before every step, ahead of the guard (T062).
            await _complete_cancel(
                session,
                ScanRepository(session, context),
                scan,
                await _now(session),
                lease_owner=me,
            )
        elif scan is not None and scan.state == ScanState.RUNNING.value and scan.lease_owner == me:
            stop = await guard(session, context, scan)
            if stop is None:
                step_input = _StepInput(scan.target_kind, scan.target_value)
            else:
                await _end_attempt(
                    ScanRepository(session, context),
                    scan,
                    await _now(session),
                    AttemptOutcome.BLOCKED,
                    error_code=stop.reason.value,
                )
                await _block(session, scan, stop, lease_owner=me)
        if step_input is None:
            await OutboxRepository(session, context).finish(instruction.id)
            return

    result = await _with_lease(
        context,
        taken.scan_id,
        me,
        preflight(step_input.kind, step_input.value, resolver or get_resolver()),
    )
    async with tenant_transaction(context) as session:
        await _record(session, context, instruction, taken.scan_id, me, result)


async def handle_lease_check(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    """The `scan.lease_check` task body (T041a). What recovers a scan whose worker died."""
    async with tenant_transaction(context) as session:
        scans = ScanRepository(session, context)
        outbox = OutboxRepository(session, context)
        now = await _now(session)
        scan = await scans.get_for_update(instruction.subject_id)
        if scan is None or scan.state != ScanState.RUNNING.value:
            await outbox.finish(instruction.id)
            return
        if scan.lease_expires_at is not None and scan.lease_expires_at > now:
            # Renewed since this check was armed: re-arm it at the new expiry.
            outbox.enqueue(
                InstructionKind.SCAN_LEASE_CHECK,
                scan.id,
                available_at=scan.lease_expires_at + LEASE_CHECK_GRACE,
                correlation_id=scan.correlation_id,
            )
            await outbox.finish(instruction.id)
            return
        if await _recover(session, scans, scan, now):
            outbox.enqueue(InstructionKind.SCAN_RUN, scan.id, correlation_id=scan.correlation_id)
        await outbox.finish(instruction.id)


async def handle_deadline(context: OrganizationContext, instruction: OutboxInstruction) -> None:
    """The `scan.deadline` task body (T068, FR-022, SC-007).

    A scan still Running or Cancelling past its deadline is Failed `timed_out`, whoever
    holds it: the transition is not guarded on the lease, because the point is to stop a
    worker that has not stopped itself. That worker's next renewal finds the scan no longer
    Running, and its eventual result finds the lease gone and is discarded.

    A Queued scan is left alone. Between retries a scan is Queued, FR-010 has no Queued →
    Failed `timed_out` edge, and its next take — or the deadline's own re-arm — will meet
    it Running if it is still going.
    """
    async with tenant_transaction(context) as session:
        scans = ScanRepository(session, context)
        outbox = OutboxRepository(session, context)
        now = await _now(session)
        scan = await scans.get_for_update(instruction.subject_id)
        live = (ScanState.RUNNING.value, ScanState.CANCELLING.value)
        if scan is None or scan.state not in live:
            await outbox.finish(instruction.id)
            return
        if scan.deadline_at is not None and scan.deadline_at > now:
            # Delivered early (a relay clock ahead of this one): wait for the real deadline.
            outbox.enqueue(
                InstructionKind.SCAN_DEADLINE,
                scan.id,
                available_at=scan.deadline_at,
                correlation_id=scan.correlation_id,
            )
            await outbox.finish(instruction.id)
            return
        await _end_attempt(
            scans, scan, now, AttemptOutcome.FAILED, error_code=ScanReason.TIMED_OUT.value
        )
        await apply_transition(
            session,
            scan,
            ScanState.FAILED,
            ScanReason.TIMED_OUT,
            attempt=scan.attempt_count or None,
        )
        log.warning("scan_timed_out", scan_id=str(scan.id))
        await outbox.finish(instruction.id)
