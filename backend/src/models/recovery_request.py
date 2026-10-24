"""Spec 005 T014 — a delayed recovery (data-model.md §recovery_requests, FR-033 to FR-037).

For someone who has lost every factor and every recovery code. It waits seven days from
``started_at`` (D12) and ``effective_at`` never moves, so nothing, a second start
included, shortens the wait (FR-034). It ends by being cancelled, by a sign-in with a
factor, a session, or the announcement's link, or by completing; never both, and the row
stays as the record of which.

The cancel link carries ``<organization_id>.<secret>`` for the same reason the pending
sign-in cookie does (research R2); only its SHA-256 is stored.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class CancelledBy(enum.StrEnum):
    SECOND_FACTOR_SIGN_IN = "second_factor_sign_in"
    SESSION = "session"
    LINK = "link"


class RecoveryRequest(Base):
    __tablename__ = "recovery_requests"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    cancel_token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "cancelled_at IS NULL OR completed_at IS NULL", name="ck_recovery_requests_one_end"
        ),
        CheckConstraint(
            "(cancelled_at IS NULL) = (cancelled_by IS NULL) AND (cancelled_by IS NULL OR "
            "cancelled_by IN ('second_factor_sign_in', 'session', 'link'))",
            name="ck_recovery_requests_cancelled_by",
        ),
        CheckConstraint("effective_at > started_at", name="ck_recovery_requests_wait"),
        Index(
            "uq_recovery_requests_pending",
            "user_id",
            unique=True,
            postgresql_where=text("cancelled_at IS NULL AND completed_at IS NULL"),
        ),
    )
