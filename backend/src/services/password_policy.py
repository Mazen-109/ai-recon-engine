"""T024, T148 — password policy and compromised-credential screening.

**Composition-based policy** (FR-002, clarified 2026-07-29): minimum 8 characters with
at least one uppercase letter, one lowercase letter, one digit, and one symbol.

This supersedes the length-over-composition rule the module originally implemented.
The trade is explicit and worth stating where the code lives: composition rules bias
users toward predictable shapes, and `Password123!` satisfies every rule above while
being one of the most breached passwords in existence.

So the HIBP screen below is **not optional hardening** — under this policy it is the
control that actually catches weak-but-compliant passwords. Two consequences follow:

* Disabling `HIBP_ENABLED` materially weakens the policy rather than merely removing a
  network call.
* The two rejection reasons must stay distinguishable. A user whose password meets
  every stated rule and is told "invalid format" reads it as a bug and retries
  variations of the same breached password.
"""

from __future__ import annotations

import hashlib
import string
from dataclasses import dataclass

import httpx
import structlog

from src.api.errors import ValidationFailedError
from src.core.config import get_settings

log = structlog.get_logger(__name__)

_HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{prefix}"

# Anything that is not a letter, digit, or control character counts — including the
# space. A user typing "Correct Horse 7" has met the spirit of every rule, and
# refusing it because a space is not punctuation is the sort of surprise that pushes
# people back toward `Password1!`.
_SYMBOLS = set(string.punctuation) | {" "}


@dataclass(frozen=True, slots=True)
class PolicyResult:
    ok: bool
    code: str | None = None
    message: str | None = None


class PasswordPolicy:
    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._client = http_client

    def check_composition(self, password: str) -> PolicyResult:
        """Synchronous, offline half of the policy: length and character classes.

        Separated from :meth:`validate` so it can be exercised without a network stub,
        and so the API layer can give the browser the same answer the server will.

        Length is checked before composition on purpose. Reporting four unmet classes
        for a three-character password is noise; the user needs the first actionable
        step, not a complete audit.
        """
        s = get_settings()

        if len(password) < s.password_min_length:
            return PolicyResult(
                ok=False,
                code="password_too_short",
                message=f"Password must be at least {s.password_min_length} characters.",
            )
        if len(password) > s.password_max_length:
            return PolicyResult(
                ok=False,
                code="password_too_long",
                message=f"Password must be at most {s.password_max_length} characters.",
            )

        requirements = (
            (
                s.password_require_uppercase,
                any(c.isupper() for c in password),
                "password_missing_uppercase",
                "Password must include at least one uppercase letter.",
            ),
            (
                s.password_require_lowercase,
                any(c.islower() for c in password),
                "password_missing_lowercase",
                "Password must include at least one lowercase letter.",
            ),
            (
                s.password_require_digit,
                any(c.isdigit() for c in password),
                "password_missing_digit",
                "Password must include at least one digit.",
            ),
            (
                s.password_require_symbol,
                any(c in _SYMBOLS for c in password),
                "password_missing_symbol",
                "Password must include at least one symbol, such as ! ? @ or #.",
            ),
        )

        for required, satisfied, code, message in requirements:
            if required and not satisfied:
                return PolicyResult(ok=False, code=code, message=message)

        return PolicyResult(ok=True)

    async def validate(self, password: str) -> PolicyResult:
        composition = self.check_composition(password)
        if not composition.ok:
            return composition

        s = get_settings()
        if s.hibp_enabled and await self._is_compromised(password):
            return PolicyResult(
                ok=False,
                code="password_compromised",
                message=(
                    "This password has appeared in a known data breach. "
                    "Please choose a different one."
                ),
            )

        return PolicyResult(ok=True)

    async def _is_compromised(self, password: str) -> bool:
        """Have I Been Pwned range API, k-anonymity.

        Only the first five hex characters of the SHA-1 leave this process — never
        the password, never a full hash. The API returns every suffix sharing that
        prefix and the comparison happens locally.

        **Fail-open by design.** If the service is unreachable, registration proceeds
        and the event is logged. The alternative turns a third-party outage into a
        registration outage, and the residual risk is one user with a weak password —
        not a breach.
        """
        s = get_settings()
        digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
        prefix, suffix = digest[:5], digest[5:]

        try:
            client = self._client or httpx.AsyncClient(timeout=s.hibp_timeout_seconds)
            owns_client = self._client is None
            try:
                response = await client.get(
                    _HIBP_RANGE_URL.format(prefix=prefix),
                    headers={"Add-Padding": "true"},
                )
                response.raise_for_status()
                body = response.text
            finally:
                if owns_client:
                    await client.aclose()
        except (httpx.HTTPError, OSError) as exc:
            log.warning("hibp_check_unavailable", error_type=type(exc).__name__)
            return False

        for line in body.splitlines():
            candidate, _, count = line.partition(":")
            if candidate.strip() == suffix and count.strip() not in {"", "0"}:
                return True
        return False


_policy: PasswordPolicy | None = None


def get_password_policy() -> PasswordPolicy:
    global _policy
    if _policy is None:
        _policy = PasswordPolicy()
    return _policy


async def assert_password_acceptable(password: str) -> None:
    """The full policy — composition **and** the breach screen — or a 400.

    **Added in US4 because it was missing everywhere.** `validate()` had no production
    callers at all: the Pydantic validator on `schemas/auth.py` runs `check_composition`
    only, because a field validator is synchronous and the corpus lookup is a network
    call. So composition was enforced and the breach check never ran on any request path,
    in any phase.

    That is a requirement gap, not a hardening opportunity. The clarified FR-002 says
    "≥ 8 chars with upper + lower + digit + symbol, ≤ 128, **breach-screened**", and
    `PROJECT-LOG.md` records why the last clause carries the weight: composition alone
    admits `Password123!`, which satisfies every stated rule and is one of the most
    breached passwords in existence. Until this function existed, that password was
    accepted at registration — verified by constructing a `RegisterRequest` with it.

    The composition check still runs in the Pydantic layer, so malformed input is
    rejected before any network call is made. This adds the half that needs `await`, and
    it is called from every path that accepts a new password: registration, reset
    completion, and change.

    Kept distinguishable from a composition failure by `error_code`. A user whose
    password satisfies every rule they were shown, told only "invalid password", reads it
    as a bug and retries variations of the same breached string.
    """
    result = await get_password_policy().validate(password)
    if not result.ok:
        raise ValidationFailedError(
            result.message or "That password does not meet the policy.",
            error_code=result.code or "password_policy",
        )
