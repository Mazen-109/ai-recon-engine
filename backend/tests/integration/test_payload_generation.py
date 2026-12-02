"""Spec 006 US4 (T027) — MSFVenom payload generation is gated on the engagement's basis.

The two acceptance scenarios, against the recorded HexStrike double (no live host, Principle
IV):

* an authorized engagement produces a payload artifact that is retained and attributed — the
  basis in force travels onto the row, and `payload.requested` + `payload.generated` are
  audited;
* an engagement with no valid basis is refused (`422`), **nothing is generated** — no artifact
  row and no backend call — and `payload.failed` is audited.

A third test pins the backend-unavailable branch: a reachable engagement whose backend fails
is `503`, audited `payload.failed`, with nothing retained.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.services.scans.backends.hexstrike.step import set_client_factory
from src.services.targets.eligibility import Decision, EligibilityResolver, Reason
from tests.conftest import role_sessions
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

_PAYLOAD = {"payload": "linux/x64/shell_reverse_tcp", "format": "elf", "options": {"LPORT": "4444"}}


@pytest.fixture
def _clear_factory() -> Iterator[None]:
    yield
    set_client_factory(None)


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def test_an_authorized_engagement_generates_a_retained_attributed_payload(
    api_client: Any, scan_eligible_target: Any, _clear_factory: None
) -> None:
    double = HexStrikeDouble()
    set_client_factory(double.client_factory())
    target = await scan_eligible_target("grant")

    created = await api_client.post(
        "/api/v1/payloads",
        headers=target["headers"],
        json={"engagement_target_id": target["id"], **_PAYLOAD},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["engagement_target_id"] == target["id"]
    assert body["kind"] == "msfvenom_payload"
    assert body["format"] == "elf"
    assert body["basis"] == "grant"
    assert body["basis_grant_id"] == target["grant_id"]
    assert body["byte_size"] == len("DEADBEEF")
    assert "content" not in body, "the list/create bodies never carry the bytes"

    # The backend was actually called to generate.
    assert "/api/payloads/generate" in double.paths()

    # The bytes come back on the single-artifact download, org-scoped.
    detail = await api_client.get(f"/api/v1/payloads/{body['id']}", headers=target["headers"])
    assert detail.status_code == 200, detail.text
    assert detail.json()["content"] == "DEADBEEF"

    listed = await api_client.get("/api/v1/payloads", headers=target["headers"])
    assert body["id"] in [row["id"] for row in listed.json()]

    # Retained with its basis, attributed to the engagement.
    [row] = await _owner(
        "SELECT basis, basis_grant_id, engagement_target_id, content"
        " FROM generated_artifacts WHERE id = :i",
        i=UUID(body["id"]),
    )
    assert row["basis"] == "grant"
    assert str(row["engagement_target_id"]) == target["id"]
    assert row["content"] == "DEADBEEF"

    actions = {
        r["action"]
        for r in await _owner(
            "SELECT action FROM audit_entries WHERE metadata ->> 'engagement_target_id' = :t",
            t=target["id"],
        )
    }
    assert {"payload.requested", "payload.generated"} <= actions


async def test_an_engagement_without_a_basis_is_refused_and_generates_nothing(
    api_client: Any,
    scan_eligible_target: Any,
    monkeypatch: pytest.MonkeyPatch,
    _clear_factory: None,
) -> None:
    """Start from an eligible target so the refusal is the gate's, not a setup artefact: the
    resolver is forced to a *no*, so no artifact and no backend call may exist."""
    double = HexStrikeDouble()
    set_client_factory(double.client_factory())
    target = await scan_eligible_target("ownership")

    async def refuse(self: Any, candidate: str) -> Decision:
        return Decision.deny(Reason.NO_AUTHORIZATION_BASIS)

    monkeypatch.setattr(EligibilityResolver, "resolve", refuse)
    refused = await api_client.post(
        "/api/v1/payloads",
        headers=target["headers"],
        json={"engagement_target_id": target["id"], **_PAYLOAD},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["rule"] == "payload_basis_invalid"

    assert "/api/payloads/generate" not in double.paths(), "a refused request makes no backend call"
    stored = await _owner(
        "SELECT count(*) AS n FROM generated_artifacts WHERE engagement_target_id = :t",
        t=UUID(target["id"]),
    )
    assert stored[0]["n"] == 0, "nothing is retained for a refused engagement"

    actions = {
        r["action"]
        for r in await _owner(
            "SELECT action FROM audit_entries WHERE metadata ->> 'engagement_target_id' = :t",
            t=target["id"],
        )
    }
    assert "payload.failed" in actions
    assert "payload.generated" not in actions


async def test_an_unreachable_backend_fails_clearly_and_retains_nothing(
    api_client: Any, scan_eligible_target: Any, _clear_factory: None
) -> None:
    double = HexStrikeDouble(payload_fails=True)
    set_client_factory(double.client_factory())
    target = await scan_eligible_target("grant")

    response = await api_client.post(
        "/api/v1/payloads",
        headers=target["headers"],
        json={"engagement_target_id": target["id"], **_PAYLOAD},
    )
    assert response.status_code == 503, response.text
    assert response.json()["rule"] == "payload_backend_unavailable"

    stored = await _owner(
        "SELECT count(*) AS n FROM generated_artifacts WHERE engagement_target_id = :t",
        t=UUID(target["id"]),
    )
    assert stored[0]["n"] == 0
    actions = {
        r["action"]
        for r in await _owner(
            "SELECT action FROM audit_entries WHERE metadata ->> 'engagement_target_id' = :t",
            t=target["id"],
        )
    }
    assert "payload.failed" in actions
    assert "payload.generated" not in actions
