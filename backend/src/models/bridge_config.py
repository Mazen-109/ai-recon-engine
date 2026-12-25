"""Spec 006 — per-scan (or per-tenant default) proxy bridge settings (US3, Burp).

When enabled, the worker passes `upstream_endpoint` to a scan's proxy-aware tools so web
traffic traverses the configured proxy. The endpoint is operator-controlled infrastructure,
not a scan target, so it is not denylist-checked. `scope` and `kind` are text under CHECK.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Boolean, DateTime, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id


class BridgeScope(enum.StrEnum):
    TENANT_DEFAULT = "tenant_default"
    SCAN = "scan"


class BridgeKind(enum.StrEnum):
    BURP = "burp"


BRIDGE_SCOPES: tuple[str, ...] = tuple(s.value for s in BridgeScope)
BRIDGE_KINDS: tuple[str, ...] = tuple(k.value for k in BridgeKind)


class BridgeConfig(Base):
    __tablename__ = "bridge_configs"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    #: Set only when scope = 'scan'; a tenant-default row leaves it NULL.
    scan_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    upstream_endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        # A scan-scoped row names its scan; a tenant default does not.
        CheckConstraint(
            "(scope = 'scan' AND scan_id IS NOT NULL)"
            " OR (scope = 'tenant_default' AND scan_id IS NULL)",
            name="ck_bridge_scope_scan_consistent",
        ),
        Index("ix_bridge_configs_scan", "organization_id", "scan_id"),
    )
