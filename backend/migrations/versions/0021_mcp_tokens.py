"""0021 — Spec 007: the `mcp_access_tokens` table and its three `audit_action` labels.

This revision does two coupled things, both prerequisites for the local MCP gateway:

1. Creates `mcp_access_tokens` — the credential an MCP client (e.g. Claude Desktop)
   presents to authenticate. It is a tenant table: `organization_id` is NOT NULL and the
   table is `FORCE ROW LEVEL SECURITY`, so a token is only ever visible within its own
   organization. The secret is never stored — only its keyed hash (`token_hash`, unique)
   and a non-secret `token_prefix` for listings.

2. Adds `mcp_token.issued`, `mcp_token.revoked`, and `mcp.session.authenticated` to the
   `audit_action` enum. As with `0018` through `0020`, a Python `AuditAction` member with no
   matching label does not fail until the first `INSERT`; the migration is what makes the
   labels exist in the type.

`ALTER TYPE … ADD VALUE` is one-way, so `downgrade` rebuilds the type without the three new
labels and casts the column back — a cast that **refuses, loudly, if any row already holds
one**, because `audit_entries` is append-only. A rollback past this revision is possible
exactly while no MCP token has been issued, revoked, or used.

Revision ID: 0021_mcp_tokens
Revises: 0020_payload_audit_actions

(The id is kept to 32 characters — Alembic stores it in `alembic_version.version_num`,
a `varchar(32)`.)
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers.rls import drop_tenant_rls, enable_tenant_rls, grant_app_crud

revision: str = "0021_mcp_tokens"
down_revision: str | None = "0020_payload_audit_actions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Spec 007, data-model.md §Audit actions.
NEW_ACTIONS: tuple[str, ...] = (
    "mcp_token.issued",
    "mcp_token.revoked",
    "mcp.session.authenticated",
)

#: The `audit_action` labels this revision found (the 58 present after `0020`), restated
#: rather than imported so the downgrade rebuilds the type as it was. 55 before `0020`
#: plus `0020`'s three `payload.*` = 58.
PRIOR_ACTIONS: tuple[str, ...] = (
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
    "target.created",
    "target.updated",
    "target.retired",
    "target.restored",
    "target.deleted",
    "target.exclusion_added",
    "target.exclusion_removed",
    "target.verification_issued",
    "target.verification_attempted",
    "grant.recorded",
    "grant.amended",
    "grant.revoked",
    "grant.target_attached",
    "grant.target_detached",
    "scan.created",
    "scan.refused",
    "scan.cancelled",
    "scan.retried",
    "scan.succeeded",
    "scan.failed",
    "scan.blocked",
    "mfa.enrollment_started",
    "mfa.factor_activated",
    "mfa.factor_replaced",
    "mfa.factor_removed",
    "mfa.challenge_succeeded",
    "mfa.challenge_failed",
    "mfa.throttled",
    "mfa.code_send_limited",
    "mfa.recovery_code_used",
    "mfa.recovery_codes_regenerated",
    "mfa.reauthenticated",
    "recovery.started",
    "recovery.reminded",
    "recovery.cancelled",
    "recovery.completed",
    "scan.dispatched",
    "scan.expiry_stopped",
    "bridge.configured",
    "payload.requested",
    "payload.generated",
    "payload.failed",
)


def upgrade() -> None:
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")

    op.create_table(
        "mcp_access_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        # The user the session acts as. Deleting the user revokes the token with them.
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        # Keyed hash of the secret — never the secret itself.
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("token_prefix", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        # Mandatory expiry (FR-005): a token past this authenticates nothing.
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        # A presented token must resolve to at most one row.
        sa.UniqueConstraint("token_hash", name="uq_mcp_tokens_token_hash"),
    )
    # The common lookup: a tenant's tokens, newest first.
    op.create_index(
        "ix_mcp_tokens_org_created",
        "mcp_access_tokens",
        ["organization_id", "created_at"],
    )
    enable_tenant_rls("mcp_access_tokens")
    grant_app_crud("mcp_access_tokens")


def downgrade() -> None:
    drop_tenant_rls("mcp_access_tokens")
    op.drop_table("mcp_access_tokens")

    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_mcp")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_mcp")
