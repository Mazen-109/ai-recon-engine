"""T124 — readiness under a failed dependency names classes only (US5 scenario 2, FR-030).

`/ready` is unauthenticated and it is the one endpoint whose whole job is to report on
infrastructure. That makes the failure path the interesting one: the natural
implementation catches the exception and puts `str(exc)` in the response, and a psycopg
or asyncpg error string carries **the host, the port, the database name, and often the
role** — a free map of our internals handed to anyone who can reach the probe.

So the dependency is broken for real rather than stubbed to `FAILING`: the engine and the
Redis client are pointed at a closed port, and the production `check_*` functions run
their own `except` branches. Stubbing the return value would leave the exact code path
that formats an error message untested, which is the code path that leaks.
"""

from __future__ import annotations

from typing import Any

import pytest
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

READY = "/ready"

#: Closed port on loopback: connection is refused immediately rather than hanging.
DEAD_DB = "postgresql+asyncpg://recon_app:secret-password@127.0.0.1:1/recon_secret_db"
DEAD_CACHE = "redis://127.0.0.1:1/0"

#: Substrings that must never reach an unauthenticated response body.
FORBIDDEN = (
    "127.0.0.1",
    "localhost",
    ":1",
    "5432",
    "6379",
    "secret-password",
    "recon_secret_db",
    "recon_app",
    "asyncpg",
    "psycopg",
    "sqlalchemy",
    "connect",
    "refused",
    "traceback",
    "exception",
)


@pytest.fixture
def broken_database(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine(DEAD_DB, connect_args={"timeout": 1})
    monkeypatch.setattr("src.services.readiness.get_engine", lambda: engine)


@pytest.fixture
def broken_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    client = redis.from_url(DEAD_CACHE, socket_connect_timeout=1)
    monkeypatch.setattr("src.services.readiness.get_redis", lambda: client)


@pytest.fixture
def broken_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec 004 (T088). The broker defaults to the cache's Redis, so it is broken on its
    own here: the check must follow `BROKER_URL`, not borrow the cache's answer."""
    client = redis.from_url(DEAD_CACHE, socket_connect_timeout=1)
    monkeypatch.setattr("src.services.readiness.get_broker", lambda: client)


def _assert_no_internals(payload: str) -> None:
    lowered = payload.lower()
    for leak in FORBIDDEN:
        assert leak not in lowered, (
            f"/ready leaked {leak!r} while a dependency was down. The response is "
            f"unauthenticated; it may name the dependency class and nothing else.\n{payload}"
        )


class TestDatabaseDown:
    async def test_reports_503(self, api_client, broken_database) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 503, response.text
        assert response.json()["status"] == "not_ready"

    async def test_names_the_class_and_nothing_more(self, api_client, broken_database) -> None:
        response = await api_client.get(READY)
        body: dict[str, Any] = response.json()

        assert body["dependencies"]["database"]["status"] == "failing"
        assert set(body["dependencies"]["database"]) == {"status"}
        _assert_no_internals(response.text)

    async def test_the_cache_is_still_reported_accurately(
        self, api_client, broken_database
    ) -> None:
        """One dependency failing must not blanket every entry as failing — an operator
        reading this is deciding *what* to go and look at."""
        body = (await api_client.get(READY)).json()
        assert body["dependencies"]["cache"]["status"] == "ok"


class TestCacheDown:
    async def test_reports_503_and_names_the_class(self, api_client, broken_cache) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 503, response.text
        assert response.json()["dependencies"]["cache"]["status"] == "failing"
        _assert_no_internals(response.text)

    async def test_the_database_is_still_reported_accurately(
        self, api_client, broken_cache
    ) -> None:
        body = (await api_client.get(READY)).json()
        assert body["dependencies"]["database"]["status"] == "ok"


class TestBrokerDown:
    """FR-039 — with the broker gone, scans and account emails stop moving, so this
    replica should not be taking the requests that create them."""

    async def test_reports_503_and_names_the_broker(self, api_client, broken_broker) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 503, response.text
        assert response.json()["dependencies"]["broker"]["status"] == "failing"
        _assert_no_internals(response.text)

    async def test_the_cache_and_database_are_still_reported_accurately(
        self, api_client, broken_broker
    ) -> None:
        body = (await api_client.get(READY)).json()
        assert body["dependencies"]["cache"]["status"] == "ok"
        assert body["dependencies"]["database"]["status"] == "ok"


class TestEverythingDown:
    async def test_reports_all_classes_failing_without_detail(
        self, api_client, broken_database, broken_cache
    ) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 503, response.text

        body = response.json()
        assert body["dependencies"]["database"]["status"] == "failing"
        assert body["dependencies"]["cache"]["status"] == "failing"
        _assert_no_internals(response.text)

    async def test_the_response_stays_small(
        self, api_client, broken_database, broken_cache
    ) -> None:
        """A body that grows under failure is a body accumulating error text. The healthy
        shape is a fixed size, and the failing shape must be the same size."""
        assert len((await api_client.get(READY)).text) < 400


class TestRecovery:
    async def test_readiness_returns_once_the_dependency_is_back(self, api_client) -> None:
        """Without this, a permanently-cached `not_ready` would satisfy every assertion
        above. Readiness has to be re-evaluated per request, not memoised at startup."""
        response = await api_client.get(READY)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "ready"
