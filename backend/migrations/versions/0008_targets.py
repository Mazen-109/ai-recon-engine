"""T014 — the six target enums, `targets`, and `target_attestations`.

The first migration of Spec 003. T015 extends this same file with the grant tables and
the `authorization_grant_id` column, T016 with exclusions, challenges and derived
targets, T017 with the containment indexes, and T018 applies RLS to all eight — so this
revision is deliberately not the whole of Phase B.

**`retired_from_status` is here because the state machine and the constraints
contradicted each other.** `data-model.md` promised that retirement preserves the prior
state so restore returns a verified target to verified, while
`ck_targets_verified_at_consistent` was written as an equality that forced `verified_at`
to NULL the moment status became `retired`. Both could not be true. The amendment keeps
the proof and the basis intact through retirement and records the interrupted state in
its own column; restore then returns there only if that basis is *still* live, and
downgrades to `unverified` otherwise, because a target must never come back more trusted
than time has left it.

**Every comparison against `retired_from_status` is NULL-safe, and that is load-bearing.**
A CHECK constraint admits a row when it evaluates to UNKNOWN, so `retired_from_status <>
'verified'` on a row where the column is NULL passes the very rows it was written to
reject — and passes them silently, looking exactly like a constraint that worked.
`IS DISTINCT FROM` is what makes the rule total.

Revision ID: 0008_targets
Revises: 0007_maintenance_role
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_targets"
down_revision: str | None = "0007_maintenance_role"
branch_labels: str | None = None
depends_on: str | None = None

TARGET_KIND = ("domain", "address", "range")
TARGET_STATUS = ("unverified", "verified", "verification_failed", "authorized", "retired")
GRANT_KIND = ("bounty_program", "pentest_engagement", "customer_authorization")
EVIDENCE_KIND = ("url", "document")
VERIFICATION_METHOD = ("dns_txt", "http_file")
VERIFICATION_OUTCOME = (
    "succeeded",
    "record_absent",
    "record_mismatch",
    "lookup_failed",
    "refused_rate_limit",
)

#: All six are created here even though only two are used by this revision's tables. They
#: are one vocabulary, and splitting their creation across three revisions means a
#: downgrade to any midpoint leaves half of it behind.
_ENUMS = {
    "target_kind": TARGET_KIND,
    "target_status": TARGET_STATUS,
    "grant_kind": GRANT_KIND,
    "evidence_kind": EVIDENCE_KIND,
    "verification_method": VERIFICATION_METHOD,
    "verification_outcome": VERIFICATION_OUTCOME,
}


def upgrade() -> None:
    bind = op.get_bind()
    for name, labels in _ENUMS.items():
        postgresql.ENUM(*labels, name=name, create_type=False).create(bind, checkfirst=True)

    target_kind = postgresql.ENUM(*TARGET_KIND, name="target_kind", create_type=False)
    target_status = postgresql.ENUM(*TARGET_STATUS, name="target_status", create_type=False)

    op.create_table(
        "targets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", target_kind, nullable=False),
        # Kept alongside the normalized form because a confusable name has to be
        # displayable as the user typed it (research R1).
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=True),
        sa.Column("address", postgresql.INET(), nullable=True),
        sa.Column("network", postgresql.CIDR(), nullable=True),
        sa.Column("status", target_status, nullable=False, server_default="unverified"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_from_status", target_status, nullable=True),
        sa.Column("note", sa.String(2000), nullable=True),
        sa.Column(
            "labels",
            postgresql.ARRAY(sa.String(32)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # Exactly one value column per kind. Without this a single value can occupy two
        # columns, and the uniqueness expression below then sees two different targets.
        sa.CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL"
            " AND address IS NULL AND network IS NULL)"
            " OR (kind = 'address' AND address IS NOT NULL"
            " AND normalized_value IS NULL AND network IS NULL)"
            " OR (kind = 'range' AND network IS NOT NULL"
            " AND normalized_value IS NULL AND address IS NULL)",
            name="ck_targets_kind_value_consistent",
        ),
        sa.CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name="ck_targets_retired_at_consistent",
        ),
        # A retired target must say what it was, and must not claim it was retired — that
        # would make restore a loop and leave `retired_at` answering nothing.
        sa.CheckConstraint(
            "(status = 'retired') = (retired_from_status IS NOT NULL)"
            " AND (retired_from_status IS DISTINCT FROM 'retired')",
            name="ck_targets_retired_from_status_consistent",
        ),
        # Verification survives retirement. `IS NOT DISTINCT FROM` rather than `=` so the
        # NULL `retired_from_status` of every live target yields FALSE and not UNKNOWN.
        sa.CheckConstraint(
            "(verified_at IS NOT NULL)"
            " = (status = 'verified'"
            " OR retired_from_status IS NOT DISTINCT FROM 'verified')",
            name="ck_targets_verified_at_consistent",
        ),
        sa.CheckConstraint("cardinality(labels) <= 16", name="ck_targets_label_count"),
        sa.CheckConstraint("'' <> ALL(labels)", name="ck_targets_label_non_empty"),
    )

    # Per project, over non-retired rows only: retirement frees the value (FR-033), the
    # same argument archival makes for project names in 0005.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_targets_project_value
            ON targets (project_id, kind,
                        COALESCE(normalized_value, host(address), text(network)))
         WHERE status <> 'retired'
        """
    )

    op.execute(
        """
        CREATE INDEX ix_targets_project_status_created
            ON targets (project_id, status, created_at DESC)
        """
    )

    op.create_table(
        "target_attestations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attested_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        # Stored in full rather than referenced by version id: a reference would make the
        # claim mean whatever that version says *today*, and the record is of what the
        # user was actually shown (FR-002, ruling D5).
        sa.Column("statement_text", sa.Text(), nullable=False),
        sa.Column("statement_version", sa.String(32), nullable=False),
        sa.Column(
            "attested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.execute("CREATE INDEX ix_target_attestations_target ON target_attestations (target_id)")


def downgrade() -> None:
    op.drop_index("ix_target_attestations_target", table_name="target_attestations")
    op.drop_table("target_attestations")
    op.drop_index("ix_targets_project_status_created", table_name="targets")
    op.drop_index("ux_targets_project_value", table_name="targets")
    op.drop_table("targets")
    for name in _ENUMS:
        op.execute(f"DROP TYPE IF EXISTS {name}")
