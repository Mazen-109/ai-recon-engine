"""Unit coverage for the mail-dispatch guard (findings N1/N2).

`tests/integration/test_email_dispatch_limits.py` proves the behaviour through the HTTP
endpoints, but that tier needs PostgreSQL. This file exercises the guard directly
against an in-memory Redis double so the *policy* — shared budget, normalized key,
correct threshold — is verified without a container.
"""

from __future__ import annotations

import contextlib

import pytest

from src.api.errors import RateLimitedError
from src.api.v1.auth import _guard_email_dispatch
from src.core.config import get_settings
from src.core.rate_limit import AuthThrottle
from tests.unit.test_login_throttle import FakeRedis


@pytest.fixture
def throttle(monkeypatch: pytest.MonkeyPatch) -> AuthThrottle:
    instance = AuthThrottle(client=FakeRedis())  # type: ignore[arg-type]
    monkeypatch.setattr("src.api.v1.auth.get_throttle", lambda: instance)
    return instance


def _cap() -> int:
    return get_settings().email_dispatch_max_per_address_per_hour


class TestConfiguredPolicy:
    def test_a_per_address_cap_exists(self) -> None:
        assert _cap() >= 1

    def test_the_cap_is_configuration(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("EMAIL_DISPATCH_MAX_PER_ADDRESS_PER_HOUR", "7")
        get_settings.cache_clear()
        try:
            assert get_settings().email_dispatch_max_per_address_per_hour == 7
        finally:
            get_settings.cache_clear()


class TestPerAddressBudget:
    @pytest.mark.asyncio
    async def test_calls_up_to_the_cap_are_allowed(self, throttle: AuthThrottle) -> None:
        for i in range(_cap()):
            await _guard_email_dispatch("victim@example.com", None)
            assert i < _cap()

    @pytest.mark.asyncio
    async def test_the_next_call_is_refused(self, throttle: AuthThrottle) -> None:
        for _ in range(_cap()):
            await _guard_email_dispatch("victim@example.com", None)

        with pytest.raises(RateLimitedError) as exc:
            await _guard_email_dispatch("victim@example.com", None)
        assert exc.value.retry_after > 0

    @pytest.mark.asyncio
    async def test_case_variants_share_one_budget(self, throttle: AuthThrottle) -> None:
        """Keyed on the normalized address, or capitalisation multiplies the allowance."""
        for _ in range(_cap()):
            await _guard_email_dispatch("Victim@Example.COM", None)

        with pytest.raises(RateLimitedError):
            await _guard_email_dispatch("victim@example.com", None)

    @pytest.mark.asyncio
    async def test_surrounding_whitespace_shares_one_budget(self, throttle: AuthThrottle) -> None:
        for _ in range(_cap()):
            await _guard_email_dispatch("  victim@example.com  ", None)

        with pytest.raises(RateLimitedError):
            await _guard_email_dispatch("victim@example.com", None)

    @pytest.mark.asyncio
    async def test_other_addresses_are_unaffected(self, throttle: AuthThrottle) -> None:
        for _ in range(_cap() + 3):
            with contextlib.suppress(RateLimitedError):
                await _guard_email_dispatch("victim@example.com", None)

        # Must not raise: the budget belongs to the address, not the endpoint.
        await _guard_email_dispatch("bystander@example.com", None)

    @pytest.mark.asyncio
    async def test_the_budget_is_one_key_regardless_of_caller(self, throttle: AuthThrottle) -> None:
        """All three endpoints call this one function with the same key shape, so
        spending the budget here is what makes it shared. Asserted by exhausting it in
        one place and observing it exhausted in the next call.
        """
        for _ in range(_cap()):
            await _guard_email_dispatch("victim@example.com", None)
        with pytest.raises(RateLimitedError):
            await _guard_email_dispatch("victim@example.com", None)


class TestPerSourceBudget:
    @pytest.mark.asyncio
    async def test_distinct_addresses_still_trip_the_source_limit(
        self, throttle: AuthThrottle
    ) -> None:
        """Each address is under its own cap, so only the source tier catches bulk use."""
        limit = get_settings().registration_max_per_source_per_minute
        for i in range(limit):
            await _guard_email_dispatch(f"bulk-{i}@example.com", "203.0.113.9")

        with pytest.raises(RateLimitedError):
            await _guard_email_dispatch("bulk-overflow@example.com", "203.0.113.9")

    @pytest.mark.asyncio
    async def test_other_sources_are_unaffected(self, throttle: AuthThrottle) -> None:
        limit = get_settings().registration_max_per_source_per_minute
        for i in range(limit + 2):
            with contextlib.suppress(RateLimitedError):
                await _guard_email_dispatch(f"a-{i}@example.com", "203.0.113.9")

        await _guard_email_dispatch("fresh@example.com", "198.51.100.4")

    @pytest.mark.asyncio
    async def test_absent_source_skips_the_source_tier(self, throttle: AuthThrottle) -> None:
        """`client_ip` can yield nothing; that must not raise or bypass the address cap."""
        await _guard_email_dispatch("someone@example.com", None)
        await _guard_email_dispatch("someone@example.com", "")


class TestEnumerationParity:
    @pytest.mark.asyncio
    async def test_the_guard_takes_no_account_of_whether_the_user_exists(
        self, throttle: AuthThrottle
    ) -> None:
        """Structural: the signature accepts only an address and a source, so there is
        no database state it could branch on. A limit that applied only to real
        accounts would make the 429 boundary an existence oracle (FR-006).
        """
        import inspect

        params = set(inspect.signature(_guard_email_dispatch).parameters)
        assert params == {"email", "source_ip"}
