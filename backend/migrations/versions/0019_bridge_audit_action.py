"""0019 — Spec 006 US3: the `bridge.configured` label, added to `audit_action`.

Like `0018` before it, this is a schema change wearing the clothes of a Python constant:
`AuditAction` gains `bridge.configured`, and a Python enum member with no matching
`audit_action` label does not fail until the first `INSERT` — which here is the first time a
Burp proxy bridge is configured for a scan or as a tenant default. The migration is what
makes the label exist in the type.

`ALTER TYPE … ADD VALUE` is one-way (PostgreSQL cannot drop an enum label), so `downgrade`
rebuilds the type without the new label and casts the column back — a cast that **refuses,
loudly, if any row already holds it**, because `audit_entries` is append-only and a rollback
that silently dropped rows it could not represent would be the one operation the table is
built to prevent. A rollback past this revision is possible exactly while no bridge has been
configured and audited.

Revision ID: 0019_bridge_audit_action
Revises: 0018_execution_audit_actions

(The id is kept to 32 characters — Alembic stores it in `alembic_version.version_num`,
a `varchar(32)` — so it reads short where the docstring carries the full intent.)
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0019_bridge_audit_action"
down_revision: str | None = "0018_execution_audit_actions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Spec 006, data-model.md §Audit actions.
NEW_ACTIONS: tuple[str, ...] = ("bridge.configured",)

#: The `audit_action` labels this revision found, restated rather than imported so the
#: downgrade rebuilds the type as it was. The 52 before 0018, plus 0018's two = 54.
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
)


def upgrade() -> None:
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_bridge")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_bridge")
