"""T142 — the breach check is load-bearing under a composition policy (research.md R3).

`Password123!` satisfies **every** clarified composition rule: 12 characters, upper,
lower, digit, symbol. It is also one of the most breached passwords in existence.

That is the whole argument for keeping the HIBP screen: composition rules bias users
toward predictable shapes, so the corpus check is not optional hardening — it is the
control that actually catches the weak-but-compliant passwords this policy admits.

The two rejection reasons must also stay distinguishable. A user who typed a password
that meets every stated rule and is told "invalid format" will read it as a bug and
retry variations of the same breached password.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.config import get_settings
from src.services.password_policy import PasswordPolicy


@pytest.fixture(autouse=True)
def _hibp_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shared test baseline disables HIBP so unit tests never touch the network.

    These tests are specifically about the screen, so re-enable it — the network is
    still never touched, because every case injects a MockTransport.
    """
    monkeypatch.setenv("HIBP_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# SHA-1("Password123!") = 49EFE F5F70D47ADC2DB2EB397FBEF5F7BC560E29
_PWNED_PREFIX = "49EFE"
_PWNED_SUFFIX = "F5F70D47ADC2DB2EB397FBEF5F7BC560E29"

# SHA-1("Recon!Engine7") = E4D98 F23A9E043685B0A5BE0E16782CDF514F2BB
_CLEAN_PREFIX = "E4D98"


def _hibp_transport(*, breached_suffix: str | None, fail: bool = False) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            raise httpx.ConnectError("simulated HIBP outage")
        body = "0000000000000000000000000000000000A:3\n"
        if breached_suffix:
            body += f"{breached_suffix}:24230577\n"
        return httpx.Response(200, text=body)

    return httpx.MockTransport(handler)


def _policy(transport: httpx.MockTransport) -> PasswordPolicy:
    return PasswordPolicy(http_client=httpx.AsyncClient(transport=transport))


class TestCompliantButBreached:
    @pytest.mark.asyncio
    async def test_password123_bang_passes_composition(self) -> None:
        """Establish the premise: this password meets every stated rule."""
        result = PasswordPolicy().check_composition("Password123!")
        assert result.ok, (
            "Password123! must satisfy composition — if it does not, this test no "
            "longer demonstrates the gap the breach check exists to close."
        )

    @pytest.mark.asyncio
    async def test_compliant_but_breached_password_is_still_rejected(self) -> None:
        policy = _policy(_hibp_transport(breached_suffix=_PWNED_SUFFIX))
        result = await policy.validate("Password123!")
        assert not result.ok
        assert result.code == "password_compromised"

    @pytest.mark.asyncio
    async def test_breach_rejection_is_distinguishable_from_a_format_rejection(self) -> None:
        policy = _policy(_hibp_transport(breached_suffix=_PWNED_SUFFIX))

        breached = await policy.validate("Password123!")
        malformed = await policy.validate("abcdefg1")  # no upper, no symbol

        assert breached.code == "password_compromised"
        assert malformed.code != "password_compromised"
        assert breached.message != malformed.message
        assert "breach" in (breached.message or "").lower()


class TestCleanPasswords:
    @pytest.mark.asyncio
    async def test_uncompromised_compliant_password_is_accepted(self) -> None:
        policy = _policy(_hibp_transport(breached_suffix=None))
        result = await policy.validate("Recon!Engine7")
        assert result.ok, result.code


class TestFailOpen:
    @pytest.mark.asyncio
    async def test_hibp_outage_does_not_block_registration(self) -> None:
        """Fail-open is deliberate (research.md R3).

        An unreachable third party must not become a registration outage. The residual
        risk is one user with a weak password, not a breach.
        """
        policy = _policy(_hibp_transport(breached_suffix=None, fail=True))
        result = await policy.validate("Recon!Engine7")
        assert result.ok

    @pytest.mark.asyncio
    async def test_composition_still_enforced_when_hibp_is_down(self) -> None:
        """Fail-open on the corpus must not fail-open on the policy itself."""
        policy = _policy(_hibp_transport(breached_suffix=None, fail=True))
        result = await policy.validate("abcdefg1")
        assert not result.ok
        assert result.code == "password_missing_uppercase"


class TestPrivacy:
    @pytest.mark.asyncio
    async def test_only_the_hash_prefix_leaves_the_process(self) -> None:
        """k-anonymity: five hex characters, never the password or a full hash."""
        seen: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            return httpx.Response(200, text="")

        policy = _policy(httpx.MockTransport(handler))
        await policy.validate("Recon!Engine7")

        assert len(seen) == 1
        url = seen[0]
        assert url.endswith(_CLEAN_PREFIX)
        assert "Recon" not in url
        # The suffix is what makes the hash identifying — it must not be sent.
        assert "F23A9E043685B0A5BE0E16782CDF514F2BB" not in url
