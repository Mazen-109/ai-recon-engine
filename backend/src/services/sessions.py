"""T075 — session issue, rotation, reuse detection, and revocation (research.md R1).

The refresh token is the session record. Rotation replaces it on every use; presenting
a token that has already been rotated means either the attacker or the legitimate user
is replaying a stolen credential, and there is no way to tell which — so the entire
family is revoked and the event is audited (CR-Audit item 11).

Expiry is two independent limits and whichever bites first wins: a 30-minute idle
window measured from ``last_active_at``, and a 30-day absolute cap measured from
``issued_at`` that rotation does not extend.

Refresh also refuses a session minted before the user's last password change. Password
changes and resets revoke the other sessions explicitly; this comparison catches one that
revocation missed, such as a session created concurrently with the change.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from uuid import UUID

import structlog
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import durable_tenant_transaction
from src.core.ids import new_id
from src.core.security import generate_token, hash_token, utcnow
from src.core.session_policy import (
    absolute_expiry,
    idle_expiry,
    is_session_live,
    predates_password_change,
)
from src.models.session import RevokedReason, Session
from src.models.user import User

log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedSession:
    session: Session
    #: Plaintext refresh token — set as an HttpOnly cookie, never persisted or logged.
    refresh_token: str


def build_refresh_token(organization_id: UUID) -> str:
    """A refresh token that carries the organization it belongs to.

    Shaped ``<organization_id>.<secret>``. The reason is an ordering constraint, not
    convenience: refresh must work when the access token has already expired, and
    ``sessions`` is deliberately unreadable by the pre-authentication role (research.md
    R2), so there is nothing else to resolve a tenant context from before the row can be
    read. Without the prefix, RLS correctly returns zero rows and every refresh fails.

    The prefix is not a secret — the same identifier already travels in the ``org`` claim
    of every access token — and it is not the credential: the secret half is 256 bits of
    randomness, and the stored digest covers the whole string, so editing the prefix
    invalidates the token rather than redirecting it at another tenant.
    """
    return f"{organization_id}.{generate_token()}"


def organization_from_refresh_token(token: str) -> UUID | None:
    """Read the tenant hint back out. ``None`` for anything malformed."""
    prefix, separator, _ = token.partition(".")
    if not separator:
        return None
    try:
        return UUID(prefix)
    except ValueError:
        return None


class ReuseDetectedError(Exception):
    """A rotated refresh token was presented again. The family is already revoked."""

    def __init__(self, user_id: UUID, organization_id: UUID, revoked: int) -> None:
        super().__init__("refresh token reuse detected")
        self.user_id = user_id
        self.organization_id = organization_id
        self.revoked = revoked


class SessionService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def issue(
        self,
        *,
        user_id: UUID,
        organization_id: UUID,
        user_agent: str | None = None,
        ip_address: str | None = None,
        auth_factors: list[str] | None = None,
        family_id: UUID | None = None,
        previous_session_id: UUID | None = None,
        issued_at_override: datetime | None = None,
    ) -> IssuedSession:
        token = build_refresh_token(organization_id)
        now = utcnow()
        # A rotated session inherits the original issue time so the absolute cap is
        # not reset by refreshing — otherwise there is no cap at all.
        issued_at = issued_at_override or now

        row = Session(
            id=new_id(),
            organization_id=organization_id,
            user_id=user_id,
            refresh_token_hash=hash_token(token),
            family_id=family_id or new_id(),
            previous_session_id=previous_session_id,
            auth_factors=auth_factors or ["password"],
            issued_at=issued_at,
            last_active_at=now,
            expires_at=idle_expiry(now),
            absolute_expires_at=absolute_expiry(issued_at),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self._db.add(row)
        await self._db.flush()
        return IssuedSession(session=row, refresh_token=token)

    async def find_live(self, refresh_token: str) -> Session | None:
        """Resolve a presented token to a session that is unrevoked, unexpired, and not
        older than the user's last password change."""
        row = await self._by_hash(refresh_token)
        if row is None or row.is_revoked:
            return None
        if not is_session_live(last_active_at=row.last_active_at, issued_at=row.issued_at):
            await self.revoke(row, RevokedReason.EXPIRED)
            return None
        if await self._predates_password_change(row):
            await self.revoke(row, RevokedReason.PASSWORD_CHANGE)
            return None
        return row

    async def rotate(
        self, *, refresh_token: str, user_agent: str | None = None, ip_address: str | None = None
    ) -> IssuedSession:
        """Exchange a refresh token for its successor.

        Raises :class:`ReuseDetectedError` when the presented token was already rotated.
        """
        row = await self._by_hash(refresh_token)
        if row is None:
            raise LookupError("unknown refresh token")

        if row.is_revoked:
            # Already rotated or revoked, yet presented again. If the family still has
            # live members this is a replay of a stolen credential.
            #
            # Committed in its own transaction: the caller raises 401, which would roll
            # the request back and *un-revoke* the family — leaving the stolen token
            # working and no record that anything happened.
            async with durable_tenant_transaction(row.organization_id) as db:
                revoked = await SessionService(db)._revoke_family(
                    row.family_id, RevokedReason.REUSE_DETECTED
                )
            log.warning(
                "refresh_token_reuse_detected",
                family_id=str(row.family_id),
                sessions_revoked=revoked,
            )
            raise ReuseDetectedError(row.user_id, row.organization_id, revoked)

        if not is_session_live(last_active_at=row.last_active_at, issued_at=row.issued_at):
            await self.revoke(row, RevokedReason.EXPIRED)
            raise LookupError("session expired")

        if await self._predates_password_change(row):
            await self.revoke(row, RevokedReason.PASSWORD_CHANGE)
            raise LookupError("session predates the password change")

        await self.revoke(row, RevokedReason.ROTATED)
        return await self.issue(
            user_id=row.user_id,
            organization_id=row.organization_id,
            user_agent=user_agent or row.user_agent,
            ip_address=ip_address or row.ip_address,
            auth_factors=list(row.auth_factors),
            family_id=row.family_id,
            previous_session_id=row.id,
            issued_at_override=row.issued_at,
        )

    async def revoke(self, row: Session, reason: RevokedReason) -> None:
        row.revoked_at = utcnow()
        row.revoked_reason = reason
        await self._db.flush()

    async def restamp(self, session_id: UUID, at: datetime) -> None:
        """Move one session's activity stamp, and its idle deadline with it, to ``at``.

        For the password change only: the caller's session survives the change (FR-026),
        and stamping it with the same instant as ``password_changed_at`` is what keeps
        ``predates_password_change`` from refusing it at the next refresh.
        """
        await self._db.execute(
            update(Session)
            .where(Session.id == session_id)
            .values(last_active_at=at, expires_at=idle_expiry(at))
        )
        await self._db.flush()

    async def list_active_for_user(self, user_id: UUID) -> list[Session]:
        """T116 — live sessions for one user, most recently active first (FR-027).

        Filters on `is_session_live` in Python as well as on `revoked_at IS NULL` in SQL.
        The two are not redundant: a session that has passed its idle window is still
        `revoked_at IS NULL` until something touches it, so a SQL-only filter would list
        sessions the refresh path would immediately reject. Showing a user a device they
        cannot actually still be signed in on invites them to "end" a session that ended
        by itself an hour ago.
        """
        rows = (
            (
                await self._db.execute(
                    select(Session)
                    .where(Session.user_id == user_id, Session.revoked_at.is_(None))
                    .order_by(Session.last_active_at.desc(), Session.id.desc())
                )
            )
            .scalars()
            .all()
        )
        return [
            row
            for row in rows
            if is_session_live(last_active_at=row.last_active_at, issued_at=row.issued_at)
        ]

    async def revoke_by_id(self, *, user_id: UUID, session_id: UUID, reason: RevokedReason) -> bool:
        """Revoke one session **belonging to this user**, reporting whether it did.

        The `user_id` predicate is in the `WHERE` clause rather than checked after a
        lookup, so there is no window in which the row is loaded and acted on before
        ownership is established. RLS confines this to the caller's organization; it does
        **not** confine it to the caller, because a tenant may hold many users — so this
        predicate is the only thing standing between two colleagues once Spec 011 lands.

        The boolean is what lets the router answer 404 for "not yours" and "not there"
        identically (FR-012). Loading the row first and branching would make the two
        distinguishable by timing even when the status code matched.
        """
        result = cast(
            "CursorResult[Any]",
            await self._db.execute(
                update(Session)
                .where(
                    Session.id == session_id,
                    Session.user_id == user_id,
                    Session.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow(), revoked_reason=reason)
            ),
        )
        await self._db.flush()
        return bool(result.rowcount)

    async def revoke_all_for_user(
        self, user_id: UUID, reason: RevokedReason, *, except_session_id: UUID | None = None
    ) -> list[UUID]:
        """Revoke every live session and return the ids that were revoked.

        Returning the ids rather than a count is what lets the caller kill the matching
        *access* tokens by session id. The alternative — comparing each token's ``iat``
        against a cutoff — is only accurate to one second, because that is the
        resolution JWT ``iat`` is defined at, so a token minted in the same second as
        the password change slips through. Rare in production, trivially reproducible in
        a test, and a session surviving the password change meant to end it.

        ``except_session_id`` is what FR-026 needs: a password *change* ends every other
        session but spares the one performing it, because signing the user out of the tab
        they are standing in — immediately after a security action they took deliberately
        — reads as the change having gone wrong. A password *reset* passes nothing and
        revokes everything, which is correct there: whoever is resetting may not be the
        person holding the live sessions.
        """
        stmt = (
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=utcnow(), revoked_reason=reason)
            .returning(Session.id)
        )
        if except_session_id is not None:
            stmt = stmt.where(Session.id != except_session_id)

        rows = (await self._db.execute(stmt)).scalars().all()
        await self._db.flush()
        return list(rows)

    async def _revoke_family(self, family_id: UUID, reason: RevokedReason) -> int:
        result = cast(
            "CursorResult[Any]",
            await self._db.execute(
                update(Session)
                .where(Session.family_id == family_id, Session.revoked_at.is_(None))
                .values(revoked_at=utcnow(), revoked_reason=reason)
            ),
        )
        await self._db.flush()
        return int(result.rowcount or 0)

    async def _predates_password_change(self, row: Session) -> bool:
        changed_at = (
            await self._db.execute(select(User.password_changed_at).where(User.id == row.user_id))
        ).scalar_one()
        return predates_password_change(
            last_active_at=row.last_active_at, password_changed_at=changed_at
        )

    async def _by_hash(self, refresh_token: str) -> Session | None:
        stmt = select(Session).where(Session.refresh_token_hash == hash_token(refresh_token))
        return (await self._db.execute(stmt)).scalar_one_or_none()


#: Ordered longest-match-first: "Edg" must be tested before "Chrome" and "Chrome" before
#: "Safari", because each of those user agents contains the tokens of the ones after it.
_BROWSERS: tuple[tuple[str, str], ...] = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)

_PLATFORMS: tuple[tuple[str, str], ...] = (
    ("Windows NT", "Windows"),
    ("Android", "Android"),  # before Linux — every Android UA also says Linux
    ("iPhone", "iOS"),
    ("iPad", "iPadOS"),
    ("Mac OS X", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def describe_device(user_agent: str | None) -> str | None:
    """T116 — "Firefox on macOS" from a user-agent string, or ``None``.

    Substring matching against a short table rather than a parsing library. Two reasons,
    and neither is that parsing is hard:

    * The string is **attacker-controlled** — it is whatever the client sent — and it is
      rendered in the user's settings page. Extracting from a fixed vocabulary means the
      output is drawn from this file's own constants, never echoed from the input, so
      there is nothing to escape and no version string to inject through.
    * The purpose is recognition, not analytics. The user is answering "is that me?"
      about a device they own, and "Chrome on Windows" settles it. A precise version does
      not help them and would age into noise.

    Returns ``None`` rather than "Unknown" when nothing matches: the contract types the
    field nullable, and the UI can then say something honest about not knowing instead of
    presenting a guess as a fact.
    """
    if not user_agent:
        return None

    browser = next((name for token, name in _BROWSERS if token in user_agent), None)
    platform = next((name for token, name in _PLATFORMS if token in user_agent), None)

    if browser and platform:
        return f"{browser} on {platform}"
    return browser or platform
