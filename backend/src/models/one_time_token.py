"""T070 — email confirmation and password reset, unified (research.md R8).

One table rather than two: the mechanics are identical, and duplicating them would
duplicate the expiry, single-use, and supersession logic — three places for the same
bug to hide.

``purpose`` is checked on redemption. Without that check a confirmation link becomes a
password-reset link, escalating "proves you own the inbox" into "takes over the
account".
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, Uuid

from src.core.db import Base
from src.core.ids import new_id


class TokenPurpose(enum.StrEnum):
    EMAIL_CONFIRMATION = "email_confirmation"
    PASSWORD_RESET = "password_reset"  # noqa: S105


class OneTimeToken(Base):
    __tablename__ = "one_time_tokens"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    purpose: Mapped[TokenPurpose] = mapped_column(
        SAEnum(TokenPurpose, name="token_purpose", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    #: SHA-256 digest. The token itself exists only in the email.
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_one_time_tokens_user_purpose", "user_id", "purpose", "consumed_at"),
        Index("ix_one_time_tokens_expires", "expires_at"),
    )
