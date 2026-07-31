"""T071 — identity tables: organizations, users, sessions, one_time_tokens.

Ordering note: ``organizations.owner_user_id`` and ``users.organization_id`` reference
each other. The constraint is added *after* both tables exist and is declared
``DEFERRABLE INITIALLY DEFERRED`` so registration can insert both rows in a single
transaction (data-model.md).

This migration also attaches the two foreign keys ``audit_entries`` has been missing.
Migration 0002 created that table with bare ``uuid`` columns because the tables it
references did not exist yet, while the ORM model has always declared the
relationships — so the database has been permitting audit rows that point at
organizations and users which never existed. Adding them here is the first moment it
is possible.

Revision ID: 0003_identity
Revises: 0002_audit
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import drop_tenant_rls, enable_tenant_rls, grant_app_crud

revision: str = "0003_identity"
down_revision: str | None = "0002_audit"
branch_labels: str | None = None
depends_on: str | None = None

USER_STATUS = ("pending_confirmation", "active", "suspended")
REVOKED_REASON = (
    "logout",
    "password_change",
    "user_revoked",
    "reuse_detected",
    "expired",
    # Normal refresh supersession. Distinct from `logout` so the session list and
    # audit trail do not show a sign-out on every token rotation.
    "rotated",
)
TOKEN_PURPOSE = ("email_confirmation", "password_reset")

AUTH_ROLE = "recon_auth"


def upgrade() -> None:
    user_status = postgresql.ENUM(*USER_STATUS, name="user_status", create_type=False)
    revoked_reason = postgresql.ENUM(
        *REVOKED_REASON, name="session_revoked_reason", create_type=False
    )
    token_purpose = postgresql.ENUM(*TOKEN_PURPOSE, name="token_purpose", create_type=False)
    for enum_type in (user_status, revoked_reason, token_purpose):
        enum_type.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("email_normalized", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("status", user_status, nullable=False, server_default="pending_confirmation"),
        sa.Column("display_name", sa.String(100), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("email_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "password_changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_users_organization", "users", ["organization_id"])

    # The circular pair. Deferred so both rows land in one transaction.
    op.create_foreign_key(
        "fk_organizations_owner_user",
        "organizations",
        "users",
        ["owner_user_id"],
        ["id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_foreign_key(
        "fk_users_organization",
        "users",
        "organizations",
        ["organization_id"],
        ["id"],
        deferrable=True,
        initially="DEFERRED",
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("refresh_token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("previous_session_id", sa.Uuid(), sa.ForeignKey("sessions.id"), nullable=True),
        sa.Column(
            "auth_factors",
            postgresql.ARRAY(sa.String(32)),
            nullable=False,
            server_default=sa.text("ARRAY['password']::varchar[]"),
        ),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "last_active_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", revoked_reason, nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
    )
    op.create_index("ix_sessions_user_revoked", "sessions", ["user_id", "revoked_at"])
    op.create_index("ix_sessions_family", "sessions", ["family_id"])
    op.create_index("ix_sessions_expires", "sessions", ["expires_at"])

    op.create_table(
        "one_time_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("purpose", token_purpose, nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_one_time_tokens_user_purpose", "one_time_tokens", ["user_id", "purpose", "consumed_at"]
    )
    op.create_index("ix_one_time_tokens_expires", "one_time_tokens", ["expires_at"])

    for table in ("organizations", "users", "sessions", "one_time_tokens"):
        column = "id" if table == "organizations" else "organization_id"
        enable_tenant_rls(table, column=column)
        grant_app_crud(table)

    # Referential integrity for audit_entries, deferred from 0002 until now.
    op.create_foreign_key(
        "fk_audit_entries_organization",
        "audit_entries",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_audit_entries_actor_user",
        "audit_entries",
        "users",
        ["actor_user_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # Pre-authentication reads (research.md R2). Sign-in resolves an address to a user
    # before any organization context exists, so it cannot run under a tenant policy.
    # The grant is column-scoped: no display name, no other table.
    op.execute(
        f"GRANT SELECT (id, organization_id, email_normalized, password_hash, status, "
        f"password_changed_at) ON users TO {AUTH_ROLE}"
    )
    op.execute(f"GRANT SELECT, UPDATE ON one_time_tokens TO {AUTH_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON one_time_tokens FROM {AUTH_ROLE}")
    op.execute(f"REVOKE ALL ON users FROM {AUTH_ROLE}")

    op.drop_constraint("fk_audit_entries_actor_user", "audit_entries", type_="foreignkey")
    op.drop_constraint("fk_audit_entries_organization", "audit_entries", type_="foreignkey")

    for table in ("one_time_tokens", "sessions", "users", "organizations"):
        drop_tenant_rls(table)

    op.drop_table("one_time_tokens")
    op.drop_table("sessions")
    op.drop_constraint("fk_users_organization", "users", type_="foreignkey")
    op.drop_constraint("fk_organizations_owner_user", "organizations", type_="foreignkey")
    op.drop_table("users")
    op.drop_table("organizations")

    for name in ("token_purpose", "session_revoked_reason", "user_status"):
        op.execute(f"DROP TYPE IF EXISTS {name}")
