"""T022 — FR-013's absolute precedence, at both levels a scope can be narrowed from.

An exclusion belongs to a target or to a grant, never to both and never to neither.
Grant-level exclusions exist because a bug bounty program's out-of-scope list belongs to
the *program*: copying it onto every target from that program is duplication that drifts
the moment the program updates it (FR-043).

**Neither level outranks the other.** FR-013 is evaluated organization-wide, so both are
read by the same first step of the resolver — which is why the indexes are organization-
scoped rather than target-scoped, and why a host excluded on one target is ineligible even
where another target's inheritance would have included it.

Addresses are stored as `/32` and `/128` networks rather than in a second `inet` column.
The `address` / `range` distinction `targets` draws exists because users think of the two
differently; an exclusion is only ever tested for containment, where a single address is
genuinely a range of one.

Mirrors migration `0008_targets`; see `models/target.py` on what keeps this copy honest.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import CIDR
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.models.target import TARGET_KIND, TargetKind


class TargetExclusion(Base):
    __tablename__ = "target_exclusions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    target_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=True
    )
    #: CASCADE here while the target *attachment* on `targets` is RESTRICT, deliberately:
    #: an exclusion is a narrowing of a grant that no longer exists, where an attachment is
    #: the record of authority a target still stands on.
    grant_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("authorization_grants.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[TargetKind] = mapped_column(TARGET_KIND, nullable=False)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    network: Mapped[str | None] = mapped_column(CIDR, nullable=True)
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        # An ownerless exclusion is reachable by neither delete path and visible to neither
        # list endpoint, so it would narrow scope with nothing able to widen it back.
        CheckConstraint("num_nonnulls(target_id, grant_id) = 1", name="ck_exclusions_one_owner"),
        # A valueless exclusion is worse than a valueless scope entry: scope that matches
        # nothing merely fails to widen, an exclusion that matches nothing is a promise the
        # user believes they made.
        CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL AND network IS NULL)"
            " OR (kind IN ('address', 'range')"
            " AND network IS NOT NULL AND normalized_value IS NULL)",
            name="ck_exclusions_kind_value_consistent",
        ),
        # Organization-scoped rather than target-scoped, because FR-013's precedence is
        # evaluated organization-wide: indexing by `target_id` alone would make the
        # resolver's first step a per-target scan.
        Index("ix_exclusions_org_normalized", "organization_id", "normalized_value"),
        Index(
            "gix_exclusions_network",
            "organization_id",
            "network",
            postgresql_using="gist",
            postgresql_ops={"network": "inet_ops"},
        ),
        # `ux_exclusions_target_value` and `ux_exclusions_grant_value` are expression
        # indexes and live in `0008` alone — see the note at the end of
        # `Target.__table_args__`.
    )

    @property
    def is_grant_level(self) -> bool:
        return self.grant_id is not None
