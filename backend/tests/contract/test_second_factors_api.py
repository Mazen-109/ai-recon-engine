"""Spec 005 T019 — contract tests for the authenticator's operations, and the amended login.

`specs/005-mfa/contracts/openapi.yaml` is the contract. Beyond status codes and bodies,
the properties a refactor would break silently are asserted directly:

* the pending sign-in is an `HttpOnly` cookie scoped to `/api/v1/auth`, and **never** in a
  body, so script on the page cannot read or forward it (research R2);
* a password alone, for an enrolled account, yields no access token and no refresh cookie;
* the authenticator's secret is returned once, while enrolling, and never again;
* recovery codes are returned once, on first activation, and never again (FR-004).

Written before any of these routes existed.
"""

from __future__ import annotations

import base64
from typing import Any

import pytest

from tests.conftest import (
    FACTORS,
    LOGIN,
    REAUTHENTICATE,
    VALID_PASSWORD,
    VERIFY,
    bearer,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

CHALLENGE_KEYS = {
    "second_factor_required",
    "methods",
    "phone_last_digits",
    "expires_in",
    "recovery_pending",
}


def _set_cookies(response: Any) -> dict[str, str]:
    """`{name: full Set-Cookie header}` for the response."""
    found: dict[str, str] = {}
    for header in response.headers.get_list("set-cookie"):
        found[header.split("=", 1)[0]] = header
    return found


class TestTheAmendedLogin:
    async def test_an_account_without_a_factor_gets_the_old_answer(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        response = await sign_in_password(api_client, confirmed_user)
        body = response.json()
        assert set(body) == {"access_token", "token_type", "expires_in"}
        cookies = _set_cookies(response)
        assert "refresh_token" in cookies
        assert "pending_sign_in" not in cookies

    async def test_an_enrolled_account_gets_a_challenge_and_no_credential(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            LOGIN, json={"email": enrolled_user["email"], "password": VALID_PASSWORD}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == CHALLENGE_KEYS
        assert body["second_factor_required"] is True
        assert body["methods"] == ["totp"]
        assert body["expires_in"] == 300
        assert "access_token" not in response.text
        cookies = _set_cookies(response)
        assert "refresh_token" not in cookies

    async def test_the_pending_sign_in_is_an_httponly_cookie_on_the_auth_path(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            LOGIN, json={"email": enrolled_user["email"], "password": VALID_PASSWORD}
        )
        cookie = _set_cookies(response)["pending_sign_in"]
        lowered = cookie.lower()
        assert "httponly" in lowered
        assert "path=/api/v1/auth" in lowered
        assert "samesite=strict" in lowered
        assert "max-age=300" in lowered
        value = cookie.split("=", 1)[1].split(";", 1)[0]
        assert value not in response.text, "the pending sign-in leaked into the body"


class TestVerify:
    async def test_without_a_pending_sign_in(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(VERIFY, json={"method": "totp", "code": "123456"})
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"

    async def test_a_wrong_code(self, api_client: Any, enrolled_user: dict[str, Any]) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        wrong = f"{(int(totp_now(enrolled_user['secret'])) + 1) % 10**6:06d}"
        response = await api_client.post(VERIFY, json={"method": "totp", "code": wrong})
        assert response.status_code == 401
        assert response.json()["error_code"] == "second_factor_invalid"

    async def test_a_valid_code_signs_in(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        response = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert {"access_token", "token_type", "expires_in"} <= set(body)
        assert body["token_type"] == "Bearer"
        cookies = _set_cookies(response)
        assert "httponly" in cookies["refresh_token"].lower()
        # Cleared: the pending sign-in is spent, and the browser should forget it.
        assert "max-age=0" in cookies["pending_sign_in"].lower() or (
            'pending_sign_in=""' in cookies["pending_sign_in"]
        )

    async def test_a_malformed_body_is_a_validation_error(
        self, api_client: Any, clean_redis: None
    ) -> None:
        response = await api_client.post(VERIFY, json={"method": "carrier-pigeon", "code": "1"})
        assert response.status_code == 400


class TestReauthenticate:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(REAUTHENTICATE, json={"password": VALID_PASSWORD})
        assert response.status_code == 401

    async def test_the_right_password_without_a_factor(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(
            REAUTHENTICATE, headers=bearer(token), json={"password": VALID_PASSWORD}
        )
        assert response.status_code == 204

    async def test_a_wrong_password(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(
            REAUTHENTICATE, headers=bearer(token), json={"password": "Wrong!Pass9"}
        )
        assert response.status_code == 401


class TestOverview:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        assert (await api_client.get(FACTORS)).status_code == 401

    async def test_an_account_without_a_factor(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        body = (await api_client.get(FACTORS, headers=bearer(token))).json()
        assert body["factors"] == []
        assert body["recovery_codes_remaining"] == 0
        assert body["recovery"] is None
        assert "totp" in body["enrollable"]

    async def test_an_enrolled_account_and_no_secret_in_it(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.get(FACTORS, headers=bearer(enrolled_user["access_token"]))
        body = response.json()
        assert [f["kind"] for f in body["factors"]] == ["totp"]
        assert body["recovery_codes_remaining"] == 10
        assert enrolled_user["secret"] not in response.text


class TestStartEnrollment:
    async def test_an_authenticator_returns_its_secret_and_qr_once(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["kind"] == "totp"
        assert body["code_sent"] is False
        assert body["expires_in"] == 900
        secret = body["totp_secret"]
        assert len(base64.b32decode(secret + "=" * (-len(secret) % 8))) == 20
        # A standalone SVG document: the page shows it as an `<img>` from a `data:` URI,
        # where an SVG without its namespace does not render. Found in the browser check,
        # where `segno`'s `svg_inline()` (no namespace) showed only the alt text.
        assert body["totp_qr_svg"].startswith("<svg")
        assert 'xmlns="http://www.w3.org/2000/svg"' in body["totp_qr_svg"]

    async def test_an_unknown_kind_is_a_validation_error(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "webauthn"})
        assert response.status_code == 400


class TestProof:
    async def test_without_a_pending_enrollment(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(
            f"{FACTORS}/totp/proof",
            headers=bearer(token),
            json={"code": "123456", "acknowledged_recovery_terms": True},
        )
        assert response.status_code == 404

    async def test_the_acknowledgement_is_required(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        """FR-028: activation needs the acknowledgement that recovery without codes takes
        seven days. A missing or false one is a malformed request."""
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        started = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        secret = started.json()["totp_secret"]
        for acknowledgement in ({}, {"acknowledged_recovery_terms": False}):
            response = await api_client.post(
                f"{FACTORS}/totp/proof",
                headers=bearer(token),
                json={"code": totp_now(secret), **acknowledgement},
            )
            assert response.status_code == 400, acknowledgement

    async def test_first_activation_returns_ten_codes(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        started = await api_client.post(FACTORS, headers=bearer(token), json={"kind": "totp"})
        response = await api_client.post(
            f"{FACTORS}/totp/proof",
            headers=bearer(token),
            json={
                "code": totp_now(started.json()["totp_secret"]),
                "acknowledged_recovery_terms": True,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"overview", "sessions_ended", "recovery_codes"}
        codes = body["recovery_codes"]
        assert len(codes) == 10
        assert len(set(codes)) == 10
        assert body["overview"]["recovery_codes_remaining"] == 10
