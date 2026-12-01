"""Spec 006 T011 — the gate runs before any tool, and an ineligible target never reaches it.

SC-004 for the HexStrike backend (Principle II, test-first under Principle IV): zero requests
reach the backend double for a target that is not authorized, whether it is refused at
creation (no basis) or stopped at the denylist while the worker runs. Both leave the audit
trail an operator would look for — `scan.refused` or `scan.blocked` — and the backend
untouched.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.services.scans.backends.hexstrike.step import set_client_factory
from src.services.targets.eligibility import Decision, EligibilityResolver, Reason
from tests.conftest import InlineEngine, role_sessions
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


async def test_a_target_refused_at_creation_never_reaches_the_backend(
    api_client: Any,
    engine: InlineEngine,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Starting from an eligible target is the point: the refusal must come from the gate,
    not from a target that was never scannable. The resolver is forced to a *no*, so no scan
    row and no instruction exist — and the backend double records nothing."""
    target = await scan_eligible_target("ownership")

    async def refuse(self: Any, candidate: str) -> Decision:
        return Decision.deny(Reason.NO_AUTHORIZATION_BASIS)

    monkeypatch.setattr(EligibilityResolver, "resolve", refuse)
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 422, response.text

    refusals = await _owner(
        "SELECT resource_id FROM audit_entries WHERE action = 'scan.refused'"
        " AND metadata ->> 'target_id' = :t",
        t=target["id"],
    )
    assert len(refusals) == 1 and refusals[0]["resource_id"] is None
    assert hexstrike.requests == [], "a refused creation must make no backend call"


async def test_a_denylisted_address_blocks_before_any_tool_runs(
    api_client: Any,
    engine: InlineEngine,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
) -> None:
    """Eligible at creation, but its name resolves into reserved space. The worker's
    preflight denylist stops it *before* the recon tools — the backend sees nothing."""
    target = await scan_eligible_target("ownership")
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    scan = dict(response.json())

    [row] = await _owner("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    engine.organization_id = row["organization_id"]
    # A reserved (private) address: preflight's denylist refuses it before the step.
    engine.resolver.answers[target["value"]] = ["10.0.0.1"]
    await _owner("UPDATE scans SET profile = 'recon' WHERE id = :s", s=UUID(scan["id"]))
    await engine.drain()

    detail = await api_client.get(f"/api/v1/scans/{scan['id']}", headers=target["headers"])
    body = detail.json()
    assert body["state"] == "blocked"
    assert body["reason"] == "denied_by_denylist"
    assert hexstrike.tool_paths() == [], "the denylist gate ran before any tool"
    stored = await _owner(
        "SELECT count(*) AS n FROM observations WHERE scan_id = :s", s=UUID(scan["id"])
    )
    assert stored[0]["n"] == 0
