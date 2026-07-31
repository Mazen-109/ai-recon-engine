"""T076 — one-time token issue and redemption (research.md R8).

Redemption is a single conditional UPDATE:

    UPDATE one_time_tokens SET consumed_at = now()
     WHERE token_hash = :h AND consumed_at IS NULL AND expires_at > now()
    RETURNING user_id

Zero rows means expired, already consumed, or never existed — the caller cannot tell
which, and two concurrent redemptions cannot both succeed. No advisory lock, no
select-then-update race.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.ids import new_id
from src.core.security import generate_token, hash_token, utcnow
from src.models.one_time_token import TokenPurpose

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedToken:
    #: Returned to the caller so it can be emailed. Never persisted in this form.
    plaintext: str
    expires_in_seconds: int


def _ttl_seconds(purpose: TokenPurpose) -> int:
    s = get_settings()
    return (
        s.email_confirmation_ttl_seconds
        if purpose is TokenPurpose.EMAIL_CONFIRMATION
        else s.password_reset_ttl_seconds
    )


class OneTimeTokenService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def issue(
        self, *, user_id: UUID, organization_id: UUID, purpose: TokenPurpose
    ) -> IssuedToken:
        """Mint a token, superseding any outstanding one of the same purpose.

        Supersession matters: without it every link ever mailed stays live, so the
        oldest leaked one still works.
        """
        await self._session.execute(
            text(
                """
                UPDATE one_time_tokens SET consumed_at = now()
                 WHERE user_id = :uid AND purpose = :purpose AND consumed_at IS NULL
                """
            ),
            {"uid": user_id, "purpose": purpose.value},
        )

        ttl = _ttl_seconds(purpose)
        plaintext = generate_token()
        await self._session.execute(
            text(
                """
                INSERT INTO one_time_tokens
                    (id, organization_id, user_id, purpose, token_hash, expires_at, created_at)
                VALUES (:id, :org, :uid, :purpose, :hash, :expires, now())
                """
            ),
            {
                "id": new_id(),
                "org": organization_id,
                "uid": user_id,
                "purpose": purpose.value,
                "hash": hash_token(plaintext),
                "expires": utcnow() + timedelta(seconds=ttl),
            },
        )
        return IssuedToken(plaintext=plaintext, expires_in_seconds=ttl)

    async def redeem(self, *, token: str, purpose: TokenPurpose) -> UUID | None:
        """Consume a token atomically. ``None`` for every failure mode.

        Returning one value for expired, consumed, and unknown is deliberate: any
        distinction here tells an attacker which tokens once existed.
        """
        result = await self._session.execute(
            text(
                """
                UPDATE one_time_tokens
                   SET consumed_at = now()
                 WHERE token_hash = :hash
                   AND purpose = :purpose
                   AND consumed_at IS NULL
                   AND expires_at > now()
                RETURNING user_id
                """
            ),
            {"hash": hash_token(token), "purpose": purpose.value},
        )
        row = result.first()
        if row is None:
            log.info("one_time_token_rejected", purpose=purpose.value)
            return None
        return UUID(str(row[0]))
