"""Create the append-only audit trail.

Revision ID: 0002_audit
Revises: 0001_roles
Create Date: 2026-07-29

research.md R5 — the application must not be able to modify or delete an audit entry.
Two independent barriers, because the constitution says "cannot", not "does not":

1. ``UPDATE`` and ``DELETE`` are revoked from ``recon_app``. This is what actually
   makes immutability true.
2. A ``BEFORE UPDATE OR DELETE`` trigger raises regardless of role, catching a future
   migration that re-grants by accident.

The table is created before ``organizations`` and ``users`` exist, so its foreign
keys are added in 0003 once those tables are in place.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import APP_ROLE, enable_tenant_rls, grant_app_append_only

revision: str = "0002_audit"
down_revision: str | None = "0001_roles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUDIT_ACTIONS = (
    "user.registered",
    "user.email_confirmed",
    "auth.login_succeeded",
    "auth.login_failed",
    "auth.logout",
    "auth.throttled",
    "auth.password_changed",
    "auth.password_reset_requested",
    "auth.password_reset_completed",
    "session.revoked",
    "session.reuse_detected",
    "project.created",
    "project.renamed",
    "project.archived",
    "project.restored",
    "project.deleted",
)


def upgrade() -> None:
    audit_action = postgresql.ENUM(*AUDIT_ACTIONS, name="audit_action", create_type=False)
    audit_outcome = postgresql.ENUM("success", "failure", name="audit_outcome", create_type=False)
    audit_action.create(op.get_bind(), checkfirst=True)
    audit_outcome.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "audit_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", audit_action, nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=True),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("outcome", audit_outcome, nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_audit_entries_org_occurred", "audit_entries", ["organization_id", "occurred_at"]
    )
    op.create_index(
        "ix_audit_entries_actor_occurred", "audit_entries", ["actor_user_id", "occurred_at"]
    )
    op.create_index("ix_audit_entries_correlation", "audit_entries", ["correlation_id"])

    enable_tenant_rls("audit_entries")
    grant_app_append_only("audit_entries")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_entries_immutable()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION
                'audit_entries is append-only: % is not permitted', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_entries_no_mutation
            BEFORE UPDATE OR DELETE ON audit_entries
            FOR EACH ROW EXECUTE FUNCTION audit_entries_immutable();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_entries_no_mutation ON audit_entries")
    op.execute("DROP FUNCTION IF EXISTS audit_entries_immutable()")
    op.execute(f"REVOKE ALL ON audit_entries FROM {APP_ROLE}")
    op.drop_index("ix_audit_entries_correlation", table_name="audit_entries")
    op.drop_index("ix_audit_entries_actor_occurred", table_name="audit_entries")
    op.drop_index("ix_audit_entries_org_occurred", table_name="audit_entries")
    op.drop_table("audit_entries")
    op.execute("DROP TYPE IF EXISTS audit_outcome")
    op.execute("DROP TYPE IF EXISTS audit_action")
