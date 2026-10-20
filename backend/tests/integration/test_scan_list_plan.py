"""Spec 004 T077 — both scan history lists are ordered index reads, not sorts (FR-029).

The method is `0012`'s pinned test in `test_target_lifecycle.py`: seed 10,000 rows through
the owner, `ANALYZE` through the owner (the application role's `ANALYZE` is a warning and
a no-op), then ask the planner, as the application role with a tenant bound, what it
*chooses*. Sequential scans stay enabled, so the claim is the stronger one.

**The assertion is the absence of a Sort node**, not only the index name. A plan can name
an index for access and still sort every matching row, which is the cost that grows with
history and the one `ix_scans_target_listing` and `ix_scans_project_listing` exist to
remove.

The statements are written to match `ScanRepository._history`: the tenant predicate
`_scoped()` adds, the owner equality, the row-value cursor, and the index's own order.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from src.core.db import get_sessionmaker, set_org_context
from tests.conftest import role_sessions, seed_scan_tenant

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PLAN_SEED = 10_000
#: Targets the seed spreads its scans over, so a target's history is a fraction of the
#: project's and the two indexes answer different questions.
SEED_TARGETS = 8

_ORDER = " ORDER BY created_at DESC, id DESC LIMIT 26"
_CURSOR = " AND (created_at, id) < (now() - interval '1 hour', gen_random_uuid())"


@pytest.fixture
async def seeded(configured_environment: None) -> dict[str, UUID]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        tenant = await seed_scan_tenant(session, label="scan-plan")
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at, updated_at)"
                " SELECT gen_random_uuid(), :org, :p, 'domain', v, v, 'unverified', '{}', :u,"
                "        now(), now()"
                " FROM (SELECT 'plan-' || g || '-' || :tag || '.example-fixture.com' AS v"
                "       FROM generate_series(2, :n) g) AS values"
            ),
            {
                "org": tenant["organization_id"],
                "p": tenant["project_id"],
                "u": tenant["user_id"],
                "n": SEED_TARGETS,
                "tag": uuid4().hex[:8],
            },
        )
        await session.execute(
            text(
                "INSERT INTO scans (id, organization_id, project_id, target_id, target_value,"
                " target_kind, state, basis, created_by_user_id, correlation_id, created_at,"
                " finished_at)"
                " SELECT gen_random_uuid(), t.organization_id, t.project_id, t.id,"
                "        t.normalized_value, 'domain', 'succeeded', 'ownership', :u,"
                "        gen_random_uuid(), now() - make_interval(secs => g),"
                "        now() - make_interval(secs => g)"
                " FROM generate_series(1, :n) g"
                " JOIN LATERAL (SELECT * FROM targets WHERE project_id = :p"
                "               ORDER BY id OFFSET (g % :k) LIMIT 1) t ON true"
            ),
            {"u": tenant["user_id"], "p": tenant["project_id"], "n": PLAN_SEED, "k": SEED_TARGETS},
        )
    async with role_sessions("migration_database_url")() as session:
        await session.execute(text("ANALYZE scans"))
        await session.commit()
    return tenant


async def _plan(organization_id: UUID, statement: str, params: dict[str, UUID]) -> str:
    """The plan the application role gets. `statement` is a fixed string from this module."""
    async with get_sessionmaker()() as session, session.begin():
        await set_org_context(session, organization_id)
        rows = await session.execute(text(f"EXPLAIN {statement}"), params)
        return "\n".join(str(row[0]) for row in rows)


async def _target_plan(tenant: dict[str, UUID], *, cursor: bool) -> str:
    statement = (
        "SELECT * FROM scans WHERE organization_id = :org AND target_id = :owner"  # noqa: S608
        + (_CURSOR if cursor else "")
        + _ORDER
    )
    return await _plan(
        tenant["organization_id"],
        statement,
        {"org": tenant["organization_id"], "owner": tenant["target_id"]},
    )


async def _project_plan(tenant: dict[str, UUID], *, cursor: bool) -> str:
    statement = (
        "SELECT * FROM scans WHERE organization_id = :org AND project_id = :owner"  # noqa: S608
        + (_CURSOR if cursor else "")
        + _ORDER
    )
    return await _plan(
        tenant["organization_id"],
        statement,
        {"org": tenant["organization_id"], "owner": tenant["project_id"]},
    )


async def test_the_seed_is_large_enough_to_mean_something(seeded: dict[str, UUID]) -> None:
    async with role_sessions("migration_database_url")() as session:
        count = await session.execute(
            text("SELECT count(*) FROM scans WHERE project_id = :p"), {"p": seeded["project_id"]}
        )
    assert count.scalar_one() == PLAN_SEED


@pytest.mark.parametrize("cursor", [False, True], ids=["first-page", "cursor-page"])
async def test_a_target_history_reads_its_index_without_sorting(
    seeded: dict[str, UUID], cursor: bool
) -> None:
    """As for the project history below: since migration 0015 the planner may read
    `ix_scans_org_recent` in order and skip other targets' rows. With this seed's eight
    targets the two cost about the same, and `ANALYZE` sampling decides which wins (seen
    flipping on unchanged data, 2026-10-21). Both are ordered and stop early; neither sorts."""
    plan = await _target_plan(seeded, cursor=cursor)
    assert "ix_scans_target_listing" in plan or "ix_scans_org_recent" in plan, plan
    assert "Sort" not in plan, f"the target history sorts:\n{plan}"


@pytest.mark.parametrize("cursor", [False, True], ids=["first-page", "cursor-page"])
async def test_a_project_history_reads_its_index_without_sorting(
    seeded: dict[str, UUID], cursor: bool
) -> None:
    """Either tenant-ordered index answers this seed without sorting, and that is the claim.

    The seed's organization has one project, so since migration 0015 `ix_scans_org_recent`
    returns the same rows as `ix_scans_project_listing` at the same cost, and the planner
    takes either: run on unchanged data, this assertion failed once and passed the next
    time when it named only the project index. With several projects the project index is
    the cheaper read and is chosen; a seed large enough to make that decisive was tried
    (2026-10-21) and is not worth its time.
    """
    plan = await _project_plan(seeded, cursor=cursor)
    assert "ix_scans_project_listing" in plan or "ix_scans_org_recent" in plan, plan
    assert "Sort" not in plan, f"the project history sorts:\n{plan}"
