"""T128 — a schema mismatch stops the service (FR-033, research.md R9).

Operating on a schema the code does not understand is worse than not starting: the
service accepts writes, half of them land against columns that mean something else, and
the damage is discovered later in data rather than immediately in a log. So the guard has
two halves and both are asserted here — `/ready` reports not-ready so the load balancer
drains the replica, and the startup check refuses to begin serving at all.

**This file also pins the bug that made the guard fire on healthy databases.**
`check_schema_version` reads `alembic_version` over the ordinary application connection,
and `recon_app` had no `SELECT` grant on it until migration `0006`. Every call raised,
was swallowed, and returned `FAILING` — so `/ready` answered 503 everywhere and
`create_app()` with its default `run_startup_checks=True` would have raised
`StartupCheckError` against a perfectly migrated database. The test suite never saw it
because every test builds the app with the checks disabled.

That is why `test_a_correct_schema_passes_the_guard` exists. A guard that always fires is
indistinguishable from a guard that works until something asserts it *stays quiet* when
it should.
"""

from __future__ import annotations

import pytest

from src.main import StartupCheckError, create_app, lifespan
from src.services.readiness import DependencyStatus, check_schema_version

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

READY = "/ready"

#: A revision this build was never written against.
BOGUS_HEAD = "9999_from_a_future_build"


@pytest.fixture
def mismatched_head(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.services.readiness.expected_head_revision", lambda: BOGUS_HEAD)


class TestGuardStaysQuietWhenCorrect:
    async def test_a_correct_schema_passes_the_guard(self, configured_environment) -> None:
        """The assertion that would have caught the missing grant.

        The containers are migrated to head, so this must report OK. It reported
        `FAILING` for four phases because the application role could not read
        `alembic_version` at all.
        """
        assert await check_schema_version() is DependencyStatus.OK

    async def test_readiness_is_green_on_a_migrated_database(self, api_client) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 200, response.text
        assert response.json()["dependencies"]["schema_version"]["status"] == "ok"


class TestReadinessOnMismatch:
    async def test_reports_not_ready(self, api_client, mismatched_head) -> None:
        response = await api_client.get(READY)
        assert response.status_code == 503, response.text
        assert response.json()["dependencies"]["schema_version"]["status"] == "failing"

    async def test_the_revisions_are_not_in_the_response(self, api_client, mismatched_head) -> None:
        """The detail belongs in the log. `/ready` is unauthenticated, and a revision
        identifier names a migration file — which names the schema, and dates the build."""
        body = (await api_client.get(READY)).text
        assert BOGUS_HEAD not in body
        assert "0005" not in body and "0006" not in body
        assert "alembic" not in body.lower()

    async def test_the_mismatch_is_logged_with_both_revisions(
        self, api_client, mismatched_head, capsys
    ) -> None:
        """The operator needs exactly what the caller must not get."""
        await api_client.get(READY)
        out = capsys.readouterr().out

        assert "schema_revision_mismatch" in out
        assert BOGUS_HEAD in out, "the log omits the expected revision, so it says nothing useful"


class TestStartupRefusesToServe:
    async def test_startup_raises_on_a_mismatch(
        self, configured_environment, mismatched_head
    ) -> None:
        app = create_app(run_startup_checks=True)
        app.state.run_startup_checks = True

        with pytest.raises(StartupCheckError) as exc:
            async with lifespan(app):
                pass  # pragma: no cover - the guard raises before the body runs

        assert "alembic upgrade head" in str(exc.value), (
            "the failure message must tell the operator what to run; a bare "
            "'schema mismatch' leaves them guessing at 3am"
        )

    async def test_startup_succeeds_against_the_real_schema(self, configured_environment) -> None:
        """The half that was broken. Without the `0006` grant this raised, which means
        `uvicorn src.main:app` could not have started against a correct database."""
        app = create_app(run_startup_checks=True)
        app.state.run_startup_checks = True

        async with lifespan(app):
            pass
