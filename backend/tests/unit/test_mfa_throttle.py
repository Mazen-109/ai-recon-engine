"""Spec 005 T010 — the second-factor throttle and the code-sending caps (research R5).

The second factor is throttled on Spec 001's terms (FR-012): five failures in fifteen
minutes, per account and per source, a flat fifteen-minute throttle. What is new is which
counters: they are keyed by **user id**, not by email address, and they are **separate
from the password's**. Sharing the password's counters would let someone who already has
the password spend the account's sign-in budget guessing codes, locking the owner out of
the step they need to get back in.

Sending caps (FR-030) are a different limit for a different harm: a sent code costs money
and lands in someone's inbox or phone even when nobody is guessing.

Unit tier, against the in-memory Redis double from `test_login_throttle.py`.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.config import get_settings
from src.core.rate_limit import AuthThrottle
from tests.unit.test_login_throttle import FakeRedis


@pytest.fixture
def throttle() -> AuthThrottle:
    return AuthThrottle(client=FakeRedis())  # type: ignore[arg-type]


class TestSecondFactorFailures:
    async def test_four_failures_still_allow_a_fifth_attempt(self, throttle: AuthThrottle) -> None:
        user = uuid4()
        for _ in range(4):
            await throttle.record_factor_failure(user_id=user, ip="198.51.100.1")
        assert (await throttle.check_factor(user_id=user, ip="198.51.100.1")).allowed

    async def test_the_fifth_failure_throttles_the_account(self, throttle: AuthThrottle) -> None:
        user = uuid4()
        for n in range(5):
            # A different source each time, so this is the account tier and not the source.
            await throttle.record_factor_failure(user_id=user, ip=f"198.51.100.{n + 1}")
        state = await throttle.check_factor(user_id=user, ip="203.0.113.9")
        assert not state.allowed
        assert state.scope == "second_factor_account"
        assert state.retry_after_seconds == get_settings().login_throttle_duration_seconds

    async def test_five_failures_from_one_source_throttle_it_across_accounts(
        self, throttle: AuthThrottle
    ) -> None:
        for _ in range(5):
            await throttle.record_factor_failure(user_id=uuid4(), ip="198.51.100.7")
        state = await throttle.check_factor(user_id=uuid4(), ip="198.51.100.7")
        assert not state.allowed
        assert state.scope == "second_factor_source"

    async def test_a_success_clears_the_account_counter(self, throttle: AuthThrottle) -> None:
        user = uuid4()
        for n in range(4):
            await throttle.record_factor_failure(user_id=user, ip=f"198.51.100.{n + 1}")
        await throttle.clear_factor(user_id=user)
        await throttle.record_factor_failure(user_id=user, ip="198.51.100.9")
        assert (await throttle.check_factor(user_id=user, ip="203.0.113.9")).allowed


class TestSeparateFromThePasswordThrottle:
    async def test_factor_failures_do_not_spend_the_password_budget(
        self, throttle: AuthThrottle
    ) -> None:
        user = uuid4()
        for n in range(5):
            await throttle.record_factor_failure(user_id=user, ip=f"198.51.100.{n + 1}")
        assert (await throttle.check_account("owner@example.com")).allowed
        assert (await throttle.check_source("198.51.100.1")).allowed

    async def test_password_failures_do_not_spend_the_factor_budget(
        self, throttle: AuthThrottle
    ) -> None:
        for _ in range(5):
            await throttle.record_account_failure("owner@example.com")
            await throttle.record_source_failure("198.51.100.1")
        assert (await throttle.check_factor(user_id=uuid4(), ip="198.51.100.1")).allowed


class TestSendingCaps:
    async def test_ten_sends_per_account_per_hour(self, throttle: AuthThrottle) -> None:
        user = uuid4()
        for n in range(10):
            state = await throttle.check_code_send(user_id=user, ip=f"198.51.100.{n + 1}")
            assert state.allowed, f"send {n + 1} was refused"
        refused = await throttle.check_code_send(user_id=user, ip="203.0.113.9")
        assert not refused.allowed
        assert refused.retry_after_seconds > 0

    async def test_thirty_sends_per_source_per_hour(self, throttle: AuthThrottle) -> None:
        for _ in range(30):
            assert (await throttle.check_code_send(user_id=uuid4(), ip="198.51.100.7")).allowed
        assert not (await throttle.check_code_send(user_id=uuid4(), ip="198.51.100.7")).allowed

    def test_the_caps_are_the_planned_ones(self) -> None:
        s = get_settings()
        assert s.factor_code_sends_per_challenge == 3
        assert s.factor_code_sends_per_account_per_hour == 10
        assert s.factor_code_sends_per_source_per_hour == 30
