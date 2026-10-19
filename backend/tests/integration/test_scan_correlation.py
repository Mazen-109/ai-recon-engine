"""T089 — one request's ID, followed across the queue (SC-008, FR-032).

A scan is created by a request carrying a chosen `X-Request-ID`. The scan then runs in
the worker, fails once with a transient error, is retried, and succeeds. Every artifact
it leaves must carry that one ID: the scan row, each outbox instruction written for it
(the first run, the retry, the lease checks, the deadline), every audit entry, and every
log line the worker writes about it. Without that, "what happened to the scan this
request started" needs a join an operator does not have at 3 a.m.

Worker log lines are read from rendered stdout, as `test_correlation_propagation.py`
reads the API's, because the rendered line is what an operator greps.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from src.services.scans.resolver import set_resolver
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions
from tests.integration.test_scan_execution import _FlakyResolver

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session:
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()]


def _lines_about(out: str, scan_id: str) -> list[dict[str, Any]]:
    found = []
    for raw in out.splitlines():
        if raw.startswith("{"):
            record = json.loads(raw)
            if record.get("scan_id") == scan_id:
                found.append(record)
    return found


async def test_one_request_id_follows_the_scan_through_a_retry_to_its_outcome(
    api_client: Any,
    engine: InlineEngine,
    scan_eligible_target: Any,
    scan_settings: Callable[..., None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    scan_settings(SCAN_RETRY_BASE_SECONDS=0.02)
    flaky = _FlakyResolver(failures=1)
    set_resolver(flaky)
    engine.resolver = flaky
    target = await scan_eligible_target()
    request_id = str(uuid4())

    response = await api_client.post(
        target["scans_path"], headers={**target["headers"], "X-Request-ID": request_id}
    )
    assert response.status_code == 202, response.text
    assert response.headers["X-Request-ID"] == request_id
    scan_id = str(response.json()["id"])
    [row] = await _owner(
        "SELECT organization_id, correlation_id FROM scans WHERE id = :s", s=UUID(scan_id)
    )
    engine.organization_id = row["organization_id"]
    flaky.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    assert str(row["correlation_id"]) == request_id, "the scan carries the request's ID"

    capsys.readouterr()
    for _ in range(40):
        await engine.drain()
        [state] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan_id))
        if state["state"] == "succeeded":
            break
        await asyncio.sleep(0.05)
    out = capsys.readouterr().out

    transitions = await _owner(
        "SELECT reason FROM scan_transitions WHERE scan_id = :s", s=UUID(scan_id)
    )
    assert "retry_scheduled" in [t["reason"] for t in transitions], "the path had a retry"
    assert state["state"] == "succeeded"

    instructions = await _owner(
        "SELECT kind, correlation_id FROM outbox_instructions WHERE subject_id = :s",
        s=UUID(scan_id),
    )
    kinds = sorted(i["kind"] for i in instructions)
    assert kinds.count("scan.run") == 2, kinds
    assert "scan.lease_check" in kinds and "scan.deadline" in kinds, kinds
    assert {str(i["correlation_id"]) for i in instructions} == {request_id}

    audits = await _owner(
        "SELECT action::text AS action, correlation_id FROM audit_entries WHERE resource_id = :s",
        s=UUID(scan_id),
    )
    assert {"scan.created", "scan.succeeded"} <= {a["action"] for a in audits}
    assert {str(a["correlation_id"]) for a in audits} == {request_id}

    worker_lines = _lines_about(out, scan_id)
    events = [line["event"] for line in worker_lines]
    assert events.count("scan_taken") == 2, events
    assert {line.get("correlation_id") for line in worker_lines} == {request_id}, (
        "a worker log line about this scan lost the ID of the request that caused it"
    )
