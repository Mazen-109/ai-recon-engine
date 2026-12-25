"""0017 — Spec 006: the HexStrike execution backend's result store.

Four tenant-owned tables, all forced under RLS with CRUD for ``recon_app``, plus a
nullable ``profile`` column on ``scans``. The tables are the seed the Spec 007 results
workspace will read: normalized ``observations`` referencing bounded ``evidence_blobs``,
``generated_artifacts`` (MSFVenom payloads), and ``bridge_configs`` (the Burp proxy).

Following 0013, ``kind``/``scope`` are **text under CHECK**, not PostgreSQL enums, so a
label a later spec adds is one statement in either direction. The value lists are restated
here rather than imported: a migration describes the schema as it was written, not as the
model says today.

Revision ID: 0017_hexstrike_backend
Revises: 0016_second_factors
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import drop_tenant_rls, enable_tenant_rls, grant_app_crud

revision: str = "0017_hexstrike_backend"
down_revision: str | None = "0016_second_factors"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES: tuple[str, ...] = (
    "evidence_blobs",
    "observations",
    "generated_artifacts",
    "bridge_configs",
)

# Restated from the models (observation.ObservationKind, generated_artifact.ArtifactKind,
# bridge_config.BridgeScope/BridgeKind) — the migration's own copy.
_OBSERVATION_KINDS = (
    "asset",
    "host",
    "dns_record",
    "technology",
    "open_port",
    "web_finding",
    "other",
)
_ARTIFACT_KINDS = ("msfvenom_payload",)
_BRIDGE_SCOPES = ("tenant_default", "scan")
_BRIDGE_KINDS = ("burp",)


def _in(column: str, values: tuple[str, ...]) -> str:
    joined = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({joined})"


def upgrade() -> None:
    op.add_column("scans", sa.Column("profile", sa.Text(), nullable=True))
    # Per-tool run/fail for a HexStrike attempt (data-model §State & lifecycle): a partial
    # failure stores its successful observations and still records which tools failed.
    op.add_column(
        "scan_attempts",
        sa.Column(
            "tool_outcomes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )

    # ── evidence_blobs (before observations, which reference it) ──────────────
    op.create_table(
        "evidence_blobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("truncated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_evidence_blobs_scan", "evidence_blobs", ["organization_id", "scan_id"])

    # ── observations ──────────────────────────────────────────────────────────
    op.create_table(
        "observations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "target_id", sa.Uuid(), sa.ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("basis_grant_id", sa.Uuid(), nullable=True),
        sa.Column(
            "evidence_blob_id",
            sa.Uuid(),
            sa.ForeignKey("evidence_blobs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(_in("kind", _OBSERVATION_KINDS), name="ck_observations_kind"),
    )
    op.create_index("ix_observations_scan", "observations", ["organization_id", "scan_id"])
    op.create_index("ix_observations_target", "observations", ["organization_id", "target_id"])

    # ── generated_artifacts ───────────────────────────────────────────────────
    op.create_table(
        "generated_artifacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "engagement_target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("basis_grant_id", sa.Uuid(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(_in("kind", _ARTIFACT_KINDS), name="ck_generated_artifacts_kind"),
    )
    op.create_index(
        "ix_generated_artifacts_engagement",
        "generated_artifacts",
        ["organization_id", "engagement_target_id"],
    )

    # ── bridge_configs ────────────────────────────────────────────────────────
    op.create_table(
        "bridge_configs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("upstream_endpoint", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(_in("scope", _BRIDGE_SCOPES), name="ck_bridge_scope"),
        sa.CheckConstraint(_in("kind", _BRIDGE_KINDS), name="ck_bridge_kind"),
        sa.CheckConstraint(
            "(scope = 'scan' AND scan_id IS NOT NULL)"
            " OR (scope = 'tenant_default' AND scan_id IS NULL)",
            name="ck_bridge_scope_scan_consistent",
        ),
    )
    op.create_index("ix_bridge_configs_scan", "bridge_configs", ["organization_id", "scan_id"])

    # ── Tenancy and privileges ────────────────────────────────────────────────
    for table in _TABLES:
        enable_tenant_rls(table)
        grant_app_crud(table)


def downgrade() -> None:
    for table in reversed(_TABLES):
        drop_tenant_rls(table)
    op.drop_table("bridge_configs")
    op.drop_table("generated_artifacts")
    op.drop_table("observations")
    op.drop_table("evidence_blobs")
    op.drop_column("scan_attempts", "tool_outcomes")
    op.drop_column("scans", "profile")
