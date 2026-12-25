"""Spec 007 — the id-discovery tools let an MCP client walk from nothing to a `scan_id`.

A client authenticates as an organization, not as a project or a target, so without a way to
list its own projects, targets and scans it would have to be told the ids out of band. These
read tools close that gap: `list_projects` → `list_targets(project_id)` → `list_scans(target_id)`
is the path to the ids the scan and read tools take. Each is tenant-scoped through its
repository (RLS); another organization's resources are never returned — not even as a
cross-tenant confirmation that an id exists. Driven directly below the transport, like the
other gate tests, because scoping lives below the MCP server.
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


async def _principal_and_project(target_id: UUID) -> tuple[MCPPrincipal, UUID]:
    [row] = await _owner(
        "SELECT organization_id, project_id, created_by_user_id FROM targets WHERE id = :t",
        t=target_id,
    )
    principal = MCPPrincipal(
        organization_id=UUID(str(row["organization_id"])),
        user_id=UUID(str(row["created_by_user_id"])),
    )
    return principal, UUID(str(row["project_id"]))


async def test_discovery_walks_from_projects_to_a_scan_id(
    app_session: AsyncSession,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
) -> None:
    """The three tools chain: a project the client owns lists the target, and the target lists
    the scan the client just started — so a client reaches a real `scan_id` on its own."""
    target = await scan_eligible_target("ownership")
    target_id = UUID(target["id"])
    principal, project_id = await _principal_and_project(target_id)

    await set_org_context(app_session, principal.organization_id)
    created = await tools.start_recon_scan(
        app_session, principal, project_id=project_id, target_id=target_id
    )
    scan_id = created["scan_id"]

    projects = await tools.list_projects(app_session, principal)
    assert str(project_id) in {p["id"] for p in projects}
    assert all({"id", "name", "status"} <= set(p) for p in projects)

    targets = await tools.list_targets(app_session, principal, project_id=project_id)
    target_ids = {t["id"] for t in targets}
    assert str(target_id) in target_ids
    assert all({"id", "value", "kind", "status"} <= set(t) for t in targets)

    scans = await tools.list_scans(app_session, principal, target_id=target_id)
    assert scan_id in {s["id"] for s in scans}
    assert all({"id", "state", "profile", "created_at"} <= set(s) for s in scans)


async def test_discovery_never_crosses_the_tenant_boundary(
    app_session: AsyncSession,
    hexstrike: HexStrikeDouble,
    scan_eligible_target: Any,
) -> None:
    """A principal from another organization gets nothing for the same project and target — an
    empty list, never a confirmation that the id exists elsewhere."""
    target = await scan_eligible_target("ownership")
    target_id = UUID(target["id"])
    owner, project_id = await _principal_and_project(target_id)

    await set_org_context(app_session, owner.organization_id)
    await tools.start_recon_scan(
        app_session, owner, project_id=project_id, target_id=target_id
    )

    stranger = MCPPrincipal(organization_id=uuid4(), user_id=uuid4())
    await set_org_context(app_session, stranger.organization_id)

    assert await tools.list_projects(app_session, stranger) == []
    assert await tools.list_targets(app_session, stranger, project_id=project_id) == []
    assert await tools.list_scans(app_session, stranger, target_id=target_id) == []
