"""T078 — transactional email bodies.

Plain text only in this increment. Every message states what happened, what to do, and
how long the user has — a confirmation link with no stated expiry generates a support
ticket when it lapses.

The duplicate-registration notice deliberately carries **no link**. Someone who does
not control the account triggered it, so it must not hand them anything actionable.
"""

from __future__ import annotations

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
