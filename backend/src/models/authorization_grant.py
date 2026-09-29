"""T021 — the second authorization basis (constitution v1.1.0, ruling D4).

An `AuthorizationGrant` records an external right to test assets the tenant does not
control: a bug bounty program, a pentest engagement, a customer's written authorization.
`GrantScopeEntry` says what that right actually covers, and a target is authorized by a
grant only if it falls inside one of these entries (FR-042).

Three rules live in the schema rather than in a Pydantic model, because a validator holds
only for the callers that went through it:

* `expires_at` is **NOT NULL**. A nullable expiry means "forever", and an engagement that
  authorizes traffic forever is what this basis degrades into first (FR-041).
* `ck_grants_evidence_present` names the characters it trims. Single-argument `btrim`
  trims spaces only, so the obvious spelling admits a tab — a required field satisfied by
  an invisible character, which is the exact bypass the CHECK exists to close (FR-040).
* Scope entries carry the same column shape as `targets`, so containment is one operator
  against one index rather than a second scope system beside the first.

Mirrors migration `0008_targets`; see `models/target.py` on why the migration is the
source of truth and what keeps this copy honest.
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import CIDR
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.core.security import utcnow
from src.models.target import TARGET_KIND, TargetKind, enum_values


class GrantKind(enum.StrEnum):
    BOUNTY_PROGRAM = "bounty_program"
    PENTEST_ENGAGEMENT = "pentest_engagement"
    CUSTOMER_AUTHORIZATION = "customer_authorization"


class GrantState(enum.StrEnum):
    """T084 — **derived from the window and revocation, never stored.**

    There is no `state` column and there must not be one, for the reason
    `Target.has_current_verification` gives at length on the other basis: a grant expires
    by time passing, nothing acts when it does, and so a stored state is only reliably
    true at the instant it was written. A resolver reading that column would authorize
    traffic under an engagement that ended months ago.
    """

    LIVE = "live"
    EXPIRED = "expired"
    REVOKED = "revoked"


class EvidenceKind(enum.StrEnum):
    URL = "url"
    DOCUMENT = "document"


class AuthorizationGrant(Base):
    __tablename__ = "authorization_grants"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    kind: Mapped[GrantKind] = mapped_column(
        SAEnum(GrantKind, name="grant_kind", values_callable=enum_values), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_kind: Mapped[EvidenceKind] = mapped_column(
        SAEnum(EvidenceKind, name="evidence_kind", values_callable=enum_values), nullable=False
    )
    #: Program URL, or the storage key of the uploaded authorization (FR-040).
    evidence_ref: Mapped[str] = mapped_column(Text, nullable=False)
    #: The scope as published, verbatim. Human context beside the machine-readable entries,
    #: never a substitute for them — FR-042 cannot be enforced against free text.
    scope_statement: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: No server default. An expiry the caller did not choose is an expiry nobody agreed
    #: to, and a default here would make the NOT NULL above unfalsifiable.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            r"length(btrim(evidence_ref, E' \t\r\n')) > 0", name="ck_grants_evidence_present"
        ),
        # `>` and not `>=`: a window that closes as it opens authorizes nothing, and a row
        # nobody can act under still reads as authority to whoever compares timestamps
        # with the wrong operator later.
        CheckConstraint("expires_at > effective_from", name="ck_grants_window_ordered"),
        # The resolver asks one question of this table — live grants for this organization
        # — so revoked history is kept out of the index rather than filtered after it.
        Index(
            "ix_grants_org_live",
            "organization_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def state(self) -> GrantState:
        """What this grant is *now*, asked at the moment of the question.

        **Revocation outranks the window**, and the order is the answer rather than a
        tidy-up: a grant revoked before its expiry date reports `revoked`, because the
        engagement was withdrawn and that is the fact a reader needs — "it ran its
        course" and "it was pulled" are fixed by different conversations.

        A grant whose `effective_from` is still ahead reports `expired` as well, which is
        the one place this name is imprecise and is kept anyway: the contract's enum has
        three values, the fact they share is *not live*, and inventing a fourth state for
        a window that has not opened would add a case to every caller to describe a row
        that authorizes exactly as much as an expired one does — nothing.
        """
        if self.revoked_at is not None:
            return GrantState.REVOKED
        now = utcnow()
        if self.effective_from > now or self.expires_at <= now:
            return GrantState.EXPIRED
        return GrantState.LIVE

    @property
    def is_live(self) -> bool:
        return self.state is GrantState.LIVE


class GrantScopeEntry(Base):
    """One entry of what a grant covers.

    Addresses fold into `network` as a `/32` or `/128`, so one column and one operator
    serve both kinds — the shape `targets` and `target_exclusions` share, which is what
    lets the resolver's containment logic be written once.
    """

    __tablename__ = "grant_scope_entries"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    grant_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("authorization_grants.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[TargetKind] = mapped_column(TARGET_KIND, nullable=False)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    network: Mapped[str | None] = mapped_column(CIDR, nullable=True)

    __table_args__ = (
        # The unique index cannot catch a valueless row: its COALESCE is NULL, NULLs are
        # distinct, and any number of them fit. They would sit in the table looking like
        # scope while authorizing nothing.
        CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL AND network IS NULL)"
            " OR (kind IN ('address', 'range')"
            " AND network IS NOT NULL AND normalized_value IS NULL)",
            name="ck_grant_scope_kind_value_consistent",
        ),
        Index("ix_grant_scope_domain", "organization_id", "normalized_value"),
        Index(
            "gix_grant_scope_network",
            "organization_id",
            "network",
            postgresql_using="gist",
            postgresql_ops={"network": "inet_ops"},
        ),
        # `ux_grant_scope_value` is an expression index and lives in `0008` alone — see the
        # note at the end of `Target.__table_args__`.
    )
