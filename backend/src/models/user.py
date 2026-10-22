"""T068 — the identity record.

Two columns carry decisions rather than data:

* ``email`` preserves what the user typed, for delivery and display.
* ``email_normalized`` is what uniqueness is enforced on — lowercased and trimmed
  only. Plus-suffixes and dots are **not** collapsed: those rules differ per provider
  and change without notice, and getting them wrong locks a user out of an address
  they own (data-model.md).
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.core.security import utcnow


class UserStatus(enum.StrEnum):
    PENDING_CONFIRMATION = "pending_confirmation"
    ACTIVE = "active"
    #: Defined now so Spec 013 does not have to migrate the enum. Nothing in this
    #: specification transitions into it.
    SUSPENDED = "suspended"


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", deferrable=True, initially="DEFERRED"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    email_normalized: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        SAEnum(UserStatus, name="user_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=UserStatus.PENDING_CONFIRMATION,
    )
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    email_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: Refresh refuses any session last stamped before this instant (FR-009). The
    #: second line behind explicit revocation: it catches a session created
    #: concurrently with a password change, which the bulk revocation cannot see. A
    #: password change re-stamps the caller's own session with this same instant, so
    #: that one survives (FR-026). Defaults on the application clock, not the
    #: database's, because it is compared with session stamps the application writes.
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (Index("ix_users_organization", "organization_id"),)

    @property
    def is_active(self) -> bool:
        return self.status is UserStatus.ACTIVE


def normalize_email(raw: str) -> str:
    """Lowercase and trim. Deliberately nothing else — see the module docstring."""
    return raw.strip().lower()
