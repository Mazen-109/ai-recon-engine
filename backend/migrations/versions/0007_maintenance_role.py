"""0007 — the retention purge role (T134).

Spec Assumptions, "Standard retention": *expired sessions and consumed one-time links
are purged on a routine schedule.* T134 requires that job to run **under a role
distinct from `recon_app`**, and the reason is worth stating rather than assuming.

`recon_app` serves requests. It is RLS-bound and has no legitimate need to delete a
row belonging to an organization it is not currently acting for. A purge is the exact
opposite shape of work: it is cross-tenant by definition and touches rows nobody asked
about. Giving `recon_app` the privilege to do it would mean every request handler,
for the rest of the product's life, runs with the ability to bulk-delete sessions —
to buy a job that runs once a night.

**Scope, deliberately narrow.** `recon_maint` gets `SELECT` and `DELETE` on exactly
two tables, plus a column-level `UPDATE` on `sessions.previous_session_id` and nothing
else. It holds no privilege at all on `organizations`, `users`, `projects`, or
`audit_entries`.

**Why the column-level UPDATE is needed.** `sessions.previous_session_id` references
`sessions.id` with no `ON DELETE` clause, so it is `NO ACTION`: deleting a rotated
predecessor while its successor still points at it raises a foreign-key violation.
The purge therefore clears the back-pointer before deleting. Granting table-wide
`UPDATE` would let this role rewrite `revoked_at`, `expires_at`, or
`refresh_token_hash` — resurrecting a revoked session is a credential-grade
capability, and it is not one a cleanup job needs.

**Why policies and not `BYPASSRLS`.** Same argument 0001 made for `recon_app` and
0004 made for `recon_auth`. Every tenant table is `FORCE ROW LEVEL SECURITY`, so a
grant alone yields zero rows; the fix is either a role attribute that is permanent,
table-wide and invisible in review, or policies that are scoped, enumerable in
`pg_policies`, and cannot silently widen. This project has now chosen policies three
times, which makes it the house style rather than a one-off.

**`audit_entries` is deliberately absent.** Spec Assumptions retain audit entries for
at least a year, and `0002` both revokes `UPDATE`/`DELETE` from `recon_app` and
installs a `BEFORE UPDATE OR DELETE` trigger that raises unconditionally — for every
role, including this one. Audit retention is not in this specification's scope, and
adding a role that could delete audit rows would quietly undo the immutability
guarantee SC-006 rests on. When audit purging is specified, it needs its own role,
its own migration, and a decision about that trigger.

Revision ID: 0007_maintenance_role
Revises: 0006_alembic_version_grant
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from urllib.parse import unquote, urlsplit

from alembic import op

revision: str = "0007_maintenance_role"
down_revision: str | None = "0006_alembic_version_grant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAINT_ROLE = "recon_maint"


def _password_from_url(env_var: str, fallback: str) -> str:
    """Same derivation 0001 uses — read the password from the URL the job will use,
    so the role cannot be created with one credential and connected to with another.

    **The fallback is a development convenience and a production hazard.** It exists
    because `.env.example`, `tests/conftest.py`, and CI all create this role without
    `MAINTENANCE_DATABASE_URL` set and then connect to it by the same well-known
    string; removing it would break all three. The cost is that a production migration
    run without that variable exported creates `recon_maint` with a password published
    in this repository — and that role can delete every session row in every tenant.

    Deploying: export `MAINTENANCE_DATABASE_URL` before `alembic upgrade head`, or
    rotate the role's password immediately afterwards. `docs/operations.md` carries
    this as a deployment step; it is not something the migration can enforce, because
    the environments that legitimately rely on the fallback are indistinguishable from
    the one that must not.
    """
    url = os.getenv(env_var, "")
    if not url:
        return fallback
    parsed = urlsplit(url)
    return unquote(parsed.password) if parsed.password else fallback


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    maint_pw = _quote_literal(_password_from_url("MAINTENANCE_DATABASE_URL", "recon_maint_pw"))

    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{MAINT_ROLE}') THEN
                CREATE ROLE {MAINT_ROLE} LOGIN PASSWORD {maint_pw};
            ELSE
                ALTER ROLE {MAINT_ROLE} LOGIN PASSWORD {maint_pw};
            END IF;
        END $$;
        """
    )

    op.execute(f"ALTER ROLE {MAINT_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {MAINT_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {MAINT_ROLE}")

    op.execute(f"GRANT SELECT, DELETE ON sessions TO {MAINT_ROLE}")
    # Column-scoped: enough to break the rotation chain, not enough to revive a session.
    op.execute(f"GRANT UPDATE (previous_session_id) ON sessions TO {MAINT_ROLE}")
    op.execute(f"GRANT SELECT, DELETE ON one_time_tokens TO {MAINT_ROLE}")

    # FORCE RLS applies to this role too, so grants alone would match zero rows.
    op.execute(
        f"""
        CREATE POLICY sessions_maintenance ON sessions
            FOR ALL TO {MAINT_ROLE}
            USING (true)
            WITH CHECK (true)
        """
    )
    op.execute(
        f"""
        CREATE POLICY one_time_tokens_maintenance ON one_time_tokens
            FOR ALL TO {MAINT_ROLE}
            USING (true)
            WITH CHECK (true)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS one_time_tokens_maintenance ON one_time_tokens")
    op.execute("DROP POLICY IF EXISTS sessions_maintenance ON sessions")
    op.execute(f"REVOKE ALL ON one_time_tokens FROM {MAINT_ROLE}")
    op.execute(f"REVOKE ALL ON sessions FROM {MAINT_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {MAINT_ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {MAINT_ROLE}")
