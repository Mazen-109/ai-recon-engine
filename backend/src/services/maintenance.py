"""T134 — retention purge for expired sessions and spent one-time tokens; and, since
Spec 005 (T058), expired pending sign-ins and unproved second-factor enrollments.

Spec Assumptions, "Standard retention": *expired sessions and consumed one-time links
are purged on a routine schedule.* This is that job.

Run it as its own process, on a schedule:

    python -m src.services.maintenance

It connects as `recon_maint` (migration 0007), **not** as `recon_app`. The API role
cannot delete these rows and should not be able to — see the migration for the full
argument.

Three properties this module is built around:

**Deletion is keyed on when a row became useless, not on when it was made.** A session
row is purgeable once it can never authenticate again — revoked, idle-expired, or past
its absolute cap — and then only after a grace period. Keying on `issued_at` would
delete a live 29-day-old session that someone is still using.

**Rotation chains are broken before the rows are dropped.** `previous_session_id`
references `sessions.id` with no `ON DELETE`, so deleting a predecessor whose successor
still points at it raises. Nulling the back-pointer first is the whole reason this role
holds a column-scoped `UPDATE`.

**Nothing here touches `audit_entries`.** Audit retention is a year and audit rows are
immutable by trigger; a purge that could reach them would undo the guarantee SC-006
rests on. When audit retention is specified it gets its own role and its own decision
about that trigger.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, cast

import structlog
from sqlalchemy import text
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.core.config import get_settings

log = structlog.get_logger(__name__)


class MaintenanceNotConfiguredError(RuntimeError):
    """Raised when the purge is asked to run without a maintenance connection.

    Deliberately loud. A purge that silently does nothing because a URL was missing
    looks identical to a purge that found nothing to do, and the table grows for
    months before anyone notices.
    """


#: Spec 005 data model: a pending sign-in is kept a day past its expiry, long enough to
#: read in an incident, then purged. It never becomes anything after it expires.
PENDING_SIGN_IN_RETENTION_DAYS = 1


@dataclass(frozen=True, slots=True)
class PurgeResult:
    sessions_deleted: int
    tokens_deleted: int
    pending_sign_ins_deleted: int = 0
    enrollments_deleted: int = 0

    @property
    def total(self) -> int:
        return (
            self.sessions_deleted
            + self.tokens_deleted
            + self.pending_sign_ins_deleted
            + self.enrollments_deleted
        )


def maintenance_engine() -> AsyncEngine:
    url = get_settings().maintenance_database_url
    if not url:
        raise MaintenanceNotConfiguredError(
            "MAINTENANCE_DATABASE_URL is not set. The retention purge runs as "
            "`recon_maint`; it must not fall back to the application role."
        )
    # A tiny pool: this process does two statements and exits.
    return create_async_engine(url, pool_size=1, max_overflow=0, pool_pre_ping=True)


#: A session can never authenticate again once any of these is true. `expires_at` is
#: the idle window (FR-008) and `absolute_expires_at` the 30-day cap; a revoked row is
#: dead regardless of either.
_DEAD_SESSION = """
    (
        revoked_at IS NOT NULL
        OR expires_at < now()
        OR absolute_expires_at < now()
    )
"""

#: Age measured from the moment the session became useless: the **earliest** of the
#: three causes in `_DEAD_SESSION`, since a session dies the first time any of them
#: becomes true and cannot die twice.
#:
#: `LEAST`, not `GREATEST`, and all three columns, not two — both halves matter:
#:
#: * Omitting `absolute_expires_at` left a session killed by the 30-day cap while its
#:   idle `expires_at` was still in the future computing a *future* died-at, so
#:   `died_at < now() - grace` was never true and the row was dead but unpurgeable.
#: * Taking the *latest* cause instead of the earliest would hold a session revoked on
#:   day 1 until 30 days after its absolute cap — punishing the rows we most want gone,
#:   because an explicit sign-out is the clearest signal a session is finished.
#:
#: The predicate that decides death and the expression that dates it have to agree.
_SESSION_DIED_AT = (
    "LEAST(COALESCE(revoked_at, 'infinity'::timestamptz), expires_at, absolute_expires_at)"
)


async def purge_expired_sessions(session: AsyncSession, *, retention_days: int) -> int:
    """Delete dead sessions older than the grace period. Returns rows removed."""
    params = {"days": retention_days}

    # Break the rotation chain first: a successor still pointing at a predecessor
    # being deleted would raise a foreign-key violation and abort the whole purge.
    await session.execute(
        text(
            f"""
            UPDATE sessions SET previous_session_id = NULL
            WHERE previous_session_id IN (
                SELECT id FROM sessions
                WHERE {_DEAD_SESSION}
                  AND {_SESSION_DIED_AT} < now() - make_interval(days => :days)
            )
            """  # noqa: S608
        ),
        params,
    )

    # S608 is suppressed on both statements above and below: the only interpolated
    # values are the two module-level SQL fragments defined in this file. The retention
    # window is a bind parameter, as it must be.
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            text(
                f"""
                DELETE FROM sessions
                WHERE {_DEAD_SESSION}
                  AND {_SESSION_DIED_AT} < now() - make_interval(days => :days)
                """  # noqa: S608
            ),
            params,
        ),
    )
    return int(result.rowcount or 0)


async def purge_spent_tokens(session: AsyncSession, *, retention_days: int) -> int:
    """Delete consumed or expired one-time tokens past the grace period.

    Both halves matter. A consumed token is spent; an unconsumed but expired one is
    equally useless, and it is the more common row — most confirmation links are
    never clicked.
    """
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            text(
                """
                DELETE FROM one_time_tokens
                WHERE (consumed_at IS NOT NULL OR expires_at < now())
                  AND GREATEST(COALESCE(consumed_at, 'epoch'::timestamptz), expires_at)
                      < now() - make_interval(days => :days)
                """
            ),
            {"days": retention_days},
        ),
    )
    return int(result.rowcount or 0)


async def purge_expired_pending_sign_ins(session: AsyncSession, *, retention_days: int) -> int:
    """Spec 005 T058: pending sign-ins past their expiry by the grace period. Completed,
    voided and abandoned alike: none of them can be completed after it expires."""
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            text(
                "DELETE FROM pending_sign_ins"
                " WHERE expires_at < now() - make_interval(days => :days)"
            ),
            {"days": retention_days},
        ),
    )
    return int(result.rowcount or 0)


async def purge_expired_enrollments(session: AsyncSession) -> int:
    """Spec 005 T058: unproved enrollments past their expiry (FR-002). They protect nothing
    and their sealed secret has no use. `status = 'pending'` is in the predicate **and** in
    `recon_maint`'s policy on the table (migration 0016), so an active factor is out of
    this role's reach even if this line were wrong."""
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            text("DELETE FROM second_factors WHERE status = 'pending' AND expires_at < now()")
        ),
    )
    return int(result.rowcount or 0)


async def run_purge() -> PurgeResult:
    """Run one full retention pass as `recon_maint`."""
    settings = get_settings()
    engine = maintenance_engine()
    maker = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with maker() as session, session.begin():
            sessions_deleted = await purge_expired_sessions(
                session, retention_days=settings.session_retention_days
            )
            tokens_deleted = await purge_spent_tokens(
                session, retention_days=settings.one_time_token_retention_days
            )
            pending_deleted = await purge_expired_pending_sign_ins(
                session, retention_days=PENDING_SIGN_IN_RETENTION_DAYS
            )
            enrollments_deleted = await purge_expired_enrollments(session)
    finally:
        await engine.dispose()

    result = PurgeResult(
        sessions_deleted=sessions_deleted,
        tokens_deleted=tokens_deleted,
        pending_sign_ins_deleted=pending_deleted,
        enrollments_deleted=enrollments_deleted,
    )
    log.info(
        "retention_purge_completed",
        sessions_deleted=result.sessions_deleted,
        tokens_deleted=result.tokens_deleted,
        pending_sign_ins_deleted=result.pending_sign_ins_deleted,
        enrollments_deleted=result.enrollments_deleted,
        session_retention_days=settings.session_retention_days,
        token_retention_days=settings.one_time_token_retention_days,
    )
    return result


def main() -> None:  # pragma: no cover - process entrypoint
    from src.core.logging import configure_logging

    configure_logging()
    asyncio.run(run_purge())


if __name__ == "__main__":  # pragma: no cover
    main()
