"""T014 / T019 — database engines, session factories, and the RLS startup assertion.

Two engines exist deliberately (research.md R2):

* ``engine``      — role ``recon_app``. Subject to row-level security. Everything
                    that touches tenant data goes through it.
* ``auth_engine`` — role ``recon_auth``. Narrow pre-authentication reads only.

Sign-in must find a user by email address before any organization context exists, so
it cannot run under a tenant policy. Splitting the role is the answer; granting
``BYPASSRLS`` to the application role would be a broad, permanent privilege solving a
narrow, temporary need.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from src.core.config import get_settings

log = structlog.get_logger(__name__)

#: Every table owned by an organization. The startup assertion below refuses to serve
#: traffic unless each of these has RLS *enabled and forced*.
#:
#: **This list fails open, so it is checked against the schema rather than trusted.**
#: ``assert_row_level_security()`` inspects only the tables named here: one that is
#: missing produces no problem to report, which at startup is indistinguishable from one
#: that is protected. ``tests/security/test_cross_tenant.py`` therefore derives the
#: expected set from ``pg_attribute`` — every table carrying an ``organization_id`` must
#: appear below — so the next tenant table is covered whether or not anyone remembers to
#: edit this tuple.
TENANT_TABLES: Final[tuple[str, ...]] = (
    # Spec 001 — foundation
    "organizations",
    "users",
    "projects",
    "sessions",
    "one_time_tokens",
    "audit_entries",
    # Spec 003 — target management (migration 0008, T018)
    "targets",
    "target_attestations",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
    "verification_challenges",
    "verification_attempts",
    "derived_targets",
    # Spec 004 — the scan engine (migration 0013, T012)
    "scans",
    "scan_transitions",
    "scan_attempts",
    "outbox_instructions",
    # Spec 004 — account emails (migration 0014, T080)
    "outbound_messages",
    # Spec 005 — second factors (migration 0016, T016)
    "second_factors",
    "recovery_codes",
    "pending_sign_ins",
    "recovery_requests",
    # Spec 006 — HexStrike execution backend (migration 0017)
    "observations",
    "evidence_blobs",
    "generated_artifacts",
    "bridge_configs",
    # Spec 007 — the local MCP gateway (migration 0021)
    "mcp_access_tokens",
)

#: Transaction-local GUC compared against ``organization_id`` by every RLS policy.
ORG_CONTEXT_KEY: Final = "app.current_org_id"


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


_engine: AsyncEngine | None = None
_auth_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_auth_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        s = get_settings()
        _engine = create_async_engine(
            s.database_url,
            pool_size=s.db_pool_size,
            max_overflow=s.db_max_overflow,
            pool_pre_ping=True,
            echo=False,
        )
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_auth_engine() -> AsyncEngine:
    global _auth_engine, _auth_sessionmaker
    if _auth_engine is None:
        s = get_settings()
        _auth_engine = create_async_engine(
            s.auth_database_url,
            pool_size=5,
            max_overflow=2,
            pool_pre_ping=True,
            echo=False,
        )
        _auth_sessionmaker = async_sessionmaker(_auth_engine, expire_on_commit=False)
    return _auth_engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


def get_auth_sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_auth_engine()
    assert _auth_sessionmaker is not None
    return _auth_sessionmaker


async def set_org_context(session: AsyncSession, organization_id: UUID) -> None:
    """Bind the tenant context for the remainder of the current transaction.

    Uses ``set_config(..., is_local => true)``, which is ``SET LOCAL`` with bind
    parameters. Two details carry the entire isolation guarantee:

    * ``is_local => true`` scopes the setting to the transaction. A plain ``SET``
      would persist on the pooled connection and leak this tenant's context into the
      next request served by that connection — precisely the bug RLS was added to
      catch.
    * ``set_config`` accepts a bind parameter; bare ``SET`` does not, so building the
      statement by string interpolation would be the only alternative.
    """
    await session.execute(
        text("SELECT set_config(:key, :value, true)"),
        {"key": ORG_CONTEXT_KEY, "value": str(organization_id)},
    )


async def current_org_context(session: AsyncSession) -> str | None:
    """Read back the bound tenant context. Used by the pool-isolation test (T048)."""
    result = await session.execute(
        text("SELECT current_setting(:key, true)"), {"key": ORG_CONTEXT_KEY}
    )
    value = result.scalar_one_or_none()
    return value or None


class RowLevelSecurityError(RuntimeError):
    """Raised when a tenant table is not protected by forced row-level security."""


async def assert_row_level_security(engine: AsyncEngine | None = None) -> None:
    """T019 — refuse to serve traffic unless RLS is enabled *and forced* everywhere.

    ``FORCE`` matters: without it the policy does not apply to the table owner, so a
    migration that happens to run as owner would quietly bypass isolation. Asserting
    at startup converts a silent misconfiguration into a loud failure, and stops the
    cross-tenant suite from passing for the wrong reason.
    """
    eng = engine or get_engine()
    async with eng.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT c.relname,
                           c.relrowsecurity,
                           c.relforcerowsecurity
                      FROM pg_class c
                      JOIN pg_namespace n ON n.oid = c.relnamespace
                     WHERE n.nspname = 'public'
                       AND c.relname = ANY(:tables)
                    """
                ),
                {"tables": list(TENANT_TABLES)},
            )
        ).all()

    seen = {r[0]: (r[1], r[2]) for r in rows}
    problems: list[str] = []

    for table in TENANT_TABLES:
        state = seen.get(table)
        if state is None:
            problems.append(f"{table}: table missing")
            continue
        enabled, forced = state
        if not enabled:
            problems.append(f"{table}: row-level security not enabled")
        elif not forced:
            problems.append(f"{table}: row-level security not FORCED")

    if problems:
        raise RowLevelSecurityError(
            "Tenant isolation is not enforced at the database level: " + "; ".join(problems)
        )

    log.info("rls_assertion_passed", tables=len(TENANT_TABLES))


def forget_engines() -> None:
    """Drop references to engines without closing them — for a freshly forked process.

    A forked child shares the parent's sockets; closing them from the child would close
    the parent's connections too. Forgetting them lets the child build its own on first
    use, on its own event loop (`src/workers/app.py`).
    """
    global _engine, _auth_engine, _sessionmaker, _auth_sessionmaker
    _engine = _auth_engine = None
    _sessionmaker = _auth_sessionmaker = None


async def dispose_engines() -> None:
    global _engine, _auth_engine, _sessionmaker, _auth_sessionmaker
    if _engine is not None:
        await _engine.dispose()
    if _auth_engine is not None:
        await _auth_engine.dispose()
    _engine = _auth_engine = None
    _sessionmaker = _auth_sessionmaker = None


async def auth_session() -> AsyncIterator[AsyncSession]:
    """Session on the narrowly-privileged pre-authentication role."""
    maker = get_auth_sessionmaker()
    async with maker() as session:
        yield session


@asynccontextmanager
async def durable_tenant_transaction(organization_id: UUID) -> AsyncIterator[AsyncSession]:
    """A tenant-scoped transaction that commits independently of the request.

    **Why this exists.** research.md R5 writes audit entries in the same transaction as
    the action they describe, so a rolled-back action leaves no misleading record. That
    is right for *successful* actions and exactly wrong for failed ones: a rejected
    sign-in, a tripped throttle, and a detected token replay all end with the handler
    raising, which rolls the request transaction back — taking the evidence with it. The
    three records an incident responder reaches for first would be the three that are
    never written.

    So failure-path records get their own short transaction that commits on its own. The
    tenant context is still bound, so RLS applies exactly as elsewhere; the only thing
    that differs is the commit boundary.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        yield session
