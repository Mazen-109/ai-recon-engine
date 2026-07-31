"""T067 — the tenant root (FR-013, FR-014).

Every other tenant-owned row traces back to exactly one of these, so a single
``organization_id`` predicate is sufficient for the RLS policy on each table.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Uuid

from src.core.db import Base
from src.core.ids import new_id


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    #: Deferrable: `users.organization_id` points back here, so registration inserts
    #: both rows in one transaction. A nullable owner backfilled afterwards would
    #: permit an ownerless organization, which nothing downstream expects.
    owner_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", deferrable=True, initially="DEFERRED"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
