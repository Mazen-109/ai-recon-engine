"""T025 — the fourteen Spec 003 actions, added to the `audit_action` type.

**No task asked for this migration, and without it T025 ships broken.** T025 reads "add
the fourteen new `AuditAction` members and extend the `sanitize_metadata` allowlist" —
both of which are Python. `audit_action` is a PostgreSQL enum created by `0002` with
sixteen labels, and `audit_entries.action` is that type. A Python enum member with no
matching label does not fail at import, at startup, or in any unit test: it fails on the
first `INSERT`, which is the first time a target is created, which is the first user-facing
action Spec 003 has. Adding members to a mapped enum is a schema change wearing the
clothes of a constant.

**`ALTER TYPE … ADD VALUE` is one-way, and this file's `downgrade()` is where that
becomes visible.** PostgreSQL cannot remove a label from an enum. Reversing this means
building the sixteen-label type again and moving the column onto it, which is what
`downgrade()` does — and the `USING action::text::audit_action` cast **fails, loudly, if
any row already holds one of these fourteen.**

That refusal is the design and not a limitation to work around. `audit_entries` is
append-only: no `UPDATE`, no `DELETE`, a trigger and a revoked privilege enforcing it.
A downgrade that quietly deleted the rows it could not represent would be the one
operation the entire table is built to make impossible, performed by the tooling rather
than by an attacker. So a rollback past this revision is possible exactly while no target
has been audited, and refuses once one has. The operator is told which, by a constraint
violation naming the column.

Revision ID: 0010_target_audit_actions
Revises: 0009_resolver_functions
"""

from __future__ import annotations

from alembic import op

revision: str = "0010_target_audit_actions"
down_revision: str | None = "0009_resolver_functions"
branch_labels: str | None = None
depends_on: str | None = None

#: The sixteen `0002` created, in its order. Restated rather than imported: a downgrade
#: has to rebuild the type this revision found, and importing the tuple from `0002` would
#: make that "whatever `0002` says today" — which is the wrong reference for a rollback,
#: because a later edit there would silently change what this file restores.
ORIGINAL_ACTIONS = (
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

#: In the order `data-model.md` §Audit actions lists them. Enum label order is stable and
#: is what `ORDER BY action` sorts by, so keeping it deliberate costs nothing now and
#: cannot be corrected later without this same one-way problem.
NEW_ACTIONS = (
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
)


def upgrade() -> None:
    # `IF NOT EXISTS` so a re-run over a partially applied revision is a no-op rather than
    # an error. PostgreSQL 12+ permits ADD VALUE inside a transaction block; the new label
    # cannot be *used* until this transaction commits, which is why nothing below writes
    # a row with one.
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    labels = ", ".join(f"'{action}'" for action in ORIGINAL_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_targets")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    # The cast is the gate. A row holding one of the fourteen cannot be represented in the
    # type being restored, and PostgreSQL refuses the whole statement rather than dropping
    # it — see the module docstring on why refusing is correct for this table.
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_targets")
