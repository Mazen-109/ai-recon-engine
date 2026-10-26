"""T063 — a completed reset ends every existing session (FR-009).

Enforced twice. Every live session is revoked explicitly, and its access tokens are
revoked in the cache. Behind that, refresh compares the session against
`users.password_changed_at`, so a session the bulk revocation missed, such as one
created concurrently with the reset, still cannot refresh.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD, refresh_cookie

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"


async def _reset(api_client, outbox, email: str) -> None:
    await api_client.post("/api/v1/auth/password-reset/request", json={"email": email})
    token = await outbox.latest_token(email)
    response = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": OTHER_VALID_PASSWORD},
    )
    assert response.status_code == 200


class TestSessionRevocation:
    async def test_all_refresh_tokens_die(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        first = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        second = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )

        await _reset(api_client, outbox, confirmed_user)

        for signed_in in (first, second):
            response = await api_client.post(
                REFRESH, headers=refresh_cookie(signed_in.cookies["refresh_token"])
            )
            assert response.status_code == 401

    async def test_a_session_that_escaped_revocation_cannot_refresh(
        self, api_client, confirmed_user, outbox, clean_redis, owner_session
    ) -> None:
        """The comparison, with the explicit revocation undone by hand to stand in for a
        session the bulk update never saw."""
        signed_in = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )

        await _reset(api_client, outbox, confirmed_user)
        await owner_session.execute(
            text(
                """
                UPDATE sessions s SET revoked_at = NULL, revoked_reason = NULL
                  FROM users u
                 WHERE u.id = s.user_id AND u.email_normalized = :email
                """
            ),
            {"email": confirmed_user.lower()},
        )
        await owner_session.commit()

        response = await api_client.post(
            REFRESH, headers=refresh_cookie(signed_in.cookies["refresh_token"])
        )
        assert response.status_code == 401

    async def test_access_tokens_die_immediately_not_in_fifteen_minutes(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        """core/revocation.py exists for exactly this.

        "Your stolen session keeps working for a quarter of an hour after you change
        your password" is the property a user changes their password to avoid.
        """
        signed_in = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        access = signed_in.json()["access_token"]

        await _reset(api_client, outbox, confirmed_user)

        response = await api_client.post(
            "/api/v1/auth/logout", headers={"Authorization": f"Bearer {access}"}
        )
        assert response.status_code == 401

    async def test_password_changed_at_moves_forward(
        self, api_client, owner_session, confirmed_user, outbox, clean_redis
    ) -> None:
        before = (
            await owner_session.execute(
                text("SELECT password_changed_at FROM users WHERE email_normalized = :e"),
                {"e": confirmed_user.lower()},
            )
        ).scalar_one()

        await _reset(api_client, outbox, confirmed_user)

        after = (
            await owner_session.execute(
                text("SELECT password_changed_at FROM users WHERE email_normalized = :e"),
                {"e": confirmed_user.lower()},
            )
        ).scalar_one()
        assert after > before


class TestAfterReset:
    async def test_new_password_works_and_old_one_does_not(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        await _reset(api_client, outbox, confirmed_user)

        old = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        new = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": OTHER_VALID_PASSWORD}
        )
        assert old.status_code == 401
        assert new.status_code == 200

    async def test_the_session_created_after_reset_survives(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        """The cutoff must not kill the session the user gets by signing in with
        their new password moments later."""
        await _reset(api_client, outbox, confirmed_user)

        signed_in = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": OTHER_VALID_PASSWORD}
        )
        assert signed_in.status_code == 200

        refreshed = await api_client.post(
            REFRESH, headers=refresh_cookie(signed_in.cookies["refresh_token"])
        )
        assert refreshed.status_code == 200
