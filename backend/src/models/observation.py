"""Spec 006 — a normalized result produced by one tool during one scan.

The seed of the results store the Spec 007 workspace will read and extend. Every row is
tenant-owned (RLS) and carries its provenance: the scan, the target, the producing tool,
and the authorization **basis** in force when the traffic was dispatched — so "what
authorized this observation" is answerable per row, not merely per tenant (constitution
Principle II).

`kind` and the producing tool decide the shape of `data`; the migration keeps `kind` as
text under a CHECK, following `scans.state` (0013) rather than a PostgreSQL enum, because a
label added by a later spec is then one statement, not an irreversible migration.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class ObservationKind(enum.StrEnum):
    ASSET = "asset"
    HOST = "host"
    DNS_RECORD = "dns_record"
    TECHNOLOGY = "technology"
    OPEN_PORT = "open_port"
    WEB_FINDING = "web_finding"
    OTHER = "other"


#: The CHECK list restated for the migration, like `scan.py`'s enums.
OBSERVATION_KINDS: tuple[str, ...] = tuple(k.value for k in ObservationKind)


class Observation(Base):
    __tablename__ = "observations"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    #: A scan's observations go when the scan goes (FR-034's shape, as for transitions).
    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
    )
    target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    tool: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    #: The basis in force at dispatch, copied from the scan so the record is self-contained.
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    basis_grant_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    evidence_blob_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("evidence_blobs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_observations_scan", "organization_id", "scan_id"),
        Index("ix_observations_target", "organization_id", "target_id"),
    )
