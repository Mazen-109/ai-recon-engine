"""T029 — a worker runs no tenant query before it has bound the tenant (test-first).

The worker is an ordinary `recon_app` session with no cross-tenant privilege; it learns its
organization from the instruction it is handed (research R4). RLS would answer an unbound
query with zero rows — the safe direction — but "safe" here is not "correct": a step that
read a target unbound would see no target, decide the scan was ineligible, and block it for
a reason that is false. So the rule is stronger than "RLS holds": **no statement touching a
tenant table runs in a transaction that has not bound `app.current_org_id`.**

The guard below enforces that on the engine itself: it watches every statement, notes when
a transaction binds the context, and raises on any tenant-table statement before that. The
negative control proves the guard bites — a handler that reads `scans` from a session it
opened itself, without `tenant_transaction`, fails here by name.

Also asserted: the correlation ID and organization are in structlog's context before the
handler runs, so every line it logs carries them (FR-032).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
import structlog
from sqlalchemy import event, select, text

from src.core.db import TENANT_TABLES, get_engine, get_sessionmaker
from src.models.outbox import InstructionKind, OutboxInstruction
from src.models.scan import Scan
from src.repositories.base import OrganizationContext
from src.workers import tasks
from tests.conftest import insert_instruction, insert_scan, role_sessions, seed_scan_tenant

_TENANT_TABLE = re.compile(r"\b(" + "|".join(TENANT_TABLES) + r")\b", re.IGNORECASE)
_BINDS = "set_config"


class UnboundTenantQueryError(AssertionError):
    pass


@pytest.fixture
def unbound_query_guard(configured_environment: None) -> Iterator[list[str]]:
    """Raise on a tenant-table statement in a transaction that has not bound the tenant."""
    engine = get_engine().sync_engine
    seen: list[str] = []

    def on_begin(conn: Any) -> None:
        conn.info["tenant_bound"] = False

    def before(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        seen.append(statement)
        if _BINDS in statement:
            conn.info["tenant_bound"] = True
            return
        if _TENANT_TABLE.search(statement) and not conn.info.get("tenant_bound", False):
            raise UnboundTenantQueryError(f"tenant query before binding: {statement[:120]}")

    event.listen(engine, "begin", on_begin)
    event.listen(engine, "before_cursor_execute", before)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", before)
        event.remove(engine, "begin", on_begin)


@pytest.fixture
async def instruction(configured_environment: None) -> dict[str, UUID]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        tenant = await seed_scan_tenant(session, label="tenancy")
        tenant["scan_id"] = await insert_scan(session, tenant)
        tenant["instruction_id"] = await insert_instruction(
            session, tenant["organization_id"], tenant["scan_id"], kind="scan.deadline"
        )
    return tenant


@pytest.fixture
def registered() -> Iterator[dict[InstructionKind, Any]]:
    saved = dict(tasks.HANDLERS)
    yield tasks.HANDLERS
    tasks.HANDLERS.clear()
    tasks.HANDLERS.update(saved)


async def test_the_prologue_and_a_well_behaved_handler_bind_first(
    unbound_query_guard: list[str],
    instruction: dict[str, UUID],
    registered: dict[InstructionKind, Any],
) -> None:
    observed: dict[str, Any] = {}

    async def handler(context: OrganizationContext, item: OutboxInstruction) -> None:
        observed.update(structlog.contextvars.get_contextvars())
        async with tasks.tenant_transaction(context) as session:
            observed["scan"] = await session.get(Scan, item.subject_id)

    registered[InstructionKind.SCAN_DEADLINE] = handler
    await tasks.execute(instruction["instruction_id"], instruction["organization_id"])

    assert observed["scan"] is not None, "the bound handler should have found its scan"
    assert observed["organization_id"] == str(instruction["organization_id"])
    assert UUID(observed["correlation_id"])  # the instruction's, not a fresh one
    assert any(_BINDS in s for s in unbound_query_guard)


async def test_the_guard_catches_a_handler_that_skips_the_binding(
    unbound_query_guard: list[str],
    instruction: dict[str, UUID],
    registered: dict[InstructionKind, Any],
) -> None:
    async def careless(context: OrganizationContext, item: OutboxInstruction) -> None:
        async with get_sessionmaker()() as session, session.begin():
            await session.execute(select(Scan).where(Scan.id == item.subject_id))

    registered[InstructionKind.SCAN_DEADLINE] = careless
    with pytest.raises(UnboundTenantQueryError, match="scans"):
        await tasks.execute(instruction["instruction_id"], instruction["organization_id"])


async def test_a_kind_with_no_handler_is_dead_lettered_not_dropped(
    instruction: dict[str, UUID], registered: dict[InstructionKind, Any]
) -> None:
    registered.pop(InstructionKind.SCAN_DEADLINE, None)
    await tasks.execute(instruction["instruction_id"], instruction["organization_id"])
    async with role_sessions("migration_database_url")() as session:
        status, error = (
            await session.execute(
                text("SELECT status, last_error FROM outbox_instructions WHERE id = :i"),
                {"i": instruction["instruction_id"]},
            )
        ).one()
    assert (status, error) == ("dead", "no_handler")


async def test_a_finished_instruction_is_not_run_again(
    instruction: dict[str, UUID], registered: dict[InstructionKind, Any]
) -> None:
    calls: list[UUID] = []

    async def handler(context: OrganizationContext, item: OutboxInstruction) -> None:
        calls.append(item.id)

    registered[InstructionKind.SCAN_DEADLINE] = handler
    async with role_sessions("migration_database_url")() as session, session.begin():
        await session.execute(
            text("UPDATE outbox_instructions SET status = 'done' WHERE id = :i"),
            {"i": instruction["instruction_id"]},
        )
    await tasks.execute(instruction["instruction_id"], instruction["organization_id"])
    assert calls == []
