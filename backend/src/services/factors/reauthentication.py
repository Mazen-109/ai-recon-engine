"""Spec 005 T026 — the five-minute window for security changes (FR-003, D7, research R9).

An open session is not enough to change how an account is protected. A session must have
confirmed the password, and a current second factor once one is active, within the last
five minutes. The time is a column on the session row, so it expires with the session, holds
against a stolen access token (the check is server-side, per session), and needs no second
credential to store and revoke.

Signing in sets it, so a user who has just signed in is not asked again. Cancelling a
delayed recovery is exempt (FR-036): it can only keep a factor, never remove one.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_service, utcnow
from src.models.audit_entry import AuditAction
from src.models.second_factor import FactorStatus, SecondFactor
from src.models.session import Session
from src.models.user import User
from src.services.audit import AuditService
from src.services.factors.errors import (
    PasswordIncorrectError,
    ReauthenticationRequiredError,
    SecondFactorInvalidError,
)
from src.services.factors.verification import verify_code

WINDOW = timedelta(minutes=5)


async def require_recent(db: AsyncSession, session_id: UUID) -> None:
    """Raise unless `session_id` confirmed within the window."""
    at = (
        await db.execute(select(Session.reauthenticated_at).where(Session.id == session_id))
    ).scalar_one_or_none()
    if at is None or utcnow() - at > WINDOW:
        raise ReauthenticationRequiredError


async def stamp(db: AsyncSession, session_id: UUID, at: datetime | None = None) -> None:
    await db.execute(
        update(Session).where(Session.id == session_id).values(reauthenticated_at=at or utcnow())
    )


async def has_active_factor(db: AsyncSession, user_id: UUID) -> bool:
    found = (
        await db.execute(
            select(SecondFactor.id)
            .where(
                SecondFactor.user_id == user_id,
                SecondFactor.status == FactorStatus.ACTIVE.value,
            )
            .limit(1)
        )
    ).first()
    return found is not None


class ReauthenticationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        user_id: UUID,
        organization_id: UUID,
        session_id: UUID,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        self._db = session
        self._user_id = user_id
        self._organization_id = organization_id
        self._session_id = session_id
        self._ip = ip_address
        self._ua = user_agent

    async def confirm(self, *, password: str, method: str | None, code: str | None) -> None:
        user = (await self._db.execute(select(User).where(User.id == self._user_id))).scalar_one()
        verification = await get_password_service().verify(user.password_hash, password)
        if not verification.ok:
            raise PasswordIncorrectError

        factors = ["password"]
        if await has_active_factor(self._db, user.id):
            if method is None or code is None:
                raise SecondFactorInvalidError
            factors.append(
                await verify_code(
                    self._db,
                    user=user,
                    method=method,
                    code=code,
                    ip_address=self._ip,
                    user_agent=self._ua,
                )
            )

        await stamp(self._db, self._session_id)
        await AuditService(self._db).record(
            action=AuditAction.MFA_REAUTHENTICATED,
            organization_id=self._organization_id,
            actor_user_id=self._user_id,
            resource_type="session",
            resource_id=self._session_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"factors": factors},
        )
