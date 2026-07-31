"""T126 — correlation identifiers propagate into the logs (FR-031, SC-007).

SC-007: an operator can trace any single user request end to end using only its
identifier. Two things have to hold for that, and Phase 2 shipped only the first.

* The identifier must be **assigned, echoed, and reused** when the caller supplies a
  well-formed one — that part worked.
* There must be **a log line to find it in.** There was not. Every metric observation
  logs at DEBUG and the level is INFO outside development, so a successful request wrote
  nothing at all; the trace an operator was promised was an empty grep. `main._observability`
  now emits one `request_completed` record per request, and this file is what keeps it there.

Asserted against **rendered stdout**, not a captured event dict. The processor chain ends
in a JSON renderer and a redaction pass, and what an operator greps is the rendered line —
capturing earlier would assert on a structure nobody ever reads.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

HEADER = "X-Request-ID"
HEALTH = "/health"


def _json_lines(captured: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in captured.splitlines():
        stripped = raw.strip()
        if not stripped.startswith("{"):
            continue
        try:
            lines.append(json.loads(stripped))
        except json.JSONDecodeError:
            continue
    return lines


def _request_lines(captured: str) -> list[dict[str, Any]]:
    return [line for line in _json_lines(captured) if line.get("event") == "request_completed"]


class TestEveryRequestIsLogged:
    async def test_a_successful_request_produces_a_log_line(self, api_client, capsys) -> None:
        """FR-031. The regression that motivated this file: this asserted nothing for
        four phases because there was nothing to assert on."""
        await api_client.get(HEALTH)
        lines = _request_lines(capsys.readouterr().out)

        assert lines, (
            "no `request_completed` record was written for a successful request. "
            "FR-031 requires a machine-readable log for every request, and SC-007's "
            "end-to-end trace is an empty grep without one."
        )

    async def test_the_line_carries_method_path_and_status(self, api_client, capsys) -> None:
        await api_client.get(HEALTH)
        line = _request_lines(capsys.readouterr().out)[-1]

        assert line["method"] == "GET"
        assert line["path"] == HEALTH
        assert line["status"] == 200
        assert isinstance(line["duration_ms"], (int, float))

    async def test_a_failing_request_is_logged_too(self, api_client, capsys) -> None:
        """The line an operator actually goes looking for."""
        await api_client.get("/api/v1/projects")  # 401, no credentials
        lines = _request_lines(capsys.readouterr().out)

        assert lines, "an unauthenticated rejection produced no log line"
        assert lines[-1]["status"] == 401


class TestInboundIdentifier:
    async def test_a_well_formed_id_is_reused_and_echoed(self, api_client, capsys) -> None:
        supplied = str(uuid4())
        response = await api_client.get(HEALTH, headers={HEADER: supplied})

        assert response.headers[HEADER] == supplied
        line = _request_lines(capsys.readouterr().out)[-1]
        assert line["correlation_id"] == supplied, (
            "the caller's identifier was echoed but not logged — the trace breaks at "
            "exactly the hop it was supposed to span"
        )

    @pytest.mark.parametrize(
        "malformed",
        ["not-a-uuid", "", "   ", "'; DROP TABLE users--", "\n injected=true", "../../etc/passwd"],
    )
    async def test_a_malformed_id_is_replaced_not_propagated(
        self, api_client, capsys, malformed: str
    ) -> None:
        """Accepting arbitrary caller text would put it in every log line for the
        request — a log-injection vector, and the newline case is the one that actually
        forges a second record."""
        response = await api_client.get(HEALTH, headers={HEADER: malformed})

        echoed = response.headers[HEADER]
        assert echoed != malformed
        UUID(echoed)  # raises if the replacement is not a well-formed UUID

        line = _request_lines(capsys.readouterr().out)[-1]
        assert line["correlation_id"] == echoed
        # Skipped for inputs that are empty once trimmed: `"" in anything` is vacuously
        # true, so the check would pass without testing anything.
        if malformed.strip():
            assert malformed.strip() not in json.dumps(line)

    async def test_an_absent_header_still_yields_an_identifier(self, api_client, capsys) -> None:
        response = await api_client.get(HEALTH)

        assigned = response.headers[HEADER]
        UUID(assigned)
        assert _request_lines(capsys.readouterr().out)[-1]["correlation_id"] == assigned


class TestIdentifiersDoNotBleed:
    async def test_two_requests_get_different_identifiers(self, api_client, capsys) -> None:
        first = await api_client.get(HEALTH)
        second = await api_client.get(HEALTH)

        assert first.headers[HEADER] != second.headers[HEADER]

        lines = _request_lines(capsys.readouterr().out)
        assert len(lines) >= 2
        assert lines[-1]["correlation_id"] != lines[-2]["correlation_id"]

    async def test_a_supplied_id_does_not_persist_into_the_next_request(
        self, api_client, capsys
    ) -> None:
        """`clear_contextvars` on the way in is what makes this true. Without it a pooled
        worker keeps the previous request's identity and the trace points at the wrong
        user."""
        supplied = str(uuid4())
        await api_client.get(HEALTH, headers={HEADER: supplied})
        second = await api_client.get(HEALTH)

        assert second.headers[HEADER] != supplied
        assert _request_lines(capsys.readouterr().out)[-1]["correlation_id"] != supplied


class TestAuthenticatedRequestsCarryTheActor:
    async def test_organization_and_user_are_bound_once_the_principal_resolves(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        """Constitution VI requires `organization_id` and `user_id` on log records where
        applicable. They are bound by `current_principal`, so they appear on the request
        line only because the observability middleware is *inside* correlation — which it
        was not until US5."""
        from tests.conftest import VALID_PASSWORD

        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        token = signed_in.json()["access_token"]
        capsys.readouterr()  # discard the sign-in noise

        await api_client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
        line = _request_lines(capsys.readouterr().out)[-1]

        assert "correlation_id" in line
        assert "organization_id" in line, "the tenant is missing from an authenticated request log"
        assert "user_id" in line
