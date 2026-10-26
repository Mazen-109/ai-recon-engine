"""Spec 005 T019 — contract tests for the authenticator's operations, and the amended login.

`specs/005-mfa/contracts/openapi.yaml` is the contract. Beyond status codes and bodies,
the properties a refactor would break silently are asserted directly:

* the pending sign-in is an `HttpOnly` cookie scoped to `/api/v1/auth`, and **never** in a
  body, so script on the page cannot read or forward it (research R2);
* a password alone, for an enrolled account, yields no access token and no refresh cookie;
* the authenticator's secret is returned once, while enrolling, and never again;
* recovery codes are returned once, on first activation, and never again (FR-004);
* a sent code travels only by email or text, never in a response body, and the phone
  number is never echoed back (FR-005, FR-031).

Written before any of these routes existed: the authenticator's for Phase 3 (T019),
the sent codes' for Phase 4 (T035), recovery's for Phase 5 (T042).
"""

from __future__ import annotations

import base64
from typing import Any

import pytest

from tests.conftest import (
    FACTORS,
    LOGIN,
    MY_RECOVERY,
    REAUTHENTICATE,
    REAUTHENTICATE_SEND,
    RECOVERY,
    RECOVERY_CANCEL,
    RECOVERY_CODES,
    SEND,
    TEST_PHONE,
    VALID_PASSWORD,
    VERIFY,
    RecordingEmailSender,
    RecordingSmsSender,
    bearer,
    latest_emailed_code,
    latest_texted_code,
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
CODE_SENT_KEYS = {"expires_in", "sends_remaining"}
#: Sent codes live 5 minutes (FR-005); a pending sign-in allows 3 sends (FR-030).
SENT_CODE_LIFETIME = 300
SENDS_PER_PENDING_SIGN_IN = 3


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
        # The enrolled kinds, plus `recovery_code` while unused codes remain (contract).
        assert body["methods"] == ["totp", "recovery_code"]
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


# ── T035 — codes sent by email or SMS ─────────────────────────────────────────────────


class TestSendDuringSignIn:
    async def test_without_a_pending_sign_in(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(SEND, json={"method": "email_code"})
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"

    async def test_the_authenticator_is_not_a_method_that_sends(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        response = await api_client.post(SEND, json={"method": "totp"})
        assert response.status_code == 400

    async def test_a_method_the_account_does_not_hold(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        response = await api_client.post(SEND, json={"method": "email_code"})
        assert response.status_code == 409
        assert response.json()["error_code"] == "method_not_enrolled"

    async def test_an_enrolled_method_is_sent_and_the_code_stays_out_of_the_body(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        challenge = await sign_in_password(api_client, email_enrolled_user["email"])
        assert "email_code" in challenge.json()["methods"]

        response = await api_client.post(SEND, json={"method": "email_code"})
        assert response.status_code == 202, response.text
        body = response.json()
        assert set(body) == CODE_SENT_KEYS
        assert body["expires_in"] == SENT_CODE_LIFETIME
        assert body["sends_remaining"] == SENDS_PER_PENDING_SIGN_IN - 1
        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        assert code not in response.text

    async def test_the_sent_code_completes_the_sign_in(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        await sign_in_password(api_client, email_enrolled_user["email"])
        await api_client.post(SEND, json={"method": "email_code"})
        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        response = await api_client.post(VERIFY, json={"method": "email_code", "code": code})
        assert response.status_code == 200, response.text
        assert response.json()["token_type"] == "Bearer"


class TestSendDuringReconfirmation:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(REAUTHENTICATE_SEND, json={"method": "email_code"})
        assert response.status_code == 401

    async def test_a_malformed_method_is_a_validation_error(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            REAUTHENTICATE_SEND,
            headers=bearer(enrolled_user["access_token"]),
            json={"method": "carrier-pigeon"},
        )
        assert response.status_code == 400

    async def test_a_method_the_account_does_not_hold(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            REAUTHENTICATE_SEND,
            headers=bearer(enrolled_user["access_token"]),
            json={"method": "sms_code"},
        )
        assert response.status_code == 409
        assert response.json()["error_code"] == "method_not_enrolled"

    async def test_an_enrolled_method_is_sent_and_confirms_the_session(
        self,
        api_client: Any,
        email_enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        headers = bearer(email_enrolled_user["access_token"])
        response = await api_client.post(
            REAUTHENTICATE_SEND, headers=headers, json={"method": "email_code"}
        )
        assert response.status_code == 202, response.text
        body = response.json()
        assert set(body) == CODE_SENT_KEYS
        assert body["expires_in"] == SENT_CODE_LIFETIME
        # What this counts outside a pending sign-in is T039's to settle (PROJECT-LOG).
        assert body["sends_remaining"] >= 0
        code = await latest_emailed_code(outbox, email_enrolled_user["email"])
        assert code not in response.text

        confirmed = await api_client.post(
            REAUTHENTICATE,
            headers=headers,
            json={"password": VALID_PASSWORD, "method": "email_code", "code": code},
        )
        assert confirmed.status_code == 204, confirmed.text


class TestStartEnrollingASentCode:
    async def test_email_is_not_offered_to_an_account_without_a_factor(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        """FR-032: an emailed code is never the only factor."""
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        overview = (await api_client.get(FACTORS, headers=bearer(token))).json()
        assert "email_code" not in overview["enrollable"]

    async def test_email_is_offered_once_an_authenticator_is_active(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        headers = bearer(enrolled_user["access_token"])
        overview = (await api_client.get(FACTORS, headers=headers)).json()
        assert "email_code" in overview["enrollable"]

    async def test_email_without_another_factor_is_refused(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "email_code"}
        )
        assert response.status_code == 409
        assert response.json()["error_code"] == "email_needs_another_factor"

    async def test_email_beside_an_authenticator_sends_a_code(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        outbox: RecordingEmailSender,
    ) -> None:
        response = await api_client.post(
            FACTORS,
            headers=bearer(enrolled_user["access_token"]),
            json={"kind": "email_code"},
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["kind"] == "email_code"
        assert body["code_sent"] is True
        # The enrollment's own 15 minutes (data model, `expires_at`), as for an
        # authenticator; the code inside it lives 5 (`enrollment_code_expires_at`).
        assert body["expires_in"] == 900
        assert body.get("totp_secret") is None
        assert body.get("totp_qr_svg") is None
        code = await latest_emailed_code(outbox, enrolled_user["email"])
        assert code not in response.text

    async def test_sms_sends_a_code_and_never_echoes_the_number(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        texts: RecordingSmsSender,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "sms_code", "phone": TEST_PHONE}
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["kind"] == "sms_code"
        assert body["code_sent"] is True
        assert TEST_PHONE.lstrip("+") not in response.text
        code = await latest_texted_code(texts, TEST_PHONE)
        assert code not in response.text

    @pytest.mark.parametrize(
        "phone",
        [None, "07700900123", "+0447700900123", "+44 7700 900123", "+1234"],
        ids=["missing", "no-plus", "leading-zero", "spaces", "too-short"],
    )
    async def test_sms_without_an_e164_number_is_unprocessable(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
        phone: str | None,
    ) -> None:
        """`422 invalid_phone_number` (FR-031), not the `400` a schema violation gets: the
        number is checked by the service, by the owner's ruling of 2026-10-25. Asserting
        the code, not only the status, keeps `kind_not_enabled`, the contract's other
        `422` here, from passing it."""
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        request: dict[str, str] = {"kind": "sms_code"}
        if phone is not None:
            request["phone"] = phone
        response = await api_client.post(FACTORS, headers=bearer(token), json=request)
        assert response.status_code == 422, response.text
        assert response.json()["error_code"] == "invalid_phone_number"

    async def test_sms_is_not_offered_while_it_is_switched_off(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        overview = (await api_client.get(FACTORS, headers=bearer(token))).json()
        assert "sms_code" not in overview["enrollable"]
        response = await api_client.post(
            FACTORS, headers=bearer(token), json={"kind": "sms_code", "phone": TEST_PHONE}
        )
        assert response.status_code == 422
        assert response.json()["error_code"] == "kind_not_enabled"

    async def test_sms_is_offered_while_it_is_switched_on(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        sms_enabled: None,
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        overview = (await api_client.get(FACTORS, headers=bearer(token))).json()
        assert "sms_code" in overview["enrollable"]


# ── T042 — recovery ──────────────────────────────────────────────────────────────


class TestSignInWithARecoveryCode:
    async def test_a_recovery_code_signs_in_and_says_how_many_remain(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        challenge = await sign_in_password(api_client, enrolled_user["email"])
        assert "recovery_code" in challenge.json()["methods"]
        response = await api_client.post(
            VERIFY, json={"method": "recovery_code", "code": enrolled_user["recovery_codes"][0]}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["token_type"] == "Bearer"
        assert body["recovery_codes_remaining"] == 9
        assert body["recovery_cancelled"] is False


class TestStartRecovery:
    async def test_without_a_pending_sign_in(self, api_client: Any, clean_redis: None) -> None:
        response = await api_client.post(RECOVERY)
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"

    async def test_it_is_pending_and_issues_nothing(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        response = await api_client.post(RECOVERY)
        assert response.status_code == 202, response.text
        assert set(response.json()) == {"started_at", "effective_at"}
        assert "access_token" not in response.text
        assert "refresh_token" not in _set_cookies(response)


class TestCancelRecoveryByLink:
    async def test_an_unknown_token_gets_the_answer_a_valid_one_would(
        self, api_client: Any, clean_redis: None
    ) -> None:
        response = await api_client.post(
            RECOVERY_CANCEL, json={"token": "00000000-0000-0000-0000-000000000000.nothing"}
        )
        assert response.status_code == 200
        assert set(response.json()) == {"message"}

    async def test_a_malformed_body_is_a_validation_error(
        self, api_client: Any, clean_redis: None
    ) -> None:
        response = await api_client.post(RECOVERY_CANCEL, json={})
        assert response.status_code == 400


class TestRegenerateRecoveryCodes:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        assert (await api_client.post(RECOVERY_CODES)).status_code == 401

    async def test_needs_an_active_factor(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        token = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        response = await api_client.post(RECOVERY_CODES, headers=bearer(token))
        assert response.status_code == 409
        assert response.json()["error_code"] == "no_active_factor"

    async def test_returns_ten_new_codes(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.post(
            RECOVERY_CODES, headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 201, response.text
        codes = response.json()["codes"]
        assert set(response.json()) == {"codes"}
        assert len(set(codes)) == 10
        assert not set(codes) & set(enrolled_user["recovery_codes"])


class TestCancelRecoveryFromASession:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        assert (await api_client.delete(MY_RECOVERY)).status_code == 401

    async def test_it_answers_204_whether_or_not_one_is_pending(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.delete(
            MY_RECOVERY, headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 204


# ── T052 — removing a factor ───────────────────────────────────────────────────────


class TestRemoveAFactor:
    async def test_needs_a_session(self, api_client: Any, clean_redis: None) -> None:
        assert (await api_client.delete(f"{FACTORS}/totp")).status_code == 401

    async def test_a_kind_not_held_is_not_found(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.delete(
            f"{FACTORS}/sms_code", headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 404

    async def test_it_answers_with_the_overview(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.delete(
            f"{FACTORS}/totp", headers=bearer(enrolled_user["access_token"])
        )
        assert response.status_code == 200, response.text
        assert set(response.json()) == {
            "factors",
            "recovery_codes_remaining",
            "recovery",
            "enrollable",
        }
        assert response.json()["factors"] == []

    async def test_email_left_alone_needs_confirming(
        self, api_client: Any, email_enrolled_user: dict[str, Any]
    ) -> None:
        response = await api_client.delete(
            f"{FACTORS}/totp", headers=bearer(email_enrolled_user["access_token"])
        )
        assert response.status_code == 409
        assert response.json()["error_code"] == "email_would_be_alone"
