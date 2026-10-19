"""T021, T028 — the relay's role reads one table, and the outbox delivers only what committed.

**T021 (test-first): `recon_relay` is the narrowest cross-tenant role this project has.**
It must read every organization's `outbox_instructions` and nothing else, and update four
bookkeeping columns and nothing else (research R4, migration 0013). Each assertion here is
a privilege that would turn the relay into a reader of tenant data if it were granted by
mistake — and the last one removes the role's policy to show that the grants alone yield
zero rows, so the cross-tenant read is the policy's doing and nothing broader's.

**T028: FR-004 and the shape of at-least-once delivery.** An instruction written in a
transaction that rolls back is never published. One that is not yet due is not published.
And a relay that publishes but dies before marking republishes on the next pass — the
duplicate this design accepts on purpose, because the opposite order loses work.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from src.models.outbox import InstructionKind
from src.workers import relay
from tests.conftest import insert_instruction, insert_scan, role_sessions, seed_scan_tenant


@pytest.fixture
async def two_tenants(configured_environment: None) -> tuple[dict[str, UUID], dict[str, UUID]]:
    owner = role_sessions("migration_database_url")
    async with owner() as session, session.begin():
        await session.execute(text("UPDATE outbox_instructions SET status = 'done'"))
        a = await seed_scan_tenant(session, label="relay-a")
        b = await seed_scan_tenant(session, label="relay-b")
        for tenant in (a, b):
            tenant["scan_id"] = await insert_scan(session, tenant)
            tenant["instruction_id"] = await insert_instruction(
                session, tenant["organization_id"], tenant["scan_id"]
            )
    return a, b


class Recorder:
    def __init__(self) -> None:
        self.sent: list[tuple[InstructionKind, UUID, UUID]] = []

    def __call__(self, kind: InstructionKind, instruction_id: UUID, organization_id: UUID) -> None:
        self.sent.append((kind, instruction_id, organization_id))


# ── T021: the role ───────────────────────────────────────────────────────────


async def test_the_relay_reads_instructions_across_organizations(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    a, b = two_tenants
    async with role_sessions("relay_database_url")() as session:
        orgs = set(
            (await session.execute(text("SELECT organization_id FROM outbox_instructions")))
            .scalars()
            .all()
        )
    assert {a["organization_id"], b["organization_id"]} <= orgs


@pytest.mark.parametrize(
    "table",
    [
        "scans",
        "scan_transitions",
        "scan_attempts",
        "targets",
        "audit_entries",
        "users",
        "outbound_messages",
    ],
)
async def test_the_relay_cannot_read_any_other_table(
    configured_environment: None, table: str
) -> None:
    async with role_sessions("relay_database_url")() as session:
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))  # noqa: S608


@pytest.mark.parametrize(
    "column", ["organization_id", "kind", "subject_id", "correlation_id", "available_at"]
)
async def test_the_relay_cannot_rewrite_what_an_instruction_is(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]], column: str
) -> None:
    a, _ = two_tenants
    async with role_sessions("relay_database_url")() as session:
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(
                text(f"UPDATE outbox_instructions SET {column} = {column} WHERE id = :i"),  # noqa: S608
                {"i": a["instruction_id"]},
            )


async def test_the_relay_cannot_insert_or_delete(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    a, _ = two_tenants
    async with role_sessions("relay_database_url")() as session:
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(
                text("DELETE FROM outbox_instructions WHERE id = :i"), {"i": a["instruction_id"]}
            )
    async with role_sessions("relay_database_url")() as session:
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(
                text(
                    "INSERT INTO outbox_instructions (id, organization_id, kind, subject_id,"
                    " correlation_id) VALUES (gen_random_uuid(), :o, 'scan.run', :s, :s)"
                ),
                {"o": a["organization_id"], "s": a["scan_id"]},
            )


async def test_without_its_policy_the_relay_sees_nothing(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    owner = role_sessions("migration_database_url")
    async with owner() as session, session.begin():
        await session.execute(
            text("ALTER POLICY outbox_instructions_relay_read ON outbox_instructions USING (false)")
        )
    try:
        async with role_sessions("relay_database_url")() as session:
            count = (
                await session.execute(text("SELECT count(*) FROM outbox_instructions"))
            ).scalar_one()
        assert count == 0
    finally:
        async with owner() as session, session.begin():
            await session.execute(
                text(
                    "ALTER POLICY outbox_instructions_relay_read ON outbox_instructions"
                    " USING (true)"
                )
            )


# ── T028: delivery ───────────────────────────────────────────────────────────


async def test_a_pass_publishes_due_instructions_and_marks_them(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    a, b = two_tenants
    recorder = Recorder()
    published = await relay.run_once(role_sessions("relay_database_url"), recorder)
    assert published == 2
    assert {(i, o) for _, i, o in recorder.sent} == {
        (a["instruction_id"], a["organization_id"]),
        (b["instruction_id"], b["organization_id"]),
    }
    # Marked, so the next pass publishes nothing.
    assert await relay.run_once(role_sessions("relay_database_url"), Recorder()) == 0


async def test_a_rolled_back_instruction_is_never_published(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    a, _ = two_tenants
    await relay.run_once(role_sessions("relay_database_url"), Recorder())  # drain the fixture's two
    owner = role_sessions("migration_database_url")
    async with owner() as session, session.begin():
        await insert_instruction(session, a["organization_id"], a["scan_id"])
        await session.rollback()
    recorder = Recorder()
    assert await relay.run_once(role_sessions("relay_database_url"), recorder) == 0
    assert recorder.sent == []


async def test_an_instruction_not_yet_due_waits(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    a, _ = two_tenants
    await relay.run_once(role_sessions("relay_database_url"), Recorder())
    async with role_sessions("migration_database_url")() as session, session.begin():
        later = await insert_instruction(
            session, a["organization_id"], a["scan_id"], available_in_seconds=60
        )
    recorder = Recorder()
    await relay.run_once(role_sessions("relay_database_url"), recorder)
    assert later not in {i for _, i, _ in recorder.sent}


async def test_a_crash_between_publish_and_mark_republishes(
    two_tenants: tuple[dict[str, UUID], dict[str, UUID]],
) -> None:
    class CrashError(Exception):
        pass

    first = Recorder()

    def publish_then_die(
        kind: InstructionKind, instruction_id: UUID, organization_id: UUID
    ) -> None:
        first(kind, instruction_id, organization_id)
        raise CrashError

    with pytest.raises(CrashError):
        await relay.run_once(role_sessions("relay_database_url"), publish_then_die)
    assert len(first.sent) == 1

    second = Recorder()
    await relay.run_once(role_sessions("relay_database_url"), second)
    # The instruction the dying pass had already published goes out again: at-least-once.
    assert first.sent[0][1] in {i for _, i, _ in second.sent}
