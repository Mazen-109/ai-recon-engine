"""Spec 007 — the MCP access token's cryptographic primitives.

An MCP client (e.g. Claude Desktop) cannot run the browser refresh-cookie flow, so it
authenticates with a presentable secret. These are the pieces every later step rests on:

* `generate_token_secret` mints a high-entropy secret with a fixed, human-recognisable
  marker so a leaked string is identifiable as an MCP token (and greppable in logs that
  should never have held it).
* `hash_token` is what the database stores — a **keyed** digest (``sealing.mcp_token_digest``),
  so a read of `mcp_access_tokens` alone cannot confirm a stolen secret against its row.
  The column is unique, so a presented secret resolves to at most one token.
* `token_prefix` is the non-secret head shown in listings so a user can tell their tokens
  apart without the secret ever being stored or shown again after issuance.

Issuing, authenticating and revoking tokens (the DB-and-audit operations) build on these
and arrive with the user stories that own their authz and tenancy tests — the gate is the
whole point, so those are written test-first against the database, not here.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import sealing
from src.core.ids import new_id
from src.models.audit_entry import AuditAction
from src.models.mcp_token import MCPAccessToken
from src.services.audit import AuditService

#: Default lifetime of an issued token (FR-005 — expiry is mandatory, not optional). A
#: standing MCP session wants a long-lived credential; 90 days balances that against the
#: blast radius of a leak, and the user can revoke sooner or issue a shorter one.
DEFAULT_TTL = timedelta(days=90)
#: The resource type recorded on every MCP-token audit entry.
_RESOURCE_TYPE = "mcp_access_token"

#: Bytes of entropy behind the secret, before URL-safe encoding. 32 bytes = 256 bits.
TOKEN_BYTE_LENGTH = 32

#: Marks the string as an MCP token wherever it surfaces. Not a secret and not security-
#: bearing — purely so a leaked or mislogged value is recognisable for what it is.
TOKEN_MARKER = "mcp_"  # noqa: S105 — an identifying marker, not a secret or a password

#: Characters of the secret kept as the non-secret `token_prefix`. Long enough to tell a
#: handful of tokens apart, short enough to reveal no useful fraction of a 256-bit secret.
PREFIX_LENGTH = 12


def generate_token_secret() -> str:
    """Mint a new token secret. Shown to the user exactly once, then only ever hashed."""
    return TOKEN_MARKER + secrets.token_urlsafe(TOKEN_BYTE_LENGTH)


def hash_token(secret: str) -> str:
    """The keyed digest stored in `mcp_access_tokens.token_hash`. Deterministic, so a
    presented secret is verified by hashing it and matching the unique column."""
    return sealing.mcp_token_digest(secret)


def token_prefix(secret: str) -> str:
    """The non-secret head of the secret, for listings."""
    return secret[:PREFIX_LENGTH]


@dataclass(frozen=True, slots=True)
class AuthenticatedToken:
    """The identity a presented secret resolves to. The server turns this into the session's
    `MCPPrincipal`; it is never built from anything the client sends."""

    token_id: UUID
    organization_id: UUID
    user_id: UUID


async def authenticate(
    session: AsyncSession, presented: str, *, now: datetime | None = None
) -> AuthenticatedToken | None:
    """Resolve a presented token secret to its identity, or `None` if it authenticates nothing.

    **Runs before any organization context exists**, so the caller must pass a session on the
    pre-authentication role (`db.auth_session`): migration `0022` grants that role a column-
    scoped SELECT and a pre-auth read policy on `mcp_access_tokens`, exactly as `0003`/`0004`
    do for sign-in against `users`. Lookup is by the unique keyed hash of the secret — a read
    of the table cannot test a guess — and a revoked or expired token resolves to nothing
    (fail-closed: unknown, revoked and expired are one answer to the client).

    This performs no write. Recording `mcp.session.authenticated` and touching `last_used_at`
    happen afterwards under the resolved tenant's own context, where the audit belongs.
    """
    now = now or datetime.now(UTC)
    # Select only the columns migration 0022 grants `recon_auth` — selecting the whole ORM
    # entity (`select(MCPAccessToken)`) reads every column, and the pre-auth role has SELECT
    # on just these six, so the mapped read raised "permission denied for table
    # mcp_access_tokens" and every token login 500'd. The `where` on `token_hash` is covered
    # by the same grant. Keep this list a subset of 0022's grant.
    row = (
        await session.execute(
            select(
                MCPAccessToken.id,
                MCPAccessToken.organization_id,
                MCPAccessToken.user_id,
                MCPAccessToken.expires_at,
                MCPAccessToken.revoked_at,
            ).where(MCPAccessToken.token_hash == hash_token(presented))
        )
    ).one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        return None
    return AuthenticatedToken(
        token_id=row.id, organization_id=row.organization_id, user_id=row.user_id
    )


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """What issuance returns: the secret, shown to the user exactly once, and the stored row
    (which holds only the hash and prefix, never the secret)."""

    secret: str
    record: MCPAccessToken


async def issue_token(
    session: AsyncSession,
    *,
    organization_id: UUID,
    user_id: UUID,
    name: str,
    ttl: timedelta = DEFAULT_TTL,
    now: datetime | None = None,
) -> IssuedToken:
    """Mint a token for a user in their own organization, under the tenant session.

    The token grants no authority the user does not already have (Principle III): it is
    issued for, and bound to, the acting user. The secret is returned once and never stored;
    the row keeps only its keyed hash and non-secret prefix. The issuance is audited.
    """
    now = now or datetime.now(UTC)
    secret = generate_token_secret()
    record = MCPAccessToken(
        id=new_id(),
        organization_id=organization_id,
        user_id=user_id,
        name=name,
        token_hash=hash_token(secret),
        token_prefix=token_prefix(secret),
        expires_at=now + ttl,
    )
    session.add(record)
    await session.flush()
    await AuditService(session).record(
        action=AuditAction.MCP_TOKEN_ISSUED,
        organization_id=organization_id,
        actor_user_id=user_id,
        resource_type=_RESOURCE_TYPE,
        resource_id=record.id,
        metadata={
            "prefix": record.token_prefix,
            "name": name,
            "expires_at": record.expires_at.isoformat(),
        },
    )
    return IssuedToken(secret=secret, record=record)


async def revoke_token(
    session: AsyncSession,
    *,
    organization_id: UUID,
    token_id: UUID,
    actor_user_id: UUID,
    now: datetime | None = None,
) -> bool:
    """Revoke a token the caller's organization owns. Returns False if no such token exists
    in this tenant (RLS makes another tenant's token simply absent). Idempotent: revoking an
    already-revoked token succeeds and audits nothing a second time."""
    now = now or datetime.now(UTC)
    row = (
        await session.execute(select(MCPAccessToken).where(MCPAccessToken.id == token_id))
    ).scalar_one_or_none()
    if row is None:
        return False
    if row.revoked_at is None:
        row.revoked_at = now
        await session.flush()
        await AuditService(session).record(
            action=AuditAction.MCP_TOKEN_REVOKED,
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            resource_type=_RESOURCE_TYPE,
            resource_id=row.id,
            metadata={"prefix": row.token_prefix},
        )
    return True


async def list_tokens(session: AsyncSession) -> list[MCPAccessToken]:
    """The caller's organization's tokens, newest first. RLS scopes this to one tenant; the
    secret is not stored, so a listing can never disclose one."""
    rows = (
        (await session.execute(select(MCPAccessToken).order_by(MCPAccessToken.created_at.desc())))
        .scalars()
        .all()
    )
    return list(rows)
