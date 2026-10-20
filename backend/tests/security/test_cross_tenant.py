"""T047 — the generated cross-tenant matrix (SC-005), and T018/T027 — forced RLS.

**Why the route matrix is generated rather than hand-written.** A hand-maintained list
of tenant-scoped routes is correct on the day it is written and decays on the first busy
week: someone adds an endpoint, forgets the isolation test, and the suite still
reports green. Deriving the list from the live FastAPI route table means a new route
is picked up automatically and fails until it is correctly scoped.

The assertion is `404`, never `403` (FR-012, research.md R4). A `403` confirms the
resource exists, which hands an attacker the identifiers of another organization's
data — the exact leak the response-shape rule exists to prevent.

**The database-level half, at the bottom of this file, is generated for the same
reason.** `TENANT_TABLES` is a hand-written tuple and `assert_row_level_security()`
checks nothing it was not told about — so a tenant table missing from that tuple
reports no problems, which at startup is indistinguishable from a tenant table that is
protected. The gate fails *open*. `test_every_table_with_a_tenant_column_is_a_tenant_
table` closes that by deriving the expected set from the schema rather than from a
second hand-written list, so the next table with an `organization_id` column is covered
whether or not anyone remembers this file exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import (
    TENANT_TABLES,
    RowLevelSecurityError,
    assert_row_level_security,
    get_sessionmaker,
    set_org_context,
)

#: Spec 003's eight, seeded one row at a time by `two_seeded_tenants` below. This is a
#: list of what the isolation test *seeds*, not a second copy of `TENANT_TABLES` — the
#: drift between the two is what `test_every_table_with_a_tenant_column_is_a_tenant_table`
#: exists to catch.
TARGET_MANAGEMENT_TABLES: tuple[str, ...] = (
    "targets",
    "target_attestations",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
    "verification_challenges",
    "verification_attempts",
    "derived_targets",
)

#: Routes that are legitimately reachable without a tenant context.
PUBLIC_PATH_PREFIXES: tuple[str, ...] = (
    "/health",
    "/ready",
    "/docs",
    "/openapi.json",
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/auth/confirm-email",
    "/api/v1/auth/resend-confirmation",
    "/api/v1/auth/password-reset",
)

_PATH_PARAM = re.compile(r"\{([^}]+)\}")

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})


@dataclass(frozen=True, slots=True)
class RouteUnderTest:
    method: str
    path: str

    def concrete_path(self, resource_id: str) -> str:
        return _PATH_PARAM.sub(resource_id, self.path)

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


def _is_public(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in PUBLIC_PATH_PREFIXES)


def discover_tenant_routes() -> list[RouteUnderTest]:
    """Enumerate every route that should be confined to one organization.

    **Read from ``app.openapi()``, not by walking ``app.routes``.** This was the original
    implementation's defect and it made the whole matrix inert: routers attached with
    ``include_router`` appear in ``app.routes`` as opaque ``_IncludedRouter`` entries with
    ``path is None`` and ``methods is None``, so the walk skipped every one of them and
    returned an empty list. The parametrized test below then had nothing to run, the
    ``skipif`` marked it "no tenant-scoped routes exist yet (Phase 2)", and SC-005 — the
    criterion that admits *no exceptions* — was enforced by nothing at all from Phase 3
    onward. Two user stories' worth of tenant routes shipped under it.

    `tests/contract/conftest.py` had already hit this exact trap and documented it; this
    file never got the fix. Worth noting that the false reassurance was cheap to produce
    and expensive to spot: a green suite reporting a skip nobody re-read.
    """
    from src.main import create_app

    app = create_app(run_startup_checks=False)
    schema = app.openapi()
    routes: list[RouteUnderTest] = []

    for path, operations in schema.get("paths", {}).items():
        if _is_public(path):
            continue
        # Only routes that address a resource **by id**. The assertion below is "a
        # foreign identifier must look absent", and a collection route has no identifier
        # to falsify — `GET /projects` and `POST /projects` correctly answer 200/201 for
        # the caller's own tenant, so asserting 404 on them would be asserting the
        # endpoint is broken. Collection isolation is a different property ("your list
        # contains none of their rows") and is covered by `test_project_isolation.py` and
        # the dashboard count tests in `test_dashboard_counts.py`.
        if not _PATH_PARAM.search(path):
            continue
        for method in operations:
            if method.lower() in _HTTP_METHODS:
                routes.append(RouteUnderTest(method=method.upper(), path=path))

    return sorted(routes, key=str)


ROUTES = discover_tenant_routes()


@pytest.mark.security
class TestCrossTenantIsolation:
    def test_route_discovery_is_wired(self) -> None:
        """Guards the generator itself.

        The original version asserted only that ``app.routes`` was non-empty, which was
        true of a bare FastAPI app — `/docs`, `/openapi.json` and the opaque router
        entries add up to seven — so it passed for two phases while
        `discover_tenant_routes` returned nothing. Asserting "some routes exist" cannot
        detect "no *tenant* routes were found"; those are different claims and only the
        second one matters here.

        Now tied to the surface: if the application serves any versioned path, the
        generator must have produced cases for it. An empty matrix can no longer report
        success.
        """
        from src.main import create_app

        app = create_app(run_startup_checks=False)
        served = [p for p in app.openapi().get("paths", {}) if p.startswith("/api/v1")]

        assert served, "the application exposes no versioned routes at all"
        assert ROUTES, (
            f"the application serves {len(served)} versioned paths but the cross-tenant "
            f"generator found none — the matrix is inert and SC-005 is unenforced"
        )

    @pytest.mark.skipif(not ROUTES, reason="no tenant-scoped routes exist yet (Phase 2)")
    @pytest.mark.parametrize("route", ROUTES, ids=str)
    async def test_actor_from_other_organization_gets_404(
        self, route: RouteUnderTest, tenant_client_factory: object
    ) -> None:
        """An actor in organization B must not distinguish "absent" from "not yours".

        **Every request carries an `If-Match`**, and the four routes that require one
        (T112) are why. That precondition is judged at the boundary, before any tenant
        table is read, so a request without one answers `428` for a target that exists and
        for one that does not — safe, and useless to this assertion, which would be
        measuring the header check rather than the scoping underneath it. Supplying a
        plausible version drives those routes through to the answer this test is about.
        The header is inert on the other routes.
        """
        client_b, _org_b = await tenant_client_factory()  # type: ignore[operator]
        foreign_id = str(uuid4())

        response = await client_b.request(
            route.method,
            route.concrete_path(foreign_id),
            json={} if route.method in {"POST", "PATCH", "PUT", "DELETE"} else None,
            headers={"If-Match": "1"},
        )

        assert response.status_code != 403, (
            f"{route} returned 403 for a cross-tenant request. A 403 confirms the "
            f"resource exists and leaks another organization's identifiers; return "
            f"404 instead (FR-012)."
        )
        assert response.status_code in {400, 404, 422}, (
            f"{route} returned {response.status_code} for a cross-tenant request; "
            f"expected 404 (or a validation error before authorization ran)."
        )


# ── T123 — the matrix against the contract, not against itself ────────────────────────

#: Spec 003's operations that address no resource by id. `GET`/`POST /authorization-grants`
#: are organization-scoped collections and `GET /attestation-statement` is the same text
#: for every tenant, so none has an identifier a foreign caller could substitute.
#: Collection isolation for the grant list is `test_the_grant_list_contains_none_of_the_
#: other_tenants_rows` below.
SPEC_003_UNADDRESSED: frozenset[str] = frozenset(
    {
        "GET /attestation-statement",
        "GET /authorization-grants",
        "POST /authorization-grants",
    }
)


def _spec_003_operations() -> list[str]:
    from tests.contract.conftest import CONTRACT_PATHS, HTTP_METHODS, _load

    document = _load(CONTRACT_PATHS[1])
    return sorted(
        f"{method.upper()} {path}"
        for path, methods in document.get("paths", {}).items()
        for method in methods
        if method.lower() in HTTP_METHODS
    )


@pytest.mark.security
class TestMatrixCoversSpec003Contract:
    """The matrix is generated from the app; this asks the contract instead.

    `discover_tenant_routes` and `test_contract_coverage.py` each read the application,
    so "the matrix covers every documented operation" was true only because two
    generators agreed with each other. Reading `contracts/openapi.yaml` directly makes it
    a claim about the document the access rules are written in: an id-addressed operation
    that the contract promises and the matrix does not reach is an untested IDOR.
    """

    def test_every_id_addressed_operation_is_in_the_matrix(self) -> None:
        in_matrix = {f"{r.method} {r.path.removeprefix('/api/v1')}" for r in ROUTES}
        addressed = [
            op for op in _spec_003_operations() if _PATH_PARAM.search(op.partition(" ")[2])
        ]

        assert len(addressed) == 20, addressed
        missing = sorted(set(addressed) - in_matrix)
        assert not missing, f"documented, id-addressed and outside the matrix: {missing}"

    def test_only_the_three_unaddressed_operations_are_left_out(self) -> None:
        unaddressed = {
            op for op in _spec_003_operations() if not _PATH_PARAM.search(op.partition(" ")[2])
        }
        assert unaddressed == SPEC_003_UNADDRESSED


# ── T018 / T027 — the gate under the routes ───────────────────────────────────────────


async def _seed_one_tenant(session: AsyncSession) -> dict[str, UUID]:
    """One organization with exactly one row in each of Spec 003's eight tables.

    Arranged on the owner connection, which is a superuser and therefore bypasses row
    security entirely — that is what makes it usable for arranging the *other* tenant's
    data, and also why `FORCE` matters for anything that connects as owner.

    Returns a map of table name to the id it seeded, so the isolation assertion can name
    the exact row each tenant is allowed to see rather than counting.
    """
    ids = {table: uuid4() for table in TARGET_MANAGEMENT_TABLES}
    org_id, user_id, project_id = uuid4(), uuid4(), uuid4()
    marker = org_id.hex[:8]

    await session.execute(
        text("INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"),
        {"id": org_id, "n": f"rls-{marker}", "o": user_id},
    )
    await session.execute(
        text(
            "INSERT INTO users (id, organization_id, email, email_normalized, password_hash,"
            " status, timezone) VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
        ),
        {"id": user_id, "org": org_id, "e": f"rls-{marker}@example.com"},
    )
    await session.execute(
        text(
            "INSERT INTO projects (id, organization_id, name, status, created_by_user_id,"
            " created_at, updated_at) VALUES (:id, :org, :n, 'active', :u, now(), now())"
        ),
        {"id": project_id, "org": org_id, "n": f"rls-{marker}", "u": user_id},
    )
    await session.execute(
        text(
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, status, labels, created_by_user_id, created_at, updated_at)"
            " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified', '{}', :u, now(), now())"
        ),
        {
            "id": ids["targets"],
            "org": org_id,
            "p": project_id,
            "v": f"rls-{marker}.example.com",
            "u": user_id,
        },
    )
    await session.execute(
        text(
            "INSERT INTO target_attestations (id, organization_id, target_id,"
            " attested_by_user_id, statement_text, statement_version, attested_at)"
            " VALUES (:id, :org, :t, :u, 'x', 'v1', now())"
        ),
        {"id": ids["target_attestations"], "org": org_id, "t": ids["targets"], "u": user_id},
    )
    await session.execute(
        text(
            "INSERT INTO authorization_grants (id, organization_id, kind, name, evidence_kind,"
            " evidence_ref, effective_from, expires_at, recorded_by_user_id, created_at,"
            " updated_at) VALUES (:id, :org, 'bounty_program', :n, 'url', :e,"
            " now() - interval '1 day', now() + interval '90 days', :u, now(), now())"
        ),
        {
            "id": ids["authorization_grants"],
            "org": org_id,
            "n": f"rls-{marker}",
            "e": f"https://example.com/{marker}",
            "u": user_id,
        },
    )
    await session.execute(
        text(
            "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
            " normalized_value) VALUES (:id, :org, :g, 'domain', :v)"
        ),
        {
            "id": ids["grant_scope_entries"],
            "org": org_id,
            "g": ids["authorization_grants"],
            "v": f"scope-{marker}.example.com",
        },
    )
    await session.execute(
        text(
            "INSERT INTO target_exclusions (id, organization_id, target_id, kind,"
            " normalized_value, created_by_user_id, created_at)"
            " VALUES (:id, :org, :t, 'domain', :v, :u, now())"
        ),
        {
            "id": ids["target_exclusions"],
            "org": org_id,
            "t": ids["targets"],
            "v": f"no-{marker}.example.com",
            "u": user_id,
        },
    )
    await session.execute(
        text(
            "INSERT INTO verification_challenges (id, organization_id, target_id, method, token,"
            " expected_record, issued_at, expires_at)"
            " VALUES (:id, :org, :t, 'dns_txt', :tok, :rec, now(), now() + interval '7 days')"
        ),
        {
            "id": ids["verification_challenges"],
            "org": org_id,
            "t": ids["targets"],
            "tok": uuid4().hex,
            "rec": f"recon-verify={marker}",
        },
    )
    await session.execute(
        text(
            "INSERT INTO verification_attempts (id, organization_id, target_id, challenge_id,"
            " method, outcome, attempted_at)"
            " VALUES (:id, :org, :t, :c, 'dns_txt', 'record_absent', now())"
        ),
        {
            "id": ids["verification_attempts"],
            "org": org_id,
            "t": ids["targets"],
            "c": ids["verification_challenges"],
        },
    )
    await session.execute(
        text(
            "INSERT INTO derived_targets (id, organization_id, parent_target_id,"
            " normalized_value, discovered_by, first_seen_at, last_seen_at)"
            " VALUES (:id, :org, :t, :v, 'fixture', now(), now())"
        ),
        {
            "id": ids["derived_targets"],
            "org": org_id,
            "t": ids["targets"],
            "v": f"found-{marker}.example.com",
        },
    )

    return {"organization_id": org_id, "user_id": user_id, **ids}


@pytest.fixture
async def two_seeded_tenants(
    configured_environment: None, owner_session: AsyncSession
) -> list[dict[str, UUID]]:
    """Two organizations, each holding one row in each of the eight tables."""
    tenants = [await _seed_one_tenant(owner_session), await _seed_one_tenant(owner_session)]
    await owner_session.commit()
    return tenants


@pytest.mark.security
class TestForcedRowLevelSecurity:
    """T018 — the startup gate, checked against the database it claims to protect."""

    async def test_every_table_with_a_tenant_column_is_a_tenant_table(
        self, app_session: AsyncSession
    ) -> None:
        """The assertion that does not rely on anyone remembering to update a tuple.

        `assert_row_level_security()` only inspects the tables `TENANT_TABLES` names, so
        an omission there is silent: the startup check passes, the table serves every
        tenant's rows to every tenant, and nothing anywhere reports a problem. Deriving
        the expected set from the schema is the only version of this test that survives
        the next table being added.
        """
        rows = await app_session.execute(
            text(
                "SELECT c.relname FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " JOIN pg_attribute a ON a.attrelid = c.oid"
                " WHERE n.nspname = 'public' AND c.relkind = 'r'"
                "   AND a.attname = 'organization_id'"
                "   AND a.attnum > 0 AND NOT a.attisdropped"
            )
        )
        tenant_owned = {str(row[0]) for row in rows}

        assert tenant_owned, "no table carries an organization_id — the query is wrong"
        missing = tenant_owned - set(TENANT_TABLES)
        assert not missing, (
            f"tables carry an organization_id but are absent from TENANT_TABLES: "
            f"{sorted(missing)}. The startup assertion checks only what it is told "
            f"about, so each of these is unprotected *and* reports no problem."
        )

    @pytest.mark.parametrize("table", TENANT_TABLES)
    async def test_row_level_security_is_enabled_and_forced(
        self, app_session: AsyncSession, table: str
    ) -> None:
        row = await app_session.execute(
            text(
                "SELECT c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'public' AND c.relname = :t"
            ),
            {"t": table},
        )
        state = row.one_or_none()
        assert state is not None, f"{table} is named in TENANT_TABLES but does not exist"
        assert tuple(state) == (True, True), (
            f"{table} reports (enabled, forced) = {tuple(state)}. Without FORCE the "
            f"policy does not apply to the table owner, so anything connecting as owner "
            f"bypasses isolation while relrowsecurity still reports true."
        )

    @pytest.mark.parametrize("table", TENANT_TABLES)
    async def test_the_gate_fails_when_force_is_removed(
        self, app_session: AsyncSession, owner_session: AsyncSession, table: str
    ) -> None:
        """The mutation. A gate nobody has watched refuse anything is a comment.

        Safe to run against the shared container for a reason worth stating: `recon_app`
        is not the owner of these tables, so removing FORCE changes nothing about what
        the application can see. It changes only what an *owner* connection can see —
        which is exactly the hole this flag closes and the reason the check exists — so
        the blast radius of the window below is the assertion itself. The restore is in a
        `finally`, and the check is re-run afterwards to prove it took.
        """
        # `table` is parametrized from this module's own constant, never from input.
        await owner_session.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
        await owner_session.commit()
        try:
            with pytest.raises(RowLevelSecurityError, match=table):
                await assert_row_level_security()
        finally:
            await owner_session.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
            await owner_session.commit()

        await assert_row_level_security()

    async def test_the_gate_passes_against_the_real_schema(self, app_session: AsyncSession) -> None:
        """The other half of the mutation: it must also stay quiet when nothing is wrong.

        A check that always fires is indistinguishable from a check that works, which is
        the argument `test_schema_guard.py` already makes about its own guard.
        """
        await assert_row_level_security()


@pytest.mark.security
class TestTargetManagementRowsAreTenantScoped:
    """T027 — the policies actually filter, on all eight tables.

    `relrowsecurity` reporting true proves a flag is set, not that a policy compares the
    right column. These assertions read the rows back through the application role with a
    tenant context bound, which is the path production uses.
    """

    @pytest.mark.parametrize("table", TARGET_MANAGEMENT_TABLES)
    async def test_each_tenant_sees_only_its_own_row(
        self, two_seeded_tenants: list[dict[str, UUID]], table: str
    ) -> None:
        maker = get_sessionmaker()
        for tenant in two_seeded_tenants:
            async with maker() as session, session.begin():
                await set_org_context(session, tenant["organization_id"])
                # S608: `table` is parametrized from this module's own constant.
                result = await session.execute(text(f"SELECT id FROM {table}"))  # noqa: S608
                visible = set(result.scalars().all())

            assert visible == {tenant[table]}, (
                f"{table}: organization {tenant['organization_id']} sees {sorted(visible)}, "
                f"expected only its own row {tenant[table]}"
            )

    @pytest.mark.parametrize("table", TARGET_MANAGEMENT_TABLES)
    async def test_an_unscoped_session_sees_nothing(
        self, two_seeded_tenants: list[dict[str, UUID]], table: str
    ) -> None:
        """Fail closed, asserted with rows present.

        The same assertion against an empty table passes for the wrong reason, so the
        seeded fixture is load-bearing here: both tenants' rows exist and none of them
        may be visible without a context.
        """
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            count = (
                await session.execute(text(f"SELECT count(*) FROM {table}"))  # noqa: S608
            ).scalar_one()

        assert count == 0, (
            f"{table} returned {count} rows to a session with no tenant context. A "
            f"missing context must never mean 'see everything'."
        )

    async def test_writing_another_organizations_id_is_refused(
        self, two_seeded_tenants: list[dict[str, UUID]]
    ) -> None:
        """`WITH CHECK`, not just `USING`.

        A policy with only a `USING` clause hides other tenants' rows on read and happily
        *writes* rows stamped with their organization id — which is worse than a leak,
        because the row is then invisible to the tenant who created it and real to the one
        who did not.
        """
        from sqlalchemy.exc import DBAPIError, ProgrammingError

        mine, theirs = two_seeded_tenants
        maker = get_sessionmaker()

        with pytest.raises((ProgrammingError, DBAPIError)) as exc_info:
            async with maker() as session, session.begin():
                await set_org_context(session, mine["organization_id"])
                await session.execute(
                    text(
                        "INSERT INTO authorization_grants (id, organization_id, kind, name,"
                        " evidence_kind, evidence_ref, effective_from, expires_at,"
                        " recorded_by_user_id, created_at, updated_at)"
                        " VALUES (:id, :org, 'bounty_program', 'smuggled', 'url', 'https://x',"
                        " now(), now() + interval '1 day', :u, now(), now())"
                    ),
                    {
                        "id": uuid4(),
                        "org": theirs["organization_id"],
                        "u": theirs["user_id"],
                    },
                )

        assert "row-level security" in str(exc_info.value).lower()


# ── T032 — the create path, with a body the endpoint actually accepts ─────────────────


@pytest.mark.security
class TestCreatingATargetUnderAnotherOrganizationsProject:
    """The generated matrix above covers this route and does not cover this case.

    It sends `{}`, which fails validation before authorization is ever consulted — so the
    matrix accepts a `400` and would keep accepting it if the tenant check were removed
    entirely. The request below is **valid in every respect except whose project it names**,
    which is the only shape that can tell "refused because it is not yours" from "refused
    because the body was empty".
    """

    async def test_a_foreign_project_is_not_found_rather_than_forbidden(
        self, tenant_client_factory, target_payload
    ) -> None:
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()
        created = await client_a.post("/api/v1/projects", json={"name": "A's engagement"})
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]

        response = await client_b.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )

        assert response.status_code != 403, (
            "a 403 confirms the project exists and hands over another organization's "
            "identifier (FR-012)"
        )
        assert response.status_code == 404, response.text

    async def test_the_owner_of_the_project_is_not_refused(
        self, tenant_client_factory, target_payload
    ) -> None:
        """The control. Without it, a broken route answers 404 for everyone and passes."""
        client_a, _ = await tenant_client_factory()
        created = await client_a.post("/api/v1/projects", json={"name": "A's own engagement"})
        project_id = created.json()["id"]

        response = await client_a.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )

        assert response.status_code == 201, response.text

    async def test_the_refused_attempt_wrote_nothing(
        self, tenant_client_factory, target_payload
    ) -> None:
        """A 404 that still inserted a row would be a cross-tenant write behind a lie.

        Witnessed through the duplicate rule: if B's attempt had landed, the value would
        be taken in A's project and A's own create would answer 409.
        """
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()
        created = await client_a.post("/api/v1/projects", json={"name": "A's third"})
        project_id = created.json()["id"]
        payload = target_payload()

        refused = await client_b.post(f"/api/v1/projects/{project_id}/targets", json=payload)
        assert refused.status_code == 404

        accepted = await client_a.post(f"/api/v1/projects/{project_id}/targets", json=payload)
        assert accepted.status_code == 201, accepted.text


# ── T063 — verification, with identifiers that are real ───────────────────────────────


@pytest.mark.security
class TestVerifyingAnotherOrganizationsTarget:
    """The same gap the class above closes, on the route where it costs the most.

    The generated matrix sends a random UUID, so it proves that an identifier which
    exists *nowhere* is not found — a property a broken endpoint also has. These use ids
    that are real and belong to somebody else, which is the only shape that can tell
    "not yours" from "not there".

    The cost is what makes this worth its own class rather than a line in the matrix.
    Issuance mints a live secret and checking performs an **outbound lookup against a
    name the caller does not control**, so a leak here is not a disclosed identifier but
    a stranger's domain being probed on request, charged against a stranger's rate limit.
    """

    async def _foreign_target_with_a_live_challenge(
        self, tenant_client_factory, target_payload
    ) -> tuple[Any, str]:
        """A's domain target, already carrying a live challenge, and B's client.

        The challenge is issued **before** either assertion below, and that is what makes
        them mean anything. Without it, B's check would be refused for having nothing to
        check — the right status arrived at for the wrong reason, and one that would
        survive the tenant scoping being deleted.
        """
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()
        created = await client_a.post("/api/v1/projects", json={"name": "A's domains"})
        assert created.status_code == 201, created.text
        project_id = str(created.json()["id"])

        target = await client_a.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )
        assert target.status_code == 201, target.text
        target_id = str(target.json()["id"])

        issued = await client_a.post(
            f"/api/v1/projects/{project_id}/targets/{target_id}/verification",
            json={"method": "dns_txt"},
        )
        assert issued.status_code == 201, issued.text

        return client_b, f"/api/v1/projects/{project_id}/targets/{target_id}/verification"

    async def test_issuing_a_challenge_for_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload
    ) -> None:
        """404, and specifically **not** the 409 the same request would earn its owner.

        A live challenge already exists, so the honest answer for the owner is
        `challenge_already_live` — which is a statement that this target exists and is
        mid-verification. Two different refusals leak the same fact as a 403 does.
        """
        client_b, path = await self._foreign_target_with_a_live_challenge(
            tenant_client_factory, target_payload
        )

        response = await client_b.post(path, json={"method": "dns_txt"})

        assert response.status_code != 403, (
            "a 403 confirms the target exists and hands over another organization's "
            "identifier (FR-012)"
        )
        assert response.status_code == 404, response.text

    async def test_checking_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload
    ) -> None:
        """The one that would cost a stranger, not merely leak to one.

        A check performs an outbound lookup against a name the caller does not control
        and spends the owner's rate-limit budget doing it. This must be refused before
        either happens.
        """
        client_b, path = await self._foreign_target_with_a_live_challenge(
            tenant_client_factory, target_payload
        )

        response = await client_b.request("PUT", path)

        assert response.status_code != 403
        assert response.status_code == 404, response.text

    async def test_the_owner_reaches_both(self, tenant_client_factory, target_payload) -> None:
        """The control. Both assertions above pass against an endpoint that 404s always."""
        client_a, _ = await tenant_client_factory()
        created = await client_a.post("/api/v1/projects", json={"name": "A's own domains"})
        project_id = str(created.json()["id"])
        target = await client_a.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )
        target_id = str(target.json()["id"])

        issued = await client_a.post(
            f"/api/v1/projects/{project_id}/targets/{target_id}/verification",
            json={"method": "dns_txt"},
        )

        assert issued.status_code == 201, issued.text
        assert issued.json()["expected_record"]


# ── T080 — grants, with identifiers that are real ─────────────────────────────────────


@pytest.mark.security
class TestAnotherOrganizationsGrant:
    """The same gap the two classes above close, on the resource that *is* authorization.

    The generated matrix sends a random UUID to these routes and proves that an identifier
    existing nowhere is not found — which a broken endpoint also does. These use a grant
    that is real and belongs to somebody else.

    **The attach route is the one that would cost the most.** A grant is the second
    authorization basis, so a cross-tenant attachment does not leak an identifier: it
    makes one organization's target scan-eligible on the strength of another
    organization's engagement, and every scan dispatched afterwards would carry a
    `basis_grant_id` naming a grant its own tenant never recorded. That is authorization
    laundering, and it is the failure mode Principle II exists to make impossible.
    """

    async def _tenants(self, tenant_client_factory, target_payload, grant_payload) -> Any:
        """A's grant and target, both real, plus B's client."""
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()

        created = await client_a.post("/api/v1/projects", json={"name": "A's program work"})
        assert created.status_code == 201, created.text
        project_id = str(created.json()["id"])

        target = await client_a.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )
        assert target.status_code == 201, target.text

        grant = await client_a.post(
            "/api/v1/authorization-grants", json=grant_payload(scope=[target.json()["value"]])
        )
        assert grant.status_code == 201, grant.text

        return {
            "client_a": client_a,
            "client_b": client_b,
            "grant_id": str(grant.json()["id"]),
            "target_id": str(target.json()["id"]),
            "version": str(target.json()["version"]),
            "project_id": project_id,
        }

    @pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
    async def test_a_foreign_grant_is_not_found(
        self, tenant_client_factory, target_payload, grant_payload, method: str
    ) -> None:
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)

        response = await state["client_b"].request(
            method, f"/api/v1/authorization-grants/{state['grant_id']}"
        )

        assert response.status_code != 403, (
            "a 403 confirms the grant exists and hands over another organization's "
            "identifier (FR-012)"
        )
        assert response.status_code == 404, response.text

    async def test_a_foreign_grant_cannot_authorize_your_own_target(
        self, tenant_client_factory, target_payload, grant_payload
    ) -> None:
        """**Authorization laundering, refused.**

        B owns this target and this project outright — the only foreign identifier in the
        request is the grant. So a 404 here cannot be arrived at by the ordinary
        project-scoping check that guards every other target route; it is specifically the
        grant lookup being tenant-scoped, and nothing else in the suite asserts that.
        """
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)
        client_b = state["client_b"]

        own_project = await client_b.post("/api/v1/projects", json={"name": "B's own"})
        own_target = await client_b.post(
            f"/api/v1/projects/{own_project.json()['id']}/targets", json=target_payload()
        )
        assert own_target.status_code == 201, own_target.text

        response = await client_b.request(
            "PUT",
            f"/api/v1/projects/{own_project.json()['id']}/targets"
            f"/{own_target.json()['id']}/authorization",
            json={"grant_id": state["grant_id"]},
            headers={"If-Match": str(own_target.json()["version"])},
        )

        assert response.status_code != 403
        assert response.status_code == 404, response.text
        assert response.json().get("rule") is None, (
            "a rule naming grant_expired or outside_grant_scope would confirm the grant "
            "is real and describe its state"
        )

    async def test_attaching_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload, grant_payload
    ) -> None:
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)

        response = await state["client_b"].request(
            "PUT",
            f"/api/v1/projects/{state['project_id']}/targets/{state['target_id']}/authorization",
            json={"grant_id": state["grant_id"]},
            headers={"If-Match": "1"},
        )

        assert response.status_code == 404, response.text

    async def test_detaching_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload, grant_payload
    ) -> None:
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)

        response = await state["client_b"].request(
            "DELETE",
            f"/api/v1/projects/{state['project_id']}/targets/{state['target_id']}/authorization",
            headers={"If-Match": "1"},
        )

        assert response.status_code == 404, response.text

    async def test_the_grant_list_contains_none_of_the_other_tenants_rows(
        self, tenant_client_factory, target_payload, grant_payload
    ) -> None:
        """The collection routes carry no id, so the generated matrix cannot cover them.

        `GET /authorization-grants` and `POST /authorization-grants` are the two
        operations T123 exempts, and this is the property that replaces the exemption:
        the list is a different claim from "a foreign id is not found", and it is the one
        that fails if the query loses its tenant predicate.
        """
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)

        listed = await state["client_b"].get("/api/v1/authorization-grants?state=all")

        assert listed.status_code == 200, listed.text
        assert [g for g in listed.json()["items"] if g["id"] == state["grant_id"]] == []

    async def test_the_owner_reaches_all_of_them(
        self, tenant_client_factory, target_payload, grant_payload
    ) -> None:
        """The control. Every assertion above passes against an endpoint that 404s always."""
        state = await self._tenants(tenant_client_factory, target_payload, grant_payload)
        client_a = state["client_a"]

        read = await client_a.get(f"/api/v1/authorization-grants/{state['grant_id']}")
        attached = await client_a.request(
            "PUT",
            f"/api/v1/projects/{state['project_id']}/targets/{state['target_id']}/authorization",
            json={"grant_id": state["grant_id"]},
            headers={"If-Match": str(state["version"])},
        )

        assert read.status_code == 200, read.text
        assert attached.status_code == 200, attached.text
        assert attached.json()["scan_eligible"] is True


# ── T105 — the lifecycle four, with identifiers that are real ─────────────────────────


@pytest.mark.security
class TestAnotherOrganizationsTargetLifecycle:
    """Edit, retire, restore and delete, against a target that exists and is not yours.

    The same gap the three classes above close, on the four operations that *change* or
    *destroy* a row. The generated matrix sends a random UUID and proves an identifier
    existing nowhere is not found — true of a broken endpoint as well. These use a real
    id belonging to somebody else, which is the only shape that distinguishes "not yours"
    from "not there".

    **Each request carries a correct `If-Match`.** B can read A's `version` from nothing,
    but `1` is what a freshly created target holds, so the precondition genuinely passes
    and the refusal that follows cannot be the header check standing in for the scoping.
    A test whose 404 came from a stale precondition would keep passing with the tenant
    predicate deleted.

    Delete is the one that matters most here and it is also the quietest: a leak on
    `PATCH` corrupts a stranger's inventory and a leak on `DELETE` removes it, and neither
    leaves the victim anything to look at except an audit entry naming an actor from an
    organization they have never heard of.
    """

    async def _foreign_target(self, tenant_client_factory, target_payload) -> dict[str, Any]:
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()

        created = await client_a.post("/api/v1/projects", json={"name": "A's inventory"})
        assert created.status_code == 201, created.text
        project_id = str(created.json()["id"])

        target = await client_a.post(
            f"/api/v1/projects/{project_id}/targets", json=target_payload()
        )
        assert target.status_code == 201, target.text

        return {
            "client_a": client_a,
            "client_b": client_b,
            "project_id": project_id,
            "target_id": str(target.json()["id"]),
            "version": str(target.json()["version"]),
            "path": f"/api/v1/projects/{project_id}/targets/{target.json()['id']}",
        }

    async def test_editing_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload
    ) -> None:
        state = await self._foreign_target(tenant_client_factory, target_payload)

        response = await state["client_b"].request(
            "PATCH",
            state["path"],
            json={"labels": ["stolen"]},
            headers={"If-Match": state["version"]},
        )

        assert response.status_code != 403, (
            "a 403 confirms the target exists and hands over another organization's "
            "identifier (FR-012)"
        )
        assert response.status_code == 404, response.text

    async def test_retiring_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload
    ) -> None:
        state = await self._foreign_target(tenant_client_factory, target_payload)

        response = await state["client_b"].request(
            "PUT", f"{state['path']}/retirement", headers={"If-Match": state["version"]}
        )

        assert response.status_code == 404, response.text

    async def test_restoring_a_foreign_target_is_not_found(
        self, tenant_client_factory, target_payload
    ) -> None:
        """Retired first by its owner, so the operation B attempts is one that would work.

        Against a live target a restore is a no-op for anyone, so this assertion would
        hold with no scoping at all. The row has to be genuinely restorable for the 404
        to be about who is asking.
        """
        state = await self._foreign_target(tenant_client_factory, target_payload)
        retired = await state["client_a"].request(
            "PUT", f"{state['path']}/retirement", headers={"If-Match": state["version"]}
        )
        assert retired.status_code == 200, retired.text

        response = await state["client_b"].request(
            "DELETE",
            f"{state['path']}/retirement",
            headers={"If-Match": str(retired.json()["version"])},
        )

        assert response.status_code == 404, response.text

    async def test_deleting_a_foreign_target_is_not_found_and_removes_nothing(
        self, tenant_client_factory, target_payload
    ) -> None:
        """The refusal, and then the proof that it was a refusal rather than a 404 after
        the fact — the owner must still be able to read the row."""
        state = await self._foreign_target(tenant_client_factory, target_payload)

        response = await state["client_b"].request(
            "DELETE", state["path"], headers={"If-Match": state["version"]}
        )

        assert response.status_code == 404, response.text
        survived = await state["client_a"].get(state["path"])
        assert survived.status_code == 200, survived.text

    async def test_the_owner_reaches_all_four(self, tenant_client_factory, target_payload) -> None:
        """The control. Every assertion above passes against endpoints that 404 always."""
        state = await self._foreign_target(tenant_client_factory, target_payload)
        client_a, path = state["client_a"], state["path"]

        edited = await client_a.request(
            "PATCH", path, json={"labels": ["prod"]}, headers={"If-Match": state["version"]}
        )
        assert edited.status_code == 200, edited.text

        retired = await client_a.request(
            "PUT", f"{path}/retirement", headers={"If-Match": str(edited.json()["version"])}
        )
        assert retired.status_code == 200, retired.text

        restored = await client_a.request(
            "DELETE",
            f"{path}/retirement",
            headers={"If-Match": str(retired.json()["version"])},
        )
        assert restored.status_code == 200, restored.text

        removed = await client_a.request(
            "DELETE", path, headers={"If-Match": str(restored.json()["version"])}
        )
        assert removed.status_code == 204, removed.text


# ── Spec 004 (T034) — what the generated matrix cannot express ────────────────────────


@pytest.mark.security
class TestScanCreationAcrossTenants:
    """T034 — two valid ids, from two organizations, on one request.

    The matrix substitutes *one* random id per route, so every id in its requests is
    foreign. The case it cannot produce is the mixed one: the caller's own project with
    another organization's target. A dispatcher that checked the project and then loaded
    the target by id alone would scan another tenant's host under this tenant's name.
    """

    async def test_my_project_with_their_target_is_404_and_creates_nothing(
        self, tenant_client_factory: Any, target_payload: Any
    ) -> None:
        client_a, _ = await tenant_client_factory()
        client_b, _ = await tenant_client_factory()
        project_a = (await client_a.post("/api/v1/projects", json={"name": "Mine"})).json()["id"]
        project_b = (await client_b.post("/api/v1/projects", json={"name": "Theirs"})).json()["id"]
        target_b = await client_b.post(
            f"/api/v1/projects/{project_b}/targets", json=target_payload()
        )
        assert target_b.status_code == 201, target_b.text

        response = await client_a.post(
            f"/api/v1/projects/{project_a}/targets/{target_b.json()['id']}/scans"
        )

        assert response.status_code == 404, response.text
        from tests.conftest import role_sessions

        async with role_sessions("migration_database_url")() as session:
            scans = await session.execute(
                text("SELECT count(*) FROM scans WHERE target_id = :t"),
                {"t": UUID(target_b.json()["id"])},
            )
            refusals = await session.execute(
                text(
                    "SELECT count(*) FROM audit_entries WHERE action = 'scan.refused'"
                    " AND metadata->>'target_id' = :t"
                ),
                {"t": target_b.json()["id"]},
            )
        assert scans.scalar_one() == 0
        assert refusals.scalar_one() == 0, "a foreign target is absent, not refused"

    async def test_my_project_with_their_target_lists_nothing_and_is_404(
        self, tenant_client_factory: Any, target_payload: Any
    ) -> None:
        """T072 — the same mixed pair, on the target's history list."""
        from tests.conftest import insert_scan, role_sessions, seed_scan_tenant

        async with role_sessions("migration_database_url")() as session, session.begin():
            other = await seed_scan_tenant(session, label="foreign-history")
            await insert_scan(session, other)
        client_a, _ = await tenant_client_factory()
        project_a = (await client_a.post("/api/v1/projects", json={"name": "Mine"})).json()["id"]

        response = await client_a.get(
            f"/api/v1/projects/{project_a}/targets/{other['target_id']}/scans"
        )

        assert response.status_code == 404, response.text

    async def test_their_real_scan_id_is_404(self, tenant_client_factory: Any) -> None:
        from tests.conftest import insert_scan, role_sessions, seed_scan_tenant

        async with role_sessions("migration_database_url")() as session, session.begin():
            other = await seed_scan_tenant(session, label="foreign-scan")
            scan_id = await insert_scan(session, other)
        client_a, _ = await tenant_client_factory()
        response = await client_a.get(f"/api/v1/scans/{scan_id}")
        assert response.status_code == 404, response.text
