"""T020 — the four scan-engine tables are tenant tables, and RLS is forced on all of them.

Written before migration 0013 existed, and watched failing: every assertion below named a
table that was not there. Two kinds of check, because each catches what the other cannot:

* **the startup assertion refuses a table whose `FORCE` was removed** — proven for each of
  the four in turn. `relrowsecurity` true and `relforcerowsecurity` false looks identical
  to success from the application (helpers/rls.py), so the only test that means anything
  is one that removes `FORCE` and watches the refusal;
* **a session bound to one organization reads none of another's rows** — the behaviour
  the flags exist to produce, observed rather than inferred from them.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.db import TENANT_TABLES, RowLevelSecurityError, assert_row_level_security
from tests.conftest import insert_instruction, insert_scan, role_sessions, seed_scan_tenant

SCAN_TABLES = ("scans", "scan_transitions", "scan_attempts", "outbox_instructions")


def test_the_startup_assertion_covers_all_four() -> None:
    assert set(SCAN_TABLES) <= set(TENANT_TABLES)


@pytest.mark.parametrize("table", SCAN_TABLES)
async def test_removing_force_is_refused_at_startup(
    configured_environment: None, table: str
) -> None:
    maker = role_sessions("migration_database_url")
    async with maker() as session, session.begin():
        await session.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
    try:
        with pytest.raises(RowLevelSecurityError, match=f"{table}: row-level security not FORCED"):
            await assert_row_level_security()
    finally:
        async with maker() as session, session.begin():
            await session.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    await assert_row_level_security()


async def _seed_two(
    maker: async_sessionmaker[AsyncSession],
) -> tuple[dict[str, UUID], dict[str, UUID]]:
    async with maker() as session, session.begin():
        a = await seed_scan_tenant(session, label="rls-a")
        b = await seed_scan_tenant(session, label="rls-b")
        for tenant in (a, b):
            scan = await insert_scan(session, tenant, state="running")
            tenant["scan_id"] = scan
            await session.execute(
                text(
                    "INSERT INTO scan_transitions (id, organization_id, scan_id, from_state,"
                    " to_state) VALUES (gen_random_uuid(), :o, :s, NULL, 'queued')"
                ),
                {"o": tenant["organization_id"], "s": scan},
            )
            await session.execute(
                text(
                    "INSERT INTO scan_attempts (id, organization_id, scan_id, number, worker)"
                    " VALUES (gen_random_uuid(), :o, :s, 1, 'fixture')"
                ),
                {"o": tenant["organization_id"], "s": scan},
            )
            await insert_instruction(session, tenant["organization_id"], scan)
    return a, b


async def test_a_bound_session_sees_only_its_own_organization(
    configured_environment: None, app_session: AsyncSession
) -> None:
    from src.core.db import set_org_context

    a, b = await _seed_two(role_sessions("migration_database_url"))
    await set_org_context(app_session, a["organization_id"])
    for table in SCAN_TABLES:
        sql = f"SELECT DISTINCT organization_id FROM {table}"  # noqa: S608 - literal table names
        orgs = set((await app_session.execute(text(sql))).scalars().all())
        assert orgs == {a["organization_id"]}, f"{table} leaked across organizations"
        assert b["organization_id"] not in orgs


async def test_an_unbound_session_sees_nothing(
    configured_environment: None, app_session: AsyncSession
) -> None:
    await _seed_two(role_sessions("migration_database_url"))
    for table in SCAN_TABLES:
        sql = f"SELECT count(*) FROM {table}"  # noqa: S608 - literal table names
        count = (await app_session.execute(text(sql))).scalar_one()
        assert count == 0, f"{table} is readable with no tenant bound"
