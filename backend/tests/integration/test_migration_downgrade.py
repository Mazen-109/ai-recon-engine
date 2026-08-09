"""T133 — `alembic downgrade base` then `upgrade head`, against a *seeded* database.

research.md R9 requires a working `downgrade()` per migration. Every one of the six
defines one, which proves only that the function exists. This runs them.

**Why this test owns a dedicated container.** `0001_roles.downgrade()` executes
`DROP ROLE recon_app` and `DROP ROLE recon_auth`. Roles are cluster-wide objects, not
per-database ones, so running this round trip against the container the rest of the
suite shares would delete the roles every other test connects as — and would do it
part-way through the session, so the damage would surface as unrelated authentication
failures somewhere downstream. A separate cluster is the only way to exercise the
first migration's downgrade honestly.

**Why the database is seeded first.** An empty schema drops cleanly almost by
definition. The failure this test exists to catch is the one that only appears with
rows present: a `DROP TABLE` ordered ahead of a table that references it, an
`ondelete="RESTRICT"` foreign key refusing to let go, or the `BEFORE UPDATE OR DELETE`
trigger on `audit_entries` blocking a downgrade that tries to clear rows rather than
drop the table. A rollback that works only on an empty database is a rollback that
works only before you needed it.

**The assertion that matters most is not "the tables came back".** It is that they
came back *with RLS forced*. A round trip that restores every table and quietly loses
`FORCE ROW LEVEL SECURITY` leaves an application that starts, serves, and has no
tenant isolation — and `assert_row_level_security()` at startup is the only thing that
would catch it, one deploy later.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.core.db import TENANT_TABLES
from tests.conftest import BACKEND_ROOT, _require_docker

pytestmark = pytest.mark.integration

#: `TENANT_TABLES` is **imported, not restated**. This module kept its own six-name copy
#: until T018, and the two had already diverged: `0008` created eight more tenant tables
#: and this tuple went on proving that FORCE survived a round trip for six of them. A
#: second copy of a security-critical list does not stay in step with the first — it just
#: stops being noticed, and it fails in the reassuring direction.

APP_ROLE_PW = "recon_app_pw"
AUTH_ROLE_PW = "recon_auth_pw"


@pytest.fixture(scope="module")
def roundtrip_container() -> Iterator[object]:
    """A cluster of this test's own. See the module docstring."""
    _require_docker()
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as container:
        yield container


@pytest.fixture(scope="module")
def roundtrip_env(roundtrip_container: object) -> dict[str, str]:
    """Environment for the alembic subprocess, pointed at the dedicated cluster."""
    host = roundtrip_container.get_container_host_ip()  # type: ignore[attr-defined]
    port = roundtrip_container.get_exposed_port(5432)  # type: ignore[attr-defined]
    db = roundtrip_container.dbname  # type: ignore[attr-defined]
    user = roundtrip_container.username  # type: ignore[attr-defined]
    password = roundtrip_container.password  # type: ignore[attr-defined]

    env = os.environ.copy()
    env.update(
        {
            "MIGRATION_DATABASE_URL": (
                f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{db}"
            ),
            # 0001 reads the role passwords out of these, so they have to be present
            # and consistent or the round trip recreates roles nothing can log in as.
            "DATABASE_URL": f"postgresql+asyncpg://recon_app:{APP_ROLE_PW}@{host}:{port}/{db}",
            "AUTH_DATABASE_URL": f"postgresql+asyncpg://recon_auth:{AUTH_ROLE_PW}@{host}:{port}/{db}",
        }
    )
    return env


def alembic(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    # S603: the argument vector is this module's own literals plus `sys.executable`.
    # Nothing here comes from a request, a file, or the environment.
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def owner_engine(env: dict[str, str]):
    """Owner connection over asyncpg — the only PostgreSQL driver this project ships.

    Reusing it here rather than adding psycopg2 for a handful of introspection
    queries keeps the dependency set honest: a driver present only for one test is
    a driver nobody audits.
    """
    return create_async_engine(env["MIGRATION_DATABASE_URL"], poolclass=None)


async def seed(env: dict[str, str]) -> None:
    """Insert one row into each table that can hold one.

    `organizations.owner_user_id` and `users.organization_id` reference each other,
    so both inserts share a transaction with constraints deferred — the same shape
    registration uses in production.
    """
    org_id, user_id, project_id = uuid4(), uuid4(), uuid4()
    engine = owner_engine(env)
    async with engine.begin() as conn:
        await conn.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        await conn.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) "
                "VALUES (:id, 'Round Trip', 'round-trip', :owner)"
            ),
            {"id": org_id, "owner": user_id},
        )
        await conn.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized, "
                "password_hash, status, timezone) VALUES (:id, :org, 'rt@example.com', "
                "'rt@example.com', 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user_id, "org": org_id},
        )
        await conn.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status, created_by_user_id) "
                "VALUES (:id, :org, 'Round Trip Project', 'active', :user)"
            ),
            {"id": project_id, "org": org_id, "user": user_id},
        )
        await conn.execute(
            text(
                "INSERT INTO audit_entries (id, organization_id, actor_user_id, action, "
                "outcome, correlation_id) VALUES (:id, :org, :user, 'project.created', "
                "'success', :corr)"
            ),
            {"id": uuid4(), "org": org_id, "user": user_id, "corr": uuid4()},
        )
    await engine.dispose()


async def existing_tables(env: dict[str, str]) -> set[str]:
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        ).scalars()
        found = {str(r) for r in rows}
    await engine.dispose()
    return found


async def rls_state(env: dict[str, str]) -> dict[str, tuple[bool, bool]]:
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                    "WHERE relname = ANY(:names)"
                ),
                {"names": list(TENANT_TABLES)},
            )
        ).all()
        state = {str(r[0]): (bool(r[1]), bool(r[2])) for r in rows}
    await engine.dispose()
    return state


async def existing_roles(env: dict[str, str]) -> set[str]:
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT rolname FROM pg_roles WHERE rolname IN ('recon_app', 'recon_auth')")
            )
        ).scalars()
        found = {str(r) for r in rows}
    await engine.dispose()
    return found


class TestMigrationRoundTrip:
    async def test_downgrade_to_base_and_back_restores_a_forced_rls_schema(
        self, roundtrip_env: dict[str, str]
    ) -> None:
        env = roundtrip_env

        # ── Forward ───────────────────────────────────────────────────────────
        up = alembic(env, "upgrade", "head")
        assert up.returncode == 0, f"initial upgrade failed:\n{up.stdout}\n{up.stderr}"

        assert set(TENANT_TABLES) <= await existing_tables(env)
        assert await existing_roles(env) == {"recon_app", "recon_auth"}

        await seed(env)

        # ── Back to nothing ───────────────────────────────────────────────────
        down = alembic(env, "downgrade", "base")
        assert down.returncode == 0, (
            "downgrade to base failed with data present. This is the case a rollback "
            f"actually faces:\n{down.stdout}\n{down.stderr}"
        )

        remaining = (await existing_tables(env)) & set(TENANT_TABLES)
        assert not remaining, (
            f"tables survived a downgrade to base: {sorted(remaining)}. A partial "
            "downgrade is worse than none — the next upgrade runs against a schema "
            "that is neither the old one nor empty."
        )
        assert await existing_roles(env) == set(), (
            "0001's downgrade should drop both roles; leaving them behind means a "
            "rollback cannot be followed by a clean re-provision"
        )

        # ── Forward again ─────────────────────────────────────────────────────
        again = alembic(env, "upgrade", "head")
        assert again.returncode == 0, (
            f"re-upgrade after a full downgrade failed:\n{again.stdout}\n{again.stderr}"
        )

        assert set(TENANT_TABLES) <= await existing_tables(env)
        assert await existing_roles(env) == {"recon_app", "recon_auth"}

        # ── The assertion that matters ────────────────────────────────────────
        state = await rls_state(env)
        missing = {t: state.get(t) for t in TENANT_TABLES if state.get(t) != (True, True)}
        assert not missing, (
            f"row-level security did not survive the round trip: {missing}. Expected "
            "(enabled, forced) = (True, True) on every tenant table. A schema that "
            "comes back without FORCE RLS serves every tenant's rows to every tenant."
        )

    def test_every_migration_defines_a_downgrade_that_does_something(self) -> None:
        """A `downgrade()` body of `pass` satisfies alembic and rolls nothing back.

        Cheap to write by accident when a migration is generated and the author only
        fills in the forward half, and invisible until the rollback is needed.
        """
        versions = sorted((BACKEND_ROOT / "migrations" / "versions").glob("*.py"))
        assert versions, "no migration files were found"

        stubs: list[str] = []
        for path in versions:
            source = path.read_text(encoding="utf-8")
            _, _, after = source.partition("def downgrade()")
            assert after, f"{path.name} defines no downgrade()"
            body = "\n".join(
                line
                for line in after.splitlines()[1:]
                if line.strip() and not line.strip().startswith("#")
            )
            # Strip a docstring, then see whether anything executable is left.
            without_docstring = body.replace('"""', "")
            if without_docstring.strip() in {"pass", ""}:
                stubs.append(path.name)

        assert not stubs, f"migrations with an empty downgrade(): {stubs}"
