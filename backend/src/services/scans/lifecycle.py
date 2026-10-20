"""T007, T008 — the scan state machine, as one table.

FR-010 lists the transitions a scan may make. They are written here **once**, as data:
`apply_transition` (T023) refuses any edge not in the table, and
`tests/unit/test_scan_transitions.py` checks the table against FR-010's own sentence in
`spec.md`, then generates one test per edge and one per disallowed pair from the spec's
list (research R10). An edge in the table that the spec does not name fails; an edge the
spec names and the table lacks fails.

**`apply_transition` is the only way a scan's state changes**, in the API and in the
worker alike. It is a single conditional `UPDATE` guarded on the state the caller read —
and, for a worker, on the lease it holds — so of two racing callers exactly one wins and
the other is told it lost (FR-013), never shown an error. In the same transaction it
appends the `scan_transitions` row and, for a terminal state, the audit entry: terminal
audit lives here rather than at call sites so that no terminal path can skip it (FR-033).

**Why a table and not a library.** A state-machine package would put the transition set
behind a DSL a reviewer has to learn before checking it against FR-010. This is the whole
machine; it reads against the spec line for line.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import metrics
from src.models.audit_entry import AuditAction
from src.models.scan import TERMINAL_STATES, Scan, ScanReason, ScanState, ScanTransition
from src.services.audit import AuditService

_Q, _R, _C = ScanState.QUEUED, ScanState.RUNNING, ScanState.CANCELLING
_OK, _FAIL, _BLOCK, _X = (
    ScanState.SUCCEEDED,
    ScanState.FAILED,
    ScanState.BLOCKED,
    ScanState.CANCELLED,
)
R = ScanReason

_CANCEL_REASONS = frozenset({R.CANCELLED_BY_USER, R.TARGET_DELETED})

#: FR-010, exactly. Each edge maps to the reasons it may carry; `None` in the set means
#: the edge may carry no reason at all. data-model.md §State machine gives each trigger.
TRANSITIONS: Mapping[tuple[ScanState, ScanState], frozenset[ScanReason | None]] = MappingProxyType(
    {
        (_Q, _R): frozenset({None}),
        (_Q, _X): _CANCEL_REASONS,
        # Denylist is not here: preflight is the only step that applies it, and it
        # runs while Running. An address the resolver itself refuses at take reports
        # `target_no_longer_eligible` with `denylisted` as its eligibility reason.
        (_Q, _BLOCK): frozenset({R.TARGET_NO_LONGER_ELIGIBLE, R.TARGET_CHANGED}),
        # The deadline is set at take, so it can never fail a scan that has not run.
        (_Q, _FAIL): frozenset({R.INTERNAL_ERROR}),
        (_R, _OK): frozenset({None}),
        (_R, _FAIL): frozenset(
            {R.UNRESOLVABLE, R.TIMED_OUT, R.RETRIES_EXHAUSTED, R.INTERNAL_ERROR}
        ),
        (_R, _BLOCK): frozenset(
            {R.TARGET_NO_LONGER_ELIGIBLE, R.DENIED_BY_DENYLIST, R.TARGET_CHANGED}
        ),
        (_R, _C): _CANCEL_REASONS,
        # An automatic retry, or a lapsed lease. A takeover is this edge then Q → R,
        # never a Running → Running the table does not have (research R3).
        (_R, _Q): frozenset({R.RETRY_SCHEDULED, R.WORKER_LOST}),
        (_C, _X): _CANCEL_REASONS,
        (_C, _FAIL): frozenset({R.TIMED_OUT}),
    }
)

INITIAL_STATE = ScanState.QUEUED


def is_allowed(from_state: ScanState, to_state: ScanState, reason: ScanReason | None) -> bool:
    """Whether FR-010 permits this edge with this reason."""
    reasons = TRANSITIONS.get((from_state, to_state))
    return reasons is not None and reason in reasons


def allowed_reasons(from_state: ScanState, to_state: ScanState) -> frozenset[ScanReason | None]:
    """The reasons an edge may carry; empty when the edge does not exist."""
    return TRANSITIONS.get((from_state, to_state), frozenset())


@dataclass(frozen=True, slots=True)
class Intended:
    """The transition a caller will actually make, after T008's precedence rule."""

    to_state: ScanState
    reason: ScanReason | None


def resolve_stop(
    current: ScanState,
    wanted: ScanState,
    reason: ScanReason | None,
    *,
    pending_cancel_reason: ScanReason | None,
) -> Intended:
    """T008 — a scan already being cancelled ends Cancelled, not Blocked.

    The user asked first, and a Cancelling scan already sends nothing, so the
    authorization stop has nothing left to prevent. Recording Blocked would replace the
    user's request with a reason they did not cause. Written against the table rather
    than as a special case at each call site: there is one place this precedence lives.

    `pending_cancel_reason` is the reason the scan entered Cancelling with — a user's
    request or a deletion — and becomes the final one.
    """
    if current is ScanState.CANCELLING and wanted is ScanState.BLOCKED:
        return Intended(ScanState.CANCELLED, pending_cancel_reason or R.CANCELLED_BY_USER)
    return Intended(wanted, reason)


# ── T023 — applying a transition ─────────────────────────────────────────────

_TERMINAL_ACTIONS: Mapping[ScanState, AuditAction] = MappingProxyType(
    {
        ScanState.SUCCEEDED: AuditAction.SCAN_SUCCEEDED,
        ScanState.FAILED: AuditAction.SCAN_FAILED,
        ScanState.BLOCKED: AuditAction.SCAN_BLOCKED,
        ScanState.CANCELLED: AuditAction.SCAN_CANCELLED,
    }
)

#: States whose row holds no reason: a reason explains a stop, and these have not stopped.
_REASONLESS = frozenset({ScanState.QUEUED, ScanState.RUNNING, ScanState.SUCCEEDED})


class IllegalTransitionError(ValueError):
    """A caller asked for an edge FR-010 does not have. A programming error, not a race."""


@dataclass(frozen=True, slots=True)
class Applied:
    from_state: ScanState
    to_state: ScanState


@dataclass(frozen=True, slots=True)
class Lost:
    """Another caller changed the scan first, or the lease moved. Nothing was written."""

    expected: ScanState


def _row_values(
    to_state: ScanState,
    reason: ScanReason | None,
    eligibility_reason: str | None,
    values: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The columns a transition writes on the scan row itself."""
    row: dict[str, Any] = {
        "state": to_state.value,
        "reason": None if to_state in _REASONLESS else (reason.value if reason else None),
        "eligibility_reason": eligibility_reason,
        **(values or {}),
    }
    if to_state in TERMINAL_STATES:
        row.update(finished_at=func.now(), lease_owner=None, lease_expires_at=None)
    elif to_state is ScanState.QUEUED:
        # Leaving Running for a retry or a takeover: the lease belonged to that attempt.
        row.update(lease_owner=None, lease_expires_at=None)
    return row


async def apply_transition(
    session: AsyncSession,
    scan: Scan,
    to_state: ScanState,
    reason: ScanReason | None = None,
    *,
    lease_owner: str | None = None,
    attempt: int | None = None,
    eligibility_reason: str | None = None,
    actor_user_id: UUID | None = None,
    values: Mapping[str, Any] | None = None,
) -> Applied | Lost:
    """Move `scan` from the state it was read in to `to_state`, or report that it lost.

    `lease_owner`, when given, is part of the guard: a worker can only move a scan it
    still holds, which is what discards a late result from an attempt whose lease was
    taken over (FR-012, research R3). `values` sets extra columns in the same statement —
    the lease on a take, `cancelled_by_user_id` on a cancel.
    """
    from_state = ScanState(scan.state)
    if not is_allowed(from_state, to_state, reason):
        raise IllegalTransitionError(f"{from_state} -> {to_state} ({reason}) is not in FR-010")

    row = _row_values(to_state, reason, eligibility_reason, values)
    guard = [Scan.id == scan.id, Scan.state == from_state.value]
    if lease_owner is not None:
        guard.append(Scan.lease_owner == lease_owner)
    result = await session.execute(
        update(Scan)
        .where(*guard)
        .values(**row)
        .returning(Scan.id)
        .execution_options(synchronize_session=False)
    )
    if result.scalar_one_or_none() is None:
        return Lost(expected=from_state)

    session.add(
        ScanTransition(
            organization_id=scan.organization_id,
            scan_id=scan.id,
            from_state=from_state.value,
            to_state=to_state.value,
            reason=reason.value if reason else None,
            attempt=attempt,
        )
    )
    await session.flush()
    await session.refresh(scan)

    action = _TERMINAL_ACTIONS.get(to_state)
    if action is not None:
        await record_scan_audit(session, scan, action, actor_user_id=actor_user_id, reason=reason)
    await _emit_metrics(session, scan, from_state, to_state, reason)
    return Applied(from_state=from_state, to_state=to_state)


async def _emit_metrics(
    session: AsyncSession,
    scan: Scan,
    from_state: ScanState,
    to_state: ScanState,
    reason: ScanReason | None,
) -> None:
    """FR-038, from the one place every transition passes (T087).

    `scan` has been refreshed, so its timestamps are the ones this transition wrote.
    """
    if to_state is ScanState.RUNNING and scan.attempt_count == 1 and scan.started_at:
        metrics.observe(
            metrics.SCAN_WAIT_MS, (scan.started_at - scan.created_at).total_seconds() * 1000
        )
    if reason is ScanReason.RETRY_SCHEDULED:
        metrics.increment(metrics.SCAN_RETRIES)
    if to_state in TERMINAL_STATES:
        metrics.increment(
            metrics.SCAN_OUTCOMES,
            labels={"state": to_state.value, "reason": reason.value if reason else "none"},
        )
        if scan.started_at and scan.finished_at:
            metrics.observe(
                metrics.SCAN_RUN_MS, (scan.finished_at - scan.started_at).total_seconds() * 1000
            )
    if ScanState.RUNNING in (from_state, to_state):
        running = await session.execute(
            select(func.count())
            .select_from(Scan)
            .where(
                Scan.organization_id == scan.organization_id,
                Scan.state == ScanState.RUNNING.value,
            )
        )
        metrics.gauge(metrics.SCANS_RUNNING, float(running.scalar_one()))


async def record_creation(session: AsyncSession, scan: Scan) -> None:
    """The first row of a scan's history: no `from_state`, into `INITIAL_STATE`.

    Here rather than in the dispatcher so that every `scan_transitions` row is written by
    this module — the creation row is the one transition with no edge to check.
    """
    session.add(
        ScanTransition(
            organization_id=scan.organization_id,
            scan_id=scan.id,
            from_state=None,
            to_state=INITIAL_STATE.value,
        )
    )
    await session.flush()


async def record_scan_audit(
    session: AsyncSession,
    scan: Scan,
    action: AuditAction,
    *,
    actor_user_id: UUID | None,
    reason: ScanReason | None = None,
) -> None:
    """One scan audit entry, carrying the basis so it can stand without its scan (FR-034).

    `actor_user_id` is the person who acted, or `None` when the system recorded an
    outcome; the person behind the scan is then named as `originating_user_id`.
    """
    metadata: dict[str, Any] = {
        "target_id": str(scan.target_id),
        "project_id": str(scan.project_id),
        "basis": scan.basis,
        "basis_grant_id": str(scan.basis_grant_id) if scan.basis_grant_id else None,
        "originating_user_id": str(scan.created_by_user_id),
    }
    if reason is not None:
        metadata["reason"] = reason.value
    if scan.eligibility_reason is not None:
        metadata["eligibility_reason"] = scan.eligibility_reason
    if scan.retry_of_scan_id is not None:
        metadata["retry_of_scan_id"] = str(scan.retry_of_scan_id)
    await AuditService(session).record(
        action=action,
        organization_id=scan.organization_id,
        actor_user_id=actor_user_id,
        resource_type="scan",
        resource_id=scan.id,
        metadata=metadata,
        correlation_id=scan.correlation_id,
    )
