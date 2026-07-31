"""T021 / T022 / T023 — password hashing, token material, and timing equalization.

Everything in this module is a security primitive. Three properties are load-bearing
and each is easy to lose in a refactor:

1. Argon2id parameters live in configuration and rehash transparently when they change.
2. Tokens are stored as SHA-256 digests, never in plaintext, so a database read does
   not yield working credentials.
3. Verifying a password for a user that does not exist costs the same as verifying one
   for a user that does. Constant-shape responses with variable timing still leak.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import jwt
import structlog
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from src.core.config import get_settings

log = structlog.get_logger(__name__)

_TOKEN_BYTES: Final = 32  # 256 bits
_JWT_ALGORITHM: Final = "HS256"


# ── Argon2id ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class VerificationResult:
    ok: bool
    #: Present when the stored hash used older parameters and should be replaced.
    rehashed: str | None = None


class PasswordHashService:
    """Argon2id hashing with transparent rehash-on-login."""

    def __init__(self) -> None:
        s = get_settings()
        self._hasher = PasswordHasher(
            time_cost=s.argon2_time_cost,
            memory_cost=s.argon2_memory_cost_kib,
            parallelism=s.argon2_parallelism,
            hash_len=32,
            salt_len=16,
        )
        # 64 MiB per verification multiplied by unbounded concurrency is a
        # self-inflicted denial of service. The semaphore bounds it.
        self._semaphore = asyncio.Semaphore(s.argon2_max_concurrent)
        # Verifying against this when the user does not exist keeps the "unknown
        # address" path the same cost as the "wrong password" path (research.md R4).
        self._dummy_hash = self._hasher.hash("timing-equalization-placeholder")

    async def hash(self, password: str) -> str:
        async with self._semaphore:
            return await asyncio.to_thread(self._hasher.hash, password)

    async def verify(self, stored_hash: str, password: str) -> VerificationResult:
        async with self._semaphore:
            try:
                await asyncio.to_thread(self._hasher.verify, stored_hash, password)
            except (VerifyMismatchError, VerificationError, InvalidHashError):
                return VerificationResult(ok=False)

            if self._hasher.check_needs_rehash(stored_hash):
                new_hash = await asyncio.to_thread(self._hasher.hash, password)
                return VerificationResult(ok=True, rehashed=new_hash)
            return VerificationResult(ok=True)

    async def verify_dummy(self, password: str) -> None:
        """T023 — burn an equivalent amount of work for a user that does not exist.

        Without this, an unregistered address returns measurably faster than a
        registered one with a wrong password, which is a account-enumeration oracle
        even when the response bodies are identical (FR-006).
        """
        async with self._semaphore:
            with suppress(VerifyMismatchError, VerificationError, InvalidHashError):
                await asyncio.to_thread(self._hasher.verify, self._dummy_hash, password)


_password_service: PasswordHashService | None = None


def get_password_service() -> PasswordHashService:
    global _password_service
    if _password_service is None:
        _password_service = PasswordHashService()
    return _password_service


# ── Opaque tokens (refresh tokens, one-time tokens) ───────────────────────────


def generate_token() -> str:
    """A 256-bit URL-safe random token. Returned to the user exactly once."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def hash_token(token: str) -> bytes:
    """Digest for storage. The plaintext token exists only in the user's hands."""
    return hashlib.sha256(token.encode("utf-8")).digest()


def tokens_equal(a: bytes, b: bytes) -> bool:
    """Constant-time comparison — never use ``==`` on secret material."""
    return hmac.compare_digest(a, b)


# ── Expiry with clock-skew leeway ─────────────────────────────────────────────


def utcnow() -> datetime:
    return datetime.now(UTC)


def is_expired(expires_at: datetime, *, leeway_seconds: int | None = None) -> bool:
    """Expiry check with a bounded tolerance for clock disagreement.

    Spec Edge Cases: clock skew must not make a valid token appear expired. The
    leeway is deliberately small and configurable — large enough to absorb ordinary
    drift between a client and the server, small enough that it does not meaningfully
    extend the life of a password-reset link.
    """
    leeway = (
        get_settings().token_clock_skew_leeway_seconds if leeway_seconds is None else leeway_seconds
    )
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return utcnow() > expires_at + timedelta(seconds=leeway)


def is_not_yet_valid(not_before: datetime, *, leeway_seconds: int | None = None) -> bool:
    leeway = (
        get_settings().token_clock_skew_leeway_seconds if leeway_seconds is None else leeway_seconds
    )
    if not_before.tzinfo is None:
        not_before = not_before.replace(tzinfo=UTC)
    return utcnow() < not_before - timedelta(seconds=leeway)


# ── Access tokens (short-lived, stateless) ────────────────────────────────────


class AccessTokenError(Exception):
    """Raised when an access token is absent, malformed, expired, or forged."""


def issue_access_token(
    *, user_id: str, organization_id: str, session_id: str, auth_factors: list[str]
) -> tuple[str, int]:
    """Mint a short-lived access token. Returns ``(token, expires_in_seconds)``.

    Deliberately stateless and short-lived: revocation is enforced on the refresh
    token, and a 15-minute lifetime bounds how long a revoked session keeps working
    (research.md R1). ``auth_factors`` is carried so a second factor can be
    represented later without changing the token shape (FR-035).
    """
    s = get_settings()
    now = utcnow()
    ttl = s.access_token_ttl_seconds
    payload: dict[str, Any] = {
        "sub": user_id,
        "org": organization_id,
        "sid": session_id,
        "amr": auth_factors,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
    }
    token = jwt.encode(payload, s.secret_key.get_secret_value(), algorithm=_JWT_ALGORITHM)
    return token, ttl


def decode_access_token(token: str) -> dict[str, Any]:
    s = get_settings()
    try:
        decoded: dict[str, Any] = jwt.decode(
            token,
            s.secret_key.get_secret_value(),
            algorithms=[_JWT_ALGORITHM],
            leeway=s.token_clock_skew_leeway_seconds,
            options={"require": ["exp", "iat", "sub", "org", "sid"]},
        )
        return decoded
    except jwt.PyJWTError as exc:
        raise AccessTokenError(str(exc)) from exc
