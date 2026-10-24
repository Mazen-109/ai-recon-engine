"""Spec 005 T014 — the state between a correct password and a valid second factor.

data-model.md §pending_sign_ins, research R2. A pending sign-in grants nothing: no route
but the second step reads it, and it becomes a session at most once (FR-008), through an
``UPDATE … WHERE completed_at IS NULL`` that two concurrent completions cannot both win.

The credential is an ``HttpOnly`` cookie shaped ``<organization_id>.<secret>``, like the
refresh token, because before a session exists there is no tenant context to read this
table under. Only its SHA-256 is stored, here in ``token_hash``.

It ends one of two ways, recorded and never deleted by the application: ``completed_at``
when it became a session, ``voided_at`` when the throttle or a factor change ended it.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, SmallInteger, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class SentCodeKind(enum.StrEnum):
    EMAIL_CODE = "email_code"
    SMS_CODE = "sms_code"


class PendingSignIn(Base):
    __tablename__ = "pending_sign_ins"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    failed_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0"), default=0
    )
    sent_code_hash: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    sent_code_kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_code_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    codes_sent: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0"), default=0
    )
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "sent_code_kind IS NULL OR sent_code_kind IN ('email_code', 'sms_code')",
            name="ck_pending_sign_ins_sent_code_kind",
        ),
        CheckConstraint(
            "completed_at IS NULL OR voided_at IS NULL", name="ck_pending_sign_ins_one_end"
        ),
        CheckConstraint(
            "failed_attempts >= 0 AND codes_sent >= 0", name="ck_pending_sign_ins_counts"
        ),
        Index("ix_pending_sign_ins_expires", "expires_at"),
    )
