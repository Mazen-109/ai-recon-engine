"""D7 — the resolver functions are a trusted boundary, so their shape is the security.

`recon_resolver` can read every row of four tables in every organization. That is the
privilege this decision buys, stated plainly rather than buried: it is what lets the
containment operators reach their indexes, because PostgreSQL will not evaluate a
non-leakproof expression ahead of a row-security qual, and a permissive policy is
constant-folded away where a tenant-shaped one cannot be.

Four things confine it, and each is asserted below rather than described:

* **`NOLOGIN`.** Nothing connects as `recon_resolver`. It exists to own functions.
* **`SELECT` only, on four tables.** Not the attestations, challenges, attempts or
  derived hosts; not a single write privilege anywhere.
* **Four fixed `LANGUAGE sql` functions.** A SQL-language function cannot execute
  dynamic SQL — not "does not", *cannot* — so there is no code path where a caller's
  string reaches the planner.
* **The caller cannot choose the tenant.** Every function takes an `organization_id`
  and returns nothing unless it equals the context bound on the connection, so the
  privilege is unreachable for any organization but the caller's own.

`recon_app` gains exactly one thing: `EXECUTE` on four functions. It does not gain
`BYPASSRLS`, and `FORCE ROW LEVEL SECURITY` is untouched on all fourteen tenant tables —
both asserted here, because the point of this decision was to avoid paying for
performance with either.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import TENANT_TABLES, get_sessionmaker, set_org_context

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

RESOLVER_ROLE = "recon_resolver"
APP_ROLE = "recon_app"

#: The only tables the resolver role may read.
RESOLVER_TABLES = (
    "targets",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
)

#: Tenant tables it must **not** reach. Challenges hold live proof-of-ownership tokens.
OFF_LIMITS_TABLES = (
    "target_attestations",
    "verification_challenges",
    "verification_attempts",
    "derived_targets",
    "users",
    "sessions",
    "one_time_tokens",
    "audit_entries",
    "projects",
    "organizations",
)

RESOLVER_FUNCTIONS = (
    "resolve_target_matches",
    "resolve_grant_scope_matches",
    "resolve_exclusion_matches",
    "resolve_labelled_target_ids",
)


@pytest.fixture(autouse=True)
def _migrated(configured_environment: None) -> None:
    """Every assertion here is about the schema, so the schema has to exist.

    `owner_session` guarantees only a container. Without this, the first test in the file
    reads an unmigrated database and reports that the role is missing — a failure that
    looks exactly like the one this file exists to catch.
    """


async def _function_rows(session: AsyncSession) -> dict[str, dict[str, object]]:
    rows = await session.execute(
        text(
            "SELECT p.proname, p.prosecdef, p.provolatile, p.proconfig, p.prosrc,"
            "       l.lanname, r.rolname"
            "  FROM pg_proc p"
            "  JOIN pg_language l ON l.oid = p.prolang"
            "  JOIN pg_roles r ON r.oid = p.proowner"
            " WHERE p.pronamespace = CAST('public' AS regnamespace)"
            "   AND p.proname = ANY(:names)"
        ),
        {"names": list(RESOLVER_FUNCTIONS)},
    )
    return {
        str(r[0]): {
            "security_definer": r[1],
            # `provolatile` is PostgreSQL's internal `"char"` type, which asyncpg hands
            # back as bytes rather than str.
            "volatility": r[2].decode() if isinstance(r[2], bytes) else str(r[2]),
            "config": list(r[3] or []),
            "source": str(r[4]),
            "language": r[5],
            "owner": r[6],
        }
        for r in rows
    }


#: `0009`'s guard, verbatim, whitespace-normalized. Repeated rather than imported from the
#: migration for the reason the migrations give for not importing each other: this pins what
#: the boundary *must* say, and a copy read from the migration would move with it.
TENANT_GUARD = (
    "p_organization_id IS NOT NULL AND p_organization_id = NULLIF("
    " pg_catalog.current_setting('app.current_org_id', true), '')::uuid"
)


def _normalized(sql: str) -> str:
    return " ".join(sql.replace("(", "( ").split()).replace("( ", "(")


class TestNoDefinerFunctionEscapesTheseTests:
    """D7's standing obligation, made a mechanism (2026-09-29).

    `PROJECT-LOG.md` carried two rules for this boundary as prose, "neither enforceable by a
    test that does not yet exist". Every test in this file iterates `RESOLVER_FUNCTIONS`, a
    fixed tuple — so a fifth definer function added by a future migration would be checked by
    none of them, and one omitted guard line is a cross-tenant read. These two tests close
    that: the catalogue must equal the tuple, and every function in it must carry the guard.
    The other rule, that containment SQL lives only in `repositories/resolution.py`, is the
    static half in `tests/unit/test_containment_sql_placement.py`.
    """

    async def test_every_definer_function_and_everything_the_role_owns_is_listed(
        self, owner_session: AsyncSession
    ) -> None:
        rows = await owner_session.execute(
            text(
                "SELECT p.proname FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner"
                " WHERE p.pronamespace = CAST('public' AS regnamespace)"
                "   AND (p.prosecdef OR r.rolname = :role)"
            ),
            {"role": RESOLVER_ROLE},
        )
        found = set(rows.scalars().all())
        assert found == set(RESOLVER_FUNCTIONS), (
            f"definer functions in public: {sorted(found)}; listed: {sorted(RESOLVER_FUNCTIONS)}. "
            "A new one must be added to RESOLVER_FUNCTIONS so every boundary test here "
            "reaches it — and must copy the tenant guard verbatim."
        )

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_every_table_read_is_behind_the_tenant_guard(
        self, owner_session: AsyncSession, name: str
    ) -> None:
        """At least one guard per table read — `resolve_target_matches` reads twice.

        Counted rather than merely searched for: a function with a `UNION` whose second
        branch forgot the guard still *contains* it once.
        """
        source = _normalized(str((await _function_rows(owner_session))[name]["source"]))
        reads = source.count("FROM public.")
        guards = source.count(_normalized(TENANT_GUARD))
        assert reads > 0, f"{name} reads no table; the count below would pass on nothing"
        assert guards >= reads, f"{name} reads {reads} table(s) behind {guards} guard(s)"


class TestTheResolverRoleIsNarrow:
    async def test_the_role_cannot_log_in_and_cannot_bypass_rls(
        self, owner_session: AsyncSession
    ) -> None:
        row = await owner_session.execute(
            text(
                "SELECT rolcanlogin, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole"
                "  FROM pg_roles WHERE rolname = :r"
            ),
            {"r": RESOLVER_ROLE},
        )
        found = row.one_or_none()
        assert found is not None, f"{RESOLVER_ROLE} does not exist"

        can_login, is_super, bypass_rls, create_db, create_role = found
        assert not can_login, (
            f"{RESOLVER_ROLE} can log in. Nothing should ever connect as the role that "
            f"can read every organization's targets — it exists only to own functions."
        )
        assert not is_super
        assert not bypass_rls, (
            f"{RESOLVER_ROLE} holds BYPASSRLS. The whole point of the permissive policy "
            f"is that this privilege was not needed."
        )
        assert not create_db
        assert not create_role

    async def test_the_application_role_still_cannot_bypass_rls(
        self, owner_session: AsyncSession
    ) -> None:
        """The regression this decision most needed to avoid."""
        row = await owner_session.execute(
            text("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = :r"),
            {"r": APP_ROLE},
        )
        bypass_rls, is_super = row.one()
        assert not bypass_rls and not is_super

    @pytest.mark.parametrize("table", RESOLVER_TABLES)
    async def test_the_role_may_read_the_tables_it_resolves_over(
        self, owner_session: AsyncSession, table: str
    ) -> None:
        row = await owner_session.execute(
            text("SELECT has_table_privilege(:r, :t, 'SELECT')"),
            {"r": RESOLVER_ROLE, "t": f"public.{table}"},
        )
        assert row.scalar_one() is True

    @pytest.mark.parametrize("table", RESOLVER_TABLES)
    @pytest.mark.parametrize("privilege", ["INSERT", "UPDATE", "DELETE", "TRUNCATE"])
    async def test_the_role_holds_no_write_privilege_anywhere(
        self, owner_session: AsyncSession, table: str, privilege: str
    ) -> None:
        row = await owner_session.execute(
            text("SELECT has_table_privilege(:r, :t, :p)"),
            {"r": RESOLVER_ROLE, "t": f"public.{table}", "p": privilege},
        )
        assert row.scalar_one() is False, (
            f"{RESOLVER_ROLE} can {privilege} on {table}. It reads; it never writes."
        )

    @pytest.mark.parametrize("table", OFF_LIMITS_TABLES)
    async def test_the_role_cannot_read_anything_else(
        self, owner_session: AsyncSession, table: str
    ) -> None:
        row = await owner_session.execute(
            text("SELECT has_table_privilege(:r, :t, 'SELECT')"),
            {"r": RESOLVER_ROLE, "t": f"public.{table}"},
        )
        assert row.scalar_one() is False, (
            f"{RESOLVER_ROLE} can read {table}, which no resolver function touches. The "
            f"grant is the boundary; widening it silently widens what a bug in a "
            f"SECURITY DEFINER function could reach."
        )


class TestTheFunctionsAreShapedSafely:
    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_function_exists_and_is_security_definer(
        self, app_session: AsyncSession, name: str
    ) -> None:
        functions = await _function_rows(app_session)
        assert name in functions, f"{name} does not exist"
        assert functions[name]["security_definer"] is True

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_function_is_owned_by_the_resolver_role(
        self, app_session: AsyncSession, name: str
    ) -> None:
        """SECURITY DEFINER runs as the owner, so the owner *is* the privilege."""
        functions = await _function_rows(app_session)
        assert functions[name]["owner"] == RESOLVER_ROLE

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_function_cannot_execute_dynamic_sql(
        self, app_session: AsyncSession, name: str
    ) -> None:
        """`LANGUAGE sql`, and that is a structural guarantee rather than a habit.

        A SQL-language function body is parsed when the function is created. There is no
        `EXECUTE`, no `format()`-into-a-string, no way for a caller's value to arrive as
        SQL text — the feature does not exist in the language. `plpgsql` would make this
        a code-review promise instead of a property.
        """
        functions = await _function_rows(app_session)
        assert functions[name]["language"] == "sql", (
            f"{name} is {functions[name]['language']}, not sql. Only a SQL-language body "
            f"is structurally incapable of dynamic SQL."
        )
        source = str(functions[name]["source"]).lower()
        assert "execute" not in source and "format(" not in source

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_function_is_read_only(self, app_session: AsyncSession, name: str) -> None:
        functions = await _function_rows(app_session)
        assert functions[name]["volatility"] == "s", (
            f"{name} is not STABLE. A VOLATILE function is allowed to write, and the "
            f"marking is what lets PostgreSQL refuse it in a read-only transaction."
        )

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_function_pins_an_empty_search_path(
        self, app_session: AsyncSession, name: str
    ) -> None:
        """`search_path = ''` with every identifier schema-qualified.

        A SECURITY DEFINER function that inherits the caller's `search_path` can be
        redirected: create a table, a function, or an operator in a schema earlier on the
        path and the definer's privileges execute the attacker's object. Empty is the
        only value that needs no reasoning about who can create what where — `pg_catalog`
        is still searched implicitly, which is why the built-in operators still resolve.
        """
        config = functions_config = (await _function_rows(app_session))[name]["config"]
        assert isinstance(functions_config, list)
        assert 'search_path=""' in config or "search_path=" in " ".join(config), (
            f"{name} does not pin a search_path: {config}"
        )
        setting = next(c for c in config if c.startswith("search_path="))
        assert setting == 'search_path=""', (
            f"{name} pins {setting!r}. Anything but empty means reasoning about who can "
            f"create objects in the schemas named."
        )


class TestOnlyTheApplicationRoleMayExecute:
    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_public_cannot_execute(self, owner_session: AsyncSession, name: str) -> None:
        """`CREATE FUNCTION` grants `EXECUTE` to `PUBLIC` by default.

        Forgetting the revoke is the classic SECURITY DEFINER mistake: the function is
        written carefully, and then every role in the cluster can call it.
        """
        row = await owner_session.execute(
            text(
                "SELECT has_function_privilege('public', p.oid, 'EXECUTE') FROM pg_proc p"
                " WHERE p.pronamespace = CAST('public' AS regnamespace) AND p.proname = :n"
            ),
            {"n": name},
        )
        assert row.scalar_one() is False, f"PUBLIC can execute {name}"

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    async def test_the_application_role_can_execute(
        self, owner_session: AsyncSession, name: str
    ) -> None:
        row = await owner_session.execute(
            text(
                "SELECT has_function_privilege(:r, p.oid, 'EXECUTE') FROM pg_proc p"
                " WHERE p.pronamespace = CAST('public' AS regnamespace) AND p.proname = :n"
            ),
            {"r": APP_ROLE, "n": name},
        )
        assert row.scalar_one() is True

    @pytest.mark.parametrize("name", RESOLVER_FUNCTIONS)
    @pytest.mark.parametrize("role", ["recon_auth", "recon_maint"])
    async def test_no_other_role_can_execute(
        self, owner_session: AsyncSession, name: str, role: str
    ) -> None:
        exists = await owner_session.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
        )
        if exists.scalar_one_or_none() is None:  # pragma: no cover - role set is fixed
            pytest.skip(f"{role} does not exist in this database")

        row = await owner_session.execute(
            text(
                "SELECT has_function_privilege(:r, p.oid, 'EXECUTE') FROM pg_proc p"
                " WHERE p.pronamespace = CAST('public' AS regnamespace) AND p.proname = :n"
            ),
            {"r": role, "n": name},
        )
        assert row.scalar_one() is False, (
            f"{role} can execute {name}. The pre-authentication and maintenance roles "
            f"have no business reading targets through a definer boundary."
        )


class TestTheCallerCannotChooseTheTenant:
    """The property that makes an explicit `organization_id` parameter safe.

    Without it, `EXECUTE` on these functions would be a complete cross-tenant read: the
    function runs with privileges that see every organization, and the caller supplies
    the organization id. Each function therefore refuses unless the argument equals the
    context bound on the connection — the same GUC every RLS policy compares against.
    """

    async def test_asking_for_another_organization_returns_nothing(
        self, two_resolver_tenants: list[dict[str, UUID]]
    ) -> None:
        mine, theirs = two_resolver_tenants
        maker = get_sessionmaker()

        async with maker() as session, session.begin():
            await set_org_context(session, mine["organization_id"])
            rows = await session.execute(
                text(
                    "SELECT target_id FROM public.resolve_target_matches("
                    " CAST(:org AS uuid), CAST(:candidate AS inet))"
                ),
                {"org": theirs["organization_id"], "candidate": "45.9.7.9"},
            )
            visible = rows.scalars().all()

        assert visible == [], (
            "a caller bound to one organization read another organization's targets by "
            "passing its id. The function trusts its argument."
        )

    async def test_the_other_tenants_row_is_really_there(
        self, two_resolver_tenants: list[dict[str, UUID]]
    ) -> None:
        """Otherwise the test above passes because the fixture seeded nothing."""
        _, theirs = two_resolver_tenants
        maker = get_sessionmaker()

        async with maker() as session, session.begin():
            await set_org_context(session, theirs["organization_id"])
            rows = await session.execute(
                text(
                    "SELECT target_id FROM public.resolve_target_matches("
                    " CAST(:org AS uuid), CAST(:candidate AS inet))"
                ),
                {"org": theirs["organization_id"], "candidate": "45.9.7.9"},
            )
            assert rows.scalars().all() == [theirs["range_target_id"]]

    async def test_an_unbound_session_resolves_nothing(
        self, two_resolver_tenants: list[dict[str, UUID]]
    ) -> None:
        """Fail closed, with rows present: no context means no answer, never every answer."""
        mine, _ = two_resolver_tenants
        maker = get_sessionmaker()

        async with maker() as session, session.begin():
            rows = await session.execute(
                text(
                    "SELECT target_id FROM public.resolve_target_matches("
                    " CAST(:org AS uuid), CAST(:candidate AS inet))"
                ),
                {"org": mine["organization_id"], "candidate": "45.8.7.9"},
            )
            assert rows.scalars().all() == []

    async def test_a_forged_context_cannot_be_set_by_the_caller(
        self, two_resolver_tenants: list[dict[str, UUID]]
    ) -> None:
        """Worth stating: the GUC is not a secret, and it does not need to be.

        A caller could set `app.current_org_id` to any value — it is a session setting,
        not a credential. What stops that being an escalation is that the value is bound
        by the request pipeline from an authenticated principal, and every RLS policy
        already trusts it for the same reason. This function is no weaker than the
        policies beside it, which is the bar; it must simply not be *weaker*.
        """
        mine, theirs = two_resolver_tenants
        maker = get_sessionmaker()

        async with maker() as session, session.begin():
            await set_org_context(session, theirs["organization_id"])
            through_function = await session.execute(
                text(
                    "SELECT target_id FROM public.resolve_target_matches("
                    " CAST(:org AS uuid), CAST(:candidate AS inet))"
                ),
                {"org": theirs["organization_id"], "candidate": "45.9.7.9"},
            )
            through_rls = await session.execute(
                text("SELECT id FROM targets WHERE network >>= CAST(:c AS inet)"),
                {"c": "45.9.7.9"},
            )

            assert through_function.scalars().all() == through_rls.scalars().all(), (
                "the definer path and the RLS path disagree about what this tenant can "
                "see. They must return the same rows for every input; the only "
                "difference is the plan."
            )

        _ = mine


class TestNoBroadPrivilegeWasIntroduced:
    @pytest.mark.parametrize("table", TENANT_TABLES)
    async def test_row_level_security_is_still_enabled_and_forced(
        self, app_session: AsyncSession, table: str
    ) -> None:
        """The resolver policies are additive; they must not have relaxed anything.

        A `FOR SELECT TO recon_resolver USING (true)` policy is permissive, and PostgreSQL
        ORs permissive policies together — so the danger is not that it disables RLS but
        that it applies to a role it was not meant for. `test_the_permissive_policy_names_
        only_the_resolver_role` covers that; this covers the flags T018 asserted.
        """
        row = await app_session.execute(
            text(
                "SELECT c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relname = :t"
            ),
            {"t": table},
        )
        assert tuple(row.one()) == (True, True)

    @pytest.mark.parametrize("table", RESOLVER_TABLES)
    async def test_the_permissive_policy_names_only_the_resolver_role(
        self, app_session: AsyncSession, table: str
    ) -> None:
        """A permissive `USING (true)` policy applying to `recon_app` would end tenancy.

        It would be ORed with the tenant policy, and every organization would see every
        row — while `relrowsecurity` still reported true and every flag test stayed green.
        """
        rows = await app_session.execute(
            text(
                "SELECT polname, pg_get_expr(polqual, polrelid),"
                "       ARRAY(SELECT rolname FROM pg_roles WHERE oid = ANY(polroles))"
                "  FROM pg_policy WHERE polrelid = CAST(:t AS regclass)"
            ),
            {"t": f"public.{table}"},
        )
        policies = [(str(n), str(q), list(r)) for n, q, r in rows]

        permissive = [p for p in policies if p[1].strip().lower() == "true"]
        assert permissive, f"{table} has no unrestricted policy, so the resolver cannot read it"

        for name, _, roles in permissive:
            assert roles == [RESOLVER_ROLE], (
                f"policy {name} on {table} grants unrestricted reads to {roles}. Only "
                f"{RESOLVER_ROLE} may hold one, and only because nothing can log in as it."
            )

    async def test_the_resolver_role_cannot_create_objects(
        self, owner_session: AsyncSession
    ) -> None:
        """`CREATE` on the schema is granted mid-migration and must not survive it.

        `ALTER FUNCTION … OWNER TO` requires the incoming owner to hold `CREATE` on the
        function's schema, so migration 0009 grants it and revokes it at the end. A
        revoke that was forgotten leaves a role that can add objects to `public` — and
        the resolver role is the one role whose objects run with rights over every
        organization.
        """
        row = await owner_session.execute(
            text("SELECT has_schema_privilege(:r, 'public', 'CREATE')"),
            {"r": RESOLVER_ROLE},
        )
        assert row.scalar_one() is False

    async def test_the_resolver_role_owns_no_tables(self, owner_session: AsyncSession) -> None:
        """Ownership would make `FORCE ROW LEVEL SECURITY` the only thing standing between
        the resolver role and unrestricted access, and would let it alter the schema."""
        rows = await owner_session.execute(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relkind = 'r' AND r.rolname = :r"
            ),
            {"r": RESOLVER_ROLE},
        )
        assert rows.scalars().all() == []


class TestTheFunctionsRunInAReadOnlyTransaction:
    async def test_a_read_only_transaction_can_still_resolve(
        self, two_resolver_tenants: list[dict[str, UUID]]
    ) -> None:
        """Behavioural proof of read-only, not just the STABLE marking.

        PostgreSQL refuses any write inside a read-only transaction, including writes
        performed by a SECURITY DEFINER function on the definer's behalf. A function that
        succeeds here has written nothing.
        """
        mine, _ = two_resolver_tenants
        maker = get_sessionmaker()

        async with maker() as session, session.begin():
            await session.execute(text("SET TRANSACTION READ ONLY"))
            await set_org_context(session, mine["organization_id"])
            rows = await session.execute(
                text(
                    "SELECT target_id FROM public.resolve_target_matches("
                    " CAST(:org AS uuid), CAST(:candidate AS inet))"
                ),
                {"org": mine["organization_id"], "candidate": "45.8.7.9"},
            )
            assert rows.scalars().all() == [mine["range_target_id"]]


@pytest.fixture
async def two_resolver_tenants(
    configured_environment: None, owner_session: AsyncSession
) -> list[dict[str, UUID]]:
    """Two organizations, each with one range target the other's candidate would match.

    Organization A owns `45.8.7.0/24`, B owns `45.9.7.0/24`. Neither candidate can
    resolve for the wrong tenant unless the boundary leaks.
    """
    tenants = []
    for octet in (8, 9):
        org_id, user_id, project_id, target_id = uuid4(), uuid4(), uuid4(), uuid4()
        marker = org_id.hex[:8]
        await owner_session.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"
            ),
            {"id": org_id, "n": f"res-{marker}", "o": user_id},
        )
        await owner_session.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized,"
                " password_hash, status, timezone)"
                " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user_id, "org": org_id, "e": f"res-{marker}@example.com"},
        )
        await owner_session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status,"
                " created_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {"id": project_id, "org": org_id, "n": f"res-{marker}", "u": user_id},
        )
        await owner_session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, network, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                " VALUES (:id, :org, :p, 'range', :raw, NULL, CAST(:network AS cidr),"
                " 'unverified', '{}', :u, now(), now())"
            ),
            {
                "id": target_id,
                "org": org_id,
                "p": project_id,
                # Two parameters for one value: asyncpg deduces a type per placeholder,
                # and reusing one as both `text` and `cidr` is ambiguous to it.
                "raw": f"45.{octet}.7.0/24",
                "network": f"45.{octet}.7.0/24",
                "u": user_id,
            },
        )
        tenants.append(
            {
                "organization_id": org_id,
                "user_id": user_id,
                "project_id": project_id,
                "range_target_id": target_id,
            }
        )
    await owner_session.commit()
    return tenants
