"""0022 — pre-authentication row visibility for `mcp_access_tokens` (Spec 007 US1).

Authenticating an MCP token resolves a presented secret to a user and organization *before*
any organization context exists, so the lookup cannot run under the tenant policy — exactly
the situation sign-in faces against `users`, solved the same way (`0003`/`0004`):

* a **column-scoped** SELECT grant to `recon_auth`: only the columns the lookup needs
  (`id`, `organization_id`, `user_id`, `token_hash`, `expires_at`, `revoked_at`) — never the
  user-chosen `name` or the usage timestamps;
* a pre-auth read policy letting that role see rows while no `app.current_org_id` is set.

This is not a hole in tenant isolation: `recon_auth` still cannot write, and the one thing it
can read is a keyed hash a stolen database cannot reverse. The authenticated session's own
writes (`mcp.session.authenticated`, `last_used_at`) happen afterwards under the resolved
tenant's `recon_app` context and its FORCE-RLS policy, not here.

Revision ID: 0022_mcp_token_preauth
Revises: 0021_mcp_tokens
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0022_mcp_token_preauth"
down_revision: str | None = "0021_mcp_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUTH_ROLE = "recon_auth"


def upgrade() -> None:
    op.execute(
        f"GRANT SELECT (id, organization_id, user_id, token_hash, expires_at, revoked_at) "
        f"ON mcp_access_tokens TO {AUTH_ROLE}"
    )
    op.execute(
        f"""
        CREATE POLICY mcp_access_tokens_preauth_read ON mcp_access_tokens
            FOR SELECT TO {AUTH_ROLE}
            USING (true)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS mcp_access_tokens_preauth_read ON mcp_access_tokens")
    op.execute(f"REVOKE ALL ON mcp_access_tokens FROM {AUTH_ROLE}")
