"""Spec 005 T022 — no path issues a session on the password alone (FR-009, FR-016, FR-019).

The second step is only worth having if nothing walks around it. Three doors are tried
here, each one a real way in today:

* **refresh**: a session that existed before enrollment, and the pending sign-in's own
  value presented as if it were a refresh token;
* **password reset**: it ends every session and must not end the factor;
* **rotation**: a refreshed session keeps exactly the factors it was issued with.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    FACTORS,
    OTHER_VALID_PASSWORD,
    VERIFY,
    bearer,
    enroll_totp,
    refresh_cookie,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REFRESH = "/api/v1/auth/refresh"


class TestRefresh:
    async def test_a_session_from_before_enrollment_cannot_refresh(
        self, api_client: Any, confirmed_user: str, clean_redis: None
    ) -> None:
        before = await sign_in_password(api_client, confirmed_user)
        old_refresh = before.cookies["refresh_token"]
        caller = (await sign_in_password(api_client, confirmed_user)).json()["access_token"]
        await enroll_totp(api_client, caller)

        response = await api_client.post(REFRESH, headers=refresh_cookie(old_refresh))
        assert response.status_code == 401

    async def test_the_pending_sign_in_is_not_a_refresh_token(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        pending = api_client.cookies.get("pending_sign_in")
        assert pending
        response = await api_client.post(REFRESH, headers=refresh_cookie(pending))
        assert response.status_code == 401

    async def test_rotation_keeps_exactly_the_factors_it_was_issued_with(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await sign_in_password(api_client, enrolled_user["email"])
        signed_in = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert signed_in.status_code == 200, signed_in.text
        rotated = await api_client.post(
            REFRESH, headers=refresh_cookie(signed_in.cookies["refresh_token"])
        )
        assert rotated.status_code == 200, rotated.text

        factors = (
            await owner_session.execute(
                text(
                    "SELECT s.auth_factors FROM sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE u.email_normalized = :e AND s.revoked_at IS NULL"
                    " ORDER BY s.issued_at DESC, s.last_active_at DESC LIMIT 1"
                ),
                {"e": enrolled_user["email"].lower()},
            )
        ).scalar_one()
        assert list(factors) == ["password", "totp"]

    async def test_a_password_only_session_stays_password_only(
        self,
        api_client: Any,
        confirmed_user: str,
        clean_redis: None,
        owner_session: AsyncSession,
    ) -> None:
        """FR-019 from the other side: refreshing never *adds* a factor."""
        signed_in = await sign_in_password(api_client, confirmed_user)
        rotated = await api_client.post(
            REFRESH, headers=refresh_cookie(signed_in.cookies["refresh_token"])
        )
        assert rotated.status_code == 200
        factors = (
            (
                await owner_session.execute(
                    text(
                        "SELECT s.auth_factors FROM sessions s JOIN users u ON u.id = s.user_id"
                        " WHERE u.email_normalized = :e AND s.revoked_at IS NULL"
                    ),
                    {"e": confirmed_user.lower()},
                )
            )
            .scalars()
            .all()
        )
        assert [list(f) for f in factors] == [["password"]]


class TestPasswordReset:
    async def test_a_reset_keeps_the_factor_and_the_next_sign_in_is_challenged(
        self, api_client: Any, enrolled_user: dict[str, Any], outbox: Any
    ) -> None:
        email = enrolled_user["email"]
        await api_client.post("/api/v1/auth/password-reset/request", json={"email": email})
        token = await outbox.latest_token(email)
        reset = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": OTHER_VALID_PASSWORD},
        )
        assert reset.status_code == 200, reset.text
        assert "access_token" not in reset.text, "a reset must not sign anyone in"

        challenged = await sign_in_password(api_client, email, OTHER_VALID_PASSWORD)
        assert challenged.json().get("second_factor_required") is True

        signed_in = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert signed_in.status_code == 200, signed_in.text
        overview = await api_client.get(FACTORS, headers=bearer(signed_in.json()["access_token"]))
        assert [f["kind"] for f in overview.json()["factors"]] == ["totp"]
