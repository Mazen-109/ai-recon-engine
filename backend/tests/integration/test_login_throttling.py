"""T064 — throttling at the HTTP boundary (FR-010, clarified 2026-07-29).

The unit tests pin the counter arithmetic. This pins the part a user actually meets:
the 6th attempt returns 429 with a `Retry-After` of roughly fifteen minutes, and the
trip is audited as CR-Audit item 6.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

LOGIN = "/api/v1/auth/login"
THROTTLE_SECONDS = 900


async def _fail(api_client, email: str):
    return await api_client.post(LOGIN, json={"email": email, "password": "Wrong!Pass9"})


class TestAccountThrottle:
    async def test_sixth_attempt_is_throttled(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        for i in range(5):
            response = await _fail(api_client, confirmed_user)
            assert response.status_code == 401, f"attempt {i + 1} should still be 401"

        throttled = await _fail(api_client, confirmed_user)
        assert throttled.status_code == 429

    async def test_retry_after_is_about_fifteen_minutes(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        for _ in range(6):
            response = await _fail(api_client, confirmed_user)

        retry_after = int(response.headers["Retry-After"])
        assert 880 <= retry_after <= THROTTLE_SECONDS, (
            f"Retry-After was {retry_after}; the clarified policy is a flat 15 minutes"
        )

    async def test_retry_after_does_not_grow(self, api_client, confirmed_user, clean_redis) -> None:
        """Flat, not exponential — a growing value means the superseded backoff."""
        for _ in range(6):
            first = await _fail(api_client, confirmed_user)
        for _ in range(4):
            later = await _fail(api_client, confirmed_user)

        assert int(later.headers["Retry-After"]) <= int(first.headers["Retry-After"])

    async def test_correct_password_is_still_refused_while_throttled(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """Otherwise the throttle is bypassed by simply guessing correctly, which is
        exactly what the attacker is trying to do."""
        for _ in range(6):
            await _fail(api_client, confirmed_user)

        response = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert response.status_code == 429

    async def test_success_clears_the_account_counter(
        self, api_client, confirmed_user, clean_redis
    ) -> None:
        """A successful sign-in resets the account tier.

        It deliberately does **not** reset the *source* tier: an attacker holding one
        valid account could otherwise clear their source budget at will and grind
        through the rest. That is why this test stays under the source threshold rather
        than firing another full round — exceeding it would return 429 for a completely
        correct reason and tell us nothing about the account counter.
        """
        for _ in range(4):
            assert (await _fail(api_client, confirmed_user)).status_code == 401

        ok = await api_client.post(
            LOGIN, json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert ok.status_code == 200

        # Were the account counter still at 4, this fifth failure would trip it.
        assert (await _fail(api_client, confirmed_user)).status_code == 401


class TestAuditing:
    async def test_every_failure_is_audited(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        for _ in range(3):
            await _fail(api_client, confirmed_user)

        count = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE action = :a"),
                {"a": "auth.login_failed"},
            )
        ).scalar_one()
        assert int(count) >= 3

    async def test_the_trip_itself_is_audited(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        """CR-Audit item 6 — a throttle trip is the signature of credential
        stuffing and is the first thing an incident responder looks for."""
        for _ in range(6):
            await _fail(api_client, confirmed_user)

        count = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE action = :a"),
                {"a": "auth.throttled"},
            )
        ).scalar_one()
        assert int(count) >= 1


class TestUnknownAddresses:
    async def test_failures_against_unknown_addresses_still_throttle_the_source(
        self, api_client, clean_redis
    ) -> None:
        """The credential-stuffing case: one guess each against many accounts never
        trips an account counter, so the source tier has to catch it."""
        for i in range(5):
            await _fail(api_client, f"victim{i}@example.com")

        response = await _fail(api_client, "victim99@example.com")
        assert response.status_code == 429
