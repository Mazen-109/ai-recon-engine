"""T028 — the resolver's default, written before the resolver exists.

Every rule that can answer *yes* is stubbed at T029, so almost everything here asserts a
refusal. That is the point rather than a limitation: the contract's guarantee is that the
answer is ineligible unless something specific authorized it, and the moment to prove a
default is before any rule has been enabled to hide it. Each user story then flips one
rule on and brings its own truth-table rows — T073, T089, T101, T113, T120.

Three properties are tested here that no later phase re-tests:

* **The denylist runs before any tenant data is read.** Asserted as "no statement reached
  the database", not by reading the code, because ordering is the kind of thing a later
  refactor changes without noticing.
* **A denylisted candidate stays denylisted even when the tenant stored a target that
  covers it.** Vacuous today and load-bearing from T120: it is the assertion that catches
  containment being enabled *above* the denylist rather than below it.
* **Every error path is ineligible.** Including the one that cannot happen yet — a step
  that raises — because that guarantee is the difference between a resolver that fails
  closed and a caller that has to remember a `try`.

The fixture inserts its rows directly rather than through the API, which is also how it
gets a target holding a private range: creation refuses those (FR-004), and a row that
predates a rule is exactly the case the denylist's second line exists for.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.db import get_engine, set_org_context
from src.repositories.base import OrganizationContext
from src.repositories.resolution import DenylistedCandidateError
from src.services.targets import denylist
from src.services.targets.eligibility import Candidate, Decision, EligibilityResolver, Reason

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: Routable and stored, so "nothing matched" is an answer about scope rather than about an
#: empty table.
ROUTABLE_RANGE = "1.1.1.0/24"

#: Private, stored, and impossible to create through the API. Simulates a row written
#: before FR-004 existed — or a range that was reassigned into reserved space afterwards.
RESERVED_RANGE = "10.31.0.0/24"


def _owner_maker() -> async_sessionmaker[AsyncSession]:
    from src.core.config import get_settings

    return async_sessionmaker(
        create_async_engine(get_settings().migration_database_url), expire_on_commit=False
    )


@pytest.fixture(scope="module")
async def eligibility_tenant(configured_environment: None) -> dict[str, UUID]:
    """One organization holding two range targets — one routable, one reserved."""
    ids = {
        key: uuid4()
        for key in (
            "organization_id",
            "user_id",
            "project_id",
            "routable_target_id",
            "reserved_target_id",
        )
    }
    org, user, project = ids["organization_id"], ids["user_id"], ids["project_id"]
    marker = org.hex[:8]

    maker = _owner_maker()
    async with maker() as session, session.begin():
        await session.execute(
            text(
                "INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"
            ),
            {"id": org, "n": f"elig-{marker}", "o": user},
        )
        await session.execute(
            text(
                "INSERT INTO users (id, organization_id, email, email_normalized,"
                " password_hash, status, timezone)"
                " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
            ),
            {"id": user, "org": org, "e": f"elig-{marker}@example.com"},
        )
        await session.execute(
            text(
                "INSERT INTO projects (id, organization_id, name, status,"
                " created_by_user_id, created_at, updated_at)"
                " VALUES (:id, :org, :n, 'active', :u, now(), now())"
            ),
            {"id": project, "org": org, "n": f"elig-{marker}", "u": user},
        )
        for key, value in (
            ("routable_target_id", ROUTABLE_RANGE),
            ("reserved_target_id", RESERVED_RANGE),
        ):
            await session.execute(
                text(
                    "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
                    " normalized_value, network, status, labels, created_by_user_id,"
                    " created_at, updated_at)"
                    # `raw` and `net` carry the same string deliberately as two
                    # parameters: bound once, asyncpg deduces `text` and `cidr` for the
                    # same placeholder and refuses the statement.
                    " VALUES (:id, :org, :p, 'range', :raw, NULL, CAST(:net AS cidr),"
                    " 'unverified', '{}', :u, now(), now())"
                ),
                {
                    "id": ids[key],
                    "org": org,
                    "p": project,
                    "raw": value,
                    "net": value,
                    "u": user,
                },
            )
    return ids


@pytest.fixture
async def resolver(
    app_session: AsyncSession, eligibility_tenant: dict[str, UUID]
) -> EligibilityResolver:
    """A resolver on a real application-role session with the tenant context bound."""
    organization_id = eligibility_tenant["organization_id"]
    await set_org_context(app_session, organization_id)
    return EligibilityResolver(app_session, OrganizationContext(organization_id))


class TestTheDefaultIsDeny:
    async def test_an_unknown_candidate_is_ineligible_and_says_nothing_covers_it(
        self, resolver: EligibilityResolver
    ) -> None:
        decision = await resolver.resolve("9.9.9.9")
        assert decision == Decision.deny(Reason.NO_MATCHING_TARGET)

    async def test_a_hostname_nobody_registered_here_is_ineligible(
        self, resolver: EligibilityResolver
    ) -> None:
        decision = await resolver.resolve("nothing-here.example.com")
        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_no_refusal_ever_carries_a_basis(self, resolver: EligibilityResolver) -> None:
        # FR-046's shape, checked on the paths a caller actually reaches. `basis` is what
        # travels with the scan record, so a populated basis on a refusal would be an
        # authorization record for traffic that was never authorized.
        for candidate in ("9.9.9.9", "127.0.0.1", "co.uk", ROUTABLE_RANGE):
            decision = await resolver.resolve(candidate)
            assert decision.eligible is False
            assert decision.basis is None
            assert decision.basis_grant_id is None


class TestTheDenylistRunsFirst:
    @pytest.mark.parametrize(
        "candidate",
        [
            "127.0.0.1",
            "10.0.0.5",
            "192.168.1.1",
            "169.254.1.1",
            "100.64.0.1",  # CGNAT — `is_private` is False (research R2)
            "224.0.0.1",  # multicast — `is_global` is True (research R2)
            "203.0.113.9",
            "::1",
            "ff02::1",
            "fe80::1",
            "192.168.0.0/24",
            "203.0.112.0/23",  # routable flags, contains TEST-NET-3 whole (research R3)
        ],
    )
    async def test_reserved_space_is_refused_by_name(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        decision = await resolver.resolve(candidate)
        assert decision.eligible is False
        assert decision.reason is Reason.DENYLISTED

    @pytest.mark.parametrize("candidate", ["1.0.0.1", "9.9.9.0/24", "2606:4700:4700::1111"])
    async def test_routable_space_reaches_the_inclusion_rules(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        # The control for the parametrization above. Without it, a denylist that refused
        # everything would pass every test in this class.
        #
        # None of these three is a value the fixture stored — deliberately, since T036
        # enabled exact-match inclusion: `1.1.1.0/24` *is* stored and now answers
        # `no_authorization_basis`, which is a different correct answer and would make
        # this a test of two things at once.
        decision = await resolver.resolve(candidate)
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_a_stored_routable_target_is_matched_and_refused_for_want_of_a_basis(
        self, resolver: EligibilityResolver, eligibility_tenant: dict[str, UUID]
    ) -> None:
        """The other half of the control, so the pair pins step 1 against step 3.

        `1.1.1.0/24` is stored and routable, so the denylist has nothing to say about it
        and inclusion does. A resolver that refused it as `denylisted` would be applying
        the table to tenant data, which is the mirror image of the defect above.
        """
        decision = await resolver.resolve(ROUTABLE_RANGE)

        assert decision.reason is Reason.NO_AUTHORIZATION_BASIS
        assert decision.matched_target_id == eligibility_tenant["routable_target_id"]
        assert decision.eligible is False

    async def test_a_denylisted_candidate_reads_no_tenant_data_at_all(
        self, resolver: EligibilityResolver, app_session: AsyncSession
    ) -> None:
        """Step 1 is ordered before step 2, asserted as an absence of queries.

        The contract's reason for the ordering outlives any one implementation: the answer
        for `127.0.0.1` must not depend on what a tenant stored, and a reserved candidate
        must not be able to make the privileged resolver path run at all.
        """
        statements: list[str] = []

        def _record(*args: Any) -> None:
            statements.append(str(args[2]))

        sync_engine = get_engine().sync_engine
        event.listen(sync_engine, "before_cursor_execute", _record)
        try:
            decision = await resolver.resolve("127.0.0.1")
        finally:
            event.remove(sync_engine, "before_cursor_execute", _record)

        assert decision.reason is Reason.DENYLISTED
        assert statements == [], f"the denylist ran after a query: {statements}"

    async def test_the_probe_above_would_have_seen_a_query(
        self, resolver: EligibilityResolver, app_session: AsyncSession
    ) -> None:
        # Otherwise the assertion above passes because the listener was never wired to
        # the engine this session runs on, which is the failure it could not distinguish.
        statements: list[str] = []

        def _record(*args: Any) -> None:
            statements.append(str(args[2]))

        sync_engine = get_engine().sync_engine
        event.listen(sync_engine, "before_cursor_execute", _record)
        try:
            await app_session.execute(text("SELECT 1"))
        finally:
            event.remove(sync_engine, "before_cursor_execute", _record)

        assert statements

    async def test_a_stored_target_covering_reserved_space_does_not_authorize_it(
        self, resolver: EligibilityResolver
    ) -> None:
        """The ordering assertion that bites from T120 onwards.

        The fixture stored `10.31.0.0/24` as a target, which the API would refuse today.
        Once range containment is enabled, a resolver that consulted inclusion before the
        denylist would answer about this row — so this test is the one that fails if the
        step order is ever inverted.
        """
        decision = await resolver.resolve("10.31.0.9")
        assert decision.reason is Reason.DENYLISTED

    async def test_a_hostname_is_not_denylisted_here(self, resolver: EligibilityResolver) -> None:
        # A name has no address until something resolves it, and resolution is dispatch
        # time — Spec 004 re-applies the denylist to whatever the name resolved to. A name
        # refused *here* would have to be refused on a lookup this module does not do.
        decision = await resolver.resolve("localhost.example.com")
        assert decision.reason is Reason.NO_MATCHING_TARGET


class TestEveryErrorPathIsIneligible:
    @pytest.mark.parametrize(
        "candidate",
        [
            "",
            "   ",
            "not a host",
            "co.uk",  # a public suffix — nobody controls it, so nobody can authorize it
            "localhost",
            "http://example.com",
            "example.com/admin",
            "1.1.1.5/24",  # not a network; widening it silently would answer about 256 hosts
            "1.1.1.0/33",
        ],
    )
    async def test_a_candidate_that_cannot_be_read_is_covered_by_nothing(
        self, resolver: EligibilityResolver, candidate: str
    ) -> None:
        decision = await resolver.resolve(candidate)
        assert decision.eligible is False
        assert decision.reason is Reason.NO_MATCHING_TARGET

    async def test_a_step_that_raises_resolves_to_ineligible_rather_than_propagating(
        self, resolver: EligibilityResolver
    ) -> None:
        """The guarantee, fault-injected — it has no other way to be exercised.

        `resolution_failed` rather than `no_matching_target` on purpose: the tenant
        authorized nothing is a claim about their data, and an audit trail that records it
        for a database outage is wrong in the direction that gets believed.
        """

        async def _explode(candidate: Candidate) -> Decision | None:
            raise RuntimeError("the database went away mid-resolution")

        resolver._exclusion_step = _explode  # type: ignore[method-assign]
        decision = await resolver.resolve("9.9.9.9")

        assert decision.eligible is False
        assert decision.reason is Reason.RESOLUTION_FAILED
        assert decision.basis is None

    async def test_the_repositorys_own_denylist_guard_still_answers_denylisted(
        self, resolver: EligibilityResolver
    ) -> None:
        """The second line, fault-injected past the first.

        `ResolutionRepository` refuses reserved space at the D7 boundary as well. If a
        future step reaches it with a candidate step 1 no longer catches, the answer must
        still be `denylisted` — the same refusal, arrived at more expensively.
        """

        async def _raise_at_the_boundary(candidate: Candidate) -> Decision | None:
            raise DenylistedCandidateError(denylist.ENTRIES[0])

        resolver._exclusion_step = _raise_at_the_boundary  # type: ignore[method-assign]
        decision = await resolver.resolve("9.9.9.9")

        assert decision.eligible is False
        assert decision.reason is Reason.DENYLISTED
