"""Spec 005 T040 — the bodies of texts. One line each: a text has no room for more, and a
link in one is what phishing looks like."""

from __future__ import annotations

from src.services.sms.base import SmsMessage


def second_factor_code_sms(*, to: str, code: str) -> SmsMessage:
    return SmsMessage(to=to, body=f"Your AI Recon Engine code is {code}. It expires in 5 minutes.")
