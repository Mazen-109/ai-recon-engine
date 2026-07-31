"""T043 — email adapters: SMTP for real delivery, sinks for development and tests.

The constitution forbids tests touching a real third-party host, so the default
adapter outside production writes to disk or stdout. Mailpit in ``docker-compose.yml``
speaks SMTP, which is why the local default is still ``smtp`` — the message is real,
the delivery is local, and the confirmation link is readable at :8025.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from email.message import EmailMessage as MIMEMessage
from pathlib import Path

import aiosmtplib
import structlog

from src.core import metrics
from src.core.config import get_settings
from src.services.email.base import EmailDeliveryError, EmailMessage, EmailSender

log = structlog.get_logger(__name__)


def _build_mime(message: EmailMessage) -> MIMEMessage:
    s = get_settings()
    mime = MIMEMessage()
    mime["From"] = f"{s.email_from_name} <{s.email_from}>"
    mime["To"] = message.to
    mime["Subject"] = message.subject
    mime.set_content(message.text_body)
    if message.html_body:
        mime.add_alternative(message.html_body, subtype="html")
    return mime


class SMTPEmailSender(EmailSender):
    async def send(self, message: EmailMessage) -> None:
        s = get_settings()
        with metrics.timed(metrics.EMAIL_SEND_DURATION):
            try:
                await aiosmtplib.send(
                    _build_mime(message),
                    hostname=s.smtp_host,
                    port=s.smtp_port,
                    username=s.smtp_username or None,
                    password=s.smtp_password.get_secret_value() or None,
                    start_tls=s.smtp_use_tls,
                    timeout=s.email_timeout_seconds,
                )
            except (aiosmtplib.SMTPException, OSError, TimeoutError) as exc:
                metrics.increment(metrics.EMAIL_SEND_FAILURES)
                # The provider's error text may name internal hosts — log it, do not
                # propagate it to the caller (FR-034).
                log.warning("email_delivery_failed", error_type=type(exc).__name__)
                raise EmailDeliveryError("Could not send the message.") from exc
        log.info("email_sent", to_domain=message.to.rpartition("@")[2], subject=message.subject)


class ConsoleEmailSender(EmailSender):
    """Writes the message to the log. Default in CI, where no SMTP host exists."""

    async def send(self, message: EmailMessage) -> None:
        # The body carries a one-time link. It is printed here on purpose — this
        # adapter never runs in production — but it is emitted as a single field so
        # the redaction processor can act on it if configuration ever says otherwise.
        log.info(
            "email_console_delivery",
            to=message.to,
            subject=message.subject,
            body_preview=message.text_body[:2000],
        )


class FilesystemEmailSender(EmailSender):
    """Writes each message to a JSON file. Useful when a test needs the link back."""

    def __init__(self, directory: str | None = None) -> None:
        self._dir = Path(directory or get_settings().mail_output_dir)

    async def send(self, message: EmailMessage) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        target = self._dir / f"{stamp}-{message.to.replace('@', '_at_')}.json"
        target.write_text(
            json.dumps(
                {
                    "to": message.to,
                    "subject": message.subject,
                    "text_body": message.text_body,
                    "html_body": message.html_body,
                    "sent_at": datetime.now(UTC).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        log.info("email_written_to_disk", path=str(target))


def build_email_sender() -> EmailSender:
    adapter = get_settings().email_adapter
    if adapter == "smtp":
        return SMTPEmailSender()
    if adapter == "filesystem":
        return FilesystemEmailSender()
    return ConsoleEmailSender()


_sender: EmailSender | None = None


def get_email_sender() -> EmailSender:
    global _sender
    if _sender is None:
        _sender = build_email_sender()
    return _sender


def set_email_sender(sender: EmailSender | None) -> None:
    """Test seam — no test may reach a real host (Constitution Principle IV)."""
    global _sender
    _sender = sender
