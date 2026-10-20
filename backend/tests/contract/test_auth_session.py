"""T055 — contract tests for sign-in, refresh, and sign-out.

Beyond schema and status codes, two properties are asserted because they are the ones
a plausible refactor breaks silently: the refresh token must arrive as an `HttpOnly`
cookie and never in the response body, and a wrong password must be indistinguishable
from an unknown address.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"


class TestLoginFailureModes:
    async def test_unknown_address_is_refused(self, api_client, clean_redis) -> None:
        response = await api_client.post(
            LOGIN, json={"email": "nobody@example.com", "password": VALID_PASSWORD}
        )
        assert response.status_code == 401

    async def test_wrong_password_matches_unknown_address(
        self, api_client, unique_email, clean_redis
    ) -> None:
        """FR-006 — the response must not reveal that the address is registered."""
        await api_client.post(REGISTER, json={"email": unique_email, "password": VALID_PASSWORD})

        unknown = await api_client.post(
            LOGIN, json={"email": "nobody@example.com", "password": VALID_PASSWORD}
        )
        wrong = await api_client.post(
            LOGIN, json={"email": unique_email, "password": "Wrong!Pass9"}
        )
        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json()["error_code"] == wrong.json()["error_code"]
        assert unknown.json()["detail"] == wrong.json()["detail"]

    async def test_no_token_is_issued_on_failure(self, api_client, clean_redis) -> None:
        response = await api_client.post(
            LOGIN, json={"email": "nobody@example.com", "password": VALID_PASSWORD}
        )
        assert "access_token" not in response.text
        assert not response.cookies


class TestRefresh:
    async def test_refresh_without_a_cookie_is_refused(self, api_client) -> None:
        response = await api_client.post(REFRESH)
        assert response.status_code == 401

    async def test_garbage_refresh_token_is_refused(self, api_client) -> None:
        api_client.cookies.set("refresh_token", "not-a-real-token")
        try:
            response = await api_client.post(REFRESH)
            assert response.status_code == 401
        finally:
            api_client.cookies.clear()

    async def test_refresh_requires_no_bearer_token(self, api_client) -> None:
        """Refresh is how an *expired* access token is replaced, so it cannot itself
        require a live one."""
        response = await api_client.post(REFRESH)
        assert response.status_code == 401
        assert response.json()["error_code"] != "forbidden"


class TestLogout:
    async def test_logout_without_authentication_is_refused(self, api_client) -> None:
        response = await api_client.post(LOGOUT)
        assert response.status_code == 401

    async def test_logout_with_a_forged_bearer_token_is_refused(self, api_client) -> None:
        response = await api_client.post(
            LOGOUT, headers={"Authorization": "Bearer forged.token.value"}
        )
        assert response.status_code == 401

    async def test_logout_succeeds_once_with_a_message(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """The success path, which no test had asserted, so its contract drifted unnoticed.

        Spec 001's contract documented `204`, no body, and idempotency. The implementation
        returns `200` with a message, and a second call with the same access token is `401`,
        because the first one revoked it. The contract was corrected on 2026-10-20 to match.
        """
        login = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        first = await api_client.post(LOGOUT, headers=headers)
        assert first.status_code == 200
        assert first.json() == {"message": "You are signed out."}

        again = await api_client.post(LOGOUT, headers=headers)
        assert again.status_code == 401


class TestTokenResponseShape:
    async def test_successful_login_returns_the_documented_shape(
        self, api_client, unique_email, clean_redis, confirmed_user
    ) -> None:
        response = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert response.status_code == 200
        body = response.json()
        assert set(body) >= {"access_token", "token_type", "expires_in"}
        assert body["token_type"] == "Bearer"
        assert isinstance(body["expires_in"], int)

    async def test_refresh_token_is_httponly_and_not_in_the_body(
        self, api_client, clean_redis, confirmed_user
    ) -> None:
        """A refresh token readable by JavaScript is a refresh token stealable by
        any XSS on the page (research.md R11)."""
        response = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert "refresh_token" not in response.json()

        cookie_header = response.headers.get("set-cookie", "")
        assert "refresh_token=" in cookie_header
        assert "HttpOnly" in cookie_header
        # Starlette renders the value lowercase; the attribute is case-insensitive.
        assert "samesite=strict" in cookie_header.lower()
