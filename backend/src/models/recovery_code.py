"""Spec 005 T014 — single-use recovery codes (data-model.md §recovery_codes, FR-015).

A set is replaced, never edited: regenerating deletes every code the user holds and
inserts ten new ones in one transaction (FR-017), so there is no moment at which an old
code and a new one both work.

``code_hash`` is SHA-256. A recovery code is fifty random bits, so the slow hash a
password needs buys nothing here (research R3); the codes themselves exist only on the
screen that showed them once (FR-004).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, Uuid

from src.core.db import Base
from src.core.ids import new_id


class RecoveryCode(Base):
    __tablename__ = "recovery_codes"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    set_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    code_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_recovery_codes_user", "user_id", "used_at"),)
