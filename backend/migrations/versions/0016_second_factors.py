"""0016 — second factors, recovery codes, pending sign-ins and delayed recovery (Spec 005).

`specs/005-mfa/data-model.md` is the specification; the four model modules are the second
description that `test_model_metadata.py` compares against this one.

**Kinds and states are CHECK-constrained text, not PostgreSQL enums.** Spec 004's tables
set that convention (`0013`, `0014`) because a CHECK can be replaced in both directions and
an enum label cannot be removed. The two existing enums this revision extends,
`audit_action` and `session_revoked_reason`, stay enums, and their downgrade carries
`0010`'s one-way gate: it refuses once a row holds a label this revision added.

**`recon_maint` may delete pending enrollments and never an active factor.** Its policy on
`second_factors` matches `status = 'pending'` only, so the retention purge cannot remove
someone's protection even if its SQL were wrong. That limit is the database's, not the
purge's.

**`recon_app` gets no DELETE on `pending_sign_ins` or `recovery_requests`.** A pending
sign-in ends by being completed or voided, and a recovery by being cancelled or completed;
both are UPDATEs, and the rows are the record of what happened.

Revision ID: 0016_second_factors
Revises: 0015_dashboard_scan_indexes
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import APP_ROLE, drop_tenant_rls, enable_tenant_rls

revision: str = "0016_second_factors"
down_revision: str | None = "0015_dashboard_scan_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAINT_ROLE = "recon_maint"

FACTOR_KINDS = ("totp", "email_code", "sms_code")
FACTOR_STATUSES = ("pending", "active")
SENT_CODE_KINDS = ("email_code", "sms_code")
CANCELLED_BY = ("second_factor_sign_in", "session", "link")
CHANNELS = ("email", "sms")

#: `0014`'s five, restated for the downgrade, then this revision's eleven.
PRIOR_MESSAGE_KINDS = (
    "confirmation",
    "confirmation_resend",
    "password_reset",
    "duplicate_registration",
    "password_changed",
)
NEW_MESSAGE_KINDS = (
    "second_factor_code",
    "factor_added",
    "factor_replaced",
    "factor_removed",
    "recovery_code_used",
    "recovery_codes_regenerated",
    "second_factor_throttled",
    "recovery_started",
    "recovery_reminder",
    "recovery_cancelled",
    "recovery_completed",
)

PRIOR_INSTRUCTION_KINDS = ("scan.run", "scan.lease_check", "scan.deadline", "message.deliver")
NEW_INSTRUCTION_KINDS = ("recovery.remind", "recovery.complete", "message.scrub")

#: `0003`'s six reasons, restated for the downgrade.
PRIOR_REVOKED_REASONS = (
    "logout",
    "password_change",
    "user_revoked",
    "reuse_detected",
    "expired",
    "rotated",
)
NEW_REVOKED_REASONS = ("factor_change", "recovery_completed")

#: data-model.md §Audit actions, in that order: enum label order is permanent.
NEW_ACTIONS = (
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
)

#: Every label `audit_action` held at `0015`: `0013`'s list plus its seven.
PRIOR_ACTIONS = (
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
)

TABLES = ("second_factors", "recovery_codes", "pending_sign_ins", "recovery_requests")


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _owner_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
    ]


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    # ── second_factors ───────────────────────────────────────────────────────
    op.create_table(
        "second_factors",
        *_owner_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("sealed_secret", sa.LargeBinary(), nullable=True),
        sa.Column("sealed_phone", sa.LargeBinary(), nullable=True),
        sa.Column("phone_last_digits", sa.String(2), nullable=True),
        sa.Column("last_accepted_step", sa.BigInteger(), nullable=True),
        sa.Column("enrollment_code_hash", sa.LargeBinary(), nullable=True),
        _at("enrollment_code_expires_at"),
        sa.Column("enrollment_codes_sent", sa.SmallInteger(), nullable=False, server_default="0"),
        _at("expires_at"),
        _at("proved_at"),
        _at("last_used_at"),
        _now("created_at"),
        sa.CheckConstraint(_in("kind", FACTOR_KINDS), name="ck_second_factors_kind"),
        sa.CheckConstraint(_in("status", FACTOR_STATUSES), name="ck_second_factors_status"),
        # An authenticator has a secret and only an authenticator does; an SMS factor has a
        # phone and its two display digits, and only an SMS factor does.
        sa.CheckConstraint(
            "(kind = 'totp') = (sealed_secret IS NOT NULL)", name="ck_second_factors_secret"
        ),
        sa.CheckConstraint(
            "(kind = 'sms_code') = (sealed_phone IS NOT NULL AND phone_last_digits IS NOT NULL)",
            name="ck_second_factors_phone",
        ),
        sa.CheckConstraint(
            "status <> 'pending' OR expires_at IS NOT NULL", name="ck_second_factors_pending"
        ),
        sa.CheckConstraint(
            "status <> 'active' OR proved_at IS NOT NULL", name="ck_second_factors_active"
        ),
        sa.CheckConstraint("enrollment_codes_sent >= 0", name="ck_second_factors_codes_sent"),
    )
    # D8: one active factor of each kind. And one enrollment in progress per kind, so two
    # tabs cannot race to activate different secrets (spec, Edge Cases).
    op.create_index(
        "uq_second_factors_active_kind",
        "second_factors",
        ["user_id", "kind"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_second_factors_pending_kind",
        "second_factors",
        ["user_id", "kind"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )

    # ── recovery_codes ───────────────────────────────────────────────────────
    op.create_table(
        "recovery_codes",
        *_owner_columns(),
        sa.Column("set_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False, unique=True),
        _at("used_at"),
        _now("created_at"),
    )
    op.create_index("ix_recovery_codes_user", "recovery_codes", ["user_id", "used_at"])

    # ── pending_sign_ins ─────────────────────────────────────────────────────
    op.create_table(
        "pending_sign_ins",
        *_owner_columns(),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("failed_attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sent_code_hash", sa.LargeBinary(), nullable=True),
        sa.Column("sent_code_kind", sa.Text(), nullable=True),
        _at("sent_code_expires_at"),
        sa.Column("codes_sent", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _at("completed_at"),
        _at("voided_at"),
        _now("created_at"),
        sa.CheckConstraint(
            f"sent_code_kind IS NULL OR {_in('sent_code_kind', SENT_CODE_KINDS)}",
            name="ck_pending_sign_ins_sent_code_kind",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR voided_at IS NULL", name="ck_pending_sign_ins_one_end"
        ),
        sa.CheckConstraint(
            "failed_attempts >= 0 AND codes_sent >= 0", name="ck_pending_sign_ins_counts"
        ),
    )
    op.create_index("ix_pending_sign_ins_expires", "pending_sign_ins", ["expires_at"])

    # ── recovery_requests ────────────────────────────────────────────────────
    op.create_table(
        "recovery_requests",
        *_owner_columns(),
        sa.Column("cancel_token_hash", sa.LargeBinary(), nullable=False, unique=True),
        _now("started_at"),
        sa.Column("started_ip", postgresql.INET(), nullable=True),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        _at("reminded_at"),
        _at("cancelled_at"),
        sa.Column("cancelled_by", sa.Text(), nullable=True),
        _at("completed_at"),
        sa.CheckConstraint(
            "cancelled_at IS NULL OR completed_at IS NULL", name="ck_recovery_requests_one_end"
        ),
        sa.CheckConstraint(
            f"(cancelled_at IS NULL) = (cancelled_by IS NULL) "
            f"AND (cancelled_by IS NULL OR {_in('cancelled_by', CANCELLED_BY)})",
            name="ck_recovery_requests_cancelled_by",
        ),
        sa.CheckConstraint("effective_at > started_at", name="ck_recovery_requests_wait"),
    )
    # FR-034: one pending recovery per account, so a second start finds the first.
    op.create_index(
        "uq_recovery_requests_pending",
        "recovery_requests",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("cancelled_at IS NULL AND completed_at IS NULL"),
    )

    # ── Tenancy and grants ───────────────────────────────────────────────────
    for table in TABLES:
        enable_tenant_rls(table)
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON second_factors TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON recovery_codes TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON pending_sign_ins TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON recovery_requests TO {APP_ROLE}")

    op.execute(f"GRANT SELECT, DELETE ON pending_sign_ins TO {MAINT_ROLE}")
    op.execute(
        f"""
        CREATE POLICY pending_sign_ins_maintenance ON pending_sign_ins
            FOR ALL TO {MAINT_ROLE} USING (true) WITH CHECK (true)
        """
    )
    op.execute(f"GRANT SELECT, DELETE ON second_factors TO {MAINT_ROLE}")
    op.execute(
        f"""
        CREATE POLICY second_factors_maintenance ON second_factors
            FOR ALL TO {MAINT_ROLE}
            USING (status = 'pending') WITH CHECK (status = 'pending')
        """
    )

    # ── Existing tables ──────────────────────────────────────────────────────
    op.add_column(
        "sessions", sa.Column("reauthenticated_at", sa.DateTime(timezone=True), nullable=True)
    )

    op.add_column(
        "outbound_messages",
        sa.Column("channel", sa.Text(), nullable=False, server_default="email"),
    )
    op.create_check_constraint(
        "ck_outbound_messages_channel", "outbound_messages", _in("channel", CHANNELS)
    )
    op.drop_constraint("ck_outbound_messages_kind", "outbound_messages", type_="check")
    op.create_check_constraint(
        "ck_outbound_messages_kind",
        "outbound_messages",
        _in("kind", PRIOR_MESSAGE_KINDS + NEW_MESSAGE_KINDS),
    )

    op.drop_constraint("ck_outbox_kind", "outbox_instructions", type_="check")
    op.create_check_constraint(
        "ck_outbox_kind",
        "outbox_instructions",
        _in("kind", PRIOR_INSTRUCTION_KINDS + NEW_INSTRUCTION_KINDS),
    )

    # ── Enum labels: one-way, see the module docstring ───────────────────────
    for reason in NEW_REVOKED_REASONS:
        op.execute(f"ALTER TYPE session_revoked_reason ADD VALUE IF NOT EXISTS '{reason}'")
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    # The audit type first, as `0013` does: once any MFA event is audited the cast refuses
    # and nothing below runs.
    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_factors")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_factors")

    reasons = ", ".join(f"'{reason}'" for reason in PRIOR_REVOKED_REASONS)
    op.execute("ALTER TYPE session_revoked_reason RENAME TO session_revoked_reason_with_factors")
    op.execute(f"CREATE TYPE session_revoked_reason AS ENUM ({reasons})")
    op.execute(
        "ALTER TABLE sessions ALTER COLUMN revoked_reason TYPE session_revoked_reason "
        "USING revoked_reason::text::session_revoked_reason"
    )
    op.execute("DROP TYPE session_revoked_reason_with_factors")

    # A CHECK narrowed back refuses rows it no longer allows, which is the same gate: a
    # rollback past this revision is possible while no MFA instruction or message exists.
    op.drop_constraint("ck_outbox_kind", "outbox_instructions", type_="check")
    op.create_check_constraint(
        "ck_outbox_kind", "outbox_instructions", _in("kind", PRIOR_INSTRUCTION_KINDS)
    )
    op.drop_constraint("ck_outbound_messages_kind", "outbound_messages", type_="check")
    op.create_check_constraint(
        "ck_outbound_messages_kind", "outbound_messages", _in("kind", PRIOR_MESSAGE_KINDS)
    )
    op.drop_constraint("ck_outbound_messages_channel", "outbound_messages", type_="check")
    op.drop_column("outbound_messages", "channel")
    op.drop_column("sessions", "reauthenticated_at")

    op.execute("DROP POLICY IF EXISTS second_factors_maintenance ON second_factors")
    op.execute("DROP POLICY IF EXISTS pending_sign_ins_maintenance ON pending_sign_ins")
    for table in TABLES:
        op.execute(f"REVOKE ALL ON {table} FROM {APP_ROLE}")
        op.execute(f"REVOKE ALL ON {table} FROM {MAINT_ROLE}")
        drop_tenant_rls(table)
    for table in reversed(TABLES):
        op.drop_table(table)
