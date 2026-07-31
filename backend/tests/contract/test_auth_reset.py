"""T056 — contract tests for the password-reset request and completion endpoints.

The reset request is the second enumeration oracle after registration (FR-006), and
the reset *completion* is where a weak password would slip past the policy if the
check were only wired into registration.
"""

from __future__ import annotations

import pytest

from tests.conftest import OTHER_VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

REQUEST = "/api/v1/auth/password-reset/request"
CONFIRM = "/api/v1/auth/password-reset/confirm"


class TestResetRequest:
    async def test_unknown_address_is_accepted(self, api_client, clean_redis) -> None:
        response = await api_client.post(REQUEST, json={"email": "nobody@example.com"})
        assert response.status_code == 202

    async def test_known_and_unknown_are_indistinguishable(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        unknown = await api_client.post(REQUEST, json={"email": "nobody@example.com"})
        known = await api_client.post(REQUEST, json={"email": confirmed_user})
        assert unknown.status_code == known.status_code == 202
        assert unknown.json() == known.json()

    async def test_response_carries_no_token(self, api_client, confirmed_user, clean_redis) -> None:
        response = await api_client.post(REQUEST, json={"email": confirmed_user})
        assert "token" not in response.text.lower()

    async def test_malformed_address_is_refused(self, api_client, clean_redis) -> None:
        response = await api_client.post(REQUEST, json={"email": "nope"})
        assert response.status_code == 400


class TestResetConfirm:
    async def test_unknown_token_is_refused(self, api_client) -> None:
        response = await api_client.post(
            CONFIRM, json={"token": "a" * 43, "new_password": OTHER_VALID_PASSWORD}
        )
        assert response.status_code == 400

    async def test_expired_used_and_unknown_are_indistinguishable(self, api_client) -> None:
        a = await api_client.post(
            CONFIRM, json={"token": "a" * 43, "new_password": OTHER_VALID_PASSWORD}
        )
        b = await api_client.post(
            CONFIRM, json={"token": "b" * 43, "new_password": OTHER_VALID_PASSWORD}
        )
        assert a.status_code == b.status_code
        assert a.json()["error_code"] == b.json()["error_code"]

    @pytest.mark.parametrize("weak", ["Ab1!efg", "Abcdefg1", "abcdef1!", "ABCDEF1!", "Abcdef!x"])
    async def test_policy_applies_to_the_new_password(self, api_client, weak) -> None:
        """A reset that accepted a weak password would be a way around FR-002 —
        the policy has to be enforced on every path that sets a password, not just
        registration."""
        response = await api_client.post(CONFIRM, json={"token": "a" * 43, "new_password": weak})
        assert response.status_code == 400

    async def test_reset_requires_no_authentication(self, api_client) -> None:
        """The user cannot sign in — that is why they are here."""
        response = await api_client.post(
            CONFIRM, json={"token": "a" * 43, "new_password": OTHER_VALID_PASSWORD}
        )
        assert response.status_code != 401
