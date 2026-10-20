"""T061 — clock skew must not invalidate a good token (spec Edge Cases).

A small, bounded leeway absorbs ordinary drift between a client and the server. The
bound matters in both directions: too little and a valid reset link fails for a user
whose clock is a few seconds fast; too much and it meaningfully extends the life of the
account-takeover primitive.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from src.core.config import get_settings
from src.core.security import is_expired, is_not_yet_valid
from tests.conftest import OTHER_VALID_PASSWORD

# No `asyncio` mark: `asyncio_mode = "auto"` runs the async tests, and a module-level mark
# also lands on the sync ones, which pytest-asyncio warns about on every run.
pytestmark = [pytest.mark.integration]


class TestLeewayBounds:
    def test_leeway_is_small(self) -> None:
        leeway = get_settings().token_clock_skew_leeway_seconds
        assert 0 < leeway <= 120, (
            f"a {leeway}s leeway meaningfully extends the life of a reset link"
        )

    def test_token_just_inside_the_leeway_is_still_valid(self) -> None:
        leeway = get_settings().token_clock_skew_leeway_seconds
        just_expired = datetime.now(UTC) - timedelta(seconds=leeway - 1)
        assert not is_expired(just_expired)

    def test_token_beyond_the_leeway_is_expired(self) -> None:
        leeway = get_settings().token_clock_skew_leeway_seconds
        assert is_expired(datetime.now(UTC) - timedelta(seconds=leeway + 5))

    def test_not_yet_valid_tolerates_a_fast_client(self) -> None:
        leeway = get_settings().token_clock_skew_leeway_seconds
        assert not is_not_yet_valid(datetime.now(UTC) + timedelta(seconds=leeway - 1))
        assert is_not_yet_valid(datetime.now(UTC) + timedelta(seconds=leeway + 5))

    def test_naive_timestamps_are_treated_as_utc(self) -> None:
        """A naive value read as local time would shift expiry by the server's
        offset — silently, and differently per deployment."""
        naive = (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None)
        assert not is_expired(naive)


class TestExpiredTokensAtTheBoundary:
    async def test_an_expired_reset_token_is_refused(
        self, api_client, owner_session, confirmed_user, outbox, clean_redis
    ) -> None:
        await api_client.post("/api/v1/auth/password-reset/request", json={"email": confirmed_user})
        token = await outbox.latest_token(confirmed_user)

        # Age it well past both the 1-hour lifetime and the leeway.
        await owner_session.execute(
            text(
                "UPDATE one_time_tokens SET expires_at = now() - interval '2 hours' "
                "WHERE consumed_at IS NULL"
            )
        )
        await owner_session.commit()

        response = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": OTHER_VALID_PASSWORD},
        )
        assert response.status_code == 400

    async def test_expired_is_indistinguishable_from_unknown(
        self, api_client, owner_session, confirmed_user, outbox, clean_redis
    ) -> None:
        await api_client.post("/api/v1/auth/password-reset/request", json={"email": confirmed_user})
        token = await outbox.latest_token(confirmed_user)
        await owner_session.execute(
            text(
                "UPDATE one_time_tokens SET expires_at = now() - interval '2 hours' "
                "WHERE consumed_at IS NULL"
            )
        )
        await owner_session.commit()

        expired = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": token, "new_password": OTHER_VALID_PASSWORD},
        )
        unknown = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": "z" * 43, "new_password": OTHER_VALID_PASSWORD},
        )
        assert expired.status_code == unknown.status_code
        assert expired.json()["error_code"] == unknown.json()["error_code"]
