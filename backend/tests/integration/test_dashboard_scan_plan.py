"""The dashboard's scan reads are tenant-indexed (open item from Spec 004 T076).

`DashboardService._scans_panel` makes three kinds of read on `scans`: the organization's
newest five, its active count, and its Blocked and Failed counts over 30 days. Until
migration 0015 no index led with `organization_id` except the partial Running one, so each
read went through every tenant's rows and let row-level security throw most of them away.
That cost grows with the platform, not with the tenant who pays it.

The method is T077's (`test_scan_list_plan.py`): seed through the owner, `ANALYZE`, then ask
the planner as the application role with one tenant bound. The seed differs on purpose. T077
seeds one organization, which cannot show this problem: the waste here is *other* tenants'
rows, so twenty organizations share the table and the one measured holds a twentieth of it.

The statements match `ScanRepository.recent`, `count_active` and `count_ended_since`,
including the tenant predicate `_scoped()` and `count()` add.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import text

from src.core.db import get_sessionmaker, set_org_context
from tests.conftest import role_sessions, seed_scan_tenant

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ORGANIZATIONS = 20
SCANS_EACH = 500


@pytest.fixture
async def measured(configured_environment: None) -> UUID:
    """Twenty tenants of 500 scans each; returns the one the plans are asked for.

    Each tenant's scans spread over 60 days and across terminal states, so the 30-day
    counts select a real fraction of a tenant's rows rather than all or none of them.
    """
    async with role_sessions("migration_database_url")() as session, session.begin():
        tenants = [
            await seed_scan_tenant(session, label=f"dash-plan-{n}") for n in range(ORGANIZATIONS)
        ]
        for tenant in tenants:
            await session.execute(
                text(
                    "INSERT INTO scans (id, organization_id, project_id, target_id, target_value,"
                    " target_kind, state, reason, basis, created_by_user_id, correlation_id,"
                    " created_at, finished_at)"
                    " SELECT gen_random_uuid(), :org, :p, :t, 'plan.example-fixture.com',"
                    "        'domain', s.state, s.reason, 'ownership', :u, gen_random_uuid(),"
                    "        now() - make_interval(hours => g * 3),"
                    "        now() - make_interval(hours => g * 3)"
                    " FROM generate_series(1, :n) g"
                    " CROSS JOIN LATERAL (SELECT CASE g % 10"
                    "     WHEN 0 THEN 'blocked' WHEN 1 THEN 'failed' ELSE 'succeeded' END AS state,"
                    "   CASE g % 10"
                    "     WHEN 0 THEN 'denied_by_denylist' WHEN 1 THEN 'unresolvable' END AS reason"
                    " ) s"
                ),
                {
                    "org": tenant["organization_id"],
                    "p": tenant["project_id"],
                    "t": tenant["target_id"],
                    "u": tenant["user_id"],
                    "n": SCANS_EACH,
                },
            )
    async with role_sessions("migration_database_url")() as session:
        await session.execute(text("ANALYZE scans"))
        await session.commit()
    return tenants[0]["organization_id"]


async def _plan(organization_id: UUID, statement: str) -> str:
    """The plan the application role gets. `statement` is a fixed string from this module."""
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, organization_id)
        rows = await session.execute(text(f"EXPLAIN {statement}"), {"org": organization_id})
        return "\n".join(str(row[0]) for row in rows)


RECENT = (
    "SELECT * FROM scans WHERE organization_id = :org ORDER BY created_at DESC, id DESC LIMIT 5"
)
ACTIVE = (
    "SELECT count(*) FROM scans WHERE organization_id = :org"
    " AND state IN ('queued', 'running', 'cancelling')"
)
ENDED = (
    "SELECT count(*) FROM scans WHERE organization_id = :org"
    " AND state = '{state}' AND finished_at >= now() - interval '30 days'"
)


async def test_the_seed_puts_other_tenants_in_the_table(measured: UUID) -> None:
    async with role_sessions("migration_database_url")() as session:
        mine = await session.execute(
            text("SELECT count(*) FROM scans WHERE organization_id = :org"), {"org": measured}
        )
        everyone = await session.execute(text("SELECT count(*) FROM scans"))
    assert mine.scalar_one() == SCANS_EACH
    assert everyone.scalar_one() >= ORGANIZATIONS * SCANS_EACH


async def test_the_newest_scans_are_an_ordered_index_read(measured: UUID) -> None:
    plan = await _plan(measured, RECENT)
    assert "ix_scans_org_recent" in plan, plan
    assert "Sort" not in plan, f"the dashboard sorts the tenant's scans:\n{plan}"


async def test_the_active_count_does_not_read_the_table(measured: UUID) -> None:
    """Weaker than the others, on purpose. Before 0015 this already read
    `uq_scans_active_target`, a partial index holding only active scans (at most one per
    target, platform-wide), so its size tracks concurrent work rather than history. Either
    that or the tenant index is fine; reading every scan ever made is not."""
    plan = await _plan(measured, ACTIVE)
    assert "Seq Scan" not in plan, f"the active count reads every tenant's scans:\n{plan}"


@pytest.mark.parametrize("state", ["blocked", "failed"])
async def test_the_30_day_counts_read_the_tenant_index(measured: UUID, state: str) -> None:
    plan = await _plan(measured, ENDED.format(state=state))
    assert "Seq Scan" not in plan, f"the {state} count reads every tenant's scans:\n{plan}"
    assert "ix_scans_org_state_finished" in plan, plan
