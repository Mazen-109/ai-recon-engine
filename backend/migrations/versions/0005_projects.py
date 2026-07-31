"""T091 — the projects table (FR-016 to FR-021).

**Numbered 0005, not 0004.** `0004_preauth_policies` was added during Phase 3
verification; two revisions sharing a number leaves Alembic with two heads it cannot
resolve.

The partial unique index is the load-bearing piece and each of its three properties was a
decision:

* scoped to `organization_id` — two tenants may both have an "Acme Corp" project, and a
  global index would also leak that a name is taken elsewhere;
* `lower(btrim(name))` — "Acme " and "acme" collide, which is what a user expects when
  they cannot see the difference;
* `WHERE status = 'active'` — archiving frees the name. Otherwise an archived project the
  user can no longer see permanently squats a name they want back.

Revision ID: 0005_projects
Revises: 0004_preauth_policies
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import drop_tenant_rls, enable_tenant_rls, grant_app_crud

revision: str = "0005_projects"
down_revision: str | None = "0004_preauth_policies"
branch_labels: str | None = None
depends_on: str | None = None

PROJECT_STATUS = ("active", "archived")


def upgrade() -> None:
    project_status = postgresql.ENUM(*PROJECT_STATUS, name="project_status", create_type=False)
    project_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("status", project_status, nullable=False, server_default="active"),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("length(btrim(name)) BETWEEN 1 AND 64", name="ck_projects_name_length"),
        sa.CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)",
            name="ck_projects_archived_at_consistent",
        ),
    )

    # Uniqueness per organization, case- and whitespace-insensitive, active rows only.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_projects_org_active_name
            ON projects (organization_id, lower(btrim(name)))
         WHERE status = 'active'
        """
    )

    # Serves the default listing and its stable ordering (FR-024).
    op.execute(
        """
        CREATE INDEX ix_projects_org_status_updated
            ON projects (organization_id, status, updated_at DESC)
        """
    )

    enable_tenant_rls("projects")
    grant_app_crud("projects")


def downgrade() -> None:
    drop_tenant_rls("projects")
    op.drop_index("ix_projects_org_status_updated", table_name="projects")
    op.drop_index("uq_projects_org_active_name", table_name="projects")
    op.drop_table("projects")
    op.execute("DROP TYPE IF EXISTS project_status")
