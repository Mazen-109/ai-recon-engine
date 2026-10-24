"""T069 — one authenticated period of access, one device (research.md R1).

The refresh token *is* the session record. Three columns do the security work:

* ``refresh_token_hash`` — SHA-256; a database read yields no working credential.
* ``family_id`` — constant across rotations, so a replay can revoke every descendant.
* ``auth_factors`` — present now so FR-035's second factor lands without migrating a
  live sessions table.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import ARRAY, INET
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, LargeBinary, String, Uuid

from src.core.db import Base
from src.core.ids import new_id


class RevokedReason(enum.StrEnum):
    LOGOUT = "logout"
    PASSWORD_CHANGE = "password_change"  # noqa: S105
    USER_REVOKED = "user_revoked"
    REUSE_DETECTED = "reuse_detected"
    EXPIRED = "expired"
    #: Superseded by its successor during a normal refresh. Distinct from LOGOUT on
    #: purpose: rotation happens on every refresh, so recording it as a sign-out would
    #: fill the session list and any forensic read of this table with logouts the user
    #: never performed.
    ROTATED = "rotated"
    #: Spec 005 research R10. A factor was activated, replaced or removed and this was one
    #: of the *other* sessions (D5). Not `password_change`: the reason is what an incident
    #: responder reads, and it must describe what happened.
    FACTOR_CHANGE = "factor_change"
    #: Delayed recovery took effect and ended every session (FR-037).
    RECOVERY_COMPLETED = "recovery_completed"


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    refresh_token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    family_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    previous_session_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("sessions.id"), nullable=True
    )
    auth_factors: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=lambda: ["password"]
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: ``last_active_at`` + the 30-minute idle window (FR-008).
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: 30 days from first issue; survives rotation so refreshing cannot extend a
    #: session indefinitely.
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[RevokedReason | None] = mapped_column(
        SAEnum(
            RevokedReason,
            name="session_revoked_reason",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    #: Spec 005 D7, research R9. When this session last confirmed the password, and a
    #: second factor if one was active. Security changes need it within five minutes.
    reauthenticated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_sessions_user_revoked", "user_id", "revoked_at"),
        Index("ix_sessions_family", "family_id"),
        Index("ix_sessions_expires", "expires_at"),
    )

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None
