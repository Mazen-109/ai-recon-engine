"""Spec 006 — bounded raw evidence from a tool, referenced by observations.

Raw tool output is kept so an observation is traceable to what produced it, but **bounded**:
`byte_size` is capped by `hexstrike_evidence_max_bytes` and `truncated` records when the
tool's output exceeded the cap. Nothing here is ever stored unbounded (data-model).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Boolean, DateTime, Integer, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class EvidenceBlob(Base):
    __tablename__ = "evidence_blobs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    tool: Mapped[str] = mapped_column(Text, nullable=False)
    #: The bounded evidence itself. Text rather than an external object key keeps the seed
    #: simple; Spec 007 may move large evidence to an object store behind this same row.
    content: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_evidence_blobs_scan", "organization_id", "scan_id"),)
