"""Spec 005 — the factor services' refusals, as problem responses.

One translation for both routers, so a refusal reads the same wherever it is raised and
the sentences live in one place. Each says what to do next (Spec 001 FR-034) and nothing
about why internally; `second_factor_invalid` in particular has one sentence for a wrong,
expired, replayed or missing code (FR-014).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from src.api.errors import (
    ForbiddenError,
    NotFoundError,
    RateLimitedError,
    UnauthenticatedError,
    UnprocessableError,
)
from src.services.factors.errors import (
    EnrollmentNotFoundError,
    FactorThrottledError,
    KindNotEnabledError,
    PasswordIncorrectError,
    PendingSignInInvalidError,
    ReauthenticationRequiredError,
    SecondFactorInvalidError,
)

PENDING_SIGN_IN_INVALID = "Your sign-in timed out. Enter your password again to continue."


@contextmanager
def factor_errors() -> Iterator[None]:
    try:
        yield
    except SecondFactorInvalidError as exc:
        raise UnauthenticatedError(
            # Recovery codes join this sentence when they can be used to sign in (Phase 5,
            # T046); until then it must not offer what the screen does not.
            "That code didn't work. Check the code and try again.",
            error_code="second_factor_invalid",
        ) from exc
    except PendingSignInInvalidError as exc:
        raise UnauthenticatedError(
            PENDING_SIGN_IN_INVALID, error_code="pending_sign_in_invalid"
        ) from exc
    except FactorThrottledError as exc:
        raise RateLimitedError(
            "Too many wrong codes. Wait before trying again.",
            retry_after=exc.retry_after_seconds,
        ) from exc
    except ReauthenticationRequiredError as exc:
        raise ForbiddenError(
            "Confirm your password to change your security settings.",
            error_code="reauthentication_required",
        ) from exc
    except PasswordIncorrectError as exc:
        raise UnauthenticatedError(
            "That password is incorrect.", error_code="invalid_credentials"
        ) from exc
    except EnrollmentNotFoundError as exc:
        raise NotFoundError("That setup expired or was replaced. Start again.") from exc
    except KindNotEnabledError as exc:
        raise UnprocessableError(
            "That kind of second factor isn't available here.", error_code="kind_not_enabled"
        ) from exc
