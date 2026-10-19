"""T123 — contract tests for `GET /health` and `GET /ready` (FR-029, FR-030).

Both are unauthenticated, which is the point and the risk: they are the only endpoints
an unauthenticated caller can reach that say anything about our infrastructure. So the
assertions are as much about what the responses **do not** contain as what they do.

The two probes answer different questions and the contract keeps them apart. `/health`
is "is this process alive" and must not consider dependencies; `/ready` is "should
traffic come here" and must. Conflating them is the classic way a database blip becomes
a full outage — every replica fails liveness, the orchestrator restarts them all, and
nothing can serve the moment the database returns.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

HEALTH = "/health"
READY = "/ready"


class TestUnauthenticated:
    @pytest.mark.parametrize("path", [HEALTH, READY])
    async def test_no_credentials_are_required(self, api_client, path: str) -> None:
        """An operator probe cannot hold a bearer token, and a probe that 401s reads to
        an orchestrator as an unhealthy process."""
        response = await api_client.get(path)
        assert response.status_code != 401


class TestLiveness:
    async def test_returns_200_and_only_a_status(self, api_client) -> None:
        response = await api_client.get(HEALTH)
        assert response.status_code == 200, response.text

        body = response.json()
        assert body == {"status": "ok"}, (
            f"/health returned {body}. The contract documents exactly one key — anything "
            f"else is unauthenticated disclosure about a running process."
        )

    async def test_reveals_no_version_or_host_detail(self, api_client) -> None:
        """US5 scenario 1. A version string tells an unauthenticated caller which CVEs
        to try; a hostname tells them what to reach for next."""
        raw = (await api_client.get(HEALTH)).text.lower()
        for leak in ("version", "host", "postgres", "redis", "python", "fastapi", "commit"):
            assert leak not in raw, f"/health leaks {leak!r}: {raw}"


class TestReadiness:
    async def test_returns_the_documented_shape(self, api_client) -> None:
        response = await api_client.get(READY)
        assert response.status_code in {200, 503}, response.text

        body = response.json()
        assert set(body) == {"status", "dependencies"}
        assert body["status"] in {"ready", "not_ready"}

    async def test_reports_each_dependency_class(self, api_client) -> None:
        body = (await api_client.get(READY)).json()
        # `broker` since Spec 004 (T088, FR-039). The schema keys dependencies by class
        # with `additionalProperties`, so adding one is within the contract.
        assert set(body["dependencies"]) == {"database", "cache", "schema_version", "broker"}

        for name, entry in body["dependencies"].items():
            assert set(entry) == {"status"}, f"{name} carries more than a status: {entry}"
            assert entry["status"] in {"ok", "failing"}

    async def test_status_agrees_with_the_dependency_map(self, api_client) -> None:
        """`ready` must be the conjunction, not an independent flag. The two disagreeing
        is how a replica stays in the load balancer while reporting a failing database."""
        body = (await api_client.get(READY)).json()
        all_ok = all(d["status"] == "ok" for d in body["dependencies"].values())
        assert (body["status"] == "ready") is all_ok

    async def test_a_healthy_environment_reports_ready(self, api_client) -> None:
        """The containers are up and migrated, so this is the positive case. Without it
        the suite would pass with readiness permanently wired to `not_ready`."""
        response = await api_client.get(READY)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "ready"
