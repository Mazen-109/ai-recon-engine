"""Spec 005 T021 — the second step of sign-in (US1; FR-006 to FR-011, FR-014).

Written before the step existed. Each test is one enforcement point, and each is asserted
against the database or the token where a status code alone could be satisfied by an
implementation that is wrong underneath:

* the password alone creates **no session row** (FR-006), not merely no token in the body;
* the session that is created records **both** factors, and the access token carries them
  (FR-007, Spec 001 FR-035);
* one pending sign-in completes **once**, even when two completions race (FR-008);
* an accepted code is refused afterwards with **the same body** as a wrong one, so the
  answer does not say which of the two it was (FR-010, FR-014);
* drift of one step is accepted and two is not (FR-011);
* "last signed in" records a sign-in that **completed**, so a password followed by an
  abandoned second step leaves it alone (owner's ruling, 2026-10-25).
"""

from __future__ import annotations

import asyncio
from typing import Any

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    VERIFY,
    clear_of_step_boundary,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _session_count(session: AsyncSession, email: str) -> int:
    return int(
        (
            await session.execute(
                text(
                    "SELECT count(*) FROM sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE u.email_normalized = :e"
                ),
                {"e": email.lower()},
            )
        ).scalar_one()
    )


async def _last_login(session: AsyncSession, email: str) -> Any:
    return (
        await session.execute(
            text("SELECT last_login_at FROM users WHERE email_normalized = :e"),
            {"e": email.lower()},
        )
    ).scalar_one()


async def _verify(api_client: Any, code: str, method: str = "totp") -> Any:
    return await api_client.post(VERIFY, json={"method": method, "code": code})


class TestThePasswordAlone:
    async def test_creates_no_session(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        before = await _session_count(owner_session, enrolled_user["email"])
        await sign_in_password(api_client, enrolled_user["email"])
        assert await _session_count(owner_session, enrolled_user["email"]) == before


class TestAValidCode:
    async def test_issues_a_session_recording_both_factors(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        response = await _verify(api_client, totp_now(enrolled_user["secret"]))
        assert response.status_code == 200, response.text

        factors = (
            await owner_session.execute(
                text(
                    "SELECT s.auth_factors FROM sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE u.email_normalized = :e ORDER BY s.issued_at DESC LIMIT 1"
                ),
                {"e": enrolled_user["email"].lower()},
            )
        ).scalar_one()
        assert list(factors) == ["password", "totp"]

        claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
        assert claims["amr"] == ["password", "totp"]


class TestTheLastSignInTime:
    """`last_login_at` is shown as "last signed in", so it records a completed sign-in.
    Set at the password step, it would report one the second step never finished."""

    async def test_the_password_alone_leaves_it_alone(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        before = await _last_login(owner_session, enrolled_user["email"])
        await sign_in_password(api_client, enrolled_user["email"])
        assert await _last_login(owner_session, enrolled_user["email"]) == before

    async def test_completing_the_second_step_sets_it(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        before = await _last_login(owner_session, enrolled_user["email"])
        await sign_in_password(api_client, enrolled_user["email"])
        response = await _verify(api_client, totp_now(enrolled_user["secret"]))
        assert response.status_code == 200, response.text
        assert await _last_login(owner_session, enrolled_user["email"]) > before

    async def test_an_account_without_a_factor_still_sets_it_at_the_password(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        assert await _last_login(owner_session, confirmed_user) is None
        await sign_in_password(api_client, confirmed_user)
        assert await _last_login(owner_session, confirmed_user) is not None


class TestOnePendingSignInCompletesOnce:
    async def test_after_five_minutes_it_has_expired(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        await owner_session.execute(
            text(
                "UPDATE pending_sign_ins SET expires_at = now() - interval '1 second'"
                " FROM users u WHERE u.id = pending_sign_ins.user_id AND u.email_normalized = :e"
            ),
            {"e": enrolled_user["email"].lower()},
        )
        await owner_session.commit()
        response = await _verify(api_client, totp_now(enrolled_user["secret"]))
        assert response.status_code == 401
        assert response.json()["error_code"] == "pending_sign_in_invalid"

    async def test_two_racing_completions_yield_one_session(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        before = await _session_count(owner_session, enrolled_user["email"])
        secret = enrolled_user["secret"]
        # Two *different* valid codes, so the replay guard is not what stops the second:
        # whichever loses must lose to the completion itself.
        first, second = await asyncio.gather(
            _verify(api_client, totp_now(secret, 0)), _verify(api_client, totp_now(secret, 1))
        )
        statuses = sorted([first.status_code, second.status_code])
        assert statuses == [200, 401], [first.text, second.text]
        assert await _session_count(owner_session, enrolled_user["email"]) == before + 1

    async def test_a_completed_one_cannot_be_used_again(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        cookie = api_client.cookies.get("pending_sign_in")
        assert (await _verify(api_client, totp_now(enrolled_user["secret"], 0))).status_code == 200
        api_client.cookies.set("pending_sign_in", cookie, path="/api/v1/auth")
        replay = await _verify(api_client, totp_now(enrolled_user["secret"], 1))
        assert replay.status_code == 401
        assert replay.json()["error_code"] == "pending_sign_in_invalid"


class TestACodeIsSingleUse:
    async def test_an_accepted_code_is_refused_like_a_wrong_one(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await clear_of_step_boundary(margin=10.0)
        secret = enrolled_user["secret"]
        code = totp_now(secret)

        await sign_in_password(api_client, enrolled_user["email"])
        assert (await _verify(api_client, code)).status_code == 200

        await sign_in_password(api_client, enrolled_user["email"])
        replayed = await _verify(api_client, code)
        await sign_in_password(api_client, enrolled_user["email"])
        wrong = await _verify(api_client, f"{(int(code) + 1) % 10**6:06d}")

        assert replayed.status_code == wrong.status_code == 401
        assert replayed.json()["error_code"] == wrong.json()["error_code"]
        assert replayed.json()["detail"] == wrong.json()["detail"]


class TestClockDrift:
    async def test_one_step_fast_is_accepted(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await clear_of_step_boundary()
        await sign_in_password(api_client, enrolled_user["email"])
        response = await _verify(api_client, totp_now(enrolled_user["secret"], 1))
        assert response.status_code == 200, response.text

    @pytest.mark.parametrize("offset", [-2, 2], ids=["two-steps-slow", "two-steps-fast"])
    async def test_two_steps_are_refused(
        self, api_client: Any, enrolled_user: dict[str, Any], offset: int
    ) -> None:
        await clear_of_step_boundary()
        await sign_in_password(api_client, enrolled_user["email"])
        response = await _verify(api_client, totp_now(enrolled_user["secret"], offset))
        assert response.status_code == 401


class TestTheEnrollmentFlagGatesEnrollmentOnly:
    """Spec 005 T062: `MFA_ENROLLMENT_ENABLED=false` stops new enrollments and nothing else.
    Switching it off must never switch anyone's protection off."""

    async def test_an_enrolled_account_is_still_challenged(
        self,
        api_client: Any,
        enrolled_user: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from src.core.config import get_settings
        from tests.conftest import FACTORS, LOGIN, VALID_PASSWORD, bearer

        monkeypatch.setenv("MFA_ENROLLMENT_ENABLED", "false")
        get_settings.cache_clear()
        try:
            challenged = await api_client.post(
                LOGIN, json={"email": enrolled_user["email"], "password": VALID_PASSWORD}
            )
            assert challenged.json().get("second_factor_required") is True
            assert "access_token" not in challenged.json()

            refused = await api_client.post(
                FACTORS, headers=bearer(enrolled_user["access_token"]), json={"kind": "totp"}
            )
            assert refused.status_code == 422
            assert refused.json()["error_code"] == "kind_not_enabled"
        finally:
            monkeypatch.undo()
            get_settings.cache_clear()
