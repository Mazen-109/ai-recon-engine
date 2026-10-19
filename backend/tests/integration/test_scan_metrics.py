"""T087 — the scan engine's operating metrics (FR-038, Principle VI).

Counters and histograms are read from `metrics.snapshot()` as deltas across a scan the
worker really runs (`InlineEngine`). The `scans_running` gauge is log-only, like every
per-organization level since T171, so it is read from the rendered log stream, which is
also where its organization is. Asserting it there is the point: a running count that
did not carry its tenant would be one number for every customer.

Queue depth (`outbox_queue_depth`) and `messages_undelivered_total` are asserted where
they are produced, in `test_outbox_relay.py` and `test_email_outbox.py`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.core import metrics
from src.services.scans.resolver import TableResolver, set_resolver
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _counter(name: str, **labels: str) -> int:
    key = name
    if labels:
        key += "{" + ",".join(f"{k}={v}" for k, v in sorted(labels.items())) + "}"
    return int(metrics.snapshot()["counters"].get(key, 0))


def _observations(name: str) -> int:
    return int(metrics.snapshot()["histograms"].get(name, {}).get("count", 0))


def _gauges(out: str, name: str) -> list[dict[str, Any]]:
    found = []
    for line in out.splitlines():
        if line.startswith("{"):
            record = json.loads(line)
            if record.get("event") == "metric_gauge" and record.get("metric") == name:
                found.append(record)
    return found


async def _scalar(sql: str, **params: Any) -> Any:
    async with role_sessions("migration_database_url")() as session:
        return (await session.execute(text(sql), params)).scalar_one()


async def _state(scan_id: str) -> str:
    return str(await _scalar("SELECT state FROM scans WHERE id = :s", s=UUID(scan_id)))


async def _start(api_client: Any, engine: InlineEngine, target: dict[str, Any]) -> str:
    """Create a scan through the API, and point the engine at its organization."""
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    target["organization_id"] = str(
        await _scalar("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    )
    engine.organization_id = UUID(target["organization_id"])
    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    return str(response.json()["id"])


async def test_a_successful_scan_is_counted_timed_and_gauged(
    api_client: Any,
    engine: InlineEngine,
    scan_eligible_target: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = await scan_eligible_target()
    succeeded = _counter(metrics.SCAN_OUTCOMES, state="succeeded", reason="none")
    waits, runs = _observations(metrics.SCAN_WAIT_MS), _observations(metrics.SCAN_RUN_MS)
    await _start(api_client, engine, target)
    capsys.readouterr()

    await engine.drain()

    assert _counter(metrics.SCAN_OUTCOMES, state="succeeded", reason="none") == succeeded + 1
    assert _observations(metrics.SCAN_WAIT_MS) == waits + 1
    assert _observations(metrics.SCAN_RUN_MS) == runs + 1

    levels = _gauges(capsys.readouterr().out, metrics.SCANS_RUNNING)
    assert [g["value"] for g in levels] == [1.0, 0.0], "one up on take, one down on finish"
    assert {g.get("organization_id") for g in levels} == {target["organization_id"]}
    assert not any(target["organization_id"] in key for key in metrics.snapshot()["counters"]), (
        "the organization is a log field, never a registry label"
    )


async def test_retries_and_the_dead_letter_are_counted(
    api_client: Any,
    engine: InlineEngine,
    scan_eligible_target: Any,
    scan_settings: Callable[..., None],
) -> None:
    scan_settings(SCAN_RETRY_BASE_SECONDS=0.02, SCAN_MAX_RETRIES=2)
    failing = TableResolver(fail="servfail")
    set_resolver(failing)
    engine.resolver = failing
    target = await scan_eligible_target()
    retries = _counter(metrics.SCAN_RETRIES)
    exhausted = _counter(metrics.SCAN_OUTCOMES, state="failed", reason="retries_exhausted")
    dead = _counter(metrics.OUTBOX_DEAD)

    scan_id = await _start(api_client, engine, target)
    for _ in range(60):
        await engine.drain()
        if await _state(scan_id) == "failed":
            break
        await asyncio.sleep(0.05)

    assert _counter(metrics.SCAN_RETRIES) == retries + 2
    assert (
        _counter(metrics.SCAN_OUTCOMES, state="failed", reason="retries_exhausted") == exhausted + 1
    )
    assert _counter(metrics.OUTBOX_DEAD) == dead + 1


async def test_a_cancelled_scan_is_an_outcome_with_its_reason(
    api_client: Any, engine: InlineEngine, scan_eligible_target: Any
) -> None:
    """Outcomes are counted where every transition is made, so the API's own cancel of a
    Queued scan counts the same as a worker's outcome."""
    target = await scan_eligible_target()
    before = _counter(metrics.SCAN_OUTCOMES, state="cancelled", reason="cancelled_by_user")
    scan_id = await _start(api_client, engine, target)

    response = await api_client.post(
        f"/api/v1/scans/{scan_id}/cancellation", headers=target["headers"]
    )
    assert response.status_code in (200, 202), response.text
    assert (
        _counter(metrics.SCAN_OUTCOMES, state="cancelled", reason="cancelled_by_user") == before + 1
    )
