"""T073 — registration (FR-001, FR-013, FR-006).

Two properties shape this module:

* **Atomic.** The organization and its owner are inserted in one transaction using the
  deferred circular FK. A partial success would leave an ownerless organization that
  is invisible to every tenant-scoped query.
* **Silent about existing addresses.** Registering a known address produces the same
  response as registering a new one, and notifies the genuine owner instead. Anything
  else makes this endpoint an account-enumeration oracle (FR-006).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ids import new_id
from src.core.security import get_password_service
from src.models.audit_entry import AuditAction
from src.models.one_time_token import TokenPurpose
from src.models.organization import Organization
from src.models.user import User, UserStatus, normalize_email
from src.services.audit import AuditService
from src.services.tokens import OneTimeTokenService

log = structlog.get_logger(__name__)

_SLUG_STRIP = re.compile(r"[^a-z0-9-]+")
_RESERVED_SLUGS = frozenset({"admin", "api", "www", "app", "support", "help", "status"})


def _slugify(value: str) -> str:
    base = _SLUG_STRIP.sub("-", value.lower()).strip("-") or "org"
    if base in _RESERVED_SLUGS:
        base = f"{base}-org"
    return base[:80]


@dataclass(frozen=True, slots=True)
class RegistrationOutcome:
    #: Returned so the caller can email it. Never persisted in this form.
    confirmation_token: str
    email: str
    display_name: str | None = None


class RegistrationService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session
        self._audit = AuditService(session)
        self._tokens = OneTimeTokenService(session)

    async def register(
        self,
        *,
        email: str,
        password: str,
        organization_id: UUID,
        display_name: str | None = None,
        organization_name: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RegistrationOutcome:
        """Create the organization and its owner in one transaction.

        ``organization_id`` is supplied by the caller rather than generated here because
        the tenant context has to be bound *before* the first insert — ``WITH CHECK`` on
        a FORCE-RLS table applies to inserts, so a session with no context cannot write
        the very row that would give it one. The caller binds the id, then passes it in,
        and every insert below satisfies its policy.

        The duplicate-address check happens in the router on the pre-authentication role
        (``services/preauth``): under this session's context an existing address in
        *another* organization is invisible, so checking here would wrongly conclude the
        address is free and fail on the unique index instead.
        """
        normalized = normalize_email(email)
        user_id = new_id()
        org_id = organization_id
        local_part = normalized.partition("@")[0]

        # The suffix comes from the id's random tail. Its first eight hex digits are the
        # high bits of a UUIDv7's millisecond timestamp and change only about once a
        # minute, so two organizations given the same name inside that minute collided on
        # `organizations_slug_key` and the second registration was a 500.
        organization = Organization(
            id=org_id,
            name=organization_name or local_part,
            slug=f"{_slugify(organization_name or local_part)}-{org_id.hex[-12:]}",
            owner_user_id=user_id,
        )
        user = User(
            id=user_id,
            organization_id=org_id,
            email=email.strip(),
            email_normalized=normalized,
            password_hash=await get_password_service().hash(password),
            status=UserStatus.PENDING_CONFIRMATION,
            display_name=display_name,
        )
        # Both added before the flush so the deferred constraint resolves at commit.
        self._db.add(organization)
        self._db.add(user)
        await self._db.flush()

        issued = await self._tokens.issue(
            user_id=user_id, organization_id=org_id, purpose=TokenPurpose.EMAIL_CONFIRMATION
        )
        await self._audit.record(
            action=AuditAction.USER_REGISTERED,
            organization_id=org_id,
            actor_user_id=user_id,
            resource_type="user",
            resource_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"organization_slug": organization.slug},
        )
        return RegistrationOutcome(
            confirmation_token=issued.plaintext,
            email=user.email,
            display_name=display_name,
        )

    async def confirm_email(
        self, *, token: str, ip_address: str | None = None, user_agent: str | None = None
    ) -> User | None:
        user_id = await self._tokens.redeem(token=token, purpose=TokenPurpose.EMAIL_CONFIRMATION)
        if user_id is None:
            return None

        user = (await self._db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user is None:  # pragma: no cover - implies a deleted user with a live token
            return None

        from src.core.security import utcnow

        user.status = UserStatus.ACTIVE
        user.email_confirmed_at = utcnow()
        await self._db.flush()

        await self._audit.record(
            action=AuditAction.USER_EMAIL_CONFIRMED,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return user

    async def issue_confirmation(self, *, email: str) -> tuple[User, str] | None:
        """Resend. ``None`` for unknown or already-confirmed addresses."""
        normalized = normalize_email(email)
        user = (
            await self._db.execute(select(User).where(User.email_normalized == normalized))
        ).scalar_one_or_none()
        if user is None or user.status is not UserStatus.PENDING_CONFIRMATION:
            return None

        issued = await self._tokens.issue(
            user_id=user.id,
            organization_id=user.organization_id,
            purpose=TokenPurpose.EMAIL_CONFIRMATION,
        )
        return user, issued.plaintext
