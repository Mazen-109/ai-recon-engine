"""T024 — hosts nobody entered, inheriting their parent's authorization (FR-010, FR-011).

**There is no attestation column, no status, and no grant, and that absence is the
design.** A derived target holds no authorization of its own: it has exactly what its
parent has, for exactly as long as the parent has it — which is what `ON DELETE CASCADE`
on `parent_target_id` makes structural rather than procedural (FR-011). A nullable
attestation column here would eventually be filled in by something, and inheritance would
quietly stop being the rule.

**This table ships empty.** No production path in Spec 003 writes to it (plan Gate I,
T124). It exists now because FR-027 must already answer for hosts that are not stored
targets, and because giving Spec 005 a compliant place to put them is cheaper than
reshaping the resolver once they arrive.

Mirrors migration `0008_targets`; see `models/target.py` on what keeps this copy honest.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class DerivedTarget(Base):
    __tablename__ = "derived_targets"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    parent_target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    normalized_value: Mapped[str] = mapped_column(Text, nullable=False)
    #: The tool or source that found it. Spec 005 fills this.
    discovered_by: Mapped[str] = mapped_column(String(64), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ux_derived_parent_value", "parent_target_id", "normalized_value", unique=True),
        Index("ix_derived_org_normalized", "organization_id", "normalized_value"),
    )
