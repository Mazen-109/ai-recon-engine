"""T020 — the target, its attestation, and the two enums the rest of Spec 003 is keyed by.

Mirrors migration `0008_targets`. **The migration is the source of truth**: these tables
are created by hand-written SQL, never by `create_all()`, so anything declared here is a
second description of a schema that already exists. It is kept faithful by `alembic check`
rather than by care — see `tests/integration/test_model_metadata.py`.

`TargetKind` is defined here and imported by `grant_scope_entries` and `target_exclusions`,
which share the column shape deliberately: the resolver's containment and ancestry logic is
written once against three tables. The SQLAlchemy type object is shared too, so the three
mappings cannot disagree about the labels of a PostgreSQL type that exists only once.

**`version` is a plain integer and must stay one.** SQLAlchemy's `version_id_col` would
increment it on flush and raise `StaleDataError` on a mismatch, which sounds like exactly
what R10 asked for — but R10's precondition arrives as an `If-Match` header and its failure
is a 409 with a `version_conflict` rule (T106, T109). Wiring both would give the same
requirement two mechanisms that fire at different layers, and the ORM one fires on writes
that never carried a precondition at all.

**`authorization_grant_id` is not a permission.** It records which grant is the basis of
record; whether that basis is *live* is the resolver's question, so an attached grant on an
ineligible target is expected rather than contradictory (FR-041).
"""

from __future__ import annotations

import enum
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import ARRAY, CIDR, INET
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime, Integer, String, Text, Uuid

from src.core.db import Base
from src.core.ids import new_id
from src.core.security import utcnow


class TargetKind(enum.StrEnum):
    DOMAIN = "domain"
    ADDRESS = "address"
    RANGE = "range"


class TargetStatus(enum.StrEnum):
    """The lifecycle in `data-model.md` §State machine.

    `VERIFICATION_FAILED` is deliberately distinct from `UNVERIFIED`: a target nobody has
    tried and a target that was tried and failed are different facts, and collapsing them
    is how "we tried and it did not work" stops being visible (FR-022).
    """

    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    VERIFICATION_FAILED = "verification_failed"
    AUTHORIZED = "authorized"
    RETIRED = "retired"


def enum_values(enum_class: type[enum.Enum]) -> list[str]:
    """Labels as PostgreSQL stores them, for `SAEnum(values_callable=...)`.

    Without this SQLAlchemy sends the member *names* — `DOMAIN` where the type declares
    `domain` — so the mapping fails against a type the migration already created.
    """
    return [member.value for member in enum_class]


#: Shared by `targets`, `grant_scope_entries` and `target_exclusions`. One instance rather
#: than three equivalent ones, because three would be three chances to drift from the one
#: PostgreSQL type they all name.
TARGET_KIND = SAEnum(TargetKind, name="target_kind", values_callable=enum_values)

TARGET_STATUS = SAEnum(TargetStatus, name="target_status", values_callable=enum_values)


class Target(Base):
    __tablename__ = "targets"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    #: CASCADE — FR-035: deleting a project removes its targets.
    project_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[TargetKind] = mapped_column(TARGET_KIND, nullable=False)
    #: Exactly what the user typed. Kept beside the normalized form because a confusable
    #: name has to be displayable as entered to be reported as confusable at all (R1).
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    #: A-label, lowercased, trailing dot stripped. NULL for address and range.
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(INET, nullable=True)
    network: Mapped[str | None] = mapped_column(CIDR, nullable=True)
    status: Mapped[TargetStatus] = mapped_column(
        TARGET_STATUS, nullable=False, server_default=TargetStatus.UNVERIFIED.value
    )
    #: Survives retirement, which is what makes a conditional restore answerable without
    #: a network call (data-model.md §State machine).
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The state retirement interrupted, so restore has somewhere to return to.
    retired_from_status: Mapped[TargetStatus | None] = mapped_column(TARGET_STATUS, nullable=True)
    note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    #: A column rather than a ninth table (data-model.md §Why labels are not a ninth table).
    #: The per-element 32-character bound is the column type's own, not a CHECK.
    labels: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, server_default=text("'{}'::varchar[]")
    )
    #: R10. Incremented by the service on every mutation — see the module docstring for why
    #: this is not `version_id_col`.
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    #: RESTRICT: nulling this would leave a target that looks attested and is authorized by
    #: nothing, which is the state FR-046 exists to make unreachable. Deleting a grant with
    #: attachments is refused; revoking it is the supported action.
    authorization_grant_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "authorization_grants.id",
            ondelete="RESTRICT",
            name="fk_targets_authorization_grant",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        # Exactly one value column per kind. Without this a value can occupy two columns
        # and the uniqueness expression then sees two different targets.
        CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL"
            " AND address IS NULL AND network IS NULL)"
            " OR (kind = 'address' AND address IS NOT NULL"
            " AND normalized_value IS NULL AND network IS NULL)"
            " OR (kind = 'range' AND network IS NOT NULL"
            " AND normalized_value IS NULL AND address IS NULL)",
            name="ck_targets_kind_value_consistent",
        ),
        CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name="ck_targets_retired_at_consistent",
        ),
        CheckConstraint(
            "(status = 'retired') = (retired_from_status IS NOT NULL)"
            " AND (retired_from_status IS DISTINCT FROM 'retired')",
            name="ck_targets_retired_from_status_consistent",
        ),
        # `IS NOT DISTINCT FROM` rather than `=`: on a live target that column is NULL, and
        # `= 'verified'` would yield UNKNOWN, which a CHECK admits. The NULL-safe spelling
        # is what makes this rule total rather than merely usually right.
        CheckConstraint(
            "(verified_at IS NOT NULL)"
            " = (status = 'verified'"
            " OR retired_from_status IS NOT DISTINCT FROM 'verified')",
            name="ck_targets_verified_at_consistent",
        ),
        # An implication, not an equality: a lapsed grant stays attached while the status
        # falls back to `unverified`, because it is the record of what authorized traffic
        # already sent (FR-041).
        CheckConstraint(
            "authorization_grant_id IS NOT NULL"
            " OR (status <> 'authorized' AND retired_from_status IS DISTINCT FROM 'authorized')",
            name="ck_targets_authorized_has_grant",
        ),
        CheckConstraint("cardinality(labels) <= 16", name="ck_targets_label_count"),
        CheckConstraint("'' <> ALL(labels)", name="ck_targets_label_non_empty"),
        # Reaches the rows a status filter asks for. It does **not** order the list, which
        # is what this comment claimed until T052a measured it: `id` is not in it and the
        # default filter is an inequality on `status`. The index below does that.
        Index(
            "ix_targets_project_status_created",
            "project_id",
            "status",
            text("created_at DESC"),
        ),
        # The list's `ORDER BY` exactly, partial on its default filter (FR-016, FR-031), so
        # a page is an ordered index read rather than a sort of every matching row (0012).
        Index(
            "ix_targets_project_listing",
            "project_id",
            text("created_at DESC"),
            text("id DESC"),
            postgresql_where=text("status <> 'retired'"),
        ),
        # Resolver ancestry (R4). `texteq` is leakproof, so this one indexes normally for
        # the application role — the two below do not, which is what D7 exists to answer.
        Index("ix_targets_org_normalized", "organization_id", "normalized_value"),
        # Both lead with `organization_id`, a uuid, and core PostgreSQL has no GiST
        # operator class for uuid — `btree_gist` is required for these to be creatable at
        # all rather than as an optimisation.
        Index(
            "gix_targets_network",
            "organization_id",
            "network",
            postgresql_using="gist",
            postgresql_ops={"network": "inet_ops"},
        ),
        Index(
            "gix_targets_address",
            "organization_id",
            "address",
            postgresql_using="gist",
            postgresql_ops={"address": "inet_ops"},
        ),
        # FR-037 is an index lookup or it is a scan of every target in the project: `@>` is
        # array containment and no btree can answer it.
        Index("gin_targets_labels", "labels", postgresql_using="gin"),
        # `ux_targets_project_value` is deliberately **not** declared here. It is a partial
        # unique index over `COALESCE(normalized_value, host(address), text(network))`, and
        # a textual index expression is compared by alembic as unconditionally different —
        # so declaring it would put a permanent false difference into every schema
        # comparison, which is worse than the gap it closes. It lives in `0008` alone, and
        # `test_model_metadata.py` checks the direction that stays honest: every index this
        # file names exists in the database.
    )

    @property
    def is_retired(self) -> bool:
        return self.status is TargetStatus.RETIRED

    @property
    def has_current_verification(self) -> bool:
        """FR-024, asked now rather than read off the status column.

        Verification expires by time passing, and nothing acts when it does — so the only
        moment at which `status = 'verified'` is reliably true is the moment it was
        written. Every path that can authorize traffic consults this instead, which is
        what makes a lapsed proof stop working at the instant it lapses rather than at the
        next time something happened to update the row.

        Both columns are checked, not just the expiry: `ck_targets_verified_at_consistent`
        keeps them in step, and a predicate that depended on the constraint holding would
        be a predicate that fails open the day it does not.
        """
        return (
            self.verified_at is not None
            and self.verification_expires_at is not None
            and self.verification_expires_at > utcnow()
        )


class TargetAttestation(Base):
    """Append-only. No `UPDATE` and no `DELETE` from application code (FR-002, ruling D5).

    `statement_text` is stored in full rather than referenced by version id. A reference
    would make the claim mean whatever that version says *today*, and the record is of what
    the user was actually shown; `statement_version` is kept beside it for grouping, not
    for resolution.

    **`ON DELETE CASCADE` deliberately.** FR-022 keeps the *audit* entry after a target is
    deleted, not this row — the audit log is the append-only record that survives, and
    duplicating that guarantee in two places invites the two to disagree.
    """

    __tablename__ = "target_attestations"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False
    )
    target_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )
    attested_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    statement_text: Mapped[str] = mapped_column(Text, nullable=False)
    statement_version: Mapped[str] = mapped_column(String(32), nullable=False)
    attested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_target_attestations_target", "target_id"),)
