"""T060 — one-time token semantics (FR-005, FR-011, research.md R8).

Confirmation expires in 24 hours, reset in 1 hour (clarified 2026-07-29). Both are
single-use, both are superseded on reissue, and every failure mode returns the same
answer so the endpoint cannot be used to probe which tokens once existed.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

CONFIRM = "/api/v1/auth/confirm-email"
RESET_REQUEST = "/api/v1/auth/password-reset/request"
RESET_CONFIRM = "/api/v1/auth/password-reset/confirm"


async def _expiry_seconds(session, purpose: str) -> float:
    row = (
        await session.execute(
            text(
                """
                SELECT EXTRACT(EPOCH FROM (expires_at - created_at))
                  FROM one_time_tokens WHERE purpose = :p
                 ORDER BY created_at DESC LIMIT 1
                """
            ),
            {"p": purpose},
        )
    ).scalar_one()
    return float(row)


class TestConfiguredLifetimes:
    async def test_confirmation_token_lives_24_hours(
        self, api_client, owner_session, unique_email, outbox
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert await _expiry_seconds(owner_session, "email_confirmation") == pytest.approx(
            86_400, abs=5
        )

    async def test_reset_token_lives_1_hour(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        await api_client.post(RESET_REQUEST, json={"email": confirmed_user})
        assert await _expiry_seconds(owner_session, "password_reset") == pytest.approx(3_600, abs=5)

    async def test_reset_is_shorter_than_confirmation(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        """A reset link is the account-takeover primitive; confirmation is not."""
        await api_client.post(RESET_REQUEST, json={"email": confirmed_user})
        reset = await _expiry_seconds(owner_session, "password_reset")
        confirmation = await _expiry_seconds(owner_session, "email_confirmation")
        assert reset < confirmation


class TestSingleUse:
    async def test_confirmation_token_cannot_be_replayed(
        self, api_client, unique_email, outbox
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(unique_email)

        assert (await api_client.post(CONFIRM, json={"token": token})).status_code == 200
        replay = await api_client.post(CONFIRM, json={"token": token})
        assert replay.status_code == 400

    async def test_replay_is_indistinguishable_from_an_unknown_token(
        self, api_client, unique_email, outbox
    ) -> None:
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(unique_email)
        await api_client.post(CONFIRM, json={"token": token})

        replay = await api_client.post(CONFIRM, json={"token": token})
        unknown = await api_client.post(CONFIRM, json={"token": "z" * 43})
        assert replay.status_code == unknown.status_code
        assert replay.json()["error_code"] == unknown.json()["error_code"]

    async def test_concurrent_redemption_yields_exactly_one_success(
        self, api_client, unique_email, outbox
    ) -> None:
        """The conditional UPDATE ... RETURNING makes this safe without a lock.

        Two tabs following the same link must not both succeed — the second would be
        consuming a token that no longer exists.
        """
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(unique_email)

        results = await asyncio.gather(
            *(api_client.post(CONFIRM, json={"token": token}) for _ in range(5))
        )
        successes = [r for r in results if r.status_code == 200]
        assert len(successes) == 1, f"expected exactly one success, got {len(successes)}"


class TestSupersession:
    async def test_reissue_invalidates_the_previous_link(
        self, api_client, unique_email, outbox
    ) -> None:
        """Otherwise every link ever mailed stays live, and the oldest leaked one
        still works."""
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        first = await outbox.latest_token(unique_email)

        await api_client.post("/api/v1/auth/resend-confirmation", json={"email": unique_email})
        second = await outbox.latest_token(unique_email)
        assert first != second

        assert (await api_client.post(CONFIRM, json={"token": first})).status_code == 400
        assert (await api_client.post(CONFIRM, json={"token": second})).status_code == 200


class TestResetCompletion:
    async def test_reset_token_sets_the_new_password(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        await api_client.post(RESET_REQUEST, json={"email": confirmed_user})
        token = await outbox.latest_token(confirmed_user)

        done = await api_client.post(
            RESET_CONFIRM, json={"token": token, "new_password": OTHER_VALID_PASSWORD}
        )
        assert done.status_code == 200

        old = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        new = await api_client.post(
            "/api/v1/auth/login",
            json={"email": confirmed_user, "password": OTHER_VALID_PASSWORD},
        )
        assert old.status_code == 401
        assert new.status_code == 200

    async def test_reset_token_is_single_use(
        self, api_client, confirmed_user, outbox, clean_redis
    ) -> None:
        await api_client.post(RESET_REQUEST, json={"email": confirmed_user})
        token = await outbox.latest_token(confirmed_user)
        await api_client.post(
            RESET_CONFIRM, json={"token": token, "new_password": OTHER_VALID_PASSWORD}
        )
        replay = await api_client.post(
            RESET_CONFIRM, json={"token": token, "new_password": "Third!Pass7"}
        )
        assert replay.status_code == 400

    async def test_confirmation_token_cannot_be_used_to_reset(
        self, api_client, unique_email, outbox
    ) -> None:
        """Purpose must be checked, or a confirmation link becomes a password-reset
        link — a privilege escalation from 'proves you own the inbox' to 'takes over
        the account'."""
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(unique_email)
        response = await api_client.post(
            RESET_CONFIRM, json={"token": token, "new_password": OTHER_VALID_PASSWORD}
        )
        assert response.status_code == 400
