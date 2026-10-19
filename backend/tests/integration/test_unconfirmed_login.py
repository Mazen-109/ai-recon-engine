"""T065 — an unconfirmed account cannot sign in (FR-004).

The tension worth noting: FR-004 wants a *specific* message so the user knows to check
their inbox, while FR-006 forbids revealing whether an address is registered. Both hold
because `email_not_confirmed` is only reachable by someone who already proved knowledge
of the correct password — which an enumerating attacker does not have.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

LOGIN = "/api/v1/auth/login"


class TestUnconfirmed:
    async def test_unconfirmed_account_cannot_sign_in(
        self, api_client, unique_email, outbox, clean_redis
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        response = await api_client.post(
            LOGIN, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert response.status_code == 401
        assert response.json()["error_code"] == "email_not_confirmed"

    async def test_no_session_is_issued(
        self, api_client, unique_email, outbox, clean_redis
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        response = await api_client.post(
            LOGIN, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert "access_token" not in response.text
        assert "refresh_token" not in response.headers.get("set-cookie", "")

    async def test_wrong_password_on_an_unconfirmed_account_looks_generic(
        self, api_client, unique_email, outbox, clean_redis
    ) -> None:
        """The specific message is only for someone holding the right password.

        Otherwise `email_not_confirmed` becomes the enumeration oracle FR-006 exists
        to close — it would confirm the address is registered to anyone who guessed.
        """
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        response = await api_client.post(
            LOGIN, json={"email": unique_email, "password": "Wrong!Pass9"}
        )
        assert response.status_code == 401
        assert response.json()["error_code"] != "email_not_confirmed"

    async def test_confirming_then_signing_in_works(
        self, api_client, unique_email, outbox, clean_redis
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(unique_email)
        assert (
            await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        ).status_code == 200

        response = await api_client.post(
            LOGIN, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert response.status_code == 200
