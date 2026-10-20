"""T045 — the one real-worker test: `POST` → relay → Celery over Redis → Succeeded.

Every other scan test runs the task body inline. This one runs what production runs: a
`celery worker` process against the test Redis, consuming what the relay publishes with
the real `celery_publisher`. It is the test that notices a task name the relay publishes
and no worker registers, a payload that does not survive JSON, or a worker that cannot
build its own event loop and engine (research R2).

The worker is a subprocess with `--pool=solo`, which is also what a Windows developer
runs. Its preflight resolver comes from the quickstart's dev switch,
`DEV_RESOLVER_OVERRIDES`, because a test cannot reach into another process to install a
fake — and no test may reach real DNS.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.models.outbox import InstructionKind
from src.workers.relay import celery_publisher, run_once
from tests.conftest import BACKEND_ROOT, ROUTABLE_IPV4_ADDRESS, role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: Generous: a cold worker imports the app, connects to Redis and Postgres, and on Windows
#: a first connection has been measured in seconds (PROJECT-LOG, 2026-10-17).
DEADLINE_SECONDS = 90


async def test_a_scan_driven_by_a_real_worker_succeeds(
    api_client: Any, scan_eligible_target: Any, tmp_path: Any
) -> None:
    target = await scan_eligible_target()
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    scan_id = UUID(response.json()["id"])
    async with role_sessions("migration_database_url")() as session:
        organization_id = (
            await session.execute(
                text("SELECT organization_id FROM scans WHERE id = :s"), {"s": scan_id}
            )
        ).scalar_one()

    def publish_mine(kind: InstructionKind, instruction_id: UUID, org: UUID) -> None:
        # The relay is cross-tenant; rows other tests left pending are not this test's.
        if org == organization_id:
            celery_publisher(kind, instruction_id, org)

    log_path = tmp_path / "worker.log"
    env = {**os.environ, "DEV_RESOLVER_OVERRIDES": f"{target['value']}={ROUTABLE_IPV4_ADDRESS}"}
    with log_path.open("w", encoding="utf-8") as log:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "src.workers.app",
                "worker",
                "--pool=solo",
                "--loglevel=WARNING",
                "--without-gossip",
                "--without-mingle",
                "--without-heartbeat",
            ],
            cwd=BACKEND_ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            state = await _wait_for_terminal(scan_id, publish_mine)
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=15)
            except subprocess.TimeoutExpired:  # pragma: no cover - a stuck worker
                worker.kill()

    assert state == "succeeded", log_path.read_text(encoding="utf-8")[-4000:]
    detail = await api_client.get(f"/api/v1/scans/{scan_id}", headers=target["headers"])
    [attempt] = detail.json()["attempts"]
    assert attempt["resolved_addresses"] == [ROUTABLE_IPV4_ADDRESS]


async def _wait_for_terminal(scan_id: UUID, publish: Any) -> str:
    deadline = time.monotonic() + DEADLINE_SECONDS
    state = "queued"
    while time.monotonic() < deadline:
        await run_once(role_sessions("relay_database_url"), publish)
        async with role_sessions("migration_database_url")() as session:
            state = (
                await session.execute(text("SELECT state FROM scans WHERE id = :s"), {"s": scan_id})
            ).scalar_one()
        if state in {"succeeded", "failed", "blocked", "cancelled"}:
            return str(state)
        await asyncio.sleep(0.5)
    return str(state)
