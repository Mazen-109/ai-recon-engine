"""Spec 005 T014 — one enrolled or enrolling second factor (data-model.md §second_factors).

**A removed or replaced factor is deleted, not marked.** Its secret must not outlive it, and
a row that still held a sealed secret after removal would be a second factor nobody could
see but the database could still open.

Three columns carry the security work:

* ``sealed_secret`` and ``sealed_phone`` — AES-GCM under the factor key, bound to this row
  id and their field name (`core/sealing.py`, research R3). Never in plaintext anywhere.
* ``last_accepted_step`` — the authenticator's replay guard (`core/otp.py`, FR-010): any
  step at or below it is refused, so a code is single-use across its whole window.
* ``status`` — a ``pending`` row protects nothing (FR-002) and expires; only proof makes a
  row ``active``.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, SmallInteger, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class FactorKind(enum.StrEnum):
    TOTP = "totp"
    EMAIL_CODE = "email_code"
    SMS_CODE = "sms_code"


class FactorStatus(enum.StrEnum):
    PENDING = "pending"
    ACTIVE = "active"


def _in(column: str, values: type[enum.StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


class SecondFactor(Base):
    __tablename__ = "second_factors"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    sealed_secret: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    sealed_phone: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    #: Display only (FR-031): "•• 42".
    phone_last_digits: Mapped[str | None] = mapped_column(String(2), nullable=True)
    last_accepted_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #: The keyed digest of a code sent to prove an email or SMS enrollment.
    enrollment_code_hash: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    enrollment_code_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    enrollment_codes_sent: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0"), default=0
    )
    #: When an unproved enrollment stops being provable.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(_in("kind", FactorKind), name="ck_second_factors_kind"),
        CheckConstraint(_in("status", FactorStatus), name="ck_second_factors_status"),
        CheckConstraint(
            "(kind = 'totp') = (sealed_secret IS NOT NULL)", name="ck_second_factors_secret"
        ),
        CheckConstraint(
            "(kind = 'sms_code') = (sealed_phone IS NOT NULL AND phone_last_digits IS NOT NULL)",
            name="ck_second_factors_phone",
        ),
        CheckConstraint(
            "status <> 'pending' OR expires_at IS NOT NULL", name="ck_second_factors_pending"
        ),
        CheckConstraint(
            "status <> 'active' OR proved_at IS NOT NULL", name="ck_second_factors_active"
        ),
        CheckConstraint("enrollment_codes_sent >= 0", name="ck_second_factors_codes_sent"),
        Index(
            "uq_second_factors_active_kind",
            "user_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_second_factors_pending_kind",
            "user_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
