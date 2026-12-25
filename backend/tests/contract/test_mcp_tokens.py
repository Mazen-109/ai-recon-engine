"""Spec 007 T013 — the MCP-tokens web API contract.

The surface a user drives to get a credential for their MCP client: issue (the secret is
returned once), list (metadata only, never the secret), revoke (idempotent, 404 for a
token that isn't theirs). Issuing is an ordinary authenticated action, so an anonymous
caller is refused.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from src.services.mcp.auth import TOKEN_MARKER

pytestmark = pytest.mark.contract


async def _issue(api_client: Any, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    body.setdefault("name", "ci-laptop")
    created = await api_client.post("/api/v1/mcp-tokens", headers=headers, json=body)
    assert created.status_code == 201, created.text
    return dict(created.json())


async def test_issuing_returns_the_secret_exactly_once(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    headers = scan_tenant["headers"]
    created = await _issue(api_client, headers, name="laptop")

    assert created["secret"].startswith(TOKEN_MARKER)
    assert created["prefix"] and created["secret"].startswith(created["prefix"])
    assert created["name"] == "laptop"
    assert created["expires_at"] > created["created_at"]
    assert created["revoked_at"] is None

    listed = await api_client.get("/api/v1/mcp-tokens", headers=headers)
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    mine = next(r for r in rows if r["id"] == created["id"])
    # The secret is disclosed on creation and never again.
    assert "secret" not in mine
    assert mine["prefix"] == created["prefix"]


async def test_revoking_is_idempotent_and_scoped(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    headers = scan_tenant["headers"]
    created = await _issue(api_client, headers)

    first = await api_client.delete(f"/api/v1/mcp-tokens/{created['id']}", headers=headers)
    assert first.status_code == 204, first.text
    second = await api_client.delete(f"/api/v1/mcp-tokens/{created['id']}", headers=headers)
    assert second.status_code == 204, second.text  # idempotent

    rows = (await api_client.get("/api/v1/mcp-tokens", headers=headers)).json()
    assert next(r for r in rows if r["id"] == created["id"])["revoked_at"] is not None

    unknown = await api_client.delete(f"/api/v1/mcp-tokens/{uuid4()}", headers=headers)
    assert unknown.status_code == 404, unknown.text


async def test_expiry_is_bounded_and_authentication_is_required(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    headers = scan_tenant["headers"]

    too_short = await api_client.post(
        "/api/v1/mcp-tokens", headers=headers, json={"name": "x", "expires_in_days": 0}
    )
    # A field-constraint violation is a request-shape error: this app maps Pydantic validation
    # to 400 `validation_error` (a semantic refusal would be a handler-raised 422).
    assert too_short.status_code == 400, too_short.text

    anonymous = await api_client.post("/api/v1/mcp-tokens", json={"name": "x"})
    assert anonymous.status_code == 401, anonymous.text


async def test_an_unknown_field_is_rejected_not_silently_ignored(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    """A misspelled lifetime field (e.g. `ttl_days` for `expires_in_days`) must be refused, not
    dropped — otherwise a client asking for 30 days silently gets the default lifetime for a
    credential it believes is short-lived."""
    headers = scan_tenant["headers"]
    misspelled = await api_client.post(
        "/api/v1/mcp-tokens", headers=headers, json={"name": "x", "ttl_days": 30}
    )
    assert misspelled.status_code == 400, misspelled.text
