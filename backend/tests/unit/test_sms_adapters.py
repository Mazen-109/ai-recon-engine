"""Spec 005 T017 — the SMS adapters, with no network (Constitution Principle IV).

The Twilio adapter is exercised only through `httpx.MockTransport`, so what is asserted is
the request it would send and how it reads each answer: retryable or permanent, and never
the provider's own text in the error.

Unit tier, no container.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from src.core.config import get_settings
from src.services.sms.adapters import FilesystemSmsSender, TwilioSmsSender, build_sms_sender
from src.services.sms.base import SmsDeliveryError, SmsMessage, SmsRejectedError

_MESSAGE = SmsMessage(to="+15550100042", body="Your AI Recon Engine code is 482193.")


@pytest.fixture
def twilio_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sms_account_sid", "AC" + "1" * 32)
    monkeypatch.setattr(settings, "sms_from", "+15550100000")
    monkeypatch.setattr(
        settings, "sms_auth_token", type(settings.sms_auth_token)("auth-token-value")
    )


def _twilio(status: int, body: str = "{}") -> tuple[TwilioSmsSender, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, text=body)

    return TwilioSmsSender(transport=httpx.MockTransport(handler)), seen


class TestTwilio:
    async def test_it_posts_to_the_account_messages_resource(self, twilio_settings: None) -> None:
        sender, seen = _twilio(201)
        await sender.send(_MESSAGE)
        (request,) = seen
        assert request.method == "POST"
        assert str(request.url) == (
            f"https://api.twilio.com/2010-04-01/Accounts/{'AC' + '1' * 32}/Messages.json"
        )
        form = parse_qs(request.content.decode())
        assert form == {
            "To": ["+15550100042"],
            "From": ["+15550100000"],
            "Body": ["Your AI Recon Engine code is 482193."],
        }
        assert request.headers["authorization"].startswith("Basic ")

    @pytest.mark.parametrize("status", [429, 500, 503])
    async def test_provider_trouble_is_retryable(self, twilio_settings: None, status: int) -> None:
        sender, _ = _twilio(status, body='{"message": "internal host db-7.twilio"}')
        with pytest.raises(SmsDeliveryError) as raised:
            await sender.send(_MESSAGE)
        assert "db-7" not in str(raised.value)

    @pytest.mark.parametrize("status", [400, 401, 404])
    async def test_a_refusal_is_permanent(self, twilio_settings: None, status: int) -> None:
        sender, _ = _twilio(status, body='{"message": "The To number is not valid"}')
        with pytest.raises(SmsRejectedError) as raised:
            await sender.send(_MESSAGE)
        assert "not valid" not in str(raised.value)

    async def test_a_transport_failure_is_retryable(self, twilio_settings: None) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        sender = TwilioSmsSender(transport=httpx.MockTransport(handler))
        with pytest.raises(SmsDeliveryError):
            await sender.send(_MESSAGE)


class TestFilesystem:
    async def test_it_writes_the_text_where_the_quickstart_reads_it(self, tmp_path: Path) -> None:
        await FilesystemSmsSender(str(tmp_path)).send(_MESSAGE)
        (written,) = tmp_path.iterdir()
        assert json.loads(written.read_text(encoding="utf-8"))["body"] == _MESSAGE.body

    async def test_its_log_line_carries_no_phone_number(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # Found by the T064 quickstart run (Scenario 8): the logged path held the number,
        # because the file was named after it (FR-005).
        await FilesystemSmsSender(str(tmp_path)).send(_MESSAGE)
        out = capsys.readouterr().out
        assert "sms_written_to_disk" in out
        assert "5550100042" not in out


class TestSelection:
    @pytest.mark.parametrize(
        ("provider", "expected"),
        [
            ("console", "ConsoleSmsSender"),
            ("filesystem", "FilesystemSmsSender"),
            ("twilio", "TwilioSmsSender"),
        ],
    )
    def test_the_setting_picks_the_adapter(
        self, monkeypatch: pytest.MonkeyPatch, provider: str, expected: str
    ) -> None:
        monkeypatch.setattr(get_settings(), "sms_provider", provider)
        assert type(build_sms_sender()).__name__ == expected


class TestProductionNeverPrintsATextOut:
    """Spec 005 T066 finding: production refuses the console and filesystem adapters only
    while `MFA_SMS_ENABLED` is on. Turned off later, with users still holding SMS factors,
    a sign-in code would have gone to the console adapter, which logs the whole text, code
    included, under a key redaction does not know. In production, any provider but Twilio
    now builds a sender that refuses to deliver and logs nothing of the message."""

    @pytest.mark.parametrize("provider", ["console", "filesystem"])
    @pytest.mark.asyncio
    async def test_a_dev_adapter_in_production_delivers_nothing_and_logs_no_code(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        provider: str,
    ) -> None:
        from types import SimpleNamespace

        from src.services.sms import adapters

        monkeypatch.setattr(
            adapters,
            "get_settings",
            lambda: SimpleNamespace(sms_provider=provider, is_production=True),
        )
        sender = adapters.build_sms_sender()
        with pytest.raises(SmsRejectedError):
            await sender.send(SmsMessage(to="+447700900123", body="Your code is 482193."))
        out = capsys.readouterr().out
        assert "482193" not in out
        assert "447700900123" not in out
