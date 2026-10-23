"""T002 — the scan engine settings, and the three guards that refuse to start.

The defaults are pinned because each is a policy value the plan names (plan.md,
Technical Context → Constraints), and a changed default changes how hard the platform
can push at a target once Spec 006 sends traffic. The guards matter more than the
values: the dev switches make the dispatch layer answer something other than the truth,
and a validator nobody has watched refuse is indistinguishable from a comment.

Unit tier, no container.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config import Settings, get_settings


def _build(**overrides: object) -> Settings:
    return Settings(**overrides)  # type: ignore[arg-type]


class TestDefaults:
    def test_engine_limits_are_the_planned_ones(self) -> None:
        s = get_settings()
        assert s.scan_max_running_per_org == 5
        assert s.scan_max_retries == 3
        assert s.scan_max_duration_seconds == 900
        assert s.scan_lease_seconds == 45
        assert s.scan_lease_renew_seconds == 15

    def test_backoff_is_bounded(self) -> None:
        s = get_settings()
        assert s.scan_retry_base_seconds == 5.0
        assert s.scan_retry_cap_seconds == 300.0

    def test_the_broker_defaults_to_the_cache_redis(self) -> None:
        s = get_settings()
        assert s.effective_broker_url == s.redis_url

    def test_no_dev_switch_is_on_by_default(self) -> None:
        s = get_settings()
        assert s.dev_resolver_overrides == ""
        assert s.dev_resolver_fail == ""
        assert s.dev_preflight_hold_seconds == 0.0


class TestDevSwitchesRefusedInProduction:
    @pytest.mark.parametrize(
        "switch",
        [
            {"dev_resolver_overrides": "example.com=192.0.2.10"},
            {"dev_resolver_fail": "servfail"},
            {"dev_preflight_hold_seconds": 20},
        ],
        ids=["overrides", "fail", "hold"],
    )
    def test_any_switch_in_production_refuses_start(self, switch: dict[str, object]) -> None:
        with pytest.raises(ValidationError, match="development switches"):
            _build(environment="production", **switch)

    def test_the_same_switch_is_accepted_in_development(self) -> None:
        s = _build(environment="development", dev_resolver_fail="servfail")
        assert s.dev_resolver_fail == "servfail"

    def test_production_without_switches_starts(self) -> None:
        # Spec 005 made FACTOR_SEALING_KEY required in production too
        # (tests/unit/test_mfa_settings.py), so a production build carries both keys.
        assert _build(
            environment="production",
            message_sealing_key="ab" * 32,
            factor_sealing_key="cd" * 32,
            email_adapter="smtp",
        ).is_production


class TestLeaseGeometry:
    def test_renewal_must_fit_twice_inside_the_lease(self) -> None:
        with pytest.raises(ValidationError, match="at most half"):
            _build(scan_lease_seconds=20, scan_lease_renew_seconds=15)


class TestSealingKey:
    def test_a_short_key_refuses_start(self) -> None:
        with pytest.raises(ValidationError, match="32 bytes"):
            _build(message_sealing_key="ab" * 16)

    def test_a_non_hex_key_refuses_start(self) -> None:
        with pytest.raises(ValidationError, match="32 bytes"):
            _build(message_sealing_key="z" * 64)

    def test_a_256_bit_key_is_accepted(self) -> None:
        assert _build(message_sealing_key="ab" * 32).message_sealing_key is not None

    def test_production_without_a_key_refuses_start(self) -> None:
        """US6 — a derived key is a development convenience, never a production one."""
        with pytest.raises(ValidationError, match="MESSAGE_SEALING_KEY is required"):
            _build(environment="production", email_adapter="smtp")

    def test_development_may_leave_it_unset(self) -> None:
        assert _build(environment="development").message_sealing_key is None


class TestMessageRetries:
    def test_delivery_retries_are_bounded(self) -> None:
        """FR-036 — five attempts, base x 3^n seconds, never more than five minutes apart."""
        s = get_settings()
        assert s.message_max_retries == 4
        assert s.message_retry_base_seconds == 15.0
        assert s.message_retry_cap_seconds == 300.0

    def test_a_retry_cannot_overtake_the_attempt_it_backs_up(self) -> None:
        with pytest.raises(ValidationError, match="must exceed EMAIL_TIMEOUT_SECONDS"):
            _build(message_retry_base_seconds=5.0, email_timeout_seconds=5.0)


class TestEmailAdapterInProduction:
    """US6 security review (2026-10-19). The console adapter logs each message's body, which
    is a working confirmation or reset link, and it is the default. The filesystem adapter
    writes the same link to disk. Either in production puts credentials where logs and
    backups go, so settings refuse to start with anything but SMTP."""

    @pytest.mark.parametrize("adapter", ["console", "filesystem"])
    def test_a_sink_adapter_refuses_start(self, adapter: str) -> None:
        with pytest.raises(ValidationError, match="EMAIL_ADAPTER"):
            _build(environment="production", message_sealing_key="ab" * 32, email_adapter=adapter)

    def test_smtp_starts(self) -> None:
        assert (
            _build(
                environment="production",
                message_sealing_key="ab" * 32,
                factor_sealing_key="cd" * 32,
                email_adapter="smtp",
            ).email_adapter
            == "smtp"
        )
