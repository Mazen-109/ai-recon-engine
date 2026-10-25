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
from dataclasses import dataclass, replace
from uuid import UUID, uuid4

import redis.asyncio as redis
import structlog

from src.core import metrics
from src.core.config import get_settings

log = structlog.get_logger(__name__)

_redis: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _redis
    if _redis is None:
        # redis-py 6.4 leaves `from_url` unannotated; 8.x annotated it. The project is on
        # 6.4 because Celery's broker transport caps it there (Spec 004, T001).
        _redis = redis.from_url(get_settings().redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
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
        # The member must be unique per failure, or two failures collapse into one and
        # the window under-counts. `time.time()` alone is not: on Windows under Python
        # 3.12 it advances in ~15 ms steps, so five failures inside one step were one
        # member — found when the venv moved from 3.14 (precise clock) to 3.12 (Spec
        # 004, T001). `id(self)` did not help, since one throttle records them all. The
        # score still carries the time; the member only has to be distinct.
        pipe.zadd(key, {f"{now}:{uuid4().hex}": now})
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

    # ── Spec 005 — the second factor (FR-012, research R5) ────────────────────
    #
    # The password's terms, five failures in fifteen minutes per account and per source,
    # on **separate counters keyed by user id**. Sharing the password's counters would let
    # someone who already has the password spend the account's sign-in budget guessing
    # codes, and lock the owner out of the step they need. Keyed by id rather than by
    # address because the pending sign-in already names the user; an address can be
    # re-cased to dodge a counter, an id cannot.

    @staticmethod
    def _factor_account_key(user_id: UUID) -> str:
        return f"throttle:factor:account:{user_id}"

    @staticmethod
    def _factor_source_key(ip: str) -> str:
        return f"throttle:factor:source:{ip}"

    async def check_factor(self, *, user_id: UUID, ip: str | None) -> ThrottleState:
        """Checked **before** the code is compared, so a correct code cannot get through a
        tripped throttle (FR-012)."""
        s = get_settings()
        account_key = self._factor_account_key(user_id)
        failures = int(await self.redis.get(account_key) or 0)
        if failures >= s.login_max_failures_per_account:
            ttl = await self.redis.ttl(account_key)
            return ThrottleState(
                allowed=False, retry_after_seconds=max(ttl, 1), scope="second_factor_account"
            )
        if ip:
            source_key = self._factor_source_key(ip)
            await self.redis.zremrangebyscore(
                source_key, 0, time.time() - s.login_source_window_seconds
            )
            if int(await self.redis.zcard(source_key)) >= s.login_max_failures_per_source:
                return ThrottleState(
                    allowed=False,
                    retry_after_seconds=s.login_throttle_duration_seconds,
                    scope="second_factor_source",
                )
        return ThrottleState(allowed=True)

    async def record_factor_failure(self, *, user_id: UUID, ip: str | None) -> int:
        """Count one failed code. Returns the account's failures in the window."""
        s = get_settings()
        key = self._factor_account_key(user_id)
        failures = int(await self.redis.incr(key))
        tripped = failures >= s.login_max_failures_per_account
        await self.redis.expire(
            key, s.login_throttle_duration_seconds if tripped else s.login_source_window_seconds
        )
        if failures == s.login_max_failures_per_account:
            metrics.increment(
                metrics.AUTH_THROTTLE_TRIPS, labels={"scope": "second_factor_account"}
            )
        if ip:
            source_key = self._factor_source_key(ip)
            now = time.time()
            pipe = self.redis.pipeline()
            # Unique members, for the reason `record_source_failure` explains.
            pipe.zadd(source_key, {f"{now}:{uuid4().hex}": now})
            pipe.zremrangebyscore(source_key, 0, now - s.login_source_window_seconds)
            pipe.zcard(source_key)
            pipe.expire(source_key, s.login_source_window_seconds)
            results = await pipe.execute()
            if int(results[2]) == s.login_max_failures_per_source:
                metrics.increment(
                    metrics.AUTH_THROTTLE_TRIPS, labels={"scope": "second_factor_source"}
                )
        return failures

    async def clear_factor(self, *, user_id: UUID) -> None:
        await self.redis.delete(self._factor_account_key(user_id))

    async def check_code_send(self, *, user_id: UUID, ip: str | None) -> ThrottleState:
        """FR-030's per-account and per-source caps on sending a code, counted on each
        attempt. The per-challenge cap is a column on the challenge row, not here."""
        s = get_settings()
        account = await self.check_fixed_window(
            f"factor_send_account:{user_id}",
            limit=s.factor_code_sends_per_account_per_hour,
            window_seconds=3600,
        )
        if not account.allowed:
            return account
        if ip:
            source = await self.check_fixed_window(
                f"factor_send_source:{ip}",
                limit=s.factor_code_sends_per_source_per_hour,
                window_seconds=3600,
            )
            if not source.allowed:
                return source
        return ThrottleState(allowed=True)

    async def code_sends_remaining(self, *, user_id: UUID) -> int:
        """What is left of the account's hourly allowance of sent codes (FR-030)."""
        used = int(await self.redis.get(f"throttle:fixed:factor_send_account:{user_id}") or 0)
        return max(get_settings().factor_code_sends_per_account_per_hour - used, 0)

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

    # ── T071 — ownership verification checks (FR-023) ─────────────────────────

    async def check_verification(self, *, target_id: UUID, organization_id: UUID) -> ThrottleState:
        """Both tiers of FR-023, narrowest first.

        The two limits answer different questions and neither is redundant. **Per
        target** is about patience: a user watching for DNS propagation presses "check
        now" every minute, and the limit turns that into a bounded number of lookups
        without stopping them making progress. **Per organization** is the safety one —
        the HTTP file method is an outbound fetch to a host the tenant nominated
        (research R6), so without an org-wide ceiling a tenant could add a thousand
        targets and aim a thousand-request burst at a third party while every per-target
        counter stayed at one.

        Narrowest first because the answer names a scope and the narrower attribution is
        the more useful one: "you are checking this target too often" is actionable, and
        "your organization is checking too much" is not, when only one target is
        involved.

        **The caller must not perform any lookup after a refusal** — that is the half of
        FR-023 this function cannot enforce, and the reason `refused_rate_limit` exists
        as a recorded outcome rather than a silent drop.
        """
        settings = get_settings()
        per_target = await self.check_fixed_window(
            f"verification:target:{target_id}",
            limit=settings.verification_max_checks_per_target_per_hour,
            window_seconds=3600,
        )
        if not per_target.allowed:
            return replace(per_target, scope="target")

        per_org = await self.check_fixed_window(
            f"verification:organization:{organization_id}",
            limit=settings.verification_max_checks_per_org_per_hour,
            window_seconds=3600,
        )
        if not per_org.allowed:
            return replace(per_org, scope="organization")
        return ThrottleState(allowed=True)


_throttle: AuthThrottle | None = None


def get_throttle() -> AuthThrottle:
    global _throttle
    if _throttle is None:
        _throttle = AuthThrottle()
    return _throttle
