"""Spec 006 T012 — an authorized target runs a recon profile and stores attributed results.

The worker runs inline (`InlineEngine`), the preflight resolver is a table, and HexStrike is
a recorded contract double — no broker, no name server, no live offensive host (Principle
IV). The scan reaches `succeeded`, its observations are stored with provenance (scan id,
tool, basis), and `scan.dispatched` carries the basis and the per-tool counts.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.services.scans.backends.hexstrike.step import set_client_factory
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions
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


async def _start_recon(
    api_client: Any, engine: InlineEngine, target: dict[str, Any]
) -> dict[str, Any]:
    """Create a scan via the API, mark it a recon scan, and point the engine at its org."""
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    scan = dict(response.json())
    [row] = await _owner("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    engine.organization_id = row["organization_id"]
    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    await _owner("UPDATE scans SET profile = 'recon' WHERE id = :s", s=UUID(scan["id"]))
    return scan


async def _detail(api_client: Any, target: dict[str, Any], scan_id: str) -> dict[str, Any]:
    response = await api_client.get(f"/api/v1/scans/{scan_id}", headers=target["headers"])
    assert response.status_code == 200, response.text
    return dict(response.json())


async def test_authorized_recon_stores_attributed_observations(
    api_client: Any, engine: InlineEngine, hexstrike: HexStrikeDouble, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target("ownership")
    scan = await _start_recon(api_client, engine, target)
    await engine.drain()

    detail = await _detail(api_client, target, scan["id"])
    assert detail["state"] == "succeeded", detail

    # Every recon tool was dispatched against the gated target (health + 4 tools).
    assert hexstrike.tool_paths() == [
        "/api/tools/subfinder",
        "/api/tools/dnsx",
        "/api/tools/httpx",
        "/api/tools/naabu",
    ]

    observations = await _owner(
        "SELECT kind, tool, basis, data FROM observations WHERE scan_id = :s ORDER BY id",
        s=UUID(scan["id"]),
    )
    assert len(observations) == 4, observations
    assert {o["tool"] for o in observations} == {"subfinder", "dnsx", "httpx", "naabu"}
    assert all(o["basis"] == "ownership" for o in observations), "every observation names its basis"

    evidence = await _owner(
        "SELECT tool, truncated FROM evidence_blobs WHERE scan_id = :s", s=UUID(scan["id"])
    )
    assert len(evidence) == 4 and not any(e["truncated"] for e in evidence)

    [attempt] = detail["attempts"]
    assert attempt["outcome"] == "succeeded"
    outcomes = await _owner(
        "SELECT tool_outcomes FROM scan_attempts WHERE scan_id = :s", s=UUID(scan["id"])
    )
    assert [o["tool"] for o in outcomes[0]["tool_outcomes"]] == [
        "subfinder",
        "dnsx",
        "httpx",
        "naabu",
    ]
    assert all(o["ok"] for o in outcomes[0]["tool_outcomes"])
    # The GET scan response exposes the same per-tool outcomes, so an API client (not only a
    # direct DB reader) can see which tools ran and which failed within a succeeded scan.
    assert [o["tool"] for o in attempt["tool_outcomes"]] == ["subfinder", "dnsx", "httpx", "naabu"]
    assert all(o["ok"] for o in attempt["tool_outcomes"])

    [dispatched] = await _owner(
        "SELECT actor_user_id, metadata FROM audit_entries"
        " WHERE resource_id = :s AND action = 'scan.dispatched'",
        s=UUID(scan["id"]),
    )
    assert dispatched["actor_user_id"] is None, "a dispatch is the system's, not the user's"
    assert dispatched["metadata"]["profile"] == "recon"
    assert dispatched["metadata"]["basis"] == "ownership"
    assert dispatched["metadata"]["tools_ran"] == 4
    assert dispatched["metadata"]["tools_failed"] == 0


async def test_a_backend_that_is_down_retries_rather_than_storing_nothing(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any, scan_settings: Any
) -> None:
    # No retries, so the first transient attempt (health never up) ends the scan at once —
    # drain cannot wait out the real backoff, and the point here is the terminal outcome.
    scan_settings(SCAN_MAX_RETRIES=0)
    down = HexStrikeDouble(healthy=False)
    set_client_factory(down.client_factory())
    try:
        target = await scan_eligible_target("ownership")
        scan = await _start_recon(api_client, engine, target)
        await engine.drain()
    finally:
        set_client_factory(None)

    detail = await _detail(api_client, target, scan["id"])
    # Health never came up, so every attempt is transient and the scan ends Failed
    # retries_exhausted — never Succeeded with an empty result set.
    assert detail["state"] == "failed"
    assert detail["reason"] == "retries_exhausted"
    stored = await _owner(
        "SELECT count(*) AS n FROM observations WHERE scan_id = :s", s=UUID(scan["id"])
    )
    assert stored[0]["n"] == 0
