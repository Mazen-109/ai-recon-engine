"""Password reset completion (FR-011, FR-009).

Completing a reset ends every existing session. Every live session is revoked
explicitly, and the revocation cache kills its already-issued *access* tokens
immediately rather than leaving them live for up to fifteen minutes (see
`core/revocation.py`). Behind that, refresh compares each session against
`password_changed_at` (`SessionService`), so a session the bulk revocation missed, such
as one created concurrently with the reset, still cannot refresh.
"""

from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.revocation import get_revocation_cache
from src.core.security import get_password_service, utcnow
from src.models.audit_entry import AuditAction
from src.models.one_time_token import TokenPurpose
from src.models.session import RevokedReason
from src.models.user import User, normalize_email
from src.services.audit import AuditService
from src.services.sessions import SessionService
from src.services.tokens import OneTimeTokenService

log = structlog.get_logger(__name__)


class PasswordResetService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session
        self._audit = AuditService(session)
        self._tokens = OneTimeTokenService(session)
        self._sessions = SessionService(session)

    async def request(
        self, *, email: str, ip_address: str | None = None, user_agent: str | None = None
    ) -> tuple[User, str] | None:
        """``None`` for an unknown address — the caller still returns 202 (FR-006)."""
        user = (
            await self._db.execute(
                select(User).where(User.email_normalized == normalize_email(email))
            )
        ).scalar_one_or_none()
        if user is None:
            return None

        issued = await self._tokens.issue(
            user_id=user.id,
            organization_id=user.organization_id,
            purpose=TokenPurpose.PASSWORD_RESET,
        )
        await self._audit.record(
            action=AuditAction.AUTH_PASSWORD_RESET_REQUESTED,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return user, issued.plaintext

    async def complete(
        self,
        *,
        token: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> User | None:
        user_id = await self._tokens.redeem(token=token, purpose=TokenPurpose.PASSWORD_RESET)
        if user_id is None:
            return None

        user = (await self._db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:  # pragma: no cover
            return None

        now = utcnow()
        user.password_hash = await get_password_service().hash(new_password)
        user.password_changed_at = now
        await self._db.flush()

        revoked_ids = await self._sessions.revoke_all_for_user(
            user.id, RevokedReason.PASSWORD_CHANGE
        )
        revoked = len(revoked_ids)

        # Access tokens are stateless, so the database change alone would leave them
        # working until they expire. FR-009 says "immediately", so two things happen:
        cache = get_revocation_cache()
        # 1. an explicit entry per session, which is exact regardless of clock
        #    resolution — a token issued in the same second as this change is still
        #    caught, which a timestamp cutoff alone cannot manage;
        for session_id in revoked_ids:
            await cache.revoke_session(organization_id=user.organization_id, session_id=session_id)
        # 2. the cutoff as well, which catches any session created concurrently with
        #    this transaction and therefore absent from the list above.
        await cache.revoke_user_before(
            organization_id=user.organization_id,
            user_id=user.id,
            issued_before=int(now.timestamp()),
        )

        for action in (
            AuditAction.AUTH_PASSWORD_RESET_COMPLETED,
            AuditAction.AUTH_PASSWORD_CHANGED,
        ):
            await self._audit.record(
                action=action,
                organization_id=user.organization_id,
                actor_user_id=user.id,
                resource_type="user",
                resource_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"sessions_revoked": revoked},
            )
        return user
