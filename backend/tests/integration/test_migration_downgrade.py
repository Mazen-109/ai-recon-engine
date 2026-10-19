"""T133 — `alembic downgrade base` then `upgrade head`, against a *seeded* database.

research.md R9 requires a working `downgrade()` per migration. All ten define one, which
proves only that the function exists. This runs them.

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

**T019 — and the seed had stopped meeting its own argument.** `0008` added eight
tables and `0009` added a role and four functions, while `seed()` still populated the
four tables Spec 001 shipped. The round trip went green throughout, proving of the new
schema exactly what the paragraph above says proves nothing: that it drops when empty.
The seed now writes a row into all eight, and the shapes are chosen for the drop order
rather than for realism — an `authorized` target holding `fk_targets_authorization_grant`
(`ON DELETE RESTRICT`), so `authorization_grants` cannot be dropped before the column
that points at it; an exclusion of each owner kind; an attempt referencing the challenge
it was made against, whose `SET NULL` says the evidence outlives the secret.

**And the resolver objects are cluster-wide, so nothing else would notice them.**
`0009` creates `recon_resolver` — `NOLOGIN`, no `BYPASSRLS`, `SELECT` on four tables —
and four `SECURITY DEFINER` functions it owns. A role is not a schema object: it
survives `DROP DATABASE`, so a downgrade that leaves it behind leaves a standing
cross-organization read grant on a machine an operator believes they rolled back, and
the *next* upgrade skips the creation branch and never says so. The round trip asserts
all three roles are gone at base and the four functions come back owned by
`recon_resolver` — owned by the migration superuser instead would be the same four
`SECURITY DEFINER` bodies with none of what confines them.

**T025 — and one rollback is meant to fail.** `0010` adds fourteen labels to
`audit_action`, and PostgreSQL cannot remove an enum label; reversing it rebuilds the
sixteen-label type, which no row holding one of the fourteen can move onto. The last class
in this file asserts that the rollback **refuses** rather than discarding those rows, and
asserts first that it succeeds while there are none — so a migration that is simply broken
cannot pass as a principled refusal. It owns a third container, because proving the point
means poisoning the database past the reach of an append-only table's own cleanup.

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

#: Every role the migrations create. `recon_resolver` is `NOLOGIN` and has no password,
#: which is why it appears here and not in the two constants above.
MIGRATION_ROLES = ("recon_app", "recon_auth", "recon_resolver", "recon_relay")

RESOLVER_ROLE = "recon_resolver"

#: `0009`'s four. Named rather than counted, so a downgrade that drops three of them
#: fails with the name of the one it kept.
RESOLVER_FUNCTIONS = (
    "resolve_target_matches",
    "resolve_grant_scope_matches",
    "resolve_exclusion_matches",
    "resolve_labelled_target_ids",
)

#: The six types `0008` creates. Restated here rather than imported: a migration module
#: is not on the import path as a package, and a test that reads its constants would
#: pass for the same reason the migration does.
SPEC_003_ENUMS = (
    "target_kind",
    "target_status",
    "grant_kind",
    "evidence_kind",
    "verification_method",
    "verification_outcome",
)


@pytest.fixture(scope="module")
def roundtrip_container() -> Iterator[object]:
    """A cluster of this test's own. See the module docstring."""
    _require_docker()
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as container:
        yield container


def _env_for(container: object) -> dict[str, str]:
    """Environment for the alembic subprocess, pointed at a dedicated cluster."""
    host = container.get_container_host_ip()  # type: ignore[attr-defined]
    port = container.get_exposed_port(5432)  # type: ignore[attr-defined]
    db = container.dbname  # type: ignore[attr-defined]
    user = container.username  # type: ignore[attr-defined]
    password = container.password  # type: ignore[attr-defined]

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


@pytest.fixture(scope="module")
def roundtrip_env(roundtrip_container: object) -> dict[str, str]:
    return _env_for(roundtrip_container)


@pytest.fixture(scope="module")
def refusal_container() -> Iterator[object]:
    """A second cluster, because the test below deliberately poisons the one it uses.

    It writes an audit row that `0010`'s downgrade cannot represent, which is the whole
    point — and `audit_entries` is append-only, so that row cannot be cleaned up
    afterwards without dismantling the immutability the test is about. Sharing the round
    trip's cluster would leave it unable to reach base ever again, and the failure would
    surface in the *other* test.
    """
    _require_docker()
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as container:
        yield container


@pytest.fixture(scope="module")
def refusal_env(refusal_container: object) -> dict[str, str]:
    return _env_for(refusal_container)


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

    The `0008` half writes rows that are *legal* rather than lifelike: a target may not
    be `authorized` without a grant attached, so the grant is written first and the
    target carries it. That ordering is not a detail of the fixture — it is the same
    ordering the downgrade has to reverse.

    Every insert runs as the migration owner, which in this container is a superuser and
    therefore bypasses `FORCE ROW LEVEL SECURITY`. Seeding a forced-RLS table any other
    way would need a tenant context bound per statement, and this test is about the
    schema, not about the policies.
    """
    org_id, user_id, project_id = uuid4(), uuid4(), uuid4()
    grant_id, target_id, challenge_id = uuid4(), uuid4(), uuid4()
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

        # ── 0008 — the eight tenant tables Spec 003 adds ──────────────────────
        await conn.execute(
            text(
                "INSERT INTO authorization_grants (id, organization_id, kind, name, "
                "evidence_kind, evidence_ref, effective_from, expires_at, "
                "recorded_by_user_id) VALUES (:id, :org, 'bounty_program', "
                "'Round Trip Program', 'url', "
                "'https://example.com/.well-known/security.txt', "
                "now() - interval '1 day', now() + interval '90 days', :user)"
            ),
            {"id": grant_id, "org": org_id, "user": user_id},
        )
        await conn.execute(
            text(
                "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind, "
                "normalized_value) VALUES (:id, :org, :grant, 'domain', "
                "'round-trip.example.com')"
            ),
            {"id": uuid4(), "org": org_id, "grant": grant_id},
        )
        # `authorized`, so `fk_targets_authorization_grant` (ON DELETE RESTRICT) is
        # loaded and `authorization_grants` cannot be dropped before the column.
        await conn.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value, "
                "normalized_value, status, authorization_grant_id, created_by_user_id) "
                "VALUES (:id, :org, :project, 'domain', 'Round-Trip.example.com', "
                "'round-trip.example.com', 'authorized', :grant, :user)"
            ),
            {
                "id": target_id,
                "org": org_id,
                "project": project_id,
                "grant": grant_id,
                "user": user_id,
            },
        )
        await conn.execute(
            text(
                "INSERT INTO target_attestations (id, organization_id, target_id, "
                "attested_by_user_id, statement_text, statement_version) "
                "VALUES (:id, :org, :target, :user, 'Round trip attestation.', 'v1')"
            ),
            {"id": uuid4(), "org": org_id, "target": target_id, "user": user_id},
        )
        # One of each owner kind: `ck_exclusions_one_owner` allows exactly one, and the
        # two sides reach `targets` and `authorization_grants` by different CASCADEs.
        # Both columns are bound on every pass and one is NULL, rather than the column
        # name being interpolated — a table-shaped fixture is not a reason to build SQL
        # by string, and the constraint reads the same either way.
        for owner_target, owner_grant, value in (
            (target_id, None, "excluded-by-target.example.com"),
            (None, grant_id, "excluded-by-grant.example.com"),
        ):
            await conn.execute(
                text(
                    "INSERT INTO target_exclusions (id, organization_id, target_id, "
                    "grant_id, kind, normalized_value, created_by_user_id) "
                    "VALUES (:id, :org, :target, :grant, 'domain', :value, :user)"
                ),
                {
                    "id": uuid4(),
                    "org": org_id,
                    "target": owner_target,
                    "grant": owner_grant,
                    "value": value,
                    "user": user_id,
                },
            )
        await conn.execute(
            text(
                "INSERT INTO verification_challenges (id, organization_id, target_id, "
                "method, token, expected_record, issued_at, expires_at) "
                "VALUES (:id, :org, :target, 'dns_txt', :token, :record, now(), "
                "now() + interval '7 days')"
            ),
            {
                "id": challenge_id,
                "org": org_id,
                "target": target_id,
                "token": uuid4().hex,
                "record": f"recon-verify={uuid4().hex}",
            },
        )
        await conn.execute(
            text(
                "INSERT INTO verification_attempts (id, organization_id, target_id, "
                "challenge_id, method, outcome) VALUES (:id, :org, :target, :challenge, "
                "'dns_txt', 'record_absent')"
            ),
            {"id": uuid4(), "org": org_id, "target": target_id, "challenge": challenge_id},
        )
        await conn.execute(
            text(
                "INSERT INTO derived_targets (id, organization_id, parent_target_id, "
                "normalized_value, discovered_by, first_seen_at, last_seen_at) "
                "VALUES (:id, :org, :parent, 'derived.round-trip.example.com', "
                "'subfinder', now(), now())"
            ),
            {"id": uuid4(), "org": org_id, "parent": target_id},
        )
        # ── Spec 004 (T015) — one row in each of 0013's four tables ──────────────
        # The scan is **active** (`running`), so the round trip drops a table while its
        # partial unique index holds a row, and the transition and attempt reference it
        # through the CASCADE foreign keys the downgrade must remove in order.
        scan_id = uuid4()
        await conn.execute(
            text(
                "INSERT INTO scans (id, organization_id, project_id, target_id, target_value, "
                "target_kind, state, basis, created_by_user_id, correlation_id) VALUES "
                "(:id, :org, :project, :target, 'round-trip.example.com', 'domain', "
                "'running', 'ownership', :user, :id)"
            ),
            {
                "id": scan_id,
                "org": org_id,
                "project": project_id,
                "target": target_id,
                "user": user_id,
            },
        )
        await conn.execute(
            text(
                "INSERT INTO scan_transitions (id, organization_id, scan_id, from_state, "
                "to_state) VALUES (:id, :org, :scan, 'queued', 'running')"
            ),
            {"id": uuid4(), "org": org_id, "scan": scan_id},
        )
        await conn.execute(
            text(
                "INSERT INTO scan_attempts (id, organization_id, scan_id, number, worker) "
                "VALUES (:id, :org, :scan, 1, 'round-trip')"
            ),
            {"id": uuid4(), "org": org_id, "scan": scan_id},
        )
        await conn.execute(
            text(
                "INSERT INTO outbox_instructions (id, organization_id, kind, subject_id, "
                "correlation_id) VALUES (:id, :org, 'scan.run', :scan, :scan)"
            ),
            {"id": uuid4(), "org": org_id, "scan": scan_id},
        )
        # ── Spec 004 US6 (T080) — a pending message in 0014's one table ─────────
        # Pending and sealed, so the downgrade drops a row that still holds ciphertext.
        await conn.execute(
            text(
                "INSERT INTO outbound_messages (id, organization_id, kind, recipient_hash, "
                "sealed_body, expires_at) VALUES (:id, :org, 'confirmation', :hash, "
                ":body, now() + interval '1 day')"
            ),
            {"id": uuid4(), "org": org_id, "hash": "0" * 64, "body": b"sealed"},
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
                text("SELECT rolname FROM pg_roles WHERE rolname = ANY(:names)"),
                {"names": list(MIGRATION_ROLES)},
            )
        ).scalars()
        found = {str(r) for r in rows}
    await engine.dispose()
    return found


async def existing_enum_types(env: dict[str, str]) -> set[str]:
    """Which of `0008`'s six types are present.

    Worth asserting at base specifically, because a survivor is invisible afterwards:
    the re-upgrade creates these with `checkfirst=True`, so a type left behind is
    adopted rather than rebuilt, and the schema then carries whatever labels the old
    one had. That is a rollback which appears to have worked and did not.
    """
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT typname FROM pg_type WHERE typname = ANY(:names)"),
                {"names": list(SPEC_003_ENUMS)},
            )
        ).scalars()
        found = {str(r) for r in rows}
    await engine.dispose()
    return found


async def installed_extensions(env: dict[str, str]) -> set[str]:
    """Which of the two contrib extensions the migrations use are installed."""
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = ANY(:names)"),
                {"names": ["citext", "btree_gist"]},
            )
        ).scalars()
        found = {str(r) for r in rows}
    await engine.dispose()
    return found


async def resolver_function_owners(env: dict[str, str]) -> dict[str, str]:
    """`0009`'s functions, mapped to the role that owns them.

    The owner is the whole of a `SECURITY DEFINER` function's privilege, so "it exists"
    is not the useful question. A function that came back owned by the migration
    superuser would run every body in `0009` with unrestricted rights instead of the
    `SELECT`-on-four-tables the decision was costed against — and it would answer the
    same queries correctly while doing it.
    """
    engine = owner_engine(env)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT p.proname, pg_get_userbyid(p.proowner) FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' AND p.proname = ANY(:names)"
                ),
                {"names": list(RESOLVER_FUNCTIONS)},
            )
        ).all()
        owners = {str(r[0]): str(r[1]) for r in rows}
    await engine.dispose()
    return owners


class TestMigrationRoundTrip:
    async def test_downgrade_to_base_and_back_restores_a_forced_rls_schema(
        self, roundtrip_env: dict[str, str]
    ) -> None:
        env = roundtrip_env

        # ── Forward ───────────────────────────────────────────────────────────
        up = alembic(env, "upgrade", "head")
        assert up.returncode == 0, f"initial upgrade failed:\n{up.stdout}\n{up.stderr}"

        assert set(TENANT_TABLES) <= await existing_tables(env)
        assert await existing_roles(env) == set(MIGRATION_ROLES)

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
            "0001's and 0009's downgrades should drop every role they create; leaving "
            "one behind means a rollback cannot be followed by a clean re-provision — "
            "and roles are cluster-wide, so a leftover recon_resolver keeps its "
            "cross-organization SELECT on a database the operator believes is gone"
        )
        assert await resolver_function_owners(env) == {}, (
            "a SECURITY DEFINER function survived the downgrade of the role that owns it"
        )
        assert await installed_extensions(env) == {"citext", "btree_gist"}, (
            "0001 and 0008 leave their contrib extensions installed on purpose: the "
            "upgrade cannot tell an extension it created from one it found, so dropping "
            "either could remove an operator's, or fail the rollback (decided 2026-09-29)"
        )
        surviving = await existing_enum_types(env)
        assert not surviving, (
            f"enum types survived a downgrade to base: {sorted(surviving)}. The "
            "re-upgrade creates them with checkfirst=True, so a survivor is adopted "
            "rather than rebuilt and carries its old labels into the new schema"
        )

        # ── Forward again ─────────────────────────────────────────────────────
        again = alembic(env, "upgrade", "head")
        assert again.returncode == 0, (
            f"re-upgrade after a full downgrade failed:\n{again.stdout}\n{again.stderr}"
        )

        assert set(TENANT_TABLES) <= await existing_tables(env)
        assert await existing_roles(env) == set(MIGRATION_ROLES)

        owners = await resolver_function_owners(env)
        assert owners == dict.fromkeys(RESOLVER_FUNCTIONS, RESOLVER_ROLE), (
            f"the resolver boundary did not survive the round trip: {owners}. All four "
            f"functions must come back owned by {RESOLVER_ROLE} — owned by the migration "
            "superuser they would read every organization's rows with no confinement at "
            "all, and answer identically while doing it"
        )

        # ── The assertion that matters ────────────────────────────────────────
        state = await rls_state(env)
        missing = {t: state.get(t) for t in TENANT_TABLES if state.get(t) != (True, True)}
        assert not missing, (
            f"row-level security did not survive the round trip: {missing}. Expected "
            "(enabled, forced) = (True, True) on every tenant table. A schema that "
            "comes back without FORCE RLS serves every tenant's rows to every tenant."
        )


class TestTheAuditEnumRollbackRefusesRatherThanDiscards:
    """T025 — `0010` adds fourteen labels to `audit_action`, and enum labels are one-way.

    PostgreSQL cannot remove one, so reversing that revision means rebuilding the
    sixteen-label type and moving the column onto it. Any row already holding one of the
    fourteen has no representation in the type being restored, and the choice at that
    moment is the whole reason this test exists: **discard the rows, or refuse the
    rollback.**

    `audit_entries` is append-only — no `UPDATE`, no `DELETE`, a trigger and a revoked
    privilege enforcing it, because an audit trail that can lose entries is not one. A
    downgrade that quietly dropped the rows it could not represent would perform exactly
    the operation the table is built to make impossible, from inside the tooling. So the
    cast is left to fail, and this asserts that it does — a docstring saying "it refuses"
    is worth nothing next to a test that watches it refuse.
    """

    async def test_a_rollback_past_0010_fails_once_a_target_action_is_recorded(
        self, refusal_env: dict[str, str]
    ) -> None:
        env = refusal_env

        up = alembic(env, "upgrade", "head")
        assert up.returncode == 0, f"upgrade failed:\n{up.stdout}\n{up.stderr}"

        # A rollback is fine while nothing has used the new labels — asserted first, so a
        # migration that is simply broken cannot pass as a principled refusal.
        clean = alembic(env, "downgrade", "0009_resolver_functions")
        assert clean.returncode == 0, (
            "rolling back 0010 on a database with no Spec 003 audit rows should succeed; "
            f"it is only meant to refuse when there is something to lose:\n{clean.stderr}"
        )
        assert alembic(env, "upgrade", "head").returncode == 0

        org_id, user_id = uuid4(), uuid4()
        engine = owner_engine(env)
        async with engine.begin() as conn:
            await conn.execute(text("SET CONSTRAINTS ALL DEFERRED"))
            await conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, owner_user_id) "
                    "VALUES (:id, 'Refusal', 'refusal', :owner)"
                ),
                {"id": org_id, "owner": user_id},
            )
            await conn.execute(
                text(
                    "INSERT INTO users (id, organization_id, email, email_normalized, "
                    "password_hash, status, timezone) VALUES (:id, :org, 'r@example.com', "
                    "'r@example.com', 'not-a-real-hash', 'active', 'UTC')"
                ),
                {"id": user_id, "org": org_id},
            )
            await conn.execute(
                text(
                    "INSERT INTO audit_entries (id, organization_id, actor_user_id, action, "
                    "outcome, correlation_id) VALUES (:id, :org, :user, 'target.created', "
                    "'success', :corr)"
                ),
                {"id": uuid4(), "org": org_id, "user": user_id, "corr": uuid4()},
            )
        await engine.dispose()

        refused = alembic(env, "downgrade", "0009_resolver_functions")
        assert refused.returncode != 0, (
            "rolling back 0010 succeeded with a `target.created` entry present. Either "
            "the entry was discarded — which is the one thing an append-only audit table "
            "must never permit, performed by the migration tooling — or the label was "
            "left in the type and the rollback did not do what it claims."
        )

        # Still there, and still readable. A refusal that rolled back part-way would be a
        # different and worse outcome than either alternative.
        engine = owner_engine(env)
        async with engine.connect() as conn:
            surviving = (
                await conn.execute(
                    text("SELECT count(*) FROM audit_entries WHERE action = 'target.created'")
                )
            ).scalar_one()
        await engine.dispose()
        assert surviving == 1, (
            "the audit entry did not survive a refused downgrade, so the refusal was not "
            "clean — the transaction should have rolled back leaving the row untouched"
        )


class TestMigrationBodies:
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
