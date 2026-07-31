"""T037, T149 — two-tier authentication throttling (FR-010, research.md R6).

**Flat policy, both tiers** (clarified 2026-07-29): 5 failures inside a 15-minute
sliding window trip a 15-minute throttle. This replaces the earlier per-account
exponential backoff — flat is easier to reason about, and the `Retry-After` a client
sees is a fixed number rather than a function of how many times the attacker has
already tried.

Both tiers are required and neither is sufficient alone:

* **Per account** — counts failures against one address, cleared on success. Stops
  brute force against one account, but a credential-stuffing attacker spreading one
  guess across ten thousand accounts never trips it.
* **Per source** — sliding window across all accounts from one address. Catches the
  stuffing case, but a distributed attacker with many addresses walks around it.

Lockout is **temporal, never permanent**. A permanent lock triggered by failed logins
is a denial-of-service primitive against any known email address.

⚠️ **Known consequence of the clarified source threshold.** At 5, the source tier is
aggressive for shared egress: five colleagues behind one office IP each mistyping once
trip a shared throttle, and the fifth is locked out by the other four's mistakes.
Research R6 proposed 20 for the source tier for exactly this reason, and 20 remains the
NAT-safe value to raise to. Every threshold here reads from settings so that is a
configuration change, not a code change and a deploy. Revisit on the first support
report of an unexplained lockout, or the first customer behind a corporate proxy.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import redis.asyncio as redis
import structlog

from src.core import metrics
from src.core.config import get_settings

log = structlog.get_logger(__name__)

_redis: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.from_url(get_settings().redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


@dataclass(frozen=True, slots=True)
class ThrottleState:
    allowed: bool
    retry_after_seconds: int = 0
    scope: str = ""


class AuthThrottle:
    def __init__(self, client: redis.Redis | None = None) -> None:
        self._redis = client

    @property
    def redis(self) -> redis.Redis:
        return self._redis or get_redis()

    # ── per account ───────────────────────────────────────────────────────────

    @staticmethod
    def _account_key(identifier: str) -> str:
        return f"throttle:account:{identifier.lower()}"

    async def check_account(self, identifier: str) -> ThrottleState:
        s = get_settings()
        key = self._account_key(identifier)
        failures = int(await self.redis.get(key) or 0)
        if failures < s.login_max_failures_per_account:
            return ThrottleState(allowed=True)

        ttl = await self.redis.ttl(key)
        return ThrottleState(
            allowed=False,
            retry_after_seconds=max(ttl, 1),
            scope="account",
        )

    async def record_account_failure(self, identifier: str) -> int:
        """Increment the failure counter, applying the flat throttle at the threshold.

        Below the threshold the key lives for the sliding-window duration, so an
        occasional typo ages out instead of accumulating toward a lockout. At or above
        it, the key lives for the throttle duration — a fixed 15 minutes, not a
        doubling backoff.
        """
        s = get_settings()
        key = self._account_key(identifier)
        failures = int(await self.redis.incr(key))

        ttl = (
            s.login_throttle_duration_seconds
            if failures >= s.login_max_failures_per_account
            else s.login_source_window_seconds
        )
        await self.redis.expire(key, ttl)

        # T167 — `==`, not `>=`: this counts the moment a throttle *engages*, once per
        # lockout. Counting every subsequent rejected attempt would conflate "how many
        # accounts got locked out" with "how hard the attacker kept pushing", and the
        # first is the number worth alerting on.
        if failures == s.login_max_failures_per_account:
            metrics.increment(metrics.AUTH_THROTTLE_TRIPS, labels={"scope": "account"})

        return failures

    async def clear_account(self, identifier: str) -> None:
        await self.redis.delete(self._account_key(identifier))

    # ── per source ────────────────────────────────────────────────────────────

    @staticmethod
    def _source_key(ip: str) -> str:
        return f"throttle:source:{ip}"

    async def check_source(self, ip: str) -> ThrottleState:
        s = get_settings()
        key = self._source_key(ip)
        cutoff = time.time() - s.login_source_window_seconds

        await self.redis.zremrangebyscore(key, 0, cutoff)
        count = int(await self.redis.zcard(key))
        # ⚠️ At the clarified threshold of 5 this also trips for legitimate users
        # sharing an office IP — see the module docstring. Raise toward 20 via
        # LOGIN_MAX_FAILURES_PER_SOURCE if that materialises (research.md R6).
        if count < s.login_max_failures_per_source:
            return ThrottleState(allowed=True)
        return ThrottleState(
            allowed=False,
            retry_after_seconds=s.login_throttle_duration_seconds,
            scope="source",
        )

    async def record_source_failure(self, ip: str) -> None:
        s = get_settings()
        key = self._source_key(ip)
        now = time.time()
        pipe = self.redis.pipeline()
        pipe.zadd(key, {f"{now}:{id(self)}": now})
        pipe.zremrangebyscore(key, 0, now - s.login_source_window_seconds)
        # `zcard` inside the same pipeline rather than a follow-up round trip: the
        # window has just been trimmed, so this is the count `check_source` will see.
        pipe.zcard(key)
        pipe.expire(key, s.login_source_window_seconds)
        results = await pipe.execute()

        # Same transition semantics as the account tier above.
        count = int(results[2])
        if count == s.login_max_failures_per_source:
            metrics.increment(metrics.AUTH_THROTTLE_TRIPS, labels={"scope": "source"})

    # ── generic fixed-window limiter (registration, reset requests) ───────────

    async def check_fixed_window(
        self, key: str, *, limit: int, window_seconds: int
    ) -> ThrottleState:
        full_key = f"throttle:fixed:{key}"
        count = int(await self.redis.incr(full_key))
        if count == 1:
            await self.redis.expire(full_key, window_seconds)
        if count <= limit:
            return ThrottleState(allowed=True)
        ttl = await self.redis.ttl(full_key)
        return ThrottleState(
            allowed=False, retry_after_seconds=max(ttl, 1), scope=key.split(":")[0]
        )


_throttle: AuthThrottle | None = None


def get_throttle() -> AuthThrottle:
    global _throttle
    if _throttle is None:
        _throttle = AuthThrottle()
    return _throttle
