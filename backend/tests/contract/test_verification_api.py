"""T127 — the two refusals `POST .../verification` documents, asserted at the endpoint.

`verification_not_applicable` and `challenge_already_live` are in the contract's 409 and
were raised by `services/targets/verification.py` from Phase 5, but the tests that reached
them were integration tests, so the union of the per-endpoint contract tests reached
neither. That union is what T127 checks: a rule no contract test asserts is a message the
contract promises and nothing holds the endpoint to.

No lookup happens in either case — both refusals are decided before a checker is called —
so nothing here needs the faked resolver.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import ROUTABLE_IPV4_ADDRESS, VALID_PASSWORD

pytestmark = pytest.mark.contract


@pytest.fixture
async def targets(api_client, confirmed_user, clean_redis) -> dict[str, Any]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    auth = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    project = await api_client.post("/api/v1/projects", headers=auth, json={"name": "Verify"})
    return {"auth": auth, "path": f"/api/v1/projects/{project.json()['id']}/targets"}


async def _challenge(api_client, targets: dict[str, Any], target_id: str) -> Any:
    return await api_client.post(
        f"{targets['path']}/{target_id}/verification",
        headers=targets["auth"],
        json={"method": "dns_txt"},
    )


async def _add(api_client, targets: dict[str, Any], body: dict[str, Any]) -> str:
    created = await api_client.post(targets["path"], headers=targets["auth"], json=body)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def test_an_address_cannot_be_verified(api_client, targets, target_payload) -> None:
    """FR-026: ownership is proved over a name, and an address has no name to publish on."""
    target_id = await _add(
        api_client, targets, target_payload(kind="address", value=ROUTABLE_IPV4_ADDRESS)
    )

    response = await _challenge(api_client, targets, target_id)

    assert response.status_code == 409, response.text
    assert response.json()["rule"] == "verification_not_applicable"


async def test_a_second_challenge_while_one_is_live_is_refused(
    api_client, targets, target_payload
) -> None:
    target_id = await _add(api_client, targets, target_payload())
    first = await _challenge(api_client, targets, target_id)
    assert first.status_code == 201, first.text

    second = await _challenge(api_client, targets, target_id)

    assert second.status_code == 409, second.text
    assert second.json()["rule"] == "challenge_already_live"
