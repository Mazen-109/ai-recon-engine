"""T143 — flat failed-sign-in throttle (FR-010, clarified 2026-07-29).

The clarified policy replaces exponential backoff with a flat rule on **both** tiers:
5 failures inside a 15-minute sliding window trip a 15-minute throttle.

Flat rather than doubling matters for testability as much as for behaviour — the
`Retry-After` a client sees is a fixed, assertable number instead of a function of how
many times the attacker has already tried.

These run against an in-memory Redis double rather than a container so the fast tier
stays fast. The double implements only the handful of operations the throttle uses,
and `test_double_matches_real_redis_semantics` pins the two behaviours the assertions
actually depend on.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from src.core.config import get_settings
from src.core.rate_limit import AuthThrottle


class FakeRedis:
    """Minimal in-memory stand-in for the operations AuthThrottle uses."""

    def __init__(self) -> None:
        self.strings: dict[str, int] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.expiries: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        v = self.strings.get(key)
        return None if v is None else str(v)

    async def incr(self, key: str) -> int:
        self.strings[key] = self.strings.get(key, 0) + 1
        return self.strings[key]

    async def expire(self, key: str, seconds: int) -> bool:
        self.expiries[key] = seconds
        return True

    async def ttl(self, key: str) -> int:
        return self.expiries.get(key, -1)

    async def delete(self, *keys: str) -> int:
        n = 0
        for key in keys:
            n += self.strings.pop(key, None) is not None
            self.zsets.pop(key, None)
            self.expiries.pop(key, None)
        return n

    async def zadd(self, key: str, mapping: dict[str, float]) -> int:
        self.zsets.setdefault(key, {}).update(mapping)
        return len(mapping)

    async def zcard(self, key: str) -> int:
        return len(self.zsets.get(key, {}))

    async def zremrangebyscore(self, key: str, minimum: float, maximum: float) -> int:
        bucket = self.zsets.get(key, {})
        doomed = [m for m, score in bucket.items() if minimum <= score <= maximum]
        for m in doomed:
            del bucket[m]
        return len(doomed)

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, client: FakeRedis) -> None:
        self._client = client
        self._ops: list[tuple[str, tuple[Any, ...]]] = []

    def zadd(self, key: str, mapping: dict[str, float]) -> FakePipeline:
        self._ops.append(("zadd", (key, mapping)))
        return self

    def zremrangebyscore(self, key: str, minimum: float, maximum: float) -> FakePipeline:
        self._ops.append(("zremrangebyscore", (key, minimum, maximum)))
        return self

    def zcard(self, key: str) -> FakePipeline:
        # T167 — `record_source_failure` reads the post-trim count from the pipeline
        # to detect the moment the source tier trips.
        self._ops.append(("zcard", (key,)))
        return self

    def expire(self, key: str, seconds: int) -> FakePipeline:
        self._ops.append(("expire", (key, seconds)))
        return self

    async def execute(self) -> list[Any]:
        results = []
        for name, args in self._ops:
            results.append(await getattr(self._client, name)(*args))
        self._ops.clear()
        return results


@pytest.fixture
def redis_double() -> FakeRedis:
    return FakeRedis()


@pytest.fixture
def throttle(redis_double: FakeRedis) -> AuthThrottle:
    return AuthThrottle(client=redis_double)  # type: ignore[arg-type]


EXPECTED_THRESHOLD = 5
EXPECTED_THROTTLE_SECONDS = 900


class TestConfiguredPolicy:
    def test_thresholds_match_the_clarified_policy(self) -> None:
        s = get_settings()
        assert s.login_max_failures_per_account == EXPECTED_THRESHOLD
        assert s.login_max_failures_per_source == EXPECTED_THRESHOLD, (
            "The source tier was clarified to 5, matching the account tier."
        )
        assert s.login_source_window_seconds == EXPECTED_THROTTLE_SECONDS

    @pytest.mark.asyncio
    async def test_source_threshold_is_configuration_not_a_literal(
        self, monkeypatch: pytest.MonkeyPatch, redis_double: FakeRedis
    ) -> None:
        """R6 records a known risk that the source tier may need raising for NAT.

        Asserted behaviourally rather than by grepping the source for a numeral: raise
        the setting and the throttle must actually tolerate more failures. That is the
        property that makes the R6 mitigation a config change rather than a deploy.
        """
        monkeypatch.setenv("LOGIN_MAX_FAILURES_PER_SOURCE", "20")
        get_settings.cache_clear()
        try:
            throttle = AuthThrottle(client=redis_double)  # type: ignore[arg-type]
            for _ in range(19):
                await throttle.record_source_failure("203.0.113.7")
            assert (await throttle.check_source("203.0.113.7")).allowed, (
                "At a configured threshold of 20, nineteen failures must still pass — "
                "if this trips, the threshold is hard-coded."
            )
            await throttle.record_source_failure("203.0.113.7")
            assert not (await throttle.check_source("203.0.113.7")).allowed
        finally:
            get_settings.cache_clear()


class TestAccountTier:
    @pytest.mark.asyncio
    async def test_first_four_failures_are_allowed(self, throttle: AuthThrottle) -> None:
        for _ in range(4):
            await throttle.record_account_failure("alice@example.com")
        assert (await throttle.check_account("alice@example.com")).allowed

    @pytest.mark.asyncio
    async def test_fifth_failure_trips_the_throttle(self, throttle: AuthThrottle) -> None:
        for _ in range(5):
            await throttle.record_account_failure("alice@example.com")
        state = await throttle.check_account("alice@example.com")
        assert not state.allowed
        assert state.scope == "account"

    @pytest.mark.asyncio
    async def test_throttle_duration_is_flat_fifteen_minutes(self, throttle: AuthThrottle) -> None:
        for _ in range(5):
            await throttle.record_account_failure("alice@example.com")
        first = (await throttle.check_account("alice@example.com")).retry_after_seconds

        # Three more failures. Under exponential backoff this would grow; under the
        # clarified flat policy it must not.
        for _ in range(3):
            await throttle.record_account_failure("alice@example.com")
        later = (await throttle.check_account("alice@example.com")).retry_after_seconds

        assert first == EXPECTED_THROTTLE_SECONDS
        assert later == first, (
            f"Retry-After grew from {first} to {later} — that is exponential backoff, "
            "which the clarification replaced with a flat 15-minute throttle."
        )

    @pytest.mark.asyncio
    async def test_successful_signin_clears_the_counter(self, throttle: AuthThrottle) -> None:
        for _ in range(4):
            await throttle.record_account_failure("alice@example.com")
        await throttle.clear_account("alice@example.com")
        assert (await throttle.check_account("alice@example.com")).allowed

        # And the next failure starts from one, not from five.
        count = await throttle.record_account_failure("alice@example.com")
        assert count == 1

    @pytest.mark.asyncio
    async def test_lockout_is_temporal_never_permanent(self, throttle: AuthThrottle) -> None:
        """A permanent lock is a denial-of-service primitive against a known address."""
        for _ in range(5):
            await throttle.record_account_failure("alice@example.com")
        state = await throttle.check_account("alice@example.com")
        assert 0 < state.retry_after_seconds <= EXPECTED_THROTTLE_SECONDS

    @pytest.mark.asyncio
    async def test_accounts_are_throttled_independently(self, throttle: AuthThrottle) -> None:
        for _ in range(5):
            await throttle.record_account_failure("alice@example.com")
        assert (await throttle.check_account("bob@example.com")).allowed

    @pytest.mark.asyncio
    async def test_account_key_is_case_insensitive(self, throttle: AuthThrottle) -> None:
        """Otherwise the throttle is bypassed by varying capitalisation."""
        for _ in range(5):
            await throttle.record_account_failure("Alice@Example.com")
        assert not (await throttle.check_account("alice@example.com")).allowed


class TestSourceTier:
    @pytest.mark.asyncio
    async def test_fifth_failure_from_one_source_trips(self, throttle: AuthThrottle) -> None:
        for _ in range(4):
            await throttle.record_source_failure("203.0.113.7")
        assert (await throttle.check_source("203.0.113.7")).allowed

        await throttle.record_source_failure("203.0.113.7")
        state = await throttle.check_source("203.0.113.7")
        assert not state.allowed
        assert state.scope == "source"
        assert state.retry_after_seconds == EXPECTED_THROTTLE_SECONDS

    @pytest.mark.asyncio
    async def test_source_tier_counts_across_different_accounts(
        self, throttle: AuthThrottle
    ) -> None:
        """This is the credential-stuffing case the account tier cannot see."""
        for i in range(5):
            await throttle.record_source_failure("203.0.113.7")
            await throttle.record_account_failure(f"victim{i}@example.com")

        assert not (await throttle.check_source("203.0.113.7")).allowed
        # No single account reached the threshold.
        assert (await throttle.check_account("victim0@example.com")).allowed

    @pytest.mark.asyncio
    async def test_sources_are_throttled_independently(self, throttle: AuthThrottle) -> None:
        for _ in range(5):
            await throttle.record_source_failure("203.0.113.7")
        assert (await throttle.check_source("198.51.100.4")).allowed

    @pytest.mark.asyncio
    async def test_failures_outside_the_window_age_out(
        self, throttle: AuthThrottle, redis_double: FakeRedis
    ) -> None:
        for _ in range(5):
            await throttle.record_source_failure("203.0.113.7")
        assert not (await throttle.check_source("203.0.113.7")).allowed

        # Age every recorded failure past the 15-minute window.
        key = "throttle:source:203.0.113.7"
        stale = time.time() - (EXPECTED_THROTTLE_SECONDS + 60)
        redis_double.zsets[key] = dict.fromkeys(redis_double.zsets[key], stale)

        assert (await throttle.check_source("203.0.113.7")).allowed, (
            "The sliding window must let old failures expire — otherwise the lockout "
            "is effectively permanent."
        )


class TestFakeFidelity:
    @pytest.mark.asyncio
    async def test_double_matches_real_redis_semantics(self, redis_double: FakeRedis) -> None:
        """Pin the two behaviours the assertions above actually rely on."""
        assert await redis_double.get("absent") is None
        assert await redis_double.incr("counter") == 1
        assert await redis_double.incr("counter") == 2
        assert await redis_double.ttl("no-expiry-set") == -1
        await redis_double.zadd("z", {"a": 1.0, "b": 2.0})
        assert await redis_double.zcard("z") == 2
        assert await redis_double.zremrangebyscore("z", 0, 1.5) == 1
        assert await redis_double.zcard("z") == 1
