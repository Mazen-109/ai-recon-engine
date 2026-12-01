"""Spec 005 T017 — SMS adapters: console, filesystem, and Twilio's REST API (research R8).

Console and filesystem are for development and tests; settings refuse both in production
while SMS is enabled, because each one logs or writes the body and a sign-in code is a
credential until it expires.

**Twilio through `httpx`, not its SDK.** Sending is one POST, and `httpx` is already a
dependency; the SDK would bring a dependency tree onto the authentication path for it.
Status codes are mapped to two outcomes and nothing else: retryable (`SmsDeliveryError`)
and permanent (`SmsRejectedError`). The provider's own text never leaves this module.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import structlog

from src.core.config import get_settings
from src.services.sms.base import SmsDeliveryError, SmsMessage, SmsRejectedError, SmsSender

log = structlog.get_logger(__name__)

_TWILIO_API = "https://api.twilio.com/2010-04-01"


class ConsoleSmsSender(SmsSender):
    """Writes the text to the log. The default, and refused in production."""

    async def send(self, message: SmsMessage) -> None:
        log.info("sms_console_delivery", to_last_digits=message.to[-2:], body=message.body)


class FilesystemSmsSender(SmsSender):
    """Writes each text to a JSON file, where the quickstart reads the code back."""

    def __init__(self, directory: str | None = None) -> None:
        self._dir = Path(directory or get_settings().sms_output_dir)

    async def send(self, message: SmsMessage) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        # Not named after the number: the path is logged below, and a phone number may
        # not appear in any log (FR-005). The number is in the file, beside the body.
        target = self._dir / f"{stamp}-{uuid4().hex[:8]}.json"
        target.write_text(
            json.dumps(
                {"to": message.to, "body": message.body, "sent_at": datetime.now(UTC).isoformat()},
                indent=2,
            ),
            encoding="utf-8",
        )
        log.info("sms_written_to_disk", path=str(target))


class TwilioSmsSender(SmsSender):
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def send(self, message: SmsMessage) -> None:
        s = get_settings()
        url = f"{_TWILIO_API}/Accounts/{s.sms_account_sid}/Messages.json"
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=s.sms_timeout_seconds
            ) as client:
                response = await client.post(
                    url,
                    auth=(s.sms_account_sid, s.sms_auth_token.get_secret_value()),
                    data={"To": message.to, "From": s.sms_from, "Body": message.body},
                )
        except httpx.HTTPError as exc:
            raise SmsDeliveryError("sms_transport_error") from exc

        if response.is_success:
            return
        # 429 and 5xx are the provider's trouble and may pass; any other 4xx is about this
        # message or this account and will not.
        if response.status_code == 429 or response.status_code >= 500:
            raise SmsDeliveryError(f"sms_provider_status_{response.status_code}")
        raise SmsRejectedError(f"sms_provider_status_{response.status_code}")


class UnconfiguredSmsSender(SmsSender):
    """Production without a real provider: refuses every text, and logs nothing of it.

    Settings refuse the development adapters in production only while SMS is switched on.
    Switched off later, with users still holding SMS factors, their sign-in codes would
    otherwise reach the console adapter, which logs the whole text. Refusing marks the
    message undelivered, so the user signs in with another factor or a recovery code.
    """

    async def send(self, message: SmsMessage) -> None:
        raise SmsRejectedError("sms_not_configured")


def build_sms_sender() -> SmsSender:
    settings = get_settings()
    provider = settings.sms_provider
    if provider == "twilio":
        return TwilioSmsSender()
    if settings.is_production:
        return UnconfiguredSmsSender()
    if provider == "filesystem":
        return FilesystemSmsSender()
    return ConsoleSmsSender()


_sender: SmsSender | None = None


def get_sms_sender() -> SmsSender:
    global _sender
    if _sender is None:
        _sender = build_sms_sender()
    return _sender


def set_sms_sender(sender: SmsSender | None) -> None:
    """Test seam: no test may reach a real host (Constitution Principle IV)."""
    global _sender
    _sender = sender
