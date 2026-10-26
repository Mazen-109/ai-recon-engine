"""T115 — profile updates and password change (FR-025, FR-026).

**The password change is the interesting half, and its shape is an asymmetry.** FR-026
ends every session *except* the one performing the change. Both simplifications are
wrong in opposite directions: revoking all of them signs the user out of the tab they
are standing in, immediately after a deliberate security action, which reads as the
change having failed; revoking none leaves the stolen session the user changed their
password to evict still working.

That asymmetry has to hold in **two** places, not one. The database revocation spares the
caller's row, and the access-token revocation cache must spare its token too — so this
path revokes each other session **by id** rather than using `revoke_user_before`. The
cutoff variant is correct for a password *reset*, where nobody's session is privileged,
and wrong here: the caller's own token was issued before "now" and the cutoff would kill
it along with the rest.

**A rejected attempt is audited durably.** The router answers 401, which rolls the
request transaction back and would take the evidence with it — the failure Phase 3V found
for sign-in, throttle trips and reuse detection. US4 scenario 3 asks for exactly the
record that rollback destroys, so it is written through `durable_tenant_transaction`.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import durable_tenant_transaction
from src.core.revocation import get_revocation_cache
from src.core.security import get_password_service, utcnow
from src.models.audit_entry import AuditAction, AuditOutcome
from src.models.organization import Organization
from src.models.session import RevokedReason
from src.models.user import User
from src.services.audit import AuditService
from src.services.password_policy import assert_password_acceptable
from src.services.sessions import SessionService

log = structlog.get_logger(__name__)


class CurrentPasswordIncorrectError(Exception):
    """Raised so the router can answer 401 without deciding what to audit."""


class ProfileService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        session_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self._db = session
        self._organization_id = organization_id
        self._actor = actor_user_id
        self._session_id = session_id
        self._ip = ip_address
        self._ua = user_agent
        self._audit = AuditService(session)
        self._sessions = SessionService(session)

    async def load(self) -> tuple[User, Organization]:
        """The user and their organization. RLS scopes both to the bound tenant."""
        user = (await self._db.execute(select(User).where(User.id == self._actor))).scalar_one()
        organization = (
            await self._db.execute(
                select(Organization).where(Organization.id == self._organization_id)
            )
        ).scalar_one()
        return user, organization

    async def update(
        self, *, display_name: str | None, timezone: str | None, fields_set: set[str]
    ) -> tuple[User, Organization]:
        """Apply only the fields the request actually named.

        `fields_set` rather than "is not None", because `display_name: null` is an
        explicit clear and must be distinguishable from omission — otherwise there is no
        way to remove a display name once set.
        """
        user, organization = await self.load()

        if "display_name" in fields_set:
            user.display_name = display_name
        if "timezone" in fields_set and timezone is not None:
            user.timezone = timezone

        await self._db.flush()
        # `updated_at` carries `onupdate=now()`, resolved server-side and then marked
        # expired; reading it to render the response would lazy-load under async, which
        # is a crash rather than a slow query (the Phase 4 `MissingGreenlet` bug).
        await self._db.refresh(user)
        return user, organization

    async def change_password(self, *, current_password: str, new_password: str) -> int:
        """Verify, re-hash, and end every other session. Returns the count revoked."""
        user = (await self._db.execute(select(User).where(User.id == self._actor))).scalar_one()

        # `verify(stored_hash, password)` — the hash comes first.
        verification = await get_password_service().verify(user.password_hash, current_password)
        if not verification.ok:
            await self._audit_failure()
            raise CurrentPasswordIncorrectError

        # FR-002: the same policy as registration, composition **and** breach screen. A
        # change path with a laxer rule is a way to walk around the policy entirely.
        await assert_password_acceptable(new_password)

        now = utcnow()
        user.password_hash = await get_password_service().hash(new_password)
        user.password_changed_at = now
        await self._db.flush()

        revoked_ids = await self._sessions.revoke_all_for_user(
            user.id, RevokedReason.PASSWORD_CHANGE, except_session_id=self._session_id
        )
        # The same instant as `password_changed_at`, so refresh's comparison spares the
        # session that made the change.
        await self._sessions.restamp(self._session_id, now)

        # Access tokens are stateless, so the database change alone leaves them working
        # until they expire. Revoked **by id**, never by cutoff — see the module
        # docstring: a cutoff would also kill the caller's own token.
        cache = get_revocation_cache()
        for session_id in revoked_ids:
            await cache.revoke_session(organization_id=user.organization_id, session_id=session_id)

        await self._audit.record(
            action=AuditAction.AUTH_PASSWORD_CHANGED,
            organization_id=user.organization_id,
            actor_user_id=user.id,
            resource_type="user",
            resource_id=user.id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"sessions_revoked": len(revoked_ids)},
        )
        return len(revoked_ids)

    async def revoke_session(self, session_id: UUID) -> bool:
        """End one of the caller's own sessions (FR-027)."""
        revoked = await self._sessions.revoke_by_id(
            user_id=self._actor, session_id=session_id, reason=RevokedReason.LOGOUT
        )
        if not revoked:
            return False

        await get_revocation_cache().revoke_session(
            organization_id=self._organization_id, session_id=session_id
        )
        await self._audit.record(
            action=AuditAction.SESSION_REVOKED,
            organization_id=self._organization_id,
            actor_user_id=self._actor,
            resource_type="session",
            resource_id=session_id,
            ip_address=self._ip,
            user_agent=self._ua,
            metadata={"reason": RevokedReason.LOGOUT.value},
        )
        return True

    async def _audit_failure(self) -> None:
        """Outside the request transaction, because the 401 rolls that back."""
        async with durable_tenant_transaction(self._organization_id) as db:
            await AuditService(db).record(
                action=AuditAction.AUTH_PASSWORD_CHANGED,
                organization_id=self._organization_id,
                actor_user_id=self._actor,
                outcome=AuditOutcome.FAILURE,
                resource_type="user",
                resource_id=self._actor,
                ip_address=self._ip,
                user_agent=self._ua,
            )
