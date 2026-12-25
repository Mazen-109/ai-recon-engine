"""Spec 007 T008 — the MCP recon tool runs the same gate as the web API, before any tool.

US1's whole claim (Principle II, test-first under Principle IV): a scan started over MCP is
authorized identically to one started over the API, because `start_recon_scan` delegates to
the same `create_scan`. So a target with no authorization basis comes back a structured
refusal with no scan row, the refusal on the audit trail, and the backend double untouched;
an authorized target produces a basis-attributed scan that is enqueued, not run inline — the
backend is still untouched, because dispatch only enqueues (Principle V).

The tool function is driven directly: the gate lives below the MCP transport, so this proves
the authority boundary without a running MCP server (the transport is covered separately).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import set_org_context
from src.services.mcp import tools
from src.services.mcp.tools import MCPPrincipal
from src.services.scans.backends.hexstrike.step import set_client_factory
from src.services.targets.eligibility import Decision, EligibilityResolver, Reason
from tests.conftest import role_sessions
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
def hexstrike() -> Iterator[HexStrikeDouble]:
    double = HexStrikeDouble()
    set_client_factory(double.client_factory())
    yield double
    set_client_factory(None)


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _principal_and_project(target_id: UUID) -> tuple[MCPPrincipal, UUID]:
    """The org and user that own the target — the identity an authenticated MCP session acts
    as. Read from the row rather than the token, so the test asserts against the real owner."""
    [row] = await _owner(
        "SELECT organization_id, project_id, created_by_user_id FROM targets WHERE id = :t",
        t=target_id,
    )
    # asyncpg returns its own UUID type; coerce to stdlib UUID so the ids compose with the
    # service and with UUID(...) calls in the tests.
    principal = MCPPrincipal(
        organization_id=UUID(str(row["organization_id"])),
        user_id=UUID(str(row["created_by_user_id"])),
    )
    return principal, UUID(str(row["project_id"]))


async def test_a_no_basis_target_is_refused_and_nothing_dispatched(
    api_client: Any,
    app_session: AsyncSession,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start from an eligible target and force the resolver to a *no*, so the refusal comes
    from the gate rather than from a target that was never scannable."""
    target = await scan_eligible_target("ownership")
    principal, project_id = await _principal_and_project(UUID(target["id"]))

    async def refuse(self: Any, candidate: str) -> Decision:
        return Decision.deny(Reason.NO_AUTHORIZATION_BASIS)

    monkeypatch.setattr(EligibilityResolver, "resolve", refuse)

    await set_org_context(app_session, principal.organization_id)
    result = await tools.start_recon_scan(
        app_session, principal, project_id=project_id, target_id=UUID(target["id"])
    )

    assert result["status"] == "refused", result
    assert result["error_code"] == "scan_target_ineligible", result

    scans = await _owner("SELECT id FROM scans WHERE target_id = :t", t=UUID(target["id"]))
    assert scans == [], "a refused scan must leave no row"
    refusals = await _owner(
        "SELECT resource_id FROM audit_entries WHERE action = 'scan.refused'"
        " AND metadata ->> 'target_id' = :t",
        t=target["id"],
    )
    assert len(refusals) == 1, "the refusal must be on the audit trail"
    assert hexstrike.requests == [], "a refused scan must make no backend call"


async def test_an_authorized_target_creates_a_basis_attributed_enqueued_scan(
    api_client: Any,
    app_session: AsyncSession,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
) -> None:
    """The real resolver says yes: a scan is created with the basis it authorized and enqueued
    through the outbox — no tool has run, so the backend is still untouched."""
    target = await scan_eligible_target("ownership")
    principal, project_id = await _principal_and_project(UUID(target["id"]))

    await set_org_context(app_session, principal.organization_id)
    result = await tools.start_recon_scan(
        app_session, principal, project_id=project_id, target_id=UUID(target["id"])
    )

    assert result["status"] == "created", result
    assert result["state"] == "queued", result
    assert result["basis"], "the scan must carry the basis the resolver authorized"

    scan_id = UUID(result["scan_id"])
    rows = (
        (await app_session.execute(text("SELECT basis FROM scans WHERE id = :s"), {"s": scan_id}))
        .mappings()
        .all()
    )
    assert len(rows) == 1 and rows[0]["basis"]
    instructions = (
        (
            await app_session.execute(
                text("SELECT kind FROM outbox_instructions WHERE subject_id = :s"), {"s": scan_id}
            )
        )
        .mappings()
        .all()
    )
    assert [row["kind"] for row in instructions] == ["scan.run"], "the scan must be enqueued"
    assert hexstrike.requests == [], "dispatch only enqueues; no tool has run yet"


async def test_get_scan_returns_state_transitions_and_attempts(
    api_client: Any,
    app_session: AsyncSession,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
) -> None:
    """`get_scan` returns the shape the contract (`mcp-tools.md`) promises a client for
    progress — state plus its transitions and attempts — not just the bare state. A freshly
    created scan already carries its queue transition; the trial found only `state`."""
    target = await scan_eligible_target("ownership")
    principal, project_id = await _principal_and_project(UUID(target["id"]))

    await set_org_context(app_session, principal.organization_id)
    created = await tools.start_recon_scan(
        app_session, principal, project_id=project_id, target_id=UUID(target["id"])
    )
    assert created["status"] == "created", created

    detail = await tools.get_scan(app_session, principal, scan_id=UUID(created["scan_id"]))
    assert detail["status"] == "ok", detail
    assert detail["state"] == "queued"
    assert isinstance(detail["transitions"], list)
    assert detail["transitions"], "a created scan already has its queue transition"
    assert {"to_state", "occurred_at"} <= set(detail["transitions"][0])
    assert isinstance(detail["attempts"], list)
    # Every attempt entry carries the per-tool outcome list the UI and a client read.
    assert all("tool_outcomes" in attempt for attempt in detail["attempts"])
