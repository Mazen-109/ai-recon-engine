"""Pre-authentication lookups on the narrowly-privileged role (research.md R2).

Every authenticated path needs an `organization_id` before it can bind a tenant context,
and the anonymous paths — sign in, resend a confirmation, request a reset, redeem a token
— have no context to read it with. That is a genuine ordering problem, not a reason to
weaken the policy:

1. resolve the organization here, on ``recon_auth``, which sees rows through the
   role-scoped policies added in migration 0004 and only the six columns 0003 grants;
2. bind that organization on the ordinary application session;
3. do the real work under RLS like everything else.

The functions below return **only an organization id** on purpose. Handing back a `User`
loaded on the auth engine would put a partially-populated object into the request — this
role cannot read `display_name` or `timezone` — and would invite callers to use the
privileged connection for work that belongs under the tenant policy.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy import text

from src.core.db import get_auth_sessionmaker
from src.core.security import hash_token
from src.models.one_time_token import TokenPurpose
from src.models.user import normalize_email

log = structlog.get_logger(__name__)


async def find_organization_for_email(email: str) -> UUID | None:
    """The organization owning an address, or ``None`` if it is not registered.

    Callers must not vary their response on the result (FR-006) — it decides which
    email to send and which context to bind, never what the caller is told.
    """
    maker = get_auth_sessionmaker()
    async with maker() as session:
        row = (
            await session.execute(
                text("SELECT organization_id FROM users WHERE email_normalized = :email"),
                {"email": normalize_email(email)},
            )
        ).first()
    return UUID(str(row[0])) if row is not None else None


async def find_organization_for_token(token: str, purpose: TokenPurpose) -> UUID | None:
    """The organization owning an unconsumed, unexpired token of this purpose.

    Deliberately does **not** consume it. Redemption stays a single conditional UPDATE
    under the tenant context, so the atomicity that makes a token single-use is not
    split across two connections.
    """
    maker = get_auth_sessionmaker()
    async with maker() as session:
        row = (
            await session.execute(
                text(
                    """
                    SELECT organization_id
                      FROM one_time_tokens
                     WHERE token_hash = :hash
                       AND purpose = :purpose
                       AND consumed_at IS NULL
                       AND expires_at > now()
                    """
                ),
                {"hash": hash_token(token), "purpose": purpose.value},
            )
        ).first()
    return UUID(str(row[0])) if row is not None else None
