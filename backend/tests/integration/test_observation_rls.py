"""Spec 006 T009 — the four HexStrike result-store tables are tenant-isolated.

`test_rls_scan_tables.py` proves the same for Spec 004's tables; this is its Spec 006
sibling. Two kinds of check, because each catches what the other cannot: the startup
assertion refuses a table whose `FORCE` was removed (identical to success from the
application side, so the only meaningful test removes `FORCE` and watches the refusal), and
a session bound to one organization reads none of another's rows — the behaviour the flags
exist to produce, observed rather than inferred. One org must not read another's
observations, evidence, artifacts or bridge configs **even for the same scan id**.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.db import TENANT_TABLES, RowLevelSecurityError, assert_row_level_security
from tests.conftest import insert_scan, role_sessions, seed_scan_tenant

pytestmark = pytest.mark.integration

RESULT_TABLES = ("evidence_blobs", "observations", "generated_artifacts", "bridge_configs")


def test_the_startup_assertion_covers_all_four() -> None:
    assert set(RESULT_TABLES) <= set(TENANT_TABLES)


@pytest.mark.parametrize("table", RESULT_TABLES)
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


async def _seed_results(session: AsyncSession, tenant: dict[str, UUID], scan_id: UUID) -> None:
    """One row in each result table for `tenant`, all tied to `scan_id`."""
    org = tenant["organization_id"]
    blob_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO evidence_blobs (id, organization_id, scan_id, tool, content, byte_size)"
            " VALUES (:id, :o, :s, 'subfinder', 'raw', 3)"
        ),
        {"id": blob_id, "o": org, "s": scan_id},
    )
    await session.execute(
        text(
            "INSERT INTO observations (id, organization_id, project_id, scan_id, target_id,"
            " kind, tool, data, basis, evidence_blob_id)"
            " VALUES (gen_random_uuid(), :o, :p, :s, :t, 'asset', 'subfinder',"
            " '{\"value\": \"a.example.com\"}'::jsonb, 'ownership', :b)"
        ),
        {"o": org, "p": tenant["project_id"], "s": scan_id, "t": tenant["target_id"], "b": blob_id},
    )
    await session.execute(
        text(
            "INSERT INTO generated_artifacts (id, organization_id, project_id,"
            " engagement_target_id, kind, parameters, basis, content, byte_size,"
            " created_by_user_id)"
            " VALUES (gen_random_uuid(), :o, :p, :t, 'msfvenom_payload', '{}'::jsonb,"
            " 'ownership', 'DEADBEEF', 4, :u)"
        ),
        {"o": org, "p": tenant["project_id"], "t": tenant["target_id"], "u": tenant["user_id"]},
    )
    await session.execute(
        text(
            "INSERT INTO bridge_configs (id, organization_id, scope, kind, upstream_endpoint)"
            " VALUES (gen_random_uuid(), :o, 'tenant_default', 'burp', 'http://burp:8080')"
        ),
        {"o": org},
    )


async def _seed_two(
    maker: async_sessionmaker[AsyncSession],
) -> tuple[dict[str, UUID], dict[str, UUID]]:
    async with maker() as session, session.begin():
        a = await seed_scan_tenant(session, label="obs-a")
        b = await seed_scan_tenant(session, label="obs-b")
        for tenant in (a, b):
            scan = await insert_scan(session, tenant, state="running")
            tenant["scan_id"] = scan
            await _seed_results(session, tenant, scan)
    return a, b


async def test_a_bound_session_sees_only_its_own_organization(
    configured_environment: None, app_session: AsyncSession
) -> None:
    from src.core.db import set_org_context

    a, b = await _seed_two(role_sessions("migration_database_url"))
    await set_org_context(app_session, a["organization_id"])
    for table in RESULT_TABLES:
        sql = f"SELECT DISTINCT organization_id FROM {table}"  # noqa: S608 - literal table names
        orgs = set((await app_session.execute(text(sql))).scalars().all())
        assert orgs == {a["organization_id"]}, f"{table} leaked across organizations"
        assert b["organization_id"] not in orgs


async def test_the_same_scan_id_is_not_a_hole_in_isolation(
    configured_environment: None, app_session: AsyncSession
) -> None:
    """A foreign scan id, even if guessed, reads none of its observations from another org."""
    from src.core.db import set_org_context

    a, b = await _seed_two(role_sessions("migration_database_url"))
    await set_org_context(app_session, a["organization_id"])
    foreign = (
        await app_session.execute(
            text("SELECT count(*) FROM observations WHERE scan_id = :s"),
            {"s": b["scan_id"]},
        )
    ).scalar_one()
    assert foreign == 0


async def test_an_unbound_session_sees_nothing(
    configured_environment: None, app_session: AsyncSession
) -> None:
    await _seed_two(role_sessions("migration_database_url"))
    for table in RESULT_TABLES:
        sql = f"SELECT count(*) FROM {table}"  # noqa: S608 - literal table names
        count = (await app_session.execute(text(sql))).scalar_one()
        assert count == 0, f"{table} is readable with no tenant bound"
