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


class TestSourceTierAuditing:
    """The source-tier trip must be audited too, not only the account-tier one.

    This class exists because of a defect that shipped and survived two audit-coverage
    tests. `_record_failure` consulted only `check_account`, so a **source**-tier
    lockout wrote no `auth.throttled` entry at all.

    Every existing test missed it for a structural reason worth keeping in mind:

    * `TestAuditing` above hammers a single account, which trips the *account* tier —
      the one that was always recorded correctly.
    * `TestUnknownAddresses` uses the right attack shape but unregistered addresses,
      and those resolve to no user and therefore no organization, so nothing is
      audited on that path by design.

    Between them the two halves of the real case were never tested together: the
    credential-stuffing *shape* against *known* accounts. Found by running quickstart
    Scenario 2 against a live service (T138).
    """

    async def _confirmed(self, api_client, outbox, address: str) -> str:
        await api_client.post(
            "/api/v1/auth/register", json={"email": address, "password": VALID_PASSWORD}
        )
        token = await outbox.latest_token(address)
        confirmed = await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        assert confirmed.status_code == 200, confirmed.text
        return address

    async def test_a_source_tier_trip_is_audited(
        self, api_client, owner_session, outbox, clean_redis
    ) -> None:
        """Spread failures across known accounts so no account counter reaches five."""
        from uuid import uuid4

        accounts = [
            await self._confirmed(api_client, outbox, f"stuff-{uuid4().hex[:10]}@example.com")
            for _ in range(3)
        ]

        before = int(
            (
                await owner_session.execute(
                    text("SELECT count(*) FROM audit_entries WHERE action = :a"),
                    {"a": "auth.throttled"},
                )
            ).scalar_one()
        )

        # 3 accounts x 2 rounds = 6 attempts. The source threshold is 5, so it trips
        # while every account counter is still at 2 — well under its own threshold.
        blocked = False
        for _ in range(2):
            for address in accounts:
                if (await _fail(api_client, address)).status_code == 429:
                    blocked = True

        assert blocked, (
            "the source tier never engaged, so this test is not exercising what it "
            "claims — check login_max_failures_per_source against the attempt count"
        )

        rows = (
            (
                await owner_session.execute(
                    text(
                        "SELECT metadata FROM audit_entries WHERE action = :a "
                        "ORDER BY occurred_at DESC"
                    ),
                    {"a": "auth.throttled"},
                )
            )
            .scalars()
            .all()
        )

        assert len(rows) > before, (
            "a source-tier throttle trip produced no auth.throttled entry. CR-Audit "
            "item 6 exists to make credential stuffing visible, and credential "
            "stuffing is exactly the attack that trips this tier rather than the "
            "account tier."
        )
        assert any((row or {}).get("scope") == "source" for row in rows), (
            f"an auth.throttled entry was written but none records scope='source'; "
            f"scopes seen: {[(row or {}).get('scope') for row in rows]}. Without the "
            "scope a responder cannot tell one locked-out user from an attack."
        )

    async def test_the_account_tier_still_reports_its_own_scope(
        self, api_client, owner_session, confirmed_user, clean_redis
    ) -> None:
        """Guards the fix from over-correcting: when the account tier is what tripped,
        it must still be attributed to `account`, not relabelled as `source`."""
        for _ in range(5):
            await _fail(api_client, confirmed_user)

        scopes = (
            (
                await owner_session.execute(
                    text("SELECT metadata FROM audit_entries WHERE action = :a"),
                    {"a": "auth.throttled"},
                )
            )
            .scalars()
            .all()
        )
        assert any((row or {}).get("scope") == "account" for row in scopes)
