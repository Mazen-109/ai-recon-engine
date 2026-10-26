"""T078 — transactional email bodies.

Plain text only in this increment. Every message states what happened, what to do, and
how long the user has — a confirmation link with no stated expiry generates a support
ticket when it lapses.

The duplicate-registration notice deliberately carries **no link**. Someone who does
not control the account triggered it, so it must not hand them anything actionable.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from src.core.config import get_settings
from src.services.email.base import EmailMessage


def _link(path: str, token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}{path}?token={token}"


def _hours(seconds: int) -> str:
    hours = seconds // 3600
    if hours >= 2:
        return f"{hours} hours"
    minutes = seconds // 60
    return "1 hour" if hours == 1 else f"{minutes} minutes"


def confirmation_email(*, to: str, token: str) -> EmailMessage:
    ttl = _hours(get_settings().email_confirmation_ttl_seconds)
    return EmailMessage(
        to=to,
        subject="Confirm your email address",
        text_body=(
            "Welcome to AI Recon Engine.\n\n"
            "Confirm this address to activate your account:\n\n"
            f"{_link('/confirm-email', token)}\n\n"
            f"The link works once and expires in {ttl}.\n\n"
            "If you did not create this account you can ignore this message — "
            "no account is active until the link is used."
        ),
    )


def password_reset_email(*, to: str, token: str) -> EmailMessage:
    ttl = _hours(get_settings().password_reset_ttl_seconds)
    return EmailMessage(
        to=to,
        subject="Reset your password",
        text_body=(
            "We received a request to reset your password.\n\n"
            f"{_link('/reset-password', token)}\n\n"
            f"The link works once and expires in {ttl}. Using it signs you out "
            "everywhere.\n\n"
            "If you did not request this, your password has not changed and no "
            "action is needed."
        ),
    )


def duplicate_registration_email(*, to: str) -> EmailMessage:
    """US1 scenario 9 — tell the genuine owner, give the stranger nothing.

    No link and no token: the person who triggered this does not control the account.
    """
    return EmailMessage(
        to=to,
        subject="Someone tried to register your email address",
        text_body=(
            "Someone tried to create an AI Recon Engine account with this address, "
            "which is already registered.\n\n"
            "No new account was created and nothing has changed.\n\n"
            "If this was you, sign in normally — or use 'forgot password' if you "
            "cannot remember your password.\n\n"
            "If it was not you, no action is needed. We never include a sign-in link "
            "in this message."
        ),
    )


def password_changed_email(*, to: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="Your password was changed",
        text_body=(
            "Your AI Recon Engine password was just changed, and every signed-in "
            "session was ended.\n\n"
            "If this was not you, reset your password immediately — whoever changed "
            "it has access to this inbox or your previous password."
        ),
    )


# ── Spec 005 — second factors (FR-023) ─────────────────────────────────────────
#
# Notices only: none carries a code, a secret, or a link that completes anything, because
# the reader may not be the person who made the change, and each one exists to tell the
# owner about a change they did not make.

FACTOR_NAMES = {
    "totp": "an authenticator app",
    "email_code": "email codes",
    "sms_code": "text message codes",
}


def factor_added_email(*, to: str, kind: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="A second factor was added to your account",
        text_body=(
            f"Your AI Recon Engine account now asks for {FACTOR_NAMES[kind]} after your "
            "password, and every other signed-in session was ended.\n\n"
            "If this was not you, someone has your password and a signed-in session. "
            "Reset your password now, then sign in and review your security settings."
        ),
    )


def factor_replaced_email(*, to: str, kind: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="Your second factor was replaced",
        text_body=(
            f"The {FACTOR_NAMES[kind]} on your AI Recon Engine account was replaced, the "
            "old one stopped working, and every other signed-in session was ended.\n\n"
            "If this was not you, reset your password now, then sign in and review your "
            "security settings."
        ),
    )


def factor_removed_email(*, to: str, kinds: Sequence[str]) -> EmailMessage:
    names = " and ".join(FACTOR_NAMES[k] for k in kinds)
    return EmailMessage(
        to=to,
        subject="A second factor was removed from your account",
        text_body=(
            f"{names[0].upper()}{names[1:]} no longer protect your AI Recon Engine account, "
            "and every other signed-in session was ended.\n\n"
            "If this was not you, reset your password now, then sign in and add a second "
            "factor again from Settings, Security."
        ),
    )


def second_factor_throttled_email(*, to: str) -> EmailMessage:
    pause = _hours(get_settings().login_throttle_duration_seconds)
    return EmailMessage(
        to=to,
        subject="Repeated wrong sign-in codes on your account",
        text_body=(
            "Someone entered your correct password and then five wrong second-factor codes, "
            f"so sign-in codes are paused on your AI Recon Engine account for {pause}.\n\n"
            "If this was not you, your password is known to someone else. Change it as soon "
            "as you can sign in. Your second factor is what stopped them."
        ),
    )


def second_factor_code_email(*, to: str, code: str) -> EmailMessage:
    """Spec 005 T040: one line, the code and its lifetime, and no link to follow."""
    return EmailMessage(
        to=to,
        subject="Your AI Recon Engine code",
        text_body=f"Your AI Recon Engine code is {code}. It expires in 5 minutes.\n",
    )


# ── Spec 005 Phase 5: recovery (T049) ──────────────────────────────────────────────


def when(at: datetime) -> str:
    """A recovery's moment, unambiguous to anyone reading it: UTC, spelled out."""
    return at.astimezone(UTC).strftime("%d %B %Y at %H:%M UTC")


def recovery_started_email(*, to: str, effective_at: datetime, cancel_token: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="Someone started recovering your account",
        text_body=(
            "Someone signed in to your AI Recon Engine account with your password and asked "
            "to remove its second factors, as if they had lost them.\n\n"
            f"Unless it is cancelled, this happens on {when(effective_at)}: every second "
            "factor and recovery code will be removed and every session ended.\n\n"
            "If this was you, there is nothing to do; you will be told when it is done.\n\n"
            "If it was not you, cancel it now, without your password:\n\n"
            f"{_link('/recovery/cancel', cancel_token)}\n\n"
            "Signing in with your second factor also cancels it. Then change your "
            "password, because whoever started this has it."
        ),
    )


def recovery_reminder_email(*, to: str, effective_at: datetime, cancel_token: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="Your account's second factors will be removed tomorrow",
        text_body=(
            f"On {when(effective_at)}, the recovery started on your AI Recon Engine account "
            "takes effect: every second factor and recovery code will be removed and every "
            "session ended.\n\n"
            "If you did not start it, cancel it now, without your password:\n\n"
            f"{_link('/recovery/cancel', cancel_token)}\n\n"
            "Signing in with your second factor also cancels it."
        ),
    )


def recovery_cancelled_email(*, to: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="The recovery of your account was cancelled",
        text_body=(
            "The recovery started on your AI Recon Engine account was cancelled. Your second "
            "factors and recovery codes are unchanged.\n\n"
            "If you did not start that recovery, change your password: whoever did has it."
        ),
    )


def recovery_completed_email(*, to: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="Your account's second factors were removed",
        text_body=(
            "The recovery of your AI Recon Engine account took effect. Every second factor "
            "and recovery code was removed and every session ended. You can now sign in "
            "with your password alone.\n\n"
            "Add a second factor again from Settings, Security, as soon as you can.\n\n"
            "If you did not start this recovery, change your password now and contact your "
            "organization's owner."
        ),
    )


def recovery_code_used_email(*, to: str, remaining: int) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="A recovery code was used to sign in",
        text_body=(
            "Someone signed in to your AI Recon Engine account with your password and a "
            f"recovery code. That code no longer works; {remaining} of 10 remain.\n\n"
            "If this was you and you have lost your second factor, replace it from Settings, "
            "Security, and generate new recovery codes there.\n\n"
            "If it was not you, change your password and generate new recovery codes now."
        ),
    )


def recovery_codes_regenerated_email(*, to: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject="New recovery codes were generated",
        text_body=(
            "A new set of recovery codes was generated for your AI Recon Engine account. "
            "Every earlier code has stopped working.\n\n"
            "If you did not do this, change your password and generate new codes now."
        ),
    )
