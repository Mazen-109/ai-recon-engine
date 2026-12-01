"""Spec 006 US2 (T020) — the web profile runs intelligence-selected named tools.

Where recon runs its whole fixed list, the `web` profile asks the intelligence layer which
of its named tools fit the target, runs **only** those, and records selected-vs-ran. The two
properties that matter are both asserted against the recorded HexStrike double (no live host,
Principle IV):

* selection only ever *narrows* the profile — a name the layer returns that the profile does
  not list (the free-form command path included) is refused, never dispatched, and the
  refusal is recorded on `scan.dispatched`;
* the tools that do run store web observations attributed to the scan's basis.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.services.scans.backends.hexstrike.profiles import FORBIDDEN_COMMAND_PATH
from src.services.scans.backends.hexstrike.step import set_client_factory
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _run_web(
    api_client: Any, engine: InlineEngine, target: dict[str, Any], double: HexStrikeDouble
) -> dict[str, Any]:
    set_client_factory(double.client_factory())
    try:
        response = await api_client.post(
            target["scans_path"], headers=target["headers"], json={"profile": "web"}
        )
        assert response.status_code == 202, response.text
        scan = dict(response.json())
        [row] = await _owner(
            "SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"])
        )
        engine.organization_id = row["organization_id"]
        engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
        await engine.drain()
        return scan
    finally:
        set_client_factory(None)


@pytest.fixture
def _clear_factory() -> Iterator[None]:
    yield
    set_client_factory(None)


async def test_only_selected_tools_run_and_store_web_observations(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any, _clear_factory: None
) -> None:
    double = HexStrikeDouble(selected_tools=("httpx", "nuclei"))
    target = await scan_eligible_target("ownership")
    scan = await _run_web(api_client, engine, target, double)

    detail = await api_client.get(f"/api/v1/scans/{scan['id']}", headers=target["headers"])
    assert detail.json()["state"] == "succeeded", detail.text

    # Exactly the selected named tools were dispatched — not the profile's whole list.
    assert double.tool_paths() == ["/api/tools/httpx", "/api/tools/nuclei"]

    observations = await _owner(
        "SELECT tool, kind, basis FROM observations WHERE scan_id = :s ORDER BY id",
        s=UUID(scan["id"]),
    )
    assert {o["tool"] for o in observations} == {"httpx", "nuclei"}
    assert any(o["kind"] == "web_finding" for o in observations), "nuclei is a web finding"
    assert all(o["basis"] == "ownership" for o in observations)

    [dispatched] = await _owner(
        "SELECT metadata FROM audit_entries WHERE resource_id = :s AND action = 'scan.dispatched'",
        s=UUID(scan["id"]),
    )
    assert dispatched["metadata"]["profile"] == "web"
    assert dispatched["metadata"]["tools_selected"] == 2
    assert dispatched["metadata"]["tools_refused"] == 0


async def test_a_selection_naming_the_command_path_is_refused_and_recorded(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any, _clear_factory: None
) -> None:
    # The layer names a real profile tool and the forbidden free-form command path. Only the
    # named tool may run; the command path can never be dispatched (constitution Principle II).
    double = HexStrikeDouble(selected_tools=("httpx", FORBIDDEN_COMMAND_PATH))
    target = await scan_eligible_target("ownership")
    scan = await _run_web(api_client, engine, target, double)

    assert double.tool_paths() == ["/api/tools/httpx"], "the command path was never dispatched"
    assert not any(p.startswith(FORBIDDEN_COMMAND_PATH) for p in double.paths())

    [dispatched] = await _owner(
        "SELECT metadata FROM audit_entries WHERE resource_id = :s AND action = 'scan.dispatched'",
        s=UUID(scan["id"]),
    )
    assert dispatched["metadata"]["tools_selected"] == 1
    assert dispatched["metadata"]["tools_refused"] == 1, "the out-of-profile name is recorded"
