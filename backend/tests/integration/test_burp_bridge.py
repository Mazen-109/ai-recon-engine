"""Spec 006 US3 (T024) — a scan's web traffic routes through a configured Burp bridge.

Two guarantees, against the recorded HexStrike double (no live host, Principle IV):

* an enabled bridge reaches the backend — every proxy-aware tool request carries the bridge's
  `upstream_endpoint` as its `proxy`, and `bridge.configured` is audited;
* when the proxy is unreachable the scan surfaces a clear failed status and there is **no
  silent direct run** — the proxy-aware tools are never retried without the proxy.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.services.scans.backends.hexstrike.profiles import ScanProfile, tools_for
from src.services.scans.backends.hexstrike.step import set_client_factory
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: The proxy-aware tools in the web profile — the ones a bridge must reach.
_PROXY_AWARE_WEB_TOOLS = {route.tool for route in tools_for(ScanProfile.WEB) if route.proxy_aware}
_BURP = "http://burp.internal:8080"


@pytest.fixture
def _clear_factory() -> Iterator[None]:
    yield
    set_client_factory(None)


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _run_web_with_bridge(
    api_client: Any, engine: InlineEngine, target: dict[str, Any], double: HexStrikeDouble
) -> dict[str, Any]:
    created = await api_client.post(
        target["scans_path"], headers=target["headers"], json={"profile": "web"}
    )
    assert created.status_code == 202, created.text
    scan = dict(created.json())

    bridge = await api_client.put(
        f"/api/v1/scans/{scan['id']}/bridge",
        headers=target["headers"],
        json={"kind": "burp", "upstream_endpoint": _BURP, "enabled": True},
    )
    assert bridge.status_code == 200, bridge.text
    assert bridge.json()["upstream_endpoint"] == _BURP

    set_client_factory(double.client_factory())
    [row] = await _owner("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    engine.organization_id = row["organization_id"]
    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    await engine.drain()
    return scan


async def test_an_enabled_bridge_reaches_every_proxy_aware_tool(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any, _clear_factory: None
) -> None:
    double = HexStrikeDouble()
    target = await scan_eligible_target("ownership")
    scan = await _run_web_with_bridge(api_client, engine, target, double)

    detail = await api_client.get(f"/api/v1/scans/{scan['id']}", headers=target["headers"])
    assert detail.json()["state"] == "succeeded", detail.text

    # Every proxy-aware web tool carried the bridge; nothing else did.
    assert double.proxies_seen() == [_BURP] * len(_PROXY_AWARE_WEB_TOOLS)

    [configured] = await _owner(
        "SELECT actor_user_id, metadata FROM audit_entries WHERE action = 'bridge.configured'"
        " AND resource_id = :s",
        s=UUID(scan["id"]),
    )
    assert configured["actor_user_id"] is not None, "a user set the bridge"
    assert configured["metadata"]["scope"] == "scan"
    assert configured["metadata"]["enabled"] is True
    assert "upstream_endpoint" not in configured["metadata"], "the endpoint is never audited"


async def test_an_unreachable_proxy_fails_clearly_without_a_direct_run(
    api_client: Any,
    engine: InlineEngine,
    scan_eligible_target: Any,
    scan_settings: Any,
    _clear_factory: None,
) -> None:
    # No retries, so the terminal outcome is reached in one drain. Every tool fails as if the
    # proxy were unreachable; the scan must fail clearly, not run the tools direct instead.
    scan_settings(SCAN_MAX_RETRIES=0)
    double = HexStrikeDouble(failing_tools=frozenset(t.tool for t in tools_for(ScanProfile.WEB)))
    target = await scan_eligible_target("ownership")
    scan = await _run_web_with_bridge(api_client, engine, target, double)

    detail = await api_client.get(f"/api/v1/scans/{scan['id']}", headers=target["headers"])
    assert detail.json()["state"] == "failed", detail.text
    assert detail.json()["reason"] == "retries_exhausted"

    # Every proxy-aware tool that ran carried the proxy — none was retried direct.
    assert double.proxies_seen() == [_BURP] * len(_PROXY_AWARE_WEB_TOOLS)
