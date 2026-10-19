"""T125 — liveness stays green while dependencies are down (FR-029, US5 scenario 1).

The single most common way to turn a degradation into an outage: wire the liveness probe
to the same checks as readiness. PostgreSQL blips, every replica fails liveness, the
orchestrator restarts all of them at once, and now nothing is running to serve traffic
when the database comes back — plus the restart storm removes the processes an operator
would have inspected.

`/health` answers "can this process serve a request", which is true regardless of what it
can reach. `/ready` answers "should traffic come here", which is not. This file exists to
keep the two from converging, because merging them is a one-line change that looks like a
simplification.
"""

from __future__ import annotations

import pytest
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

HEALTH = "/health"
READY = "/ready"

DEAD_DB = "postgresql+asyncpg://recon_app:x@127.0.0.1:1/none"
DEAD_CACHE = "redis://127.0.0.1:1/0"


@pytest.fixture
def everything_down(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine(DEAD_DB, connect_args={"timeout": 1})
    client = redis.from_url(DEAD_CACHE, socket_connect_timeout=1)
    monkeypatch.setattr("src.services.readiness.get_engine", lambda: engine)
    monkeypatch.setattr("src.services.readiness.get_redis", lambda: client)
    # Spec 004 (T088): the broker is a dependency of readiness, never of liveness.
    monkeypatch.setattr("src.services.readiness.get_broker", lambda: client)


class TestLivenessIsIndependent:
    async def test_health_is_200_with_every_dependency_down(
        self, api_client, everything_down
    ) -> None:
        response = await api_client.get(HEALTH)
        assert response.status_code == 200, (
            "liveness failed during a dependency outage. An orchestrator reads that as "
            "'restart this process', which turns a database blip into a restart storm."
        )
        assert response.json() == {"status": "ok"}

    async def test_readiness_is_503_at_the_same_moment(self, api_client, everything_down) -> None:
        """The other half of the same assertion: if readiness also stayed 200, the probes
        would agree for the wrong reason and traffic would keep arriving at a replica
        that cannot serve it."""
        assert (await api_client.get(READY)).status_code == 503

    async def test_the_two_probes_disagree_under_failure(self, api_client, everything_down) -> None:
        """Stated as one assertion because it is the actual requirement: under a
        dependency outage these two endpoints must return *different* answers."""
        health = await api_client.get(HEALTH)
        ready = await api_client.get(READY)

        assert health.status_code == 200
        assert ready.status_code == 503
        assert health.status_code != ready.status_code

    async def test_liveness_does_not_touch_the_dependencies_at_all(
        self, api_client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Stronger than "returns 200": it must not *check*.

        A liveness handler that queries the database and swallows the error still holds
        a connection and still waits for a timeout, so under an outage it becomes slow
        rather than false — and a probe that times out is failed by the orchestrator just
        the same.
        """
        calls: list[str] = []

        async def _record_db() -> object:
            calls.append("database")
            raise AssertionError("liveness must not check the database")

        async def _record_cache() -> object:
            calls.append("cache")
            raise AssertionError("liveness must not check the cache")

        async def _record_broker() -> object:
            calls.append("broker")
            raise AssertionError("liveness must not check the broker")

        monkeypatch.setattr("src.services.readiness.check_database", _record_db)
        monkeypatch.setattr("src.services.readiness.check_cache", _record_cache)
        monkeypatch.setattr("src.services.readiness.check_broker", _record_broker)

        assert (await api_client.get(HEALTH)).status_code == 200
        assert calls == [], f"liveness consulted {calls}"
