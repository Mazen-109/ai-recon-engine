"""T024 — `apply_transition` against a real database: races, leases, the trigger, the audit.

The unit tests prove the transition *table*. These prove the *mechanism* that applies it,
which is where FR-012 and FR-013 actually live:

* two sessions racing one transition — exactly one wins and the other is told it lost
  (FR-013), never shown an error;
* a guard on a lease the caller no longer holds does nothing (FR-012: a late result from
  an attempt whose lease was taken over is discarded);
* the database refuses a terminal row's state change even when application code is
  bypassed (the trigger, T011);
* every terminal transition writes exactly one audit entry, and a lost one writes none
  (FR-033, T023 — the remediation that moved terminal audit out of the call sites).
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from src.core.db import get_sessionmaker, set_org_context
from src.models.audit_entry import AuditAction, AuditEntry
from src.models.scan import Scan, ScanReason, ScanState, ScanTransition
from src.services.scans.lifecycle import Applied, Lost, apply_transition
from tests.conftest import insert_scan, role_sessions, seed_scan_tenant


@pytest.fixture
async def tenant(configured_environment: None) -> dict[str, UUID]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        return await seed_scan_tenant(session, label="transition")


async def _scan_in(tenant: dict[str, UUID], state: str) -> UUID:
    async with role_sessions("migration_database_url")() as session, session.begin():
        return await insert_scan(session, tenant, state=state)


async def _attempt(
    tenant: dict[str, UUID],
    scan_id: UUID,
    to: ScanState,
    reason: ScanReason | None,
    *,
    barrier: asyncio.Barrier | None = None,
    **kw: object,
) -> Applied | Lost:
    """Read the scan, optionally wait for a rival to have read it too, then transition.

    The barrier is what makes a race a race. Without it `gather` lets the first caller
    commit before the second reads, and the second then asks for an edge out of a
    terminal state — a different test, and one `apply_transition` rightly refuses.
    """
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, tenant["organization_id"])
        scan = await session.get(Scan, scan_id)
        assert scan is not None
        if barrier is not None:
            await barrier.wait()
        return await apply_transition(session, scan, to, reason, **kw)  # type: ignore[arg-type]


async def _audit(tenant: dict[str, UUID], scan_id: UUID) -> list[AuditEntry]:
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, tenant["organization_id"])
        rows = await session.execute(select(AuditEntry).where(AuditEntry.resource_id == scan_id))
        return list(rows.scalars())


async def test_two_racing_cancels_resolve_to_one(tenant: dict[str, UUID]) -> None:
    scan_id = await _scan_in(tenant, "queued")
    both_read = asyncio.Barrier(2)
    results = await asyncio.gather(
        *(
            _attempt(
                tenant,
                scan_id,
                ScanState.CANCELLED,
                ScanReason.CANCELLED_BY_USER,
                barrier=both_read,
            )
            for _ in range(2)
        )
    )
    assert sorted(type(r).__name__ for r in results) == ["Applied", "Lost"]
    audits = await _audit(tenant, scan_id)
    assert [a.action for a in audits] == [AuditAction.SCAN_CANCELLED]


async def test_success_racing_cancel_leaves_one_terminal_state(tenant: dict[str, UUID]) -> None:
    scan_id = await _scan_in(tenant, "running")
    both_read = asyncio.Barrier(2)
    results = await asyncio.gather(
        _attempt(tenant, scan_id, ScanState.SUCCEEDED, None, barrier=both_read),
        _attempt(
            tenant, scan_id, ScanState.CANCELLING, ScanReason.CANCELLED_BY_USER, barrier=both_read
        ),
    )
    winners = [r for r in results if isinstance(r, Applied)]
    assert len(winners) == 1


async def test_a_stale_lease_moves_nothing(tenant: dict[str, UUID]) -> None:
    scan_id = await _scan_in(tenant, "running")
    async with role_sessions("migration_database_url")() as session, session.begin():
        await session.execute(
            text(
                "UPDATE scans SET lease_owner = 'worker-b',"
                " lease_expires_at = now() + interval '1 minute' WHERE id = :id"
            ),
            {"id": scan_id},
        )
    late = await _attempt(tenant, scan_id, ScanState.SUCCEEDED, None, lease_owner="worker-a")
    assert isinstance(late, Lost)
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, tenant["organization_id"])
        scan = await session.get(Scan, scan_id)
        assert scan is not None and scan.state == ScanState.RUNNING
        transitions = (
            await session.execute(select(ScanTransition).where(ScanTransition.scan_id == scan_id))
        ).scalars()
        assert list(transitions) == []
    assert await _audit(tenant, scan_id) == []


@pytest.mark.parametrize("terminal", ["succeeded", "failed", "blocked", "cancelled"])
async def test_the_trigger_refuses_a_terminal_state_change(
    tenant: dict[str, UUID], terminal: str
) -> None:
    reason = {
        "succeeded": None,
        "failed": "internal_error",
        "blocked": "target_changed",
        "cancelled": "cancelled_by_user",
    }[terminal]
    async with role_sessions("migration_database_url")() as session, session.begin():
        scan_id = await insert_scan(session, tenant, state=terminal, reason=reason)
    async with role_sessions("migration_database_url")() as session:
        with pytest.raises(DBAPIError, match="cannot change state"):
            await session.execute(
                text("UPDATE scans SET state = 'queued', reason = NULL WHERE id = :id"),
                {"id": scan_id},
            )


@pytest.mark.parametrize(
    ("start", "to", "reason", "action"),
    [
        ("running", ScanState.SUCCEEDED, None, AuditAction.SCAN_SUCCEEDED),
        ("running", ScanState.FAILED, ScanReason.UNRESOLVABLE, AuditAction.SCAN_FAILED),
        ("queued", ScanState.BLOCKED, ScanReason.TARGET_CHANGED, AuditAction.SCAN_BLOCKED),
        ("queued", ScanState.CANCELLED, ScanReason.CANCELLED_BY_USER, AuditAction.SCAN_CANCELLED),
    ],
    ids=["succeeded", "failed", "blocked", "cancelled"],
)
async def test_each_terminal_transition_writes_one_audit_entry_carrying_the_basis(
    tenant: dict[str, UUID],
    start: str,
    to: ScanState,
    reason: ScanReason | None,
    action: AuditAction,
) -> None:
    scan_id = await _scan_in(tenant, start)
    assert isinstance(await _attempt(tenant, scan_id, to, reason), Applied)
    audits = await _audit(tenant, scan_id)
    assert [a.action for a in audits] == [action]
    metadata = audits[0].audit_metadata
    # FR-034 as clarified: the entry must stand on its own once the scan row is gone.
    assert metadata["basis"] == "ownership"
    assert metadata["target_id"] == str(tenant["target_id"])
    assert metadata["originating_user_id"] == str(tenant["user_id"])
    assert audits[0].actor_user_id is None


async def test_a_non_terminal_transition_writes_no_audit(tenant: dict[str, UUID]) -> None:
    scan_id = await _scan_in(tenant, "queued")
    assert isinstance(await _attempt(tenant, scan_id, ScanState.RUNNING, None), Applied)
    assert await _audit(tenant, scan_id) == []
