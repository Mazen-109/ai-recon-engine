"""Spec 005 T040, T049 — the bodies of texts. One line each.

A sign-in code's text carries no link: a link in a text that also holds a code is what
phishing looks like, and the code is all it needs. A recovery announcement does carry the
cancel link (FR-035, FR-036): it is sent to an owner who may have lost the use of their
email, it can only *keep* the account's factors, never remove them, and it needs no
password, so following it hands an impostor nothing.
"""

from __future__ import annotations

from datetime import datetime

from src.core.config import get_settings
from src.services.email.templates import when
from src.services.sms.base import SmsMessage


def _cancel_link(token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/recovery/cancel?token={token}"


def second_factor_code_sms(*, to: str, code: str) -> SmsMessage:
    return SmsMessage(to=to, body=f"Your AI Recon Engine code is {code}. It expires in 5 minutes.")


def recovery_started_sms(*, to: str, effective_at: datetime, cancel_token: str) -> SmsMessage:
    return SmsMessage(
        to=to,
        body=(
            "AI Recon Engine: someone started removing your second factors. It happens on "
            f"{when(effective_at)}. Not you? Cancel: {_cancel_link(cancel_token)}"
        ),
    )


def recovery_reminder_sms(*, to: str, effective_at: datetime, cancel_token: str) -> SmsMessage:
    return SmsMessage(
        to=to,
        body=(
            "AI Recon Engine: your second factors will be removed on "
            f"{when(effective_at)}. Not you? Cancel: {_cancel_link(cancel_token)}"
        ),
    )
