"""Create the two application database roles and required extensions.

Revision ID: 0001_roles
Revises:
Create Date: 2026-07-29

research.md R2 — two roles, deliberately:

* ``recon_app``  is subject to row-level security and serves every request that
  touches tenant data.
* ``recon_auth`` exists only because sign-in must look a user up by email address
  before any organization context exists, so it cannot run under a tenant policy.
  It receives a narrow column-level grant in 0003 and nothing else.

Granting ``BYPASSRLS`` to ``recon_app`` would have solved the same problem with a
broad, permanent privilege. This is the narrow, auditable alternative.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from urllib.parse import unquote, urlsplit

from alembic import op

revision: str = "0001_roles"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "recon_app"
AUTH_ROLE = "recon_auth"


def _password_from_url(env_var: str, fallback: str) -> str:
    """Read the role password out of the URL the application will actually use.

    Deriving it from the connection string rather than a separate variable removes
    the failure mode where the role is created with one password and the app connects
    with another.
    """
    url = os.getenv(env_var, "")
    if not url:
        return fallback
    parsed = urlsplit(url)
    return unquote(parsed.password) if parsed.password else fallback


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    app_pw = _quote_literal(_password_from_url("DATABASE_URL", "recon_app_pw"))
    auth_pw = _quote_literal(_password_from_url("AUTH_DATABASE_URL", "recon_auth_pw"))

    # citext gives case-insensitive uniqueness for email addresses (FR-003) without
    # a functional index the application could forget to use.
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} LOGIN PASSWORD {app_pw};
            ELSE
                ALTER ROLE {APP_ROLE} LOGIN PASSWORD {app_pw};
            END IF;

            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{AUTH_ROLE}') THEN
                CREATE ROLE {AUTH_ROLE} LOGIN PASSWORD {auth_pw};
            ELSE
                ALTER ROLE {AUTH_ROLE} LOGIN PASSWORD {auth_pw};
            END IF;
        END $$;
        """
    )

    # Neither role may create objects in the schema it is isolated by.
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}, {AUTH_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {APP_ROLE}, {AUTH_ROLE}")

    # Neither role is a superuser and neither may bypass row-level security.
    op.execute(f"ALTER ROLE {APP_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
    op.execute(f"ALTER ROLE {AUTH_ROLE} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")

    # Sequences only. Table privileges are granted explicitly per table, so a new
    # table is inaccessible until a migration deliberately opens it up — the safe
    # default. recon_auth gets no default privileges at all.
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}"
    )
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}, {AUTH_ROLE}")
    # Roles may own nothing at this point; DROP is safe and keeps downgrade honest.
    op.execute(f"DROP ROLE IF EXISTS {APP_ROLE}")
    op.execute(f"DROP ROLE IF EXISTS {AUTH_ROLE}")
    # `citext` is deliberately left installed. The upgrade's `CREATE EXTENSION IF NOT EXISTS`
    # cannot say whether it created the extension or found it, so a drop here would remove
    # one an operator installed first — or be refused, failing the rollback, where another
    # schema depends on it. A contrib extension outliving this schema costs nothing, and
    # the re-upgrade adopts it. Decided 2026-09-29; `0008` does the same for `btree_gist`.
