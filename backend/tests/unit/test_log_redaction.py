"""T028 — the redaction processor must not be bypassable.

FR-032 and SC-008. The point of these tests is not that redaction works on a tidy
event dict — it is that redaction still works when something *upstream* misbehaves.
A processor chain where redaction runs early is indistinguishable from a correct one
until the day a new processor is appended after it.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
import structlog

from src.core.logging import (
    REDACTED,
    build_processor_chain,
    redaction_processor,
)


def _apply(event: dict[str, Any]) -> dict[str, Any]:
    return redaction_processor(None, "info", event)  # type: ignore[arg-type]


class TestSensitiveKeys:
    @pytest.mark.parametrize(
        "key",
        [
            "password",
            "Password",
            "new_password",
            "current_password",
            "token",
            "refresh_token",
            "access_token",
            "authorization",
            "Authorization",
            "cookie",
            "set-cookie",
            "session_id",
            "api_key",
            "secret_key",
            "password_hash",
            "reset_link",
            "confirmation_link",
        ],
    )
    def test_sensitive_key_is_dropped(self, key: str) -> None:
        out = _apply({"event": "login", key: "super-secret-value"})
        assert out[key] == REDACTED
        assert "super-secret-value" not in json.dumps(out)

    def test_ordinary_keys_survive(self) -> None:
        out = _apply({"event": "login", "user_id": "u-1", "organization_id": "o-1", "count": 3})
        assert out["user_id"] == "u-1"
        assert out["organization_id"] == "o-1"
        assert out["count"] == 3


class TestSecondFactorKeys:
    """Spec 005 T009 — the keys multi-factor sign-in adds (FR-005, Spec 001 FR-032).

    `secret`, `otp` and `token` were already fragments, so `otpauth_uri`, `totp_secret`
    and `cancel_token` were covered before this spec. `code` could not simply join them:
    as a substring it would also drop `error_code` and `status_code`, which every problem
    response and request log carries. A bare `code` key is therefore matched exactly.
    """

    @pytest.mark.parametrize(
        "key",
        [
            "code",
            "Code",
            "recovery_code",
            "recovery_codes",
            "sent_code",
            "otpauth_uri",
            "totp_secret",
            "phone",
            "sealed_phone",
            "pending_sign_in",
            "cancel_token",
        ],
    )
    def test_second_factor_key_is_dropped(self, key: str) -> None:
        out = _apply({"event": "second_factor", key: "482193"})
        assert out[key] == REDACTED
        assert "482193" not in json.dumps(out)

    @pytest.mark.parametrize("key", ["error_code", "status_code", "rule"])
    def test_diagnostic_keys_that_contain_code_survive(self, key: str) -> None:
        out = _apply({"event": "request_completed", key: "invalid_token"})
        assert out[key] == "invalid_token"


class TestSensitiveValues:
    """Credential-shaped values are caught even under an innocuous key name."""

    @pytest.mark.parametrize(
        "value",
        [
            "Bearer abcdefghijklmnopqrstuvwxyz012345",
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghij",
            "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$aBcDeFgHiJkLmNoP",
            "https://app.local/confirm?token=abcdefghijklmnopqrstuvwxyz012345",
            "sk-abcdefghijklmnopqrstuvwxyz",
        ],
    )
    def test_credential_shaped_value_is_scrubbed(self, value: str) -> None:
        out = _apply({"event": "note", "detail": value})
        assert REDACTED in out["detail"]

    def test_nested_structures_are_scrubbed(self) -> None:
        out = _apply(
            {
                "event": "request",
                "headers": {"authorization": "Bearer aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
                "body": {"user": {"password": "hunter2hunter2"}},
                "items": [{"token": "abc"}, {"safe": "ok"}],
            }
        )
        assert out["headers"]["authorization"] == REDACTED
        assert out["body"]["user"]["password"] == REDACTED
        assert out["items"][0]["token"] == REDACTED
        assert out["items"][1]["safe"] == "ok"
        assert "hunter2hunter2" not in json.dumps(out)


class TestChainPosition:
    """The structural guarantee: redaction is the last processor to see the dict."""

    def test_redaction_is_last_before_the_renderer(self) -> None:
        chain = build_processor_chain(json_output=True)
        assert chain[-2] is redaction_processor, (
            "redaction must be the final dict-level processor; anything appended after "
            "it could reintroduce credential material into the rendered event"
        )

    def test_processor_added_before_redaction_cannot_leak(self) -> None:
        """A misbehaving upstream processor is exactly the case redaction exists for."""

        def leaky(_logger: Any, _name: str, event: dict[str, Any]) -> dict[str, Any]:
            event["password"] = "leaked-by-upstream-processor"
            event["detail"] = "Bearer aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
            return event

        chain = build_processor_chain(json_output=True)
        # Insert immediately before redaction — the worst realistic position.
        chain.insert(-2, leaky)

        structlog.configure(
            processors=chain,
            logger_factory=structlog.testing.CapturingLoggerFactory(),
            cache_logger_on_first_use=False,
        )
        cap = structlog.get_logger("t")
        cap.info("something happened")

        rendered = json.dumps(structlog.get_config()["logger_factory"].logger.calls[0].args)
        assert "leaked-by-upstream-processor" not in rendered
        assert REDACTED in rendered
        structlog.reset_defaults()
