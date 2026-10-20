"""0013 — the scan engine: scans, their history, the outbox, and the relay role (T010-T014).

Four tables, all tenant-owned and forced under RLS, plus `recon_relay` — the one role in
this project that may read a table across organizations without being a cleanup job.
`data-model.md` is the specification of every column here; this file is its executable
form and the model module is the second description `test_model_metadata.py` compares.

**`state` and `reason` are text under CHECK constraints, not enum types.** `0010` shows the
cost of the alternative: a PostgreSQL enum label cannot be removed, so each label added
later is a migration with no clean way back. Spec 005 will add scan reasons. A CHECK is
replaced in one statement in either direction. The lists below restate `models/scan.py`
rather than importing it, because a migration must describe the schema as it was when the
migration was written, not as the application module says it is today.

**FR-008 is a partial unique index, not application code** (research R9). Two concurrent
requests that each check "no active scan" and then insert both succeed; the race is
exactly two scans of one target. The index makes the rule impossible to break rather than
unlikely to be broken.

**FR-012 has a trigger as well as a state machine.** `lifecycle.TRANSITIONS` refuses a
terminal edge in the application. The trigger refuses it in the database, for every role,
so a future code path that forgets the table cannot move a finished scan.

**`recon_relay` follows `0007`, not `BYPASSRLS`.** The relay is cross-tenant by definition
(research R4), and the project's settled answer to that shape — chosen three times now — is
a dedicated role with a policy on named tables. It reads exactly one table, whose rows are
ids and nothing else, and may update four bookkeeping columns. It holds no privilege on
`scans`, `targets`, or anything a tenant wrote.

**`scan_transitions` is append-only by privilege, not by trigger.** `audit_entries` refuses
`DELETE` for every role, which is right for an audit log. A transition row must instead go
when its scan goes (FR-034, clarified: deleting a target deletes its scans), and that
deletion is the foreign key's cascade — so `recon_app` loses `UPDATE` and `DELETE`, and
the cascade, which runs as the referencing table's owner, still works.

Revision ID: 0013_scan_engine
Revises: 0012_target_list_order
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from urllib.parse import unquote, urlsplit

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import (
    drop_tenant_rls,
    enable_tenant_rls,
    grant_app_append_only,
    grant_app_crud,
)

revision: str = "0013_scan_engine"
down_revision: str | None = "0012_target_list_order"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RELAY_ROLE = "recon_relay"

STATES = ("queued", "running", "cancelling", "succeeded", "failed", "blocked", "cancelled")
BLOCKED_REASONS = ("target_no_longer_eligible", "denied_by_denylist", "target_changed")
FAILED_REASONS = ("unresolvable", "timed_out", "retries_exhausted", "internal_error")
CANCEL_REASONS = ("cancelled_by_user", "target_deleted")
TRANSITION_ONLY_REASONS = ("retry_scheduled", "worker_lost")
ALL_REASONS = BLOCKED_REASONS + FAILED_REASONS + CANCEL_REASONS + TRANSITION_ONLY_REASONS
ATTEMPT_OUTCOMES = (
    "succeeded",
    "transient_error",
    "failed",
    "blocked",
    "cancelled",
    "lease_lost",
)
INSTRUCTION_KINDS = ("scan.run", "scan.lease_check", "scan.deadline", "message.deliver")
INSTRUCTION_STATUSES = ("pending", "dispatched", "done", "dead")
TERMINAL = ("succeeded", "failed", "blocked", "cancelled")

#: data-model.md §Audit actions, in that order — enum label order is permanent.
NEW_ACTIONS = (
    "scan.created",
    "scan.refused",
    "scan.cancelled",
    "scan.retried",
    "scan.succeeded",
    "scan.failed",
    "scan.blocked",
)

#: Every label `audit_action` held at `0012`: Spec 001's sixteen, then `0010`'s fourteen.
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
)

TABLES = ("scans", "scan_transitions", "scan_attempts", "outbox_instructions")


def _in(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _password_from_url(env_var: str, fallback: str) -> str:
    """The derivation `0001` and `0007` use: the role gets the password its URL carries.

    Same hazard as `0007`'s, and the same remedy: export `RELAY_DATABASE_URL` before
    migrating a real deployment, or rotate the password afterwards. The fallback exists
    because the test suite and CI create the role without it.
    """
    url = os.getenv(env_var, "")
    if not url:
        return fallback
    parsed = urlsplit(url)
    return unquote(parsed.password) if parsed.password else fallback


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _timestamps(*names: str, required: Sequence[str] = ()) -> list[sa.Column]:
    columns = []
    for name in names:
        if name in required:
            columns.append(
                sa.Column(
                    name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
                )
            )
        else:
            columns.append(sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    return columns


def upgrade() -> None:
    target_kind = postgresql.ENUM(name="target_kind", create_type=False)

    # ── scans (T010) ─────────────────────────────────────────────────────────
    op.create_table(
        "scans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "target_id", sa.Uuid(), sa.ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
        ),
        # The value **as it was at creation** (FR-003). Compared before every step: an edit
        # to the target blocks the scan rather than redirecting it (clarified 2026-10-17).
        sa.Column("target_value", sa.Text(), nullable=False),
        sa.Column("target_kind", target_kind, nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default="queued"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("eligibility_reason", sa.Text(), nullable=True),
        # The basis snapshot (research R6). No foreign keys, deliberately: "what authorized
        # this traffic" must stay answerable after the grant or proof it names is gone.
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("basis_grant_id", sa.Uuid(), nullable=True),
        sa.Column("basis_target_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "cancelled_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "retry_of_scan_id",
            sa.Uuid(),
            sa.ForeignKey("scans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("attempt_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("lease_owner", sa.String(128), nullable=True),
        *_timestamps(
            "lease_expires_at",
            "deadline_at",
            "created_at",
            "started_at",
            "finished_at",
            required=("created_at",),
        ),
        sa.CheckConstraint(_in("state", STATES), name="ck_scans_state"),
        # A reason belongs to the state it explains. Queued, Running and Succeeded carry
        # none; Cancelling carries the request that caused it; each terminal state carries
        # only its own (models/scan.py FINAL_REASONS). Blocked and Failed share nothing.
        sa.CheckConstraint(
            f"(state IN ('queued', 'running', 'succeeded') AND reason IS NULL)"
            f" OR (state = 'cancelling' AND {_in('reason', CANCEL_REASONS)})"
            f" OR (state = 'cancelled' AND {_in('reason', CANCEL_REASONS)})"
            f" OR (state = 'blocked' AND {_in('reason', BLOCKED_REASONS)})"
            f" OR (state = 'failed' AND {_in('reason', FAILED_REASONS)})",
            name="ck_scans_reason_matches_state",
        ),
        sa.CheckConstraint(
            "eligibility_reason IS NULL OR reason = 'target_no_longer_eligible'",
            name="ck_scans_eligibility_reason",
        ),
        sa.CheckConstraint(
            "(basis = 'ownership' AND basis_grant_id IS NULL)"
            " OR (basis = 'grant' AND basis_grant_id IS NOT NULL)",
            name="ck_scans_basis",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_scans_attempt_count"),
        sa.CheckConstraint(
            "(lease_owner IS NULL) = (lease_expires_at IS NULL)", name="ck_scans_lease_pair"
        ),
    )
    # FR-008 — one active scan per target, enforced where a race cannot get past it.
    op.create_index(
        "uq_scans_active_target",
        "scans",
        ["target_id"],
        unique=True,
        postgresql_where=sa.text(f"{_in('state', ('queued', 'running', 'cancelling'))}"),
    )
    # FR-007 — the key is scoped to the organization; keys older than a day are nulled by
    # the retention job, so the index stays small and a key is reusable after expiry.
    op.create_index(
        "uq_scans_idempotency",
        "scans",
        ["organization_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    # FR-029 — the same shape as 0012's target listing index, which was measured.
    op.create_index(
        "ix_scans_target_listing",
        "scans",
        ["target_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_scans_project_listing",
        "scans",
        ["project_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    # FR-019 — the per-organization Running count at take.
    op.create_index(
        "ix_scans_org_running",
        "scans",
        ["organization_id"],
        postgresql_where=sa.text("state = 'running'"),
    )

    # ── FR-012, a layer below the state machine (T011) ───────────────────────
    op.execute(
        f"""
        CREATE FUNCTION scans_refuse_terminal_state_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.state IN ({", ".join(repr(s) for s in TERMINAL)})
               AND NEW.state IS DISTINCT FROM OLD.state THEN
                RAISE EXCEPTION 'scan % is % and cannot change state', OLD.id, OLD.state
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER scans_terminal_state_is_final
            BEFORE UPDATE OF state ON scans
            FOR EACH ROW EXECUTE FUNCTION scans_refuse_terminal_state_change()
        """
    )

    # ── scan_transitions ─────────────────────────────────────────────────────
    op.create_table(
        "scan_transitions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("from_state", sa.Text(), nullable=True),
        sa.Column("to_state", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("attempt", sa.SmallInteger(), nullable=True),
        *_timestamps("occurred_at", required=("occurred_at",)),
        sa.CheckConstraint(
            f"from_state IS NULL OR {_in('from_state', STATES)}",
            name="ck_scan_transitions_from_state",
        ),
        sa.CheckConstraint(_in("to_state", STATES), name="ck_scan_transitions_to_state"),
        sa.CheckConstraint(
            f"reason IS NULL OR {_in('reason', ALL_REASONS)}", name="ck_scan_transitions_reason"
        ),
    )
    op.create_index("ix_scan_transitions_scan", "scan_transitions", ["scan_id", "id"])

    # ── scan_attempts ────────────────────────────────────────────────────────
    op.create_table(
        "scan_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("number", sa.SmallInteger(), nullable=False),
        sa.Column("worker", sa.String(128), nullable=False),
        *_timestamps("started_at", "ended_at", required=("started_at",)),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column(
            "resolved_addresses",
            postgresql.ARRAY(postgresql.INET()),
            nullable=False,
            server_default=sa.text("'{}'::inet[]"),
        ),
        sa.UniqueConstraint("scan_id", "number", name="uq_scan_attempts_number"),
        sa.CheckConstraint("number >= 1", name="ck_scan_attempts_number"),
        sa.CheckConstraint(
            f"outcome IS NULL OR {_in('outcome', ATTEMPT_OUTCOMES)}",
            name="ck_scan_attempts_outcome",
        ),
        # Research R5: resolver output is untrusted and bounded before it is stored.
        sa.CheckConstraint(
            "cardinality(resolved_addresses) <= 64", name="ck_scan_attempts_address_bound"
        ),
    )

    # ── outbox_instructions (research R1) ────────────────────────────────────
    op.create_table(
        "outbox_instructions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        # No FK: an instruction may outlive its subject, and the worker that finds a
        # deleted scan must do nothing rather than fail (FR-034).
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(64), nullable=True),
        *_timestamps("created_at", "dispatched_at", "finished_at", required=("created_at",)),
        sa.CheckConstraint(_in("kind", INSTRUCTION_KINDS), name="ck_outbox_kind"),
        sa.CheckConstraint(_in("status", INSTRUCTION_STATUSES), name="ck_outbox_status"),
    )
    op.create_index(
        "ix_outbox_due",
        "outbox_instructions",
        ["available_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index("ix_outbox_subject", "outbox_instructions", ["subject_id"])

    # ── Tenancy and privileges (T011, T012) ──────────────────────────────────
    for table in TABLES:
        enable_tenant_rls(table)
    for table in ("scans", "scan_attempts", "outbox_instructions"):
        grant_app_crud(table)
    grant_app_append_only("scan_transitions")

    # ── recon_relay (T013, research R4) ──────────────────────────────────────
    relay_pw = _quote_literal(_password_from_url("RELAY_DATABASE_URL", "recon_relay_pw"))
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{RELAY_ROLE}') THEN
                CREATE ROLE {RELAY_ROLE} LOGIN PASSWORD {relay_pw};
            ELSE
                ALTER ROLE {RELAY_ROLE} LOGIN PASSWORD {relay_pw};
            END IF;
        END $$;
        """
    )
    op.execute(f"ALTER ROLE {RELAY_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {RELAY_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {RELAY_ROLE}")
    op.execute(f"GRANT SELECT ON outbox_instructions TO {RELAY_ROLE}")
    op.execute(
        f"GRANT UPDATE (status, attempts, last_error, dispatched_at) "
        f"ON outbox_instructions TO {RELAY_ROLE}"
    )
    # Two narrow policies rather than one FOR ALL: the relay has no INSERT or DELETE
    # privilege, and a policy that names those commands would read as if it might.
    op.execute(
        f"""
        CREATE POLICY outbox_instructions_relay_read ON outbox_instructions
            FOR SELECT TO {RELAY_ROLE} USING (true)
        """
    )
    op.execute(
        f"""
        CREATE POLICY outbox_instructions_relay_update ON outbox_instructions
            FOR UPDATE TO {RELAY_ROLE} USING (true) WITH CHECK (true)
        """
    )

    # ── Audit actions (T014) ─────────────────────────────────────────────────
    for action in NEW_ACTIONS:
        op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{action}'")


def downgrade() -> None:
    # The audit type first: if any scan has been audited, the cast refuses and nothing
    # else in this downgrade runs — the property `0010` documents and keeps.
    labels = ", ".join(f"'{action}'" for action in PRIOR_ACTIONS)
    op.execute("ALTER TYPE audit_action RENAME TO audit_action_with_scans")
    op.execute(f"CREATE TYPE audit_action AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE audit_entries ALTER COLUMN action TYPE audit_action "
        "USING action::text::audit_action"
    )
    op.execute("DROP TYPE audit_action_with_scans")

    op.execute("DROP POLICY IF EXISTS outbox_instructions_relay_update ON outbox_instructions")
    op.execute("DROP POLICY IF EXISTS outbox_instructions_relay_read ON outbox_instructions")
    op.execute(f"REVOKE ALL ON outbox_instructions FROM {RELAY_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {RELAY_ROLE}")
    # A role is cluster-wide: left behind, it would keep its login on a database the
    # operator believes is rolled back, and the next upgrade's ELSE branch would adopt it.
    op.execute(f"DROP ROLE IF EXISTS {RELAY_ROLE}")

    for table in reversed(TABLES):
        drop_tenant_rls(table)
    op.drop_table("outbox_instructions")
    op.drop_table("scan_attempts")
    op.drop_table("scan_transitions")
    op.execute("DROP TRIGGER IF EXISTS scans_terminal_state_is_final ON scans")
    op.execute("DROP FUNCTION IF EXISTS scans_refuse_terminal_state_change()")
    op.drop_table("scans")
