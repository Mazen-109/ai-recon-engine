"""Spec 007 US2 — an MCP access token as the API takes and renders it.

A token is a credential an MCP client presents to authenticate as the issuing user. The
secret is returned **once**, on creation (`MCPTokenCreatedResponse`), and never again: every
other representation carries only the non-secret prefix, so a listing can never disclose one.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

#: Bounds on a client-requested lifetime. Expiry is mandatory (FR-005); the cap keeps a
#: leaked token's blast radius finite even when the client asks for the longest life.
_MIN_TTL_DAYS = 1
_MAX_TTL_DAYS = 365


class MCPTokenCreateRequest(BaseModel):
    """Issue a token for the calling user. `name` is a human label to tell tokens apart;
    `expires_in_days` is optional and defaults (server-side) to the standard lifetime."""

    # Reject unknown fields rather than silently ignore them: a client that misspells
    # `expires_in_days` (e.g. `ttl_days`) would otherwise get the default lifetime, not the one
    # it asked for, with no error — a surprising, security-relevant mismatch for a credential.
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    expires_in_days: int | None = Field(default=None, ge=_MIN_TTL_DAYS, le=_MAX_TTL_DAYS)


class MCPTokenSummary(BaseModel):
    """A token in a listing — metadata only, never the secret."""

    id: UUID
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class MCPTokenCreatedResponse(MCPTokenSummary):
    """The creation response — the one and only time the secret is returned."""

    secret: str
