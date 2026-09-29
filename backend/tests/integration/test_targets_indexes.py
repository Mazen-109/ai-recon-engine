"""T017 / T017a — the containment indexes, and whether the planner can use them.

An index that exists and can never be chosen is worse than no index: it costs every
write, it reassures every reader of the schema, and the scan it was meant to prevent
happens anyway. So this file asserts two different things about each one.

**Existence with the right access method.** `gix_*` must be GiST and `gin_targets_labels`
must be GIN, because the operator each is there to serve — `>>=` for containment,
`@>` for labels — cannot be answered by a btree at all. A btree index created under a
`gix_` name would look correct in `\\d` and be useless.

**Use by the planner, asserted on `Index Cond` and not on the index's name.** Every index
here leads with `organization_id`, so it can be chosen to satisfy the tenant predicate
alone while the operator it was built for is applied afterwards by scanning. That plan
mentions the index by name. The first version of this file asserted the name, and two of
the five specialised indexes passed on exactly that plan — proving nothing while looking
thorough. Only the `Index Cond` line says the index did the work it exists for.

**And that is how the finding in `TestContainmentIsFilteredUnderRowLevelSecurity` was
reached.** The containment queries use their index for the owner and *cannot* use it for
the application role, because `>>=` and `@>` are not leakproof and PostgreSQL will not
evaluate a non-leakproof expression ahead of a row-security qual. `texteq` is leakproof,
so the equality lookups are unaffected — which is precisely why the gap was invisible
until the assertions got specific. That class documents the mechanism, the consequences
for the resolver, and the three ways out; the seed here is ~10,000 targets so the plans
being compared are the ones production would produce, not small-table artefacts.

**The application-role queries carry no `organization_id` predicate of their own**, on
purpose. The only organization filter is the one the RLS policy adds, which is the shape
every real request has — and every index here leads with `organization_id` so that the
filter each tenant query already carries is the filter the index is sorted by.
`test_every_containment_index_leads_with_the_tenant_column` asserts that separately,
because a plan test cannot: an index missing its leading column still produces a plan,
just a worse one.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import get_sessionmaker, set_org_context

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: Every index T017 adds, with the access method the operator it serves requires.
EXPECTED_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("targets", "ix_targets_org_normalized", "btree"),
    ("targets", "gix_targets_network", "gist"),
    ("targets", "gix_targets_address", "gist"),
    ("targets", "gin_targets_labels", "gin"),
    ("grant_scope_entries", "ix_grant_scope_domain", "btree"),
    ("grant_scope_entries", "gix_grant_scope_network", "gist"),
    ("target_exclusions", "ix_exclusions_org_normalized", "btree"),
    ("target_exclusions", "gix_exclusions_network", "gist"),
)

#: Enough rows that preferring the specialised index is the *right* answer, not a lucky
#: one. See the module docstring for what the first, smaller seed proved instead.
SEEDED_DOMAINS = 2000
SEEDED_NETWORKS = 4000
SEEDED_ADDRESSES = 4000


@pytest.fixture(scope="module")
async def indexed_tenant(configured_environment: None) -> dict[str, UUID]:
    """One organization carrying enough rows in all three containment tables.

    Module-scoped: the seed is read-only for every test here and costs several hundred
    inserts, so paying for it once is the difference between a fast file and a slow one.
    Written through the owner connection because it arranges rows that predate any
    request, exactly as the schema fixtures do.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.core.config import get_settings

    org_id, user_id, project_id = uuid4(), uuid4(), uuid4()
    grant_id, target_id = uuid4(), uuid4()
    marker = org_id.hex[:8]

    engine = create_async_engine(get_settings().migration_database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async with maker() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"
            ),
            {"id": org_id, "n": f"idx-{marker}", "o": user_id},
        )
        await session.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized,"
                " password_hash, status, timezone)"
                " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user_id, "org": org_id, "e": f"idx-{marker}@example.com"},
        )
        await session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status,"
                " created_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {"id": project_id, "org": org_id, "n": f"idx-{marker}", "u": user_id},
        )

        # Domains, for the ancestry lookup and the label filter. `45.0.0.0/8` and the
        # hostnames below are globally routable space by design (research R9): a
        # documentation range is a refusal fixture, and using one here would quietly
        # make every happy path in this file a value the validator rejects.
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at,"
                " updated_at)"
                " SELECT gen_random_uuid(), :org, :p, 'domain',"
                "        'seed-' || g || '.example.com', 'seed-' || g || '.example.com',"
                "        'unverified',"
                "        CASE WHEN g = 1 THEN ARRAY['prod']::varchar(32)[]"
                "             ELSE ARRAY['bulk']::varchar(32)[] END,"
                "        :u, now(), now()"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org_id, "p": project_id, "u": user_id, "n": SEEDED_DOMAINS},
        )
        # Ranges and addresses, for containment. Built by `inet` arithmetic rather than
        # by pasting `g` into an octet: at these volumes string building runs past 255
        # and produces values PostgreSQL refuses, and the seed would then be silently
        # capped at whatever fits.
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, network, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                " SELECT gen_random_uuid(), :org, :p, 'range',"
                "        host(set_masklen('45.1.0.0'::inet + (g * 256), 24)) || '/24', NULL,"
                "        set_masklen('45.1.0.0'::inet + (g * 256), 24)::cidr,"
                "        'unverified', '{}', :u, now(), now()"
                "   FROM generate_series(0, :n - 1) g"
            ),
            {"org": org_id, "p": project_id, "u": user_id, "n": SEEDED_NETWORKS},
        )
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, address, status, labels, created_by_user_id,"
                " created_at, updated_at)"
                " SELECT gen_random_uuid(), :org, :p, 'address',"
                "        host('45.2.0.0'::inet + g), NULL, ('45.2.0.0'::inet + g),"
                "        'unverified', '{}', :u, now(), now()"
                "   FROM generate_series(0, :n - 1) g"
            ),
            {"org": org_id, "p": project_id, "u": user_id, "n": SEEDED_ADDRESSES},
        )

        # One target to hang exclusions off, and one grant to hang scope off.
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at,"
                " updated_at)"
                " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified', '{}', :u,"
                " now(), now())"
            ),
            {
                "id": target_id,
                "org": org_id,
                "p": project_id,
                "v": f"anchor-{marker}.example.com",
                "u": user_id,
            },
        )
        await session.execute(
            text(
                "INSERT INTO authorization_grants (id, organization_id, kind, name,"
                " evidence_kind, evidence_ref, effective_from, expires_at,"
                " recorded_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, 'bounty_program', :n, 'url', :e,"
                " now() - interval '1 day', now() + interval '90 days', :u, now(), now())"
            ),
            {
                "id": grant_id,
                "org": org_id,
                "n": f"idx-{marker}",
                "e": f"https://example.com/{marker}",
                "u": user_id,
            },
        )
        await session.execute(
            text(
                "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
                " normalized_value)"
                " SELECT gen_random_uuid(), :org, :g, 'domain', 'scope-' || g"
                "        || '.example.com'"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org_id, "g": grant_id, "n": SEEDED_DOMAINS},
        )
        await session.execute(
            text(
                "INSERT INTO grant_scope_entries (id, organization_id, grant_id, kind,"
                " normalized_value, network)"
                " SELECT gen_random_uuid(), :org, :g, 'range', NULL,"
                "        set_masklen('45.3.0.0'::inet + (g * 256), 24)::cidr"
                "   FROM generate_series(0, :n - 1) g"
            ),
            {"org": org_id, "g": grant_id, "n": SEEDED_NETWORKS},
        )
        await session.execute(
            text(
                "INSERT INTO target_exclusions (id, organization_id, target_id, kind,"
                " normalized_value, created_by_user_id, created_at)"
                " SELECT gen_random_uuid(), :org, :t, 'domain', 'no-' || g"
                "        || '.example.com', :u, now()"
                "   FROM generate_series(1, :n) g"
            ),
            {"org": org_id, "t": target_id, "u": user_id, "n": SEEDED_DOMAINS},
        )
        await session.execute(
            text(
                "INSERT INTO target_exclusions (id, organization_id, target_id, kind,"
                " normalized_value, network, created_by_user_id, created_at)"
                " SELECT gen_random_uuid(), :org, :t, 'range', NULL,"
                "        set_masklen('45.4.0.0'::inet + (g * 256), 24)::cidr, :u, now()"
                "   FROM generate_series(0, :n - 1) g"
            ),
            {"org": org_id, "t": target_id, "u": user_id, "n": SEEDED_NETWORKS},
        )

    # Without statistics the planner is guessing, and a plan test against a guess is a
    # coin toss that will eventually flip in CI rather than here.
    async with maker() as session, session.begin():
        await session.execute(text("ANALYZE targets, grant_scope_entries, target_exclusions"))

    await engine.dispose()
    return {"organization_id": org_id, "project_id": project_id, "user_id": user_id}


async def _plan(organization_id: UUID, query: str) -> str:
    """The plan for `query`, as the application role sees it with a tenant bound.

    `enable_seqscan = off` is `SET LOCAL`, so it dies with the transaction and cannot
    leak into another test's planning.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        await session.execute(text("SET LOCAL enable_seqscan = off"))
        rows = await session.execute(text(f"EXPLAIN {query}"))
        return "\n".join(str(row[0]) for row in rows)


async def _owner_plan(organization_id: UUID, query: str) -> str:
    """The same plan with **no row-level security in the way**.

    The owner is a superuser and bypasses RLS entirely, so this is what each index is
    capable of. The difference between this and `_plan` is the whole subject of
    `TestContainmentIsFilteredUnderRowLevelSecurity` below, and it is large.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.core.config import get_settings

    engine = create_async_engine(get_settings().migration_database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as session, session.begin():
            await session.execute(text("SET LOCAL enable_seqscan = off"))
            rows = await session.execute(
                text(f"EXPLAIN {query} AND organization_id = :org"),
                {"org": organization_id},
            )
            return "\n".join(str(row[0]) for row in rows)
    finally:
        await engine.dispose()


class TestTheIndexesExist:
    @pytest.mark.parametrize(
        ("table", "index", "method"), EXPECTED_INDEXES, ids=[i for _, i, _ in EXPECTED_INDEXES]
    )
    async def test_the_index_exists_with_the_access_method_its_operator_needs(
        self, app_session: AsyncSession, table: str, index: str, method: str
    ) -> None:
        row = await app_session.execute(
            text(
                "SELECT t.relname, am.amname FROM pg_class i"
                " JOIN pg_index x ON x.indexrelid = i.oid"
                " JOIN pg_class t ON t.oid = x.indrelid"
                " JOIN pg_am am ON am.oid = i.relam"
                " WHERE i.relname = :index"
            ),
            {"index": index},
        )
        found = row.one_or_none()
        assert found is not None, f"{index} does not exist"
        assert found[0] == table, f"{index} is on {found[0]}, expected {table}"
        assert found[1] == method, (
            f"{index} uses {found[1]}, expected {method}. The operator this index "
            f"serves cannot be answered by {found[1]}, so the index would exist, cost "
            f"every write, and never be chosen."
        )

    async def test_every_containment_index_leads_with_the_tenant_column(
        self, app_session: AsyncSession
    ) -> None:
        """The reason the multicolumn form was chosen over a bare `network` index.

        Every tenant query already carries an `organization_id` predicate — the RLS
        policy adds one whether the caller wrote it or not. An index that does not lead
        with that column makes the resolver's first step a scan of every organization's
        rows, filtered afterwards.
        """
        multicolumn = [i for _, i, m in EXPECTED_INDEXES if m in {"btree", "gist"}]
        rows = await app_session.execute(
            text(
                "SELECT i.relname, pg_get_indexdef(i.oid) FROM pg_class i"
                " WHERE i.relname = ANY(:names)"
            ),
            {"names": multicolumn},
        )
        definitions = {str(name): str(definition) for name, definition in rows}

        missing = set(multicolumn) - set(definitions)
        assert not missing, f"indexes absent, so nothing was checked: {sorted(missing)}"

        wrong = {
            name: definition
            for name, definition in definitions.items()
            if "(organization_id" not in definition
        }
        assert not wrong, f"these do not lead with organization_id: {sorted(wrong)}"


#: The specialised indexes, the query each exists for, and the operator it must answer.
CONTAINMENT_CASES: tuple[tuple[str, str, str], ...] = (
    (
        "gix_targets_network",
        "SELECT id FROM targets WHERE network >>= '45.1.7.9'::inet",
        ">>=",
    ),
    (
        "gix_targets_address",
        "SELECT id FROM targets WHERE address >>= '45.2.0.7'::inet",
        ">>=",
    ),
    (
        "gix_grant_scope_network",
        "SELECT id FROM grant_scope_entries WHERE network >>= '45.3.7.9'::inet",
        ">>=",
    ),
    (
        "gix_exclusions_network",
        "SELECT id FROM target_exclusions WHERE network >>= '45.4.7.9'::inet",
        ">>=",
    ),
    (
        "gin_targets_labels",
        "SELECT id FROM targets WHERE labels @> ARRAY['prod']::varchar(32)[]",
        "@>",
    ),
)


class TestTheIndexesAnswerTheirOperators:
    """Each specialised index, proved against a planner with nothing in its way.

    Read with `TestContainmentIsFilteredUnderRowLevelSecurity` below, which is the same
    five queries as the *application* role sees them. The split is the finding: these
    indexes are correct, and the application cannot currently use them for containment.
    """

    @pytest.mark.parametrize(
        ("index", "query", "operator"),
        CONTAINMENT_CASES,
        ids=[i for i, _, _ in CONTAINMENT_CASES],
    )
    async def test_the_operator_becomes_an_index_condition(
        self, indexed_tenant: dict[str, UUID], index: str, query: str, operator: str
    ) -> None:
        """Naming the index in the plan is not enough, and that is not a nitpick.

        Every one of these indexes leads with `organization_id`, so it can be chosen to
        satisfy the *tenant* predicate alone while the operator it was built for is
        applied afterwards as a filter — a plan that mentions the index by name and
        scans the whole organization. An earlier version of this file asserted only the
        name and passed on exactly that plan for two of the five. The assertion is
        therefore on `Index Cond`, which is the only line that says the index did the
        work.
        """
        plan = await _owner_plan(indexed_tenant["organization_id"], query)

        assert index in plan, plan
        index_conditions = [line for line in plan.splitlines() if "Index Cond:" in line]
        assert any(operator in line for line in index_conditions), (
            f"{index} appears in the plan but `{operator}` is not an index condition, so "
            f"the index served only the tenant predicate and the operator was applied by "
            f"scanning:\n{plan}"
        )

    async def test_the_ancestry_lookup_uses_the_targets_btree_index(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        """The resolver's domain step (R4): one candidate expands to its ancestor set and
        the whole set is looked up at once, so the index has to serve `= ANY(...)`."""
        plan = await _plan(
            indexed_tenant["organization_id"],
            "SELECT id FROM targets WHERE normalized_value = ANY("
            "ARRAY['a.b.seed-1.example.com','b.seed-1.example.com','seed-1.example.com'])",
        )
        assert "ix_targets_org_normalized" in plan, plan

    async def test_the_scope_lookup_uses_its_btree_index(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        plan = await _plan(
            indexed_tenant["organization_id"],
            "SELECT id FROM grant_scope_entries WHERE normalized_value = 'scope-7.example.com'",
        )
        assert "ix_grant_scope_domain" in plan, plan

    async def test_the_exclusion_lookup_uses_its_btree_index(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        plan = await _plan(
            indexed_tenant["organization_id"],
            "SELECT id FROM target_exclusions WHERE normalized_value = 'no-7.example.com'",
        )
        assert "ix_exclusions_org_normalized" in plan, plan


class TestContainmentIsFilteredUnderRowLevelSecurity:
    """**A finding, pinned as a test rather than written down and forgotten.**

    The three btree lookups above run through the application role and use their index.
    The five containment queries do not: under RLS the operator is demoted to a `Filter`
    and the resolver scans every row in the organization.

    The mechanism is exact. A policy qual is a *security* qual, and PostgreSQL will not
    evaluate a non-leakproof expression ahead of one — a non-leakproof function could
    reveal the contents of a row the policy was about to hide, through an error message
    or a side channel. Index conditions are evaluated inside the access method, ahead of
    everything, so a non-leakproof operator cannot become one while a policy is in force.
    `texteq` **is** marked leakproof, which is why the equality lookups above are
    unaffected and why this looked like it worked. `>>=` and `@>` are not.

    Consequences, for whoever writes the resolver (T101, T120) and the label filter
    (T053a): every containment step is a scan of the tenant's rows, and FR-037's "index
    lookup rather than a scan" is not currently true for the role that serves requests.
    The options, none of which belong inside an index task:

    1. `ALTER FUNCTION network_supeq(inet,inet) LEAKPROOF` (and `arraycontains`). One
       statement, and these operators genuinely raise nothing — but it is superuser-only
       and cluster-wide, so it is a security ruling, not a migration detail.
    2. Run containment through a `SECURITY DEFINER` function that takes the organization
       id explicitly. Restores the index and reintroduces exactly one trusted code path
       that RLS exists to make unnecessary.
    3. Accept the scan while an organization's target count stays small, and measure.

    **If these tests start failing, the limitation is gone.** Delete this class, and go
    read whichever of the three was chosen.
    """

    @pytest.mark.parametrize(("operator", "left_type"), [(">>=", "inet"), ("@>", "anyarray")])
    async def test_the_operator_is_not_leakproof(
        self, app_session: AsyncSession, operator: str, left_type: str
    ) -> None:
        """The cause, asserted directly, so the plans below have a stated reason."""
        row = await app_session.execute(
            text(
                "SELECT p.proleakproof FROM pg_operator o JOIN pg_proc p ON p.oid = o.oprcode"
                " WHERE o.oprname = :op AND o.oprleft = CAST(:t AS regtype)"
                " LIMIT 1"
            ),
            {"op": operator, "t": left_type},
        )
        assert row.scalar_one() is False, (
            f"`{operator}` is now leakproof, so containment can be indexed under RLS. "
            f"This whole class is obsolete — see its docstring."
        )

    async def test_texteq_is_leakproof_which_is_why_the_btree_lookups_work(
        self, app_session: AsyncSession
    ) -> None:
        """The control. Without it, "not leakproof" is not obviously the discriminator."""
        row = await app_session.execute(
            text(
                "SELECT p.proleakproof FROM pg_proc p"
                " WHERE p.oid = CAST('texteq(text,text)' AS regprocedure)"
            )
        )
        assert row.scalar_one() is True

    @pytest.mark.parametrize(
        ("index", "query", "operator"),
        CONTAINMENT_CASES,
        ids=[i for i, _, _ in CONTAINMENT_CASES],
    )
    async def test_containment_is_a_filter_for_the_application_role(
        self, indexed_tenant: dict[str, UUID], index: str, query: str, operator: str
    ) -> None:
        plan = await _plan(indexed_tenant["organization_id"], query)

        index_conditions = [line for line in plan.splitlines() if "Index Cond:" in line]
        assert not any(operator in line for line in index_conditions), (
            f"`{operator}` reached an index condition under RLS on {index}. That is the "
            f"good news this class exists to detect — delete it and read its docstring:"
            f"\n{plan}"
        )
        assert any(operator in line for line in plan.splitlines() if "Filter:" in line), (
            f"`{operator}` is neither an index condition nor a filter; the plan changed "
            f"shape and this test no longer describes it:\n{plan}"
        )

    async def test_the_containment_query_returns_the_right_row(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        """A plan assertion says nothing about correctness, so one query is also run.

        An index that is chosen and returns the wrong set is the failure a plan test
        cannot see.
        """
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, indexed_tenant["organization_id"])
            rows = await session.execute(
                text("SELECT raw_value FROM targets WHERE network >>= '45.1.7.9'::inet")
            )
            values = [str(v) for v in rows.scalars().all()]

        assert values == ["45.1.7.0/24"], values


class TestLabelBoundsAreTheDatabases:
    """T017a — FR-036, and the spec's "enforced in the database, not only in the form".

    `test_targets_schema.py` already asserts both bounds on the **owner** connection.
    These run the same two writes through the **application role with a tenant context
    bound** — the connection a request actually travels on, and the one a future service
    path would use to work around a Pydantic validator. A bound that held only for the
    superuser would satisfy the letter of the requirement and none of its purpose.
    """

    async def test_a_seventeenth_label_is_refused(self, indexed_tenant: dict[str, UUID]) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_label_count"):
            await _insert_labelled(indexed_tenant, [f"l{i}" for i in range(17)])

    async def test_sixteen_labels_are_accepted(self, indexed_tenant: dict[str, UUID]) -> None:
        await _insert_labelled(indexed_tenant, [f"l{i}" for i in range(16)])

    async def test_a_thirty_three_character_label_is_refused(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        # Carried by the `varchar(32)[]` column type rather than a CHECK, so it raises a
        # DataError and names no constraint. Asserted anyway, because a bound nobody has
        # watched reject anything is indistinguishable from a comment.
        with pytest.raises(DBAPIError, match=r"value too long"):
            await _insert_labelled(indexed_tenant, ["a" * 33])

    async def test_a_thirty_two_character_label_is_accepted(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        await _insert_labelled(indexed_tenant, ["a" * 32])

    async def test_an_empty_string_is_still_not_a_label(
        self, indexed_tenant: dict[str, UUID]
    ) -> None:
        with pytest.raises(IntegrityError, match="ck_targets_label_non_empty"):
            await _insert_labelled(indexed_tenant, ["prod", ""])


async def _insert_labelled(tenant: dict[str, UUID], labels: list[str]) -> None:
    """One target with the given labels, written as the application role would."""
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, tenant["organization_id"])
        value = f"labelled-{uuid4().hex[:10]}.example.com"
        await session.execute(
            text(
                "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                " normalized_value, status, labels, created_by_user_id, created_at,"
                " updated_at)"
                " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified', :labels, :u,"
                " now(), now())"
            ),
            {
                "id": uuid4(),
                "org": tenant["organization_id"],
                "p": tenant["project_id"],
                "v": value,
                "labels": labels,
                "u": tenant["user_id"],
            },
        )
