"""T090 — a named container within an organization (FR-016 to FR-021).

Holds no targets, scans, or findings in this specification — those entities do not exist
yet. Spec 002 attaches targets here.

Two lifecycle decisions live in the schema rather than the service, so they hold even if
a future caller bypasses the service:

* the name check is a database `CHECK`, so an over-long name cannot be written by any
  path;
* uniqueness is a **partial** unique index covering active rows only, so archiving frees
  the name.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Uuid

from src.core.db import Base
from src.core.ids import new_id


class ProjectStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        SAEnum(
            ProjectStatus, name="project_status", values_callable=lambda e: [m.value for m in e]
        ),
        nullable=False,
        default=ProjectStatus.ACTIVE,
    )
    #: Non-null if and only if `status = archived` — enforced by a CHECK below, because
    #: a project that reports "archived" with no archive time is unexplainable to a user.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: FR-021. RESTRICT rather than SET NULL: losing the creator would make the audit
    #: trail the only record of who made this, and Spec 001 never deletes users anyway.
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 64", name="ck_projects_name_length"),
        CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)",
            name="ck_projects_archived_at_consistent",
        ),
        # Serves the default dashboard listing and its stable ordering (FR-024).
        Index(
            "ix_projects_org_status_updated",
            "organization_id",
            "status",
            text("updated_at DESC"),
        ),
    )

    @property
    def is_archived(self) -> bool:
        return self.status is ProjectStatus.ARCHIVED
