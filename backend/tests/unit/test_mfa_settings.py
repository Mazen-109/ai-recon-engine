"""Spec 005 T002 — the multi-factor settings, and the guards that refuse to start.

`FACTOR_SEALING_KEY` follows `MESSAGE_SEALING_KEY`'s rules (research R3): optional on a
laptop and in CI, where it is derived from SECRET_KEY under its own label; required in
production; and a configured key of the wrong length refuses start. One rule is new: the
two keys may not be the same key, because messages are scrubbed within a day and factor
secrets live for years, and one key for both would tie those lifetimes together.

Unit tier, no container.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config import Settings

_PRODUCTION = {
    "environment": "production",
    "email_adapter": "smtp",
    "message_sealing_key": "ab" * 32,
    "factor_sealing_key": "cd" * 32,
}


def _build(**overrides: object) -> Settings:
    return Settings(**overrides)  # type: ignore[arg-type]


class TestDefaults:
    def test_enrollment_is_on_and_sms_is_off(self) -> None:
        """SMS is off unless a deployment turns it on, because turning it on in production
        requires a provider account (research R8). A default of on would make production
        refuse to start until one existed."""
        s = _build()
        assert s.mfa_enrollment_enabled is True
        assert s.mfa_sms_enabled is False

    def test_sms_defaults_to_the_console_adapter(self) -> None:
        """The same default email has, and refused in production for the same reason."""
        assert _build().sms_provider == "console"

    def test_no_factor_key_is_configured_by_default(self) -> None:
        assert _build().factor_sealing_key is None


class TestFactorSealingKey:
    def test_production_with_both_keys_starts(self) -> None:
        assert _build(**_PRODUCTION).is_production

    def test_production_without_a_factor_key_refuses_start(self) -> None:
        with pytest.raises(ValidationError, match="FACTOR_SEALING_KEY is required"):
            _build(**{**_PRODUCTION, "factor_sealing_key": None})

    def test_a_short_key_refuses_start(self) -> None:
        with pytest.raises(ValidationError, match="FACTOR_SEALING_KEY must be 32 bytes"):
            _build(factor_sealing_key="ab" * 16)

    def test_a_non_hex_key_refuses_start(self) -> None:
        with pytest.raises(ValidationError, match="FACTOR_SEALING_KEY must be 32 bytes"):
            _build(factor_sealing_key="zz" * 32)

    def test_the_message_key_cannot_double_as_the_factor_key(self) -> None:
        with pytest.raises(ValidationError, match="must differ from MESSAGE_SEALING_KEY"):
            _build(message_sealing_key="ab" * 32, factor_sealing_key="ab" * 32)

    def test_the_comparison_ignores_hex_case(self) -> None:
        """`AB…` and `ab…` are the same 32 bytes, so they are the same key."""
        with pytest.raises(ValidationError, match="must differ from MESSAGE_SEALING_KEY"):
            _build(message_sealing_key="ab" * 32, factor_sealing_key="AB" * 32)


class TestSmsProvider:
    def test_console_is_refused_in_production(self) -> None:
        """It logs each body, and a sign-in code is a credential for five minutes."""
        with pytest.raises(ValidationError, match="SMS_PROVIDER=console is refused"):
            _build(**_PRODUCTION, mfa_sms_enabled=True, sms_provider="console")

    def test_filesystem_is_refused_in_production(self) -> None:
        with pytest.raises(ValidationError, match="SMS_PROVIDER=filesystem is refused"):
            _build(**_PRODUCTION, mfa_sms_enabled=True, sms_provider="filesystem")

    def test_console_is_accepted_in_production_while_sms_is_off(self) -> None:
        """With SMS off nothing is ever sent, so the adapter cannot leak anything."""
        assert _build(**_PRODUCTION, sms_provider="console").is_production

    def test_twilio_needs_its_credentials(self) -> None:
        with pytest.raises(ValidationError, match="SMS_PROVIDER=twilio requires"):
            _build(mfa_sms_enabled=True, sms_provider="twilio")

    def test_twilio_with_credentials_starts(self) -> None:
        s = _build(
            mfa_sms_enabled=True,
            sms_provider="twilio",
            sms_account_sid="AC" + "0" * 32,
            sms_auth_token="token-value",
            sms_from="+15550100000",
        )
        assert s.sms_provider == "twilio"
