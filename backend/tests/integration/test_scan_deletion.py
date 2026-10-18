"""T063, FR-034 — deleting a target or project stops its active scans first.

Clarified FR-034: the scans are deleted with what they scanned, and **the audit entries
alone must answer which basis authorized each one**. So each test ends by reading the
audit log for scans whose rows no longer exist.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.repositories.base import OrganizationContext
from src.services.scans import execution
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session:
        return [dict(row) for row in (await session.execute(text(sql), params)).mappings()]


async def _start(api_client: Any, engine: InlineEngine, target: dict[str, Any]) -> UUID:
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    [row] = await _owner("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    engine.organization_id = row["organization_id"]
    return UUID(response.json()["id"])


async def _stops(scan_id: UUID) -> list[dict[str, Any]]:
    return await _owner(
        "SELECT action, actor_user_id, metadata FROM audit_entries"
        " WHERE resource_id = :s AND action = 'scan.cancelled'",
        s=scan_id,
    )


async def test_deleting_a_target_stops_its_queued_scan_and_keeps_the_basis(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target("grant")
    scan_id = await _start(api_client, engine, target)
    detail_path = target["scans_path"].removesuffix("/scans")
    current = (await api_client.get(detail_path, headers=target["headers"])).json()

    response = await api_client.delete(
        detail_path, headers={**target["headers"], "If-Match": str(current["version"])}
    )
    assert response.status_code == 204, response.text

    assert await _owner("SELECT id FROM scans WHERE id = :s", s=scan_id) == []
    [stop] = await _stops(scan_id)
    assert stop["actor_user_id"] is None, "a deletion's stop is the system's"
    assert stop["metadata"]["reason"] == "target_deleted"
    assert stop["metadata"]["basis"] == "grant"
    assert stop["metadata"]["basis_grant_id"] == target["grant_id"]


async def test_deleting_a_project_stops_running_and_cancelling_scans(
    api_client: Any,
    engine: InlineEngine,
    scan_eligible_target: Any,
    scan_tenant: dict[str, Any],
) -> None:
    running_target = await scan_eligible_target()
    cancelling_target = await scan_eligible_target()
    running = await _start(api_client, engine, running_target)
    cancelling = await _start(api_client, engine, cancelling_target)
    held = await engine.take(running, worker="holding-worker")
    await engine.take(cancelling, worker="other-worker")
    await api_client.post(
        f"/api/v1/scans/{cancelling}/cancellation", headers=scan_tenant["headers"]
    )

    response = await api_client.request(
        "DELETE",
        f"/api/v1/projects/{scan_tenant['project_id']}",
        headers=scan_tenant["headers"],
        json={"confirm_name": "Scans"},
    )
    assert response.status_code == 204, response.text

    for scan_id in (running, cancelling):
        [stop] = await _stops(scan_id)
        assert stop["metadata"]["basis"] == "ownership"
        assert stop["metadata"]["reason"] == "target_deleted"
        assert await _owner("SELECT id FROM scans WHERE id = :s", s=scan_id) == []

    # The worker still holding the running scan finishes its step and finds nothing.
    context = OrganizationContext(engine.organization_id)  # type: ignore[arg-type]
    async with execution.tenant_transaction(context) as session:
        await execution._record(
            session,
            context,
            held,
            running,
            "holding-worker",
            execution.Clear((ROUTABLE_IPV4_ADDRESS,)),
        )
    [instruction] = await _owner("SELECT status FROM outbox_instructions WHERE id = :i", i=held.id)
    assert instruction["status"] == "done"
