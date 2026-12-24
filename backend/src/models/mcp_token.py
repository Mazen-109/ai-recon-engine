"""Spec 007 — the MCP access token: a credential an MCP client presents to authenticate.

An MCP client (e.g. Claude Desktop) cannot run the browser refresh-cookie flow, so it needs
a presentable, long-lived secret. The secret is shown once at issuance and stored **only** as
a hash; the row keeps a non-secret `token_prefix` so a user can tell their tokens apart in a
list. The token is bound to one user and one organization, carries a mandatory expiry, and is
revocable — it grants no authority the user does not already have (constitution Principle III,
and FR-004/FR-005). Every tool reached with it runs the same authorization gate as the web
API, so the token is an identity, never a bypass.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class MCPAccessToken(Base):
    __tablename__ = "mcp_access_tokens"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    #: The user the session acts as. Deleting the user revokes the token with them.
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: A human label the user gives the token ("Claude Desktop, laptop").
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: Keyed hash of the secret — never the secret itself. Unique so a presented token
    #: resolves to at most one row.
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    #: A short, non-secret prefix shown in listings so a user can tell tokens apart.
    token_prefix: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: Mandatory expiry (FR-005): a token past this authenticates nothing.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: Set on revoke; a revoked token authenticates nothing.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Updated on use, for the user's own visibility. Not security-bearing.
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # The common lookup: a tenant's live tokens, newest first.
        Index("ix_mcp_tokens_org_created", "organization_id", "created_at"),
    )
