"""0020 — Spec 006 US4: the three `payload.*` labels, added to `audit_action`.

Like `0018` and `0019` before it, this is a schema change wearing the clothes of Python
constants: `AuditAction` gains `payload.requested`, `payload.generated` and `payload.failed`,
and a Python enum member with no matching `audit_action` label does not fail until the first
`INSERT` — which here is the first time an MSFVenom payload is requested for an engagement.
The migration is what makes the labels exist in the type.

`ALTER TYPE … ADD VALUE` is one-way (PostgreSQL cannot drop an enum label), so `downgrade`
rebuilds the type without the new labels and casts the column back — a cast that **refuses,
loudly, if any row already holds one**, because `audit_entries` is append-only and a rollback
that silently dropped rows it could not represent would be the one operation the table is
built to prevent. A rollback past this revision is possible exactly while no payload has been
requested, generated, or refused.

Revision ID: 0020_payload_audit_actions
Revises: 0019_bridge_audit_action

(The id is kept to 32 characters — Alembic stores it in `alembic_version.version_num`,
a `varchar(32)`.)
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0020_payload_audit_actions"
down_revision: str | None = "0019_bridge_audit_action"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Spec 006, data-model.md §Audit actions.
NEW_ACTIONS: tuple[str, ...] = (
    "payload.requested",
    "payload.generated",
    "payload.failed",
)

#: The `audit_action` labels this revision found, restated rather than imported so the
#: downgrade rebuilds the type as it was. The 54 before 0018, 0018's two, and 0019's one = 55.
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
)


def upgrade() -> None:
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_payloads")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_payloads")
