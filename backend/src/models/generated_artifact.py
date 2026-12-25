"""Spec 006 — an offensive artifact generated on the backend (v1: MSFVenom payloads).

Generation is gated by the same authorization **basis** that gates traffic: an artifact is
produced only for an engagement that resolves to a valid, in-scope, unexpired basis, and the
basis is retained on the row so "what authorized this payload" is answerable (constitution
Principle II). `kind` is text under a CHECK so later artifact kinds are one statement.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, Integer, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class ArtifactKind(enum.StrEnum):
    MSFVENOM_PAYLOAD = "msfvenom_payload"


ARTIFACT_KINDS: tuple[str, ...] = tuple(k.value for k in ArtifactKind)


class GeneratedArtifact(Base):
    __tablename__ = "generated_artifacts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    #: The authorized engagement (a target) the artifact was generated for.
    engagement_target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    basis_grant_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index(
            "ix_generated_artifacts_engagement",
            "organization_id",
            "engagement_target_id",
        ),
    )
