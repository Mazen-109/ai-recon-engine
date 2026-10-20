"""T034 — ``recon_auth`` must reach nothing but what sign-in needs.

The narrow grant *is* the reason this role exists (research.md R2). If it drifted to
a broad `GRANT SELECT ON ALL TABLES`, every stated benefit would evaporate silently:
the application would keep working, the cross-tenant suite would keep passing, and
the pre-authentication role would quietly be a second unrestricted reader.

Nothing else in the suite would notice. Hence this test.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

AUTH_ROLE = "recon_auth"

#: Tables the pre-authentication role must never be able to read. Spec 003's eight were
#: added by T018: `verification_challenges` holds live proof-of-ownership tokens and
#: `authorization_grants` holds the evidence behind every scan, and a role that exists to
#: resolve an email address to a password hash has no business reaching either.
FORBIDDEN_TABLES = (
    "audit_entries",
    "projects",
    "sessions",
    "organizations",
    "targets",
    "target_attestations",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
    "verification_challenges",
    "verification_attempts",
    "derived_targets",
    "scans",
    "scan_transitions",
    "scan_attempts",
    "outbox_instructions",
    # US6 (T080): sealed account emails. The role that resolves an address to a hash
    # has no reason to learn what was mailed to it.
    "outbound_messages",
)

#: The only columns of ``users`` sign-in needs before an org context exists.
PERMITTED_USER_COLUMNS = frozenset(
    {
        "id",
        "organization_id",
        "email_normalized",
        "password_hash",
        "status",
        "password_changed_at",
    }
)


async def _existing_tables(session: AsyncSession) -> set[str]:
    rows = (
        (await session.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))
        .scalars()
        .all()
    )
    return set(rows)


@pytest.mark.security
class TestAuthRolePrivilegeScope:
    async def test_role_exists_and_cannot_bypass_rls(self, app_session: AsyncSession) -> None:
        row = (
            await app_session.execute(
                text(
                    "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                    "FROM pg_roles WHERE rolname = :r"
                ),
                {"r": AUTH_ROLE},
            )
        ).one_or_none()
        assert row is not None, f"{AUTH_ROLE} does not exist"
        rolsuper, rolbypassrls, rolcreatedb, rolcreaterole = row
        assert not rolsuper, f"{AUTH_ROLE} is a superuser"
        assert not rolbypassrls, (
            f"{AUTH_ROLE} can bypass row-level security — the entire point of the "
            f"separate role was to avoid granting exactly this"
        )
        assert not rolcreatedb
        assert not rolcreaterole

    async def test_no_table_privileges_beyond_the_narrow_grant(
        self, app_session: AsyncSession
    ) -> None:
        rows = (
            await app_session.execute(
                text(
                    """
                    SELECT table_name, privilege_type
                      FROM information_schema.role_table_grants
                     WHERE grantee = :role
                    """
                ),
                {"role": AUTH_ROLE},
            )
        ).all()
        granted = {(t, p.upper()) for t, p in rows}
        allowed_tables = {"users", "one_time_tokens"}

        offending = {(t, p) for t, p in granted if t not in allowed_tables}
        assert not offending, f"{AUTH_ROLE} holds unexpected table privileges: {sorted(offending)}"

        mutating = {(t, p) for t, p in granted if p in {"INSERT", "DELETE", "TRUNCATE"}}
        assert not mutating, f"{AUTH_ROLE} holds mutating privileges: {sorted(mutating)}"

    async def test_cannot_read_forbidden_tables(
        self, auth_role_session: AsyncSession, app_session: AsyncSession
    ) -> None:
        present = await _existing_tables(app_session)
        # Every name in the list must actually be reached. The previous guard asked only
        # that *some* table was checked, which stays true while a table is misspelled or
        # renamed away — and a forbidden table nobody probed reads exactly like one that
        # refused the probe.
        absent = set(FORBIDDEN_TABLES) - present
        assert not absent, (
            f"forbidden tables that do not exist, so nothing was verified for them: "
            f"{sorted(absent)}"
        )

        for table in FORBIDDEN_TABLES:
            with pytest.raises((ProgrammingError, DBAPIError)) as exc_info:
                async with auth_role_session.begin():
                    await auth_role_session.execute(text(f"SELECT * FROM {table} LIMIT 1"))  # noqa: S608
            assert "permission denied" in str(exc_info.value).lower(), (
                f"{AUTH_ROLE} could read {table}"
            )
            await auth_role_session.rollback()

    async def test_cannot_create_objects(self, auth_role_session: AsyncSession) -> None:
        with pytest.raises((ProgrammingError, DBAPIError)):
            async with auth_role_session.begin():
                await auth_role_session.execute(text("CREATE TABLE _should_not_exist (id int)"))

    async def test_permitted_user_columns_are_the_documented_set(
        self, app_session: AsyncSession
    ) -> None:
        """Pins the column list so a future widening is a deliberate, reviewed change."""
        present = await _existing_tables(app_session)
        if "users" not in present:
            pytest.skip("users table arrives in Phase 3 (migration 0003)")

        # `has_column_privilege` rather than `information_schema.column_privileges`:
        # the view only exposes rows where the *current* role is grantor or grantee, so
        # asking as `recon_app` about a grant the owner made to `recon_auth` returns an
        # empty set — which would make this assertion pass vacuously the moment the
        # expected set were also empty, and fail confusingly otherwise.
        rows = (
            (
                await app_session.execute(
                    text(
                        """
                    SELECT c.column_name
                      FROM information_schema.columns c
                     WHERE c.table_name = 'users'
                       AND has_column_privilege(:role, 'users', c.column_name, 'SELECT')
                    """
                    ),
                    {"role": AUTH_ROLE},
                )
            )
            .scalars()
            .all()
        )
        granted = set(rows)
        assert granted == PERMITTED_USER_COLUMNS, (
            f"{AUTH_ROLE} column grant on users drifted.\n"
            f"  expected: {sorted(PERMITTED_USER_COLUMNS)}\n"
            f"  actual:   {sorted(granted)}"
        )
