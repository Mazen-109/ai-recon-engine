"""T127 — no credential material reaches the logs (SC-008, FR-032).

SC-008 asks for an automated inspection finding **zero** occurrences. So this exercises
every flow that handles a secret — registration, confirmation, sign-in success and
failure, refresh, logout, reset request and completion, password change — and then scans
the rendered log output for the actual secret values it used.

**Scanned against known values, not against patterns.** A regex for "things that look like
a token" is a guess about shape and misses whatever the next release logs. Feeding in
distinctive strings and asserting they never appear is exact: if `Recon!Engine7` is in the
output, something logged a password, whatever field it was called.

The redaction processor is installed last in the chain precisely so it sees the final
event dict, and asserting on **rendered stdout** is the matching choice — it is the only
place where "after redaction" and "what an operator can actually read" are the same thing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

import pytest

from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

#: Distinctive enough that a match cannot be coincidental.
DISTINCTIVE_PASSWORD = "Zx!Leak9Probe"
DISTINCTIVE_NEW_PASSWORD = "Qw!Leak8Second"

#: Field names that must never appear as log keys, whatever their value.
FORBIDDEN_KEYS = (
    "password",
    "authorization",
    "refresh_token",
    "access_token",
    "set-cookie",
    "cookie",
    "secret",
    "password_hash",
)


def _capture(capsys) -> str:
    return capsys.readouterr().out


def _keys(value: object) -> Iterator[str]:
    """Every key at every depth — a nested `password` is as much a field as a top-level one."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def _log_keys(out: str) -> tuple[set[str], int]:
    """Every key of every JSON log line, lower-cased, and how many JSON lines there were.

    Keys, not substrings: a substring check also matches *values*, and fails on a sign-in's
    audit line naming the factor used (`["password"]`), which is what an operator needs to
    read. A line that is not JSON keeps the stricter check — every quoted forbidden word in
    it counts as a key, because there is no structure to tell the two apart. The count is
    returned so a caller can refuse to pass on an empty capture.
    """
    keys: set[str] = set()
    parsed = 0
    for line in out.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            keys |= {k for k in FORBIDDEN_KEYS if f'"{k}"' in line.lower()}
            continue
        parsed += 1
        keys |= {key.lower() for key in _keys(record)}
    return keys, parsed


def test_the_key_scan_sees_a_nested_key_and_not_a_value() -> None:
    """The scan must catch a forbidden key at depth and must not fire on a value."""
    nested = '{"event": "x", "meta": {"Password": "***"}}'
    value_only = '{"event": "audit_recorded", "meta_auth_factors": ["password"]}'
    assert "password" in _log_keys(nested)[0]
    assert "password" not in _log_keys(value_only)[0]
    assert "password" in _log_keys('not json "password" here')[0]


def _assert_absent(haystack: str, needle: str, what: str) -> None:
    assert needle not in haystack, (
        f"{what} appeared in the log output. SC-008 permits zero occurrences; the "
        f"redaction processor runs last in the chain and should have removed it."
    )


class TestRegistrationAndConfirmation:
    async def test_no_password_or_token_is_logged(
        self, api_client, unique_email, outbox, clean_redis, capsys
    ) -> None:
        registered = await api_client.post(
            "/api/v1/auth/register",
            json={"email": unique_email, "password": DISTINCTIVE_PASSWORD},
        )
        assert registered.status_code == 202, registered.text

        token = await outbox.latest_token(unique_email)
        confirmed = await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        assert confirmed.status_code == 200, confirmed.text

        out = _capture(capsys)
        _assert_absent(out, DISTINCTIVE_PASSWORD, "the registration password")
        _assert_absent(out, token, "the confirmation token")


class TestSignIn:
    async def test_neither_success_nor_failure_logs_the_password(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": "Wrong!Guess7"}
        )
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert signed_in.status_code == 200, signed_in.text

        out = _capture(capsys)
        _assert_absent(out, "Wrong!Guess7", "a rejected password")
        _assert_absent(out, VALID_PASSWORD, "an accepted password")

    async def test_the_issued_tokens_are_not_logged(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        access_token = signed_in.json()["access_token"]
        refresh_cookie = signed_in.cookies.get("refresh_token", "")

        await api_client.get("/api/v1/me", headers={"Authorization": f"Bearer {access_token}"})

        out = _capture(capsys)
        _assert_absent(out, access_token, "the access token")
        if refresh_cookie:
            _assert_absent(out, refresh_cookie, "the refresh token")

    async def test_a_tripped_throttle_logs_no_credential(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        """The throttle path writes an audit entry and a warning — both are places a
        careless implementation attaches the attempted password."""
        for _ in range(7):
            await api_client.post(
                "/api/v1/auth/login",
                json={"email": confirmed_user, "password": DISTINCTIVE_PASSWORD},
            )

        _assert_absent(_capture(capsys), DISTINCTIVE_PASSWORD, "a throttled password")


class TestRefreshAndLogout:
    async def test_rotation_does_not_log_either_token(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        before = signed_in.cookies.get("refresh_token", "")

        refreshed = await api_client.post("/api/v1/auth/refresh")
        assert refreshed.status_code == 200, refreshed.text
        after = refreshed.cookies.get("refresh_token", "")

        out = _capture(capsys)
        for name, value in (("the presented refresh token", before), ("its successor", after)):
            if value:
                _assert_absent(out, value, name)

    async def test_logout_logs_no_token(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        access_token = signed_in.json()["access_token"]

        await api_client.post(
            "/api/v1/auth/logout", headers={"Authorization": f"Bearer {access_token}"}
        )
        _assert_absent(_capture(capsys), access_token, "the access token at sign-out")


class TestPasswordReset:
    async def test_the_reset_link_never_reaches_the_logs(
        self, api_client, confirmed_user, outbox, clean_redis, capsys
    ) -> None:
        """A reset token in a log line is a full account takeover for anyone with log
        access — and logs are routinely shipped somewhere with weaker controls."""
        requested = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": confirmed_user}
        )
        assert requested.status_code == 202, requested.text

        token = await outbox.latest_token(confirmed_user)
        completed = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": DISTINCTIVE_NEW_PASSWORD},
        )
        assert completed.status_code == 200, completed.text

        out = _capture(capsys)
        _assert_absent(out, token, "the reset token")
        _assert_absent(out, DISTINCTIVE_NEW_PASSWORD, "the new password")


class TestPasswordChange:
    async def test_neither_password_is_logged(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

        await api_client.post(
            "/api/v1/me/password",
            headers=headers,
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )

        out = _capture(capsys)
        _assert_absent(out, VALID_PASSWORD, "the current password")
        _assert_absent(out, OTHER_VALID_PASSWORD, "the new password")

    async def test_a_rejected_change_logs_no_password(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

        await api_client.post(
            "/api/v1/me/password",
            headers=headers,
            json={"current_password": DISTINCTIVE_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )
        _assert_absent(_capture(capsys), DISTINCTIVE_PASSWORD, "a wrong current password")


class TestForbiddenKeys:
    async def test_no_credential_shaped_key_appears_in_any_line(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        """Complements the value scan: a key named `password` whose value was redacted to
        `***` is still a field nobody should be emitting, and it is how the next careless
        addition arrives."""
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
        await api_client.get("/api/v1/me", headers=headers)

        emitted, parsed = _log_keys(_capture(capsys))
        assert parsed, "no log line was captured, so this test would pass vacuously"
        for key in FORBIDDEN_KEYS:
            assert key not in emitted, f"a log line carries a {key!r} field"

    async def test_bearer_tokens_never_appear_in_any_form(
        self, api_client, confirmed_user, clean_redis, capsys
    ) -> None:
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        await api_client.get(
            "/api/v1/me",
            headers={"Authorization": f"Bearer {signed_in.json()['access_token']}"},
        )

        out = _capture(capsys)
        assert not re.search(r"Bearer\s+[A-Za-z0-9._-]{10,}", out), (
            "an Authorization header value reached the logs"
        )
        # JWTs are three base64url segments; catch one even if it arrived unlabelled.
        assert not re.search(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.", out), (
            "something that looks like a JWT reached the logs"
        )


# ── Spec 005 T060 — every second-factor flow, against the values it handled ───────


class TestSecondFactorFlows:
    """FR-005 and quickstart Scenario 8: drive enrollment (authenticator, SMS, email), the
    second step by every method, sending, re-confirmation, a new set of recovery codes and a
    delayed recovery cancelled by its link, collecting every secret value on the way. None
    may appear in the rendered log output, however it was named."""

    async def test_no_secret_value_reaches_the_logs(
        self,
        api_client,
        enrolled_user,
        outbox,
        texts,
        sms_enabled,
        capsys,
    ) -> None:
        from tests.conftest import (
            REAUTHENTICATE,
            REAUTHENTICATE_SEND,
            RECOVERY,
            RECOVERY_CANCEL,
            RECOVERY_CODES,
            SEND,
            TEST_PHONE,
            VERIFY,
            bearer,
            enroll_email_code,
            enroll_sms_code,
            latest_cancel_token,
            latest_emailed_code,
            latest_texted_code,
            sign_in_password,
            totp_now,
        )

        email, headers = enrolled_user["email"], bearer(enrolled_user["access_token"])
        secrets: dict[str, str] = {
            "authenticator secret": enrolled_user["secret"],
            "phone number": TEST_PHONE,
            "phone number without its plus": TEST_PHONE.lstrip("+"),
        }
        for n, code in enumerate(enrolled_user["recovery_codes"]):
            secrets[f"recovery code {n}"] = code
        capsys.readouterr()

        await enroll_sms_code(api_client, enrolled_user["access_token"], TEST_PHONE, texts)
        await enroll_email_code(api_client, enrolled_user["access_token"], email, outbox)

        confirm_code = totp_now(enrolled_user["secret"])
        secrets["re-confirmation authenticator code"] = confirm_code
        await api_client.post(
            REAUTHENTICATE,
            headers=headers,
            json={"password": VALID_PASSWORD, "method": "totp", "code": confirm_code},
        )
        await api_client.post(REAUTHENTICATE_SEND, headers=headers, json={"method": "sms_code"})
        secrets["re-confirmation texted code"] = await latest_texted_code(texts, TEST_PHONE)

        fresh = (await api_client.post(RECOVERY_CODES, headers=headers)).json()["codes"]
        for n, code in enumerate(fresh):
            secrets[f"new recovery code {n}"] = code

        challenged = await sign_in_password(api_client, email)
        pending = challenged.cookies.get("pending_sign_in")
        assert pending, "the pending sign-in cookie was not set"
        secrets["pending sign-in"] = pending
        await api_client.post(SEND, json={"method": "email_code"})
        emailed = await latest_emailed_code(outbox, email)
        secrets["emailed sign-in code"] = emailed
        await api_client.post(VERIFY, json={"method": "email_code", "code": emailed})

        await sign_in_password(api_client, email)
        await api_client.post(VERIFY, json={"method": "recovery_code", "code": fresh[0]})

        await sign_in_password(api_client, email)
        await api_client.post(RECOVERY)
        cancel = await latest_cancel_token(outbox, email)
        secrets["recovery cancel token"] = cancel
        await api_client.post(RECOVERY_CANCEL, json={"token": cancel})

        out = _capture(capsys)
        assert "mfa." in out, "the capture saw none of the flow, so proves nothing"
        for what, value in secrets.items():
            _assert_absent(out, value, what)
