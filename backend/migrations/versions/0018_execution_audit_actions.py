"""0018 — Spec 006: the two HexStrike execution actions, added to `audit_action`.

Like `0010` and the scan/MFA revisions before it, this is a schema change wearing the
clothes of a Python constant: `AuditAction` gains `scan.dispatched` and
`scan.expiry_stopped`, and a Python enum member with no matching `audit_action` label does
not fail until the first `INSERT` — which, for `scan.dispatched`, is the first HexStrike
scan that runs. The migration is what makes the two labels exist in the type.

`ALTER TYPE … ADD VALUE` is one-way (PostgreSQL cannot drop an enum label), so `downgrade`
rebuilds the type without the two new labels and casts the column back — a cast that
**refuses, loudly, if any row already holds one of them**, because `audit_entries` is
append-only and a rollback that silently dropped rows it could not represent would be the
one operation the whole table is built to prevent. That is the design, not a limitation:
a rollback past this revision is possible exactly while no HexStrike scan has been audited.

Revision ID: 0018_execution_audit_actions
Revises: 0017_hexstrike_backend
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018_execution_audit_actions"
down_revision: str | None = "0017_hexstrike_backend"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Spec 006, data-model.md §Audit actions, in order.
NEW_ACTIONS: tuple[str, ...] = (
    "scan.dispatched",
    "scan.expiry_stopped",
)

#: The `audit_action` labels this revision found, restated rather than imported so the
#: downgrade rebuilds the type as it was, not as a later edit elsewhere would describe it.
#: Spec 001's 16 + Spec 003's 14 + Spec 004's 7 + Spec 005's 15 = 52, in declaration order.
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
)


def upgrade() -> None:
    # `IF NOT EXISTS` so a re-run over a partially applied revision is a no-op. PostgreSQL
    # 12+ permits ADD VALUE inside a transaction block; the new label cannot be *used*
    # until this transaction commits, which is why nothing here writes a row with one.
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_execution")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    # The cast is the gate: a row holding one of the two new labels cannot be represented
    # in the restored type, and PostgreSQL refuses the whole statement rather than dropping
    # it. See the module docstring on why refusing is correct for an append-only table.
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_execution")
