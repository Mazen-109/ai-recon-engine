"""T017 — reusable row-level-security helper for migrations.

Every tenant table gets the same treatment, so the policy is written once here rather
than copy-pasted into each migration where one of them would eventually drift.
"""

from __future__ import annotations

from alembic import op

APP_ROLE = "recon_app"
ORG_CONTEXT_KEY = "app.current_org_id"


def enable_tenant_rls(table: str, *, column: str = "organization_id") -> None:
    """Enable **and force** RLS on ``table`` and install the tenant policy.

    ``FORCE`` is the part that is easy to omit and expensive to omit: without it the
    policy does not apply to the table owner, so anything connecting as owner silently
    bypasses isolation while ``relrowsecurity`` still reports true.

    ``current_setting(..., true)`` returns NULL rather than raising when the GUC has
    never been set. NULL fails the equality comparison, so an unscoped connection sees
    zero rows — the safe direction. A missing context must never mean "see
    everything".

    **``NULLIF`` is load-bearing, not defensive tidiness.** A GUC set with
    ``set_config(..., is_local => true)`` does not revert to NULL when the transaction
    commits — it reverts to the *empty string*. ``''::uuid`` then raises
    ``invalid input syntax for type uuid: ""``. Without the ``NULLIF``, the first
    tenant-scoped transaction on a pooled connection poisons it: every later unscoped
    query against a tenant table errors instead of returning zero rows, so the
    fail-closed path fails *loudly and wrongly* rather than quietly and correctly.
    Verified against PostgreSQL 16.
    """
    guc = f"NULLIF(current_setting('{ORG_CONTEXT_KEY}', true), '')::uuid"
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY {table}_tenant_isolation ON {table}
            USING ({column} = {guc})
            WITH CHECK ({column} = {guc})
        """
    )


def drop_tenant_rls(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def grant_app_crud(table: str) -> None:
    """Full CRUD for the application role. Not used for ``audit_entries``."""
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")


def grant_app_append_only(table: str) -> None:
    """Insert and read only — the privilege half of append-only (research.md R5).

    Revoking is what makes immutability true; the trigger installed alongside is the
    second barrier in case a future migration re-grants by accident.
    """
    op.execute(f"GRANT SELECT, INSERT ON {table} TO {APP_ROLE}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {table} FROM {APP_ROLE}")
