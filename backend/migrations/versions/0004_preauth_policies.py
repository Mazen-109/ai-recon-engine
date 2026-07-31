"""Pre-authentication row visibility for ``recon_auth``.

**The gap this closes.** research.md R2 says the pre-authentication role exists so that
sign-in can resolve an address to a user "without weakening the policy", and states that
RLS does not apply to it for that narrow read. Migration 0001 creates the role
``NOBYPASSRLS``, and every tenant table is ``FORCE ROW LEVEL SECURITY``. Those two facts
together mean the column grant controls which *columns* ``recon_auth`` may read while
RLS still controls which *rows* — and with no ``app.current_org_id`` bound, that is zero
rows. Sign-in could never have worked.

**Why a role-scoped policy rather than ``BYPASSRLS``.** Granting ``BYPASSRLS`` would fix
it in one line, and 0001 explicitly rejected that for ``recon_app`` — the same argument
applies here: it is a permanent, table-wide, all-operations privilege bought to solve a
narrow, read-only need, and it would also lift RLS on `projects`, `sessions`, and
`audit_entries` the moment anyone granted this role access to them. A permissive policy
scoped to this role, these two tables, and these operations is reviewable in
``pg_policies`` and cannot silently widen.

Row visibility here is not a hole in tenant isolation: ``recon_auth`` still cannot see
any column beyond the six sign-in needs, and holds no privilege at all on the other four
tenant tables. Confining it further is the column grant's job, and 0003 does that.

Revision ID: 0004_preauth_policies
Revises: 0003_identity
"""

from __future__ import annotations

from alembic import op

revision: str = "0004_preauth_policies"
down_revision: str | None = "0003_identity"
branch_labels: str | None = None
depends_on: str | None = None

AUTH_ROLE = "recon_auth"


def upgrade() -> None:
    # Sign-in resolves an address to (id, organization_id, password_hash, …) before any
    # organization context can exist. SELECT only — this role never writes to users.
    op.execute(
        f"""
        CREATE POLICY users_preauth_read ON users
            FOR SELECT TO {AUTH_ROLE}
            USING (true)
        """
    )

    # Redeeming a confirmation or reset token is the same situation: the token is the
    # only credential presented, and the organization is a *result* of resolving it.
    op.execute(
        f"""
        CREATE POLICY one_time_tokens_preauth_read ON one_time_tokens
            FOR SELECT TO {AUTH_ROLE}
            USING (true)
        """
    )
    op.execute(
        f"""
        CREATE POLICY one_time_tokens_preauth_consume ON one_time_tokens
            FOR UPDATE TO {AUTH_ROLE}
            USING (true)
            WITH CHECK (true)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS one_time_tokens_preauth_consume ON one_time_tokens")
    op.execute("DROP POLICY IF EXISTS one_time_tokens_preauth_read ON one_time_tokens")
    op.execute("DROP POLICY IF EXISTS users_preauth_read ON users")
