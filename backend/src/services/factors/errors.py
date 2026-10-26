"""Spec 005 — the refusals the factor services raise; the routers map them to problems.

Kept out of the API layer so a service can be tested without HTTP, and kept few: each one
is a distinct thing the user can do something about, and nothing finer is said, so the
answer never tells an attacker which of several failures occurred (FR-014).
"""

from __future__ import annotations


class SecondFactorInvalidError(Exception):
    """A wrong, expired, replayed, or missing code: one answer for all four (FR-014)."""


class PendingSignInInvalidError(Exception):
    """The pending sign-in is missing, expired, completed, or voided. Start again."""


class FactorThrottledError(Exception):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("second factor throttled")
        self.retry_after_seconds = retry_after_seconds


class ReauthenticationRequiredError(Exception):
    """This session has not confirmed the password (and a factor) in the last five minutes."""


class PasswordIncorrectError(Exception):
    """The password given to re-confirm is not the account's."""


class EnrollmentNotFoundError(Exception):
    """No pending enrollment of that kind, or it expired."""


class KindNotEnabledError(Exception):
    """This deployment does not offer that kind of factor (yet)."""


class EmailNeedsAnotherFactorError(Exception):
    """An emailed code may be enrolled only beside an authenticator or SMS (FR-032, D11)."""


class InvalidPhoneNumberError(Exception):
    """An SMS enrollment without a phone number in E.164 form (FR-031)."""


class CodeSendLimitedError(Exception):
    """One of FR-030's caps on sending a code was reached."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("code send limited")
        self.retry_after_seconds = retry_after_seconds


class MethodNotEnrolledError(Exception):
    """A code was asked for by a method this account does not hold."""


class NoActiveFactorError(Exception):
    """Recovery codes belong to an account with a second factor; this one has none."""


class FactorNotFoundError(Exception):
    """No active factor of that kind to remove."""


class EmailWouldBeAloneError(Exception):
    """Removing this would leave email codes as the only factor (FR-038); confirm to
    remove both."""
