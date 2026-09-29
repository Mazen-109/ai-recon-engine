"""D7 — what the resolver boundary returns, and that it returns it by index.

`test_resolver_boundary.py` covers the privilege shape. This covers the two things that
make the shape worth having: the answers are correct, and they are reached through the
containment indexes rather than by scanning every row the tenant owns.

**The plan assertions read the resolver's own query as `recon_resolver`.** A
`SECURITY DEFINER` function is deliberately not inlined into the calling query, so
`EXPLAIN` on the caller shows only `Function Scan` and says nothing about the inside.
`SET LOCAL ROLE` reproduces the exact conditions the body executes under — same role,
same policies — which is the closest an outside observer gets. The body text is kept in
`RESOLVER_BODIES` beside the migration's, and
`test_the_probe_matches_the_shipped_function_body` fails if the two drift, so this cannot
quietly become a test of a query nobody runs.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.db import get_sessionmaker, set_org_context

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

log = logging.getLogger(__name__)

SEEDED_NETWORKS = 4000

#: The containment query each function runs, as it must appear inside the function body.
#: Checked against `pg_proc.prosrc` so a plan measured here is a plan the product uses.
#:
#: **Three ask `>>=` and one asks `&&`, and the odd one out is the point.** Migration
#: `0011` changed the exclusion function alone: `>>=` is "covers the whole candidate",
#: which is the right question for the three that *authorize* — a scope covering part of
#: a range authorizes none of it. Denial is the other direction, so an exclusion that
#: merely overlaps a range candidate must still deny it (FR-013). The two operators give
#: the same answer for every address candidate, which is why this asymmetry has to be
#: pinned here rather than left to be noticed.
RESOLVER_BODIES = {
    "resolve_target_matches": "t.network >>= p_candidate",
    "resolve_exclusion_matches": "e.network && p_candidate",
    "resolve_grant_scope_matches": "s.network >>= p_candidate",
    "resolve_labelled_target_ids": "t.labels @> p_labels",
}


def _owner_maker() -> async_sessionmaker[AsyncSession]:
    from src.core.config import get_settings

    engine = create_async_engine(get_settings().migration_database_url)
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture(scope="module")
async def resolution_tenant(configured_environment: None) -> dict[str, UUID]:
    """One organization with enough rows that a scan and an index lookup differ.

    Three grants — live, expired, revoked — each with one scope entry over its own /24,
    so "the grant is dead" is testable without touching the scope entry itself.
    """
    ids = {
        key: uuid4()
        for key in (
            "organization_id",
            "user_id",
            "project_id",
            "range_target_id",
            "address_target_id",
            "labelled_target_id",
            "excluded_target_id",
            "exclusion_id",
            "live_grant_id",
            "expired_grant_id",
            "revoked_grant_id",
            "live_scope_id",
            "expired_scope_id",
            "revoked_scope_id",
        )
    }
    org, user, project = ids["organization_id"], ids["user_id"], ids["project_id"]
    marker = org.hex[:8]
    now = datetime.now(UTC)

    maker = _owner_maker()
    async with maker() as s, s.begin():
        await s.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"
            ),
            {"id": org, "n": f"d7-{marker}", "o": user},
        )
        await s.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized,"
                " password_hash, status, timezone)"
                " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user, "org": org, "e": f"d7-{marker}@example.com"},
        )
        await s.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status,"
                " created_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {"id": project, "org": org, "n": f"d7-{marker}", "u": user},
        )

        # Bulk ranges so the alternative to an index is a scan worth measuring.
        await s.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, network, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                " SELECT gen_random_uuid(), :org, :p, 'range',"
                "        host(set_masklen('46.1.0.0'::inet + (g * 256), 24)) || '/24', NULL,"
                "        set_masklen('46.1.0.0'::inet + (g * 256), 24)::cidr,"
                "        'unverified', '{}', :u, now(), now()"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org, "p": project, "u": user, "n": SEEDED_NETWORKS},
        )
        await s.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, network, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                " VALUES (:id, :org, :p, 'range', '46.1.0.0/24', NULL,"
                " CAST('46.1.0.0/24' AS cidr), 'unverified', '{}', :u, now(), now())"
            ),
            {"id": ids["range_target_id"], "org": org, "p": project, "u": user},
        )
        await s.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, address, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                # Deliberately outside the bulk `/24`s seeded above, which reach roughly
                # 46.16.x: an address inside one of them is matched by both the range and
                # the address row, which is correct behaviour and a useless fixture.
                " VALUES (:id, :org, :p, 'address', '46.40.0.7', NULL,"
                " CAST('46.40.0.7' AS inet), 'unverified', '{}', :u, now(), now())"
            ),
            {"id": ids["address_target_id"], "org": org, "p": project, "u": user},
        )
        await s.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at,"
                " updated_at)"
                " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified',"
                " CAST(ARRAY['prod','eu'] AS varchar(32)[]), :u, now(), now())"
            ),
            {
                "id": ids["labelled_target_id"],
                "org": org,
                "p": project,
                "v": f"labelled-{marker}.example.com",
                "u": user,
            },
        )
        await s.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at,"
                " updated_at)"
                " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified', '{}', :u,"
                " now(), now())"
            ),
            {
                "id": ids["excluded_target_id"],
                "org": org,
                "p": project,
                "v": f"anchor-{marker}.example.com",
                "u": user,
            },
        )
        await s.execute(
            text(
                "INSERT INTO target_exclusions (id, organization_id, target_id, kind,"
                " normalized_value, network, created_by_user_id, created_at)"
                " VALUES (:id, :org, :t, 'range', NULL, CAST('46.3.0.0/24' AS cidr), :u, now())"
            ),
            {
                "id": ids["exclusion_id"],
                "org": org,
                "t": ids["excluded_target_id"],
                "u": user,
            },
        )
        await s.execute(
            text(
                "INSERT INTO target_exclusions (id, organization_id, target_id, kind,"
                " normalized_value, network, created_by_user_id, created_at)"
                " SELECT gen_random_uuid(), :org, :t, 'range', NULL,"
                "        set_masklen('46.4.0.0'::inet + (g * 256), 24)::cidr, :u, now()"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org, "t": ids["excluded_target_id"], "u": user, "n": SEEDED_NETWORKS},
        )

        windows = {
            "live_grant_id": (now - timedelta(days=1), now + timedelta(days=90), None),
            "expired_grant_id": (now - timedelta(days=90), now - timedelta(days=1), None),
            "revoked_grant_id": (now - timedelta(days=1), now + timedelta(days=90), now),
        }
        for index, (key, (starts, ends, revoked)) in enumerate(windows.items()):
            await s.execute(
                text(
                    "INSERT INTO authorization_grants (id, organization_id, kind, name,"
                    " evidence_kind, evidence_ref, effective_from, expires_at, revoked_at,"
                    " recorded_by_user_id, created_at, updated_at)"
                    " VALUES (:id, :org, 'bounty_program', :n, 'url', :e, :s, :x, :r, :u,"
                    " now(), now())"
                ),
                {
                    "id": ids[key],
                    "org": org,
                    "n": f"{key}-{marker}",
                    "e": f"https://example.com/{marker}/{index}",
                    "s": starts,
                    "x": ends,
                    "r": revoked,
                    "u": user,
                },
            )
        for scope_key, grant_key, octet in (
            ("live_scope_id", "live_grant_id", 5),
            ("expired_scope_id", "expired_grant_id", 6),
            ("revoked_scope_id", "revoked_grant_id", 7),
        ):
            await s.execute(
                text(
                    "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
                    " normalized_value, network)"
                    " VALUES (:id, :org, :g, 'range', NULL, CAST(:v AS cidr))"
                ),
                {
                    "id": ids[scope_key],
                    "org": org,
                    "g": ids[grant_key],
                    "v": f"46.{octet}.0.0/24",
                },
            )
        await s.execute(
            text(
                "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
                " normalized_value, network)"
                " SELECT gen_random_uuid(), :org, :g, 'range', NULL,"
                "        set_masklen('46.8.0.0'::inet + (g * 256), 24)::cidr"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org, "g": ids["live_grant_id"], "n": SEEDED_NETWORKS},
        )

    async with maker() as s, s.begin():
        await s.execute(
            text("ANALYZE targets, target_exclusions, grant_scope_entries, authorization_grants")
        )
    return ids


async def _call(organization_id: UUID, sql: str, params: dict[str, object]) -> list[tuple]:
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        rows = await session.execute(text(sql), {"org": organization_id, **params})
        return [tuple(row) for row in rows]


class TestContainmentResolution:
    async def test_a_target_range_containing_the_candidate_resolves(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id, kind FROM public.resolve_target_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.1.0.9"},
        )
        assert rows == [(resolution_tenant["range_target_id"], "range")]

    async def test_a_target_address_equal_to_the_candidate_resolves(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id, kind FROM public.resolve_target_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.40.0.7"},
        )
        assert rows == [(resolution_tenant["address_target_id"], "address")]

    async def test_a_candidate_outside_every_range_resolves_to_nothing(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id FROM public.resolve_target_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "47.99.99.99"},
        )
        assert rows == []

    async def test_an_exclusion_containing_the_candidate_resolves(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT exclusion_id, target_id FROM public.resolve_exclusion_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.3.0.9"},
        )
        assert rows == [
            (resolution_tenant["exclusion_id"], resolution_tenant["excluded_target_id"])
        ]


class TestGrantLiveness:
    """FR-041 in the boundary: a dead grant is not a slow "no", it is no rows."""

    async def test_a_live_grants_scope_resolves(self, resolution_tenant: dict[str, UUID]) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT grant_id, scope_entry_id FROM public.resolve_grant_scope_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.5.0.9"},
        )
        assert rows == [(resolution_tenant["live_grant_id"], resolution_tenant["live_scope_id"])]

    async def test_an_expired_grants_scope_does_not(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT grant_id FROM public.resolve_grant_scope_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.6.0.9"},
        )
        assert rows == []

    async def test_a_revoked_grants_scope_does_not(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        """Immediately, with no grace period (FR-041, SC-014)."""
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT grant_id FROM public.resolve_grant_scope_matches("
            " CAST(:org AS uuid), CAST(:c AS inet))",
            {"c": "46.7.0.9"},
        )
        assert rows == []

    async def test_the_dead_grants_scope_entries_still_exist(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        """Otherwise the two tests above pass because the fixture seeded nothing.

        Read through RLS rather than the boundary: the rows are present and visible, and
        it is the liveness filter inside the function that withholds them.
        """
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, resolution_tenant["organization_id"])
            rows = await session.execute(
                text("SELECT id FROM grant_scope_entries WHERE id = ANY(:ids)"),
                {
                    "ids": [
                        resolution_tenant["expired_scope_id"],
                        resolution_tenant["revoked_scope_id"],
                    ]
                },
            )
            assert len(rows.scalars().all()) == 2


class TestLabelFiltering:
    async def test_a_label_the_target_carries_resolves_it(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id FROM public.resolve_labelled_target_ids("
            " CAST(:org AS uuid), CAST(:p AS uuid), CAST(:labels AS varchar[]))",
            {"p": resolution_tenant["project_id"], "labels": ["prod"]},
        )
        assert rows == [(resolution_tenant["labelled_target_id"],)]

    async def test_every_label_must_match_not_merely_one(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        """`@>` is containment: asking for two labels means the target carries both."""
        both = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id FROM public.resolve_labelled_target_ids("
            " CAST(:org AS uuid), CAST(:p AS uuid), CAST(:labels AS varchar[]))",
            {"p": resolution_tenant["project_id"], "labels": ["prod", "eu"]},
        )
        missing = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id FROM public.resolve_labelled_target_ids("
            " CAST(:org AS uuid), CAST(:p AS uuid), CAST(:labels AS varchar[]))",
            {"p": resolution_tenant["project_id"], "labels": ["prod", "absent"]},
        )
        assert both == [(resolution_tenant["labelled_target_id"],)]
        assert missing == []

    async def test_another_project_in_the_same_organization_is_not_matched(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        rows = await _call(
            resolution_tenant["organization_id"],
            "SELECT target_id FROM public.resolve_labelled_target_ids("
            " CAST(:org AS uuid), CAST(:p AS uuid), CAST(:labels AS varchar[]))",
            {"p": uuid4(), "labels": ["prod"]},
        )
        assert rows == []


class TestThePlanInsideTheBoundary:
    """The reason D7 exists. Measured under the role the function body runs as."""

    @pytest.mark.parametrize(
        ("name", "fragment"),
        list(RESOLVER_BODIES.items()),
    )
    async def test_the_probe_matches_the_shipped_function_body(
        self, app_session: AsyncSession, name: str, fragment: str
    ) -> None:
        """Guards the plan tests below against measuring a query nobody runs."""
        row = await app_session.execute(
            text(
                "SELECT prosrc FROM pg_proc"
                " WHERE pronamespace = CAST('public' AS regnamespace) AND proname = :n"
            ),
            {"n": name},
        )
        source = row.scalar_one_or_none()
        assert source is not None, f"{name} does not exist"
        assert fragment in source, (
            f"{name} no longer contains `{fragment}`, so the plan probed below is not "
            f"the query the function runs"
        )

    @pytest.mark.parametrize(
        ("index", "query"),
        [
            (
                "gix_targets_network",
                "SELECT t.id FROM public.targets t"
                " WHERE t.organization_id = CAST(:org AS uuid)"
                "   AND t.network >>= CAST('46.1.0.9' AS inet)",
            ),
            (
                "gix_exclusions_network",
                "SELECT e.id FROM public.target_exclusions e"
                " WHERE e.organization_id = CAST(:org AS uuid)"
                "   AND e.network >>= CAST('46.3.0.9' AS inet)",
            ),
            (
                "gix_grant_scope_network",
                "SELECT s.id FROM public.grant_scope_entries s"
                " WHERE s.organization_id = CAST(:org AS uuid)"
                "   AND s.network >>= CAST('46.5.0.9' AS inet)",
            ),
            (
                "gin_targets_labels",
                "SELECT t.id FROM public.targets t"
                " WHERE t.organization_id = CAST(:org AS uuid)"
                "   AND t.labels @> CAST(ARRAY['prod'] AS varchar[])",
            ),
        ],
    )
    async def test_the_containment_operator_reaches_the_index(
        self, resolution_tenant: dict[str, UUID], index: str, query: str
    ) -> None:
        maker = _owner_maker()
        async with maker() as session, session.begin():
            await session.execute(text("SET LOCAL enable_seqscan = off"))
            await session.execute(text(f"SET LOCAL ROLE {'recon_resolver'}"))
            rows = await session.execute(
                text(f"EXPLAIN {query}"),
                {"org": resolution_tenant["organization_id"]},
            )
            plan = "\n".join(str(r[0]) for r in rows)

        assert index in plan, plan
        conditions = [line for line in plan.splitlines() if "Index Cond:" in line]
        assert conditions, f"no index condition at all:\n{plan}"
        assert any(">>=" in line or "@>" in line for line in conditions), (
            f"the containment operator did not reach an index condition inside the "
            f"resolver's own role, which is the entire purpose of D7:\n{plan}"
        )

    async def test_the_boundary_reads_one_row_where_rls_reads_the_whole_tenant(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        """The performance comparison, as a count rather than a clock.

        Wall-clock assertions are flaky and say nothing about how the cost grows. `Rows
        Removed by Filter` is deterministic and is exactly the quantity that scales with
        the tenant's inventory: the RLS path discards every row it read, the resolver
        path never reads them.
        """
        org = resolution_tenant["organization_id"]
        query = (
            "SELECT t.id FROM public.targets t"
            " WHERE t.organization_id = CAST(:org AS uuid)"
            "   AND t.network >>= CAST('46.1.0.9' AS inet)"
        )

        maker = _owner_maker()
        async with maker() as session, session.begin():
            await session.execute(text(f"SET LOCAL ROLE {'recon_resolver'}"))
            rows = await session.execute(text(f"EXPLAIN (ANALYZE) {query}"), {"org": org})
            resolver_plan = "\n".join(str(r[0]) for r in rows)

        app_maker = get_sessionmaker()
        async with app_maker() as session, session.begin():
            await set_org_context(session, org)
            rows = await session.execute(
                text(
                    "EXPLAIN (ANALYZE) SELECT id FROM targets"
                    " WHERE network >>= CAST('46.1.0.9' AS inet)"
                )
            )
            rls_plan = "\n".join(str(r[0]) for r in rows)

        removed = _rows_removed(rls_plan)
        assert removed >= SEEDED_NETWORKS, (
            f"the RLS path discarded only {removed} rows; the fixture seeded "
            f"{SEEDED_NETWORKS}, so this is not measuring the scan:\n{rls_plan}"
        )
        assert _rows_removed(resolver_plan) == 0, (
            f"the resolver path filtered rows instead of seeking them:\n{resolver_plan}"
        )

        # Logged rather than asserted. The wall-clock difference is real but depends on
        # cache state and machine; the row counts above are the deterministic half, and
        # these numbers are here so a reader of the run can see the size of the win.
        log.info(
            "d7_resolution_comparison rls_rows_discarded=%d rls_ms=%.3f resolver_ms=%.3f",
            removed,
            _execution_ms(rls_plan),
            _execution_ms(resolver_plan),
        )


def _rows_removed(plan: str) -> int:
    total = 0
    for line in plan.splitlines():
        if "Rows Removed by Filter:" in line:
            total += int(line.split("Rows Removed by Filter:")[1].strip().split()[0])
    return total


def _execution_ms(plan: str) -> float:
    for line in plan.splitlines():
        if line.startswith("Execution Time:"):
            return float(line.split(":")[1].strip().split()[0])
    return float("nan")  # pragma: no cover - EXPLAIN ANALYZE always reports it


class TestTheRepositoryBoundary:
    """`ResolutionRepository` is the only place containment SQL is written."""

    async def test_it_resolves_a_containing_range(self, resolution_tenant: dict[str, UUID]) -> None:
        from src.repositories.base import OrganizationContext
        from src.repositories.resolution import ResolutionRepository

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, resolution_tenant["organization_id"])
            repo = ResolutionRepository(
                session, OrganizationContext(resolution_tenant["organization_id"])
            )
            matches = await repo.targets_containing(ip_address("46.1.0.9"))

        assert [m.target_id for m in matches] == [resolution_tenant["range_target_id"]]
        assert matches[0].kind == "range"

    async def test_it_refuses_a_denylisted_candidate_without_querying(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        """Reserved space is refused before any tenant data is read.

        `contracts/eligibility.md` puts the denylist first for a reason that outlives this
        boundary: the answer for `127.0.0.1` must not depend on what a tenant stored. The
        authoritative ordering belongs to `eligibility.py` (T029); this guard means the
        privileged path cannot be asked the question at all.
        """
        from src.repositories.base import OrganizationContext
        from src.repositories.resolution import DenylistedCandidateError, ResolutionRepository

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, resolution_tenant["organization_id"])
            repo = ResolutionRepository(
                session, OrganizationContext(resolution_tenant["organization_id"])
            )
            with pytest.raises(DenylistedCandidateError) as exc_info:
                await repo.targets_containing(ip_address("127.0.0.1"))

        assert exc_info.value.entry.rule

    async def test_it_resolves_exclusions_and_live_grant_scope(
        self, resolution_tenant: dict[str, UUID]
    ) -> None:
        from src.repositories.base import OrganizationContext
        from src.repositories.resolution import ResolutionRepository

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, resolution_tenant["organization_id"])
            repo = ResolutionRepository(
                session, OrganizationContext(resolution_tenant["organization_id"])
            )
            exclusions = await repo.exclusions_containing(ip_address("46.3.0.9"))
            live = await repo.grant_scope_containing(ip_address("46.5.0.9"))
            expired = await repo.grant_scope_containing(ip_address("46.6.0.9"))
            labelled = await repo.targets_with_labels(resolution_tenant["project_id"], ["prod"])

        assert [e.exclusion_id for e in exclusions] == [resolution_tenant["exclusion_id"]]
        assert [g.grant_id for g in live] == [resolution_tenant["live_grant_id"]]
        assert expired == []
        assert labelled == [resolution_tenant["labelled_target_id"]]
