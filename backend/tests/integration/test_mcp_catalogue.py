"""Spec 007 T017 — the advertised MCP catalogue is the gated capabilities, and every traffic
tool refuses a no-basis target.

US3's claim is parity without a new authority path: the tools the gateway advertises are
exactly the Spec 006 capabilities (recon/web/exploit scans, the proxy bridge, payload
generation, and the reads around them), each still behind the same gate. So a no-basis
target is refused by each traffic tool — scan, payload, and the bridge's own scan lookup —
with nothing dispatched or retained. Driven directly, below the transport.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import set_org_context
from src.services.mcp import tools
from src.services.mcp.tools import MCPPrincipal
from src.services.scans.backends.hexstrike.step import set_client_factory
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
        return [dict(row) for row in result.mappings()]


def test_the_catalogue_is_the_gated_capabilities_and_no_command() -> None:
    names = {fn.__name__ for fn in tools.CATALOGUE}
    assert names == {
        "start_recon_scan",
        "start_web_scan",
        "start_exploit_scan",
        "get_scan",
        "list_observations",
        "generate_payload",
        "set_scan_bridge",
        "list_generated_artifacts",
    }
    # No free-form command path hides in the set.
    assert not any("command" in n for n in names)


async def test_every_scan_profile_refuses_a_no_basis_target(
    api_client: Any,
    app_session: AsyncSession,
    scan_tenant: dict[str, Any],
    target_payload: Any,
    hexstrike: HexStrikeDouble,
) -> None:
    """A target with no authorization basis is refused by recon, web and exploit alike — the
    profile does not change the gate — and the backend double is never touched."""
    org = UUID(scan_tenant["organization_id"])
    project = UUID(scan_tenant["project_id"])
    [row] = await _owner("SELECT id FROM users WHERE organization_id = :o LIMIT 1", o=org)
    principal = MCPPrincipal(organization_id=org, user_id=UUID(str(row["id"])))

    # A real target in the tenant, created but never verified and attached to no grant — so
    # it has no authorization basis.
    created = await api_client.post(
        scan_tenant["targets_path"], headers=scan_tenant["headers"], json=target_payload()
    )
    assert created.status_code == 201, created.text
    target_id = UUID(created.json()["id"])

    await set_org_context(app_session, org)
    for start in (tools.start_recon_scan, tools.start_web_scan, tools.start_exploit_scan):
        refusal = await start(app_session, principal, project_id=project, target_id=target_id)
        assert refusal["status"] == "refused", (start.__name__, refusal)
        assert "scan_id" not in refusal
    assert hexstrike.requests == [], "a refused scan must make no backend call"


async def test_payload_and_artifact_tools_refuse_a_missing_engagement(
    app_session: AsyncSession, scan_tenant: dict[str, Any]
) -> None:
    """Payload generation refuses an engagement with no basis (here, one that does not exist
    in the tenant → not found), and listing an unknown engagement's artifacts is empty."""
    org = UUID(scan_tenant["organization_id"])
    [row] = await _owner("SELECT id FROM users WHERE organization_id = :o LIMIT 1", o=org)
    principal = MCPPrincipal(organization_id=org, user_id=UUID(str(row["id"])))

    await set_org_context(app_session, org)
    refusal = await tools.generate_payload(
        app_session,
        principal,
        engagement_target_id=uuid4(),
        payload="windows/x64/meterpreter/reverse_tcp",
        output_format="exe",
    )
    assert refusal["status"] == "refused"
    assert "content" not in refusal

    empty = await tools.list_generated_artifacts(
        app_session, principal, engagement_target_id=uuid4()
    )
    assert empty == []
