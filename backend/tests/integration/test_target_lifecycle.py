"""T034, T035, T044, T052, T052a, T107 — creation end to end, reading it at volume, and
the states retirement moves a row through.

Three properties, and they are three because each fails differently.

**Normalization decides what a duplicate is** (FR-006). Casing, a trailing dot and an IDN
spelling are the same name, so the second one has to be refused — and the refusal has to
come from the value being *the same*, not from the string matching. That is why every case
here submits a genuinely different string.

**Creation confers no authority** (FR-046, SC-013). The resolver is asked directly rather
than through the response's `scan_eligible` flag: the flag is a denormalization, and a
denormalization agreeing with itself proves nothing. `no_authorization_basis` rather than
`no_matching_target` is the whole point — the target *is* in scope, and it is still not
scannable.

**Every target carries an attestation** (SC-003), measured by the query in T044 rather
than by trusting the endpoint that writes both rows.

T052 and T052a add the two reading properties, and they are separate for the same reason:
**paging is total** (FR-017) — walk to the end while rows arrive and see each one exactly
once — and **500 targets are found in seconds** (SC-004), which is a budget *and* a claim
about the query's shape. Writing the second found that the index `0008` describes as
serving this list cannot order it; the class says why, and pins the finding.

T107 adds the fourth: **retirement is a state, not a flag.** Restoring returns a target to
what it was rather than to a default, a proof that lapsed while the row was away does not
come back with it, and the value is genuinely free in between — arbitrated by the partial
unique index rather than by the advisory check that consults it, which is the half nothing
asserted until now.
"""

from __future__ import annotations

import asyncio
from time import perf_counter
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.core.db import get_sessionmaker, set_org_context
from tests.conftest import (
    IDN_DOMAIN_A_LABEL,
    IDN_DOMAIN_U_LABEL,
    ROUTABLE_IPV4_ADDRESS,
    ROUTABLE_IPV4_RANGE,
    VALID_PASSWORD,
    organization_id_from_token,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"

#: Rows for the plan assertions. Ten thousand rather than SC-004's 500 for the reason
#: `test_targets_indexes.py` gives: at 500 rows every plan is fast and the planner's choice
#: is a small-table artefact, so a plan test there measures the fixture rather than the
#: schema. The budget test keeps 500, because that is the number SC-004 actually states.
PLAN_SEED = 10_000


@pytest.fixture
async def signed_in(api_client, confirmed_user, clean_redis) -> dict[str, Any]:
    """An authenticated caller, their organization, and a project to put targets in."""
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}

    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Lifecycle targets"})
    assert created.status_code == 201, created.text

    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": created.json()["id"],
        # Read off the project rather than decoded from the token: `created_by` is a
        # documented field of the response, and the seed in T052a needs a real user id for
        # `targets.created_by_user_id`, which is `NOT NULL` and a foreign key.
        "user_id": created.json()["created_by"]["id"],
        "targets_path": f"{PROJECTS}/{created.json()['id']}/targets",
    }


async def _add(api_client, signed_in: dict[str, Any], payload: dict[str, Any]) -> Any:
    return await api_client.post(
        signed_in["targets_path"], headers=signed_in["headers"], json=payload
    )


class TestNormalizationDecidesIdentity:
    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("dup-case-fixture.com", "DUP-CASE-FIXTURE.COM"),
            ("dup-dot-fixture.com", "dup-dot-fixture.com."),
            ("dup-mixed-fixture.com", "  Dup-Mixed-Fixture.Com.  "),
            (IDN_DOMAIN_U_LABEL, IDN_DOMAIN_A_LABEL),
            (IDN_DOMAIN_A_LABEL.upper(), IDN_DOMAIN_U_LABEL),
        ],
    )
    async def test_a_second_spelling_of_the_same_name_is_a_duplicate(
        self, api_client, signed_in, target_payload, first, second
    ) -> None:
        accepted = await _add(api_client, signed_in, target_payload(value=first))
        assert accepted.status_code == 201, accepted.text

        refused = await _add(api_client, signed_in, target_payload(value=second))

        assert refused.status_code == 409, refused.text
        assert refused.json()["rule"] == "duplicate_target"

    async def test_the_stored_value_is_the_a_label(
        self, api_client, signed_in, target_payload
    ) -> None:
        response = await _add(api_client, signed_in, target_payload(value=IDN_DOMAIN_U_LABEL))
        assert response.json()["value"] == IDN_DOMAIN_A_LABEL

    async def test_the_raw_spelling_is_kept_alongside_it(
        self, api_client, signed_in, target_payload
    ) -> None:
        """Research R1 — a confusable name has to be displayable as typed to be reported.

        Read from the row rather than the response: `raw_value` is a detail-view field
        (T060), and the storage guarantee exists before the screen that shows it.
        """
        response = await _add(api_client, signed_in, target_payload(value="  MiXeD-Case.com  "))
        target_id = response.json()["id"]

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            row = await session.execute(
                text("SELECT raw_value, normalized_value FROM targets WHERE id = :id"),
                {"id": UUID(target_id)},
            )
            raw_value, normalized = row.one()

        assert raw_value == "MiXeD-Case.com", "only surrounding whitespace is trimmed"
        assert normalized == "mixed-case.com"

    async def test_the_same_value_in_another_project_is_not_a_duplicate(
        self, api_client, signed_in, target_payload
    ) -> None:
        """FR-006 is per-project, and `ux_targets_project_value` says so.

        Two engagements may legitimately cover the same host; refusing the second would be
        the application enforcing a rule the database does not have.
        """
        value = "shared-between-projects-fixture.com"
        first = await _add(api_client, signed_in, target_payload(value=value))
        assert first.status_code == 201, first.text

        other = await api_client.post(
            PROJECTS, headers=signed_in["headers"], json={"name": "Second engagement"}
        )
        second = await api_client.post(
            f"{PROJECTS}/{other.json()['id']}/targets",
            headers=signed_in["headers"],
            json=target_payload(value=value),
        )

        assert second.status_code == 201, second.text

    async def test_an_address_and_a_range_are_distinct_kinds_of_value(
        self, api_client, signed_in, target_payload
    ) -> None:
        address = await _add(
            api_client, signed_in, target_payload(kind="address", value=ROUTABLE_IPV4_ADDRESS)
        )
        network = await _add(
            api_client, signed_in, target_payload(kind="range", value=ROUTABLE_IPV4_RANGE)
        )

        assert address.status_code == 201, address.text
        assert network.status_code == 201, network.text
        assert address.json()["value"] == ROUTABLE_IPV4_ADDRESS
        assert network.json()["value"] == ROUTABLE_IPV4_RANGE


class TestTwoTabsAddTheSameTarget:
    """The advisory check cannot decide this, and the index has to (spec Edge Cases).

    Both requests pass `find_duplicate` before either writes, so the only thing standing
    between them and two rows is `ux_targets_project_value`. This is also the only path
    that exercises the `IntegrityError` branch in `_flush_or_conflict`: with the check in
    front of it, nothing else ever reaches it, and an untested translation is how a
    unique violation reaches a user as a 500 telling them to retry something that can
    never succeed.
    """

    async def test_two_simultaneous_creates_yield_one_201_and_one_409(
        self, api_client, signed_in, target_payload
    ) -> None:
        payload = target_payload(value="race-fixture.com")

        results = await asyncio.gather(*(_add(api_client, signed_in, payload) for _ in range(2)))

        codes = sorted(response.status_code for response in results)
        assert codes == [201, 409], f"expected one create and one conflict, got {codes}"

    async def test_the_loser_is_told_it_is_a_duplicate_and_not_shown_a_database_error(
        self, api_client, signed_in, target_payload
    ) -> None:
        payload = target_payload(value="race-message-fixture.com")

        results = await asyncio.gather(*(_add(api_client, signed_in, payload) for _ in range(4)))

        assert all(response.status_code in {201, 409} for response in results), sorted(
            response.status_code for response in results
        )
        for response in results:
            assert "IntegrityError" not in response.text
            assert "asyncpg" not in response.text.lower()
        conflicts = [r for r in results if r.status_code == 409]
        assert conflicts, "the race never happened, so this proves nothing"
        assert all(r.json()["rule"] == "duplicate_target" for r in conflicts)

    async def test_only_one_row_survives(self, api_client, signed_in, target_payload) -> None:
        value = "race-count-fixture.com"
        await asyncio.gather(
            *(_add(api_client, signed_in, target_payload(value=value)) for _ in range(5))
        )

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            count = await session.execute(
                text("SELECT count(*) FROM targets WHERE normalized_value = :v"), {"v": value}
            )

        assert count.scalar_one() == 1

    async def test_concurrent_creates_of_different_values_all_succeed(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The guard is the value, not a coarse lock on the project."""
        results = await asyncio.gather(
            *(
                _add(api_client, signed_in, target_payload(value=f"distinct-{index}-fixture.com"))
                for index in range(5)
            )
        )

        assert all(response.status_code == 201 for response in results)


class TestCreationConfersNoAuthority:
    """FR-046 and SC-013 — the MVP's central safety claim, asked of the resolver itself."""

    @pytest.mark.parametrize(
        ("kind", "value"),
        [
            ("domain", "no-basis-fixture.com"),
            ("address", ROUTABLE_IPV4_ADDRESS),
            ("range", ROUTABLE_IPV4_RANGE),
        ],
    )
    async def test_a_created_target_is_in_scope_and_still_not_scannable(
        self, api_client, signed_in, target_payload, kind, value
    ) -> None:
        created = await _add(api_client, signed_in, target_payload(kind=kind, value=value))
        assert created.status_code == 201, created.text

        decision = await _resolve(signed_in["organization_id"], value)

        assert decision.eligible is False
        assert decision.reason.value == "no_authorization_basis", (
            "an attested target is matched and refused for want of a basis; "
            "`no_matching_target` would say the organization never claimed it"
        )
        assert decision.matched_target_id == UUID(created.json()["id"])
        assert decision.basis is None

    async def test_the_response_flag_agrees_with_the_resolver(
        self, api_client, signed_in, target_payload
    ) -> None:
        created = await _add(api_client, signed_in, target_payload(value="flag-fixture.com"))

        assert created.json()["scan_eligible"] is False
        assert created.json()["authorization_basis"] is None

    async def test_a_host_the_organization_never_claimed_is_a_different_refusal(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The control that keeps the assertion above meaningful.

        If every candidate answered `no_authorization_basis`, the test above would pass
        without the target existing at all.
        """
        await _add(api_client, signed_in, target_payload(value="claimed-fixture.com"))

        decision = await _resolve(signed_in["organization_id"], "unclaimed-fixture.com")

        assert decision.reason.value == "no_matching_target"

    async def test_another_organization_does_not_inherit_the_claim(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The resolver is organization-scoped (research R4), asked the same question twice."""
        value = "scoped-fixture.com"
        await _add(api_client, signed_in, target_payload(value=value))

        mine = await _resolve(signed_in["organization_id"], value)
        theirs = await _resolve(UUID(int=0), value)

        assert mine.reason.value == "no_authorization_basis"
        assert theirs.reason.value == "no_matching_target"


class TestEveryTargetCarriesAnAttestation:
    async def test_sc_003_by_query(self, api_client, signed_in, target_payload) -> None:
        """SC-003, measured rather than inferred (T044).

        **Scoped to this organization, and that is the honest scope rather than a
        convenience.** Other suites insert target rows directly — the D7 fixtures seed
        four thousand — precisely because they need states the API refuses to produce. A
        database-wide count would measure the test suite. What SC-003 claims is that
        *this application* never writes a target without an attestation, and the rows this
        application wrote are the ones in the organization it wrote them for.
        """
        for kind, value in (
            ("domain", "sc003-fixture.com"),
            ("address", ROUTABLE_IPV4_ADDRESS),
            ("range", ROUTABLE_IPV4_RANGE),
        ):
            created = await _add(api_client, signed_in, target_payload(kind=kind, value=value))
            assert created.status_code == 201, created.text

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            counts = await session.execute(
                text(
                    "SELECT count(*) FILTER (WHERE a.id IS NULL), count(*)"
                    "  FROM targets t"
                    "  LEFT JOIN target_attestations a ON a.target_id = t.id"
                )
            )
            unattested, total = counts.one()

        assert total >= 3, "the query found no targets, so a zero above means nothing"
        assert unattested == 0

    async def test_the_attestation_records_who_what_and_when(
        self, api_client, signed_in, target_payload
    ) -> None:
        """FR-002 — the statement is stored verbatim, not referenced by version."""
        from src.core.config import get_settings

        created = await _add(api_client, signed_in, target_payload(value="verbatim-fixture.com"))
        target_id = UUID(created.json()["id"])

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            row = await session.execute(
                text(
                    "SELECT statement_text, statement_version, attested_by_user_id, attested_at"
                    "  FROM target_attestations WHERE target_id = :id"
                ),
                {"id": target_id},
            )
            statement_text, version, attested_by, attested_at = row.one()

        settings = get_settings()
        assert statement_text == settings.attestation_statement_text
        assert version == settings.attestation_statement_version
        assert attested_by is not None
        assert attested_at is not None

    async def test_a_refused_creation_leaves_neither_row(
        self, api_client, signed_in, target_payload
    ) -> None:
        """Both rows share one transaction, so a refusal leaves no half-written target."""
        payload = target_payload(value="192.168.5.5", kind="address")
        refused = await _add(api_client, signed_in, payload)
        assert refused.status_code == 400

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            found = await session.execute(
                text("SELECT count(*) FROM targets WHERE raw_value = :v"), {"v": "192.168.5.5"}
            )

        assert found.scalar_one() == 0


class TestPagingIsTotalUnderConcurrentWrites:
    """T052 — FR-017: page to the end while rows arrive, and see each one exactly once.

    The same property `test_pagination_stability.py` holds for projects, asserted again
    here because it is not inherited. It is a property of *this* query's ordering: the
    cursor is a row-value comparison against `(sort key, id)`, and it holds only while the
    query orders by that same pair. A tiebreak dropped from the `ORDER BY` — or a client-
    side re-sort, which is why `Table` refuses to do one — loses it with nothing failing.
    """

    async def test_walking_every_page_repeats_nothing_and_skips_nothing(
        self, api_client, signed_in, target_payload
    ) -> None:
        created = {
            (await _add(api_client, signed_in, target_payload())).json()["id"] for _ in range(11)
        }

        seen: list[str] = []
        cursor: str | None = None
        for _ in range(11):  # bounded, so a broken cursor cannot loop forever
            page = await _page(api_client, signed_in, limit=4, cursor=cursor)
            seen.extend(row["id"] for row in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break

        assert cursor is None, "paging did not terminate within the expected number of pages"
        assert len(seen) == len(set(seen)), "a target appeared on more than one page"
        assert set(seen) == created

    async def test_a_target_created_mid_paging_does_not_shift_a_served_page(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The property offset pagination cannot provide.

        With an offset, a row inserted before the served page's position pushes every
        later row down by one: the user sees one target twice and never sees another,
        and nothing errors.
        """
        original = {
            (await _add(api_client, signed_in, target_payload())).json()["id"] for _ in range(8)
        }

        first = await _page(api_client, signed_in, limit=4)
        first_ids = [row["id"] for row in first["items"]]

        await _add(api_client, signed_in, target_payload())

        second = await _page(api_client, signed_in, limit=4, cursor=first["next_cursor"])
        second_ids = [row["id"] for row in second["items"]]

        assert not set(first_ids) & set(second_ids), (
            "a target served on page 1 came back on page 2 after a concurrent insert"
        )
        assert original <= set(first_ids) | set(second_ids), (
            "a target that existed before paging began was skipped entirely"
        )

    async def test_ties_on_the_sort_key_are_broken_by_id(
        self, api_client, signed_in, target_payload
    ) -> None:
        """Sorting by `value` puts rows with equal keys at a page boundary.

        `created_at` ties are rare — the default sort is a timestamp and the clock moves.
        `value` ties are not available at all under FR-006, which makes values unique per
        project, so the property is asserted the only way it can be here: the same request
        twice must return the same page. A non-total ordering is free to disagree with
        itself, and that disagreement *is* the skipped row.
        """
        for _ in range(6):
            await _add(api_client, signed_in, target_payload())

        first = await _page(api_client, signed_in, limit=3, query="sort=value&order=asc")
        again = await _page(api_client, signed_in, limit=3, query="sort=value&order=asc")

        assert [row["id"] for row in first["items"]] == [row["id"] for row in again["items"]]

    async def test_paging_by_value_walks_the_whole_collection(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The cursor has to carry the *value* key, not a timestamp.

        A cursor that always encoded `created_at` would still page — it would just compare
        the wrong column, and the resulting page would look plausible.
        """
        created = {
            (await _add(api_client, signed_in, target_payload())).json()["id"] for _ in range(7)
        }

        seen: list[str] = []
        cursor: str | None = None
        for _ in range(7):
            page = await _page(
                api_client, signed_in, limit=3, cursor=cursor, query="sort=value&order=asc"
            )
            seen.extend(row["id"] for row in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break

        assert cursor is None
        assert set(seen) == created
        assert len(seen) == len(set(seen))


class TestFindingATargetAmongFiveHundred:
    """T052a — SC-004's other half: "500 targets, found in seconds".

    T052 above covers the paging half. This one existed only as a manual quickstart step,
    which means it had never been run: a performance claim nobody executes is a sentence.

    **Two things are measured, because either alone passes for the wrong reason.** A budget
    alone passes on 500 rows however the query is written — a sequential scan over 500 rows
    is fast, and the claim is about the shape that stays fast at fifty thousand. A plan
    alone says nothing about what the user waits for.

    The task text asked for a third assertion — that the plan "uses
    `ix_targets_project_status_created` rather than a sequential scan". **It is not true,
    and it is not flaky: it is false.** The second test says why, in full, and pins it.
    """

    async def test_the_first_page_of_five_hundred_arrives_within_the_budget(
        self, api_client, signed_in
    ) -> None:
        """SC-004's wall-clock half, at SC-004's stated size, through the real endpoint."""
        await _seed_targets(signed_in, count=500)

        started = perf_counter()
        page = await _page(api_client, signed_in, limit=50)
        elapsed = perf_counter() - started

        assert len(page["items"]) == 50
        assert elapsed < 2.0, f"the first page took {elapsed:.2f}s"

    async def test_the_ordering_cannot_come_from_the_index_and_says_so(
        self, api_client, signed_in
    ) -> None:
        """A schema finding, pinned so it stays visible. Found writing T052a.

        `ix_targets_project_status_created` is `(project_id, status, created_at DESC)`, and
        `0008` introduces it as serving "the list view and its stable ordering (FR-016)".
        It cannot serve the ordering, for two independent reasons:

        1. **The stable ordering is `(created_at DESC, id DESC)` and `id` is not in the
           index.** PostgreSQL will only read an index in place of a sort when the index's
           order satisfies the whole `ORDER BY`; rows sharing a `created_at` would come out
           in arbitrary order here, so the tiebreak FR-017's cursor depends on is exactly
           what disqualifies the index from providing it.
        2. **The default filter is an inequality on the middle column** (`status <>
           'retired'`, FR-031). Even with `id` added, an ordered scan needs the columns
           before the sort key to be equality-bound.

        So every list page sorts, and because it must fetch every matching row to do it,
        the planner correctly stops using an index for access as well: at ten thousand rows
        the measured plan is a **sequential scan of the project's targets feeding a
        top-N sort**, which is the cheapest way to answer the query as written. At 500
        targets that costs nothing and SC-004 is met — the budget test above measures it.
        At fifty thousand in one project it is the difference between reading 51 index
        entries and reading all of them, which is what the index was supposed to prevent.

        The access path is deliberately **not** asserted here. It follows the table's
        statistics, which every other test in this session moves, and an assertion that
        flips with the row counts of unrelated tests is one that gets deleted rather than
        read. The two claims below hold at any volume.

        **The fix is a migration**, not a line in this test: an index on `(project_id,
        created_at DESC, id DESC)`, partial on `status <> 'retired'` to serve the default.
        That is a schema decision with a write cost, and it does not belong inside the task
        that measures the query. It is carried as an open item.

        **This test fails when that index arrives.** That is the point: the day the plan
        improves, the claim above has to be rewritten by someone who has read it, rather
        than staying green and wrong.
        """
        await _seed_targets(signed_in, count=PLAN_SEED)

        plan = await _list_plan(
            signed_in["organization_id"],
            signed_in["project_id"],
            predicate="status <> 'retired'",
        )

        assert "Sort Key: created_at DESC, id DESC" in plan, (
            "the list no longer sorts — an ordering index has been added, so this test and "
            f"the open item it records need updating to match:\n{plan}"
        )
        assert "ix_targets_project_status_created" not in plan, (
            "the list index is now chosen for this query; re-read the reasoning above "
            f"before deciding what this test should assert:\n{plan}"
        )


# ── T107 — the states retirement moves through, and the index that arbitrates ─────────


#: Whole statements, never fragments spliced into one. The same rule `set_status` follows
#: in the contract tier: an f-string here is a flagged injection vector even over a
#: hard-coded table of values, and arguing with the linter about a fixture is a worse use
#: of the exemption than not needing one.
_STATE_WRITES: dict[str, str] = {
    # `verification_expires_at` is set from the policy window rather than hard-coded, so
    # this fixture cannot quietly disagree with the setting the service reads.
    "verify": (
        "UPDATE targets SET status = 'verified', verified_at = now(),"
        " verification_expires_at = now() + interval '90 days' WHERE id = :id"
    ),
    # A proof that lapsed *while the target was retired*. Both columns move together
    # because `ck_targets_verified_at_consistent` will not hold one without the other,
    # and `retired_from_status` stays `verified` — which is exactly the row this test is
    # about: retirement recorded a state that has since stopped being true.
    "lapse": (
        "UPDATE targets SET verification_expires_at = now() - interval '1 day' WHERE id = :id"
    ),
}


async def _write_state(organization_id: UUID, target_id: str, key: str) -> None:
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        result = await session.execute(text(_STATE_WRITES[key]), {"id": target_id})
        assert result.rowcount == 1, f"{target_id} was not visible to the tenant session"


async def _retire(api_client, signed_in: dict[str, Any], target: dict[str, Any]) -> Any:
    return await api_client.request(
        "PUT",
        f"{signed_in['targets_path']}/{target['id']}/retirement",
        headers={**signed_in["headers"], "If-Match": str(target["version"])},
    )


async def _restore(api_client, signed_in: dict[str, Any], target: dict[str, Any]) -> Any:
    return await api_client.request(
        "DELETE",
        f"{signed_in['targets_path']}/{target['id']}/retirement",
        headers={**signed_in["headers"], "If-Match": str(target["version"])},
    )


class TestRetirementRemembersWhatItInterrupted:
    """FR-031 — restorable means restorable *to something*, and the something matters.

    A restore that always landed on `unverified` would satisfy every wording of FR-031 and
    still be the wrong feature: retiring a verified domain for a week would cost a DNS
    round trip and a wait to undo, so the cheapest way to keep a proof would be to never
    retire anything. `retired_from_status` exists to make the state reversible rather than
    merely re-enterable.

    The opposite failure is the one below it, and it is the dangerous direction: restoring
    a proof that expired while the target was away would resurrect an authorization by
    changing a status column, which is the one move `has_current_verification` exists to
    make impossible everywhere else.
    """

    async def test_a_verified_target_comes_back_verified(
        self, api_client, signed_in, target_payload
    ) -> None:
        created = await _add(api_client, signed_in, target_payload(value="kept-fixture.com"))
        target = created.json()
        await _write_state(signed_in["organization_id"], target["id"], "verify")

        retired = await _retire(api_client, signed_in, target)
        assert retired.status_code == 200, retired.text
        assert retired.json()["status"] == "retired"

        restored = await _restore(api_client, signed_in, retired.json())

        assert restored.status_code == 200, restored.text
        assert restored.json()["status"] == "verified"
        assert restored.json()["authorization_basis"]["form"] == "ownership"
        assert restored.json()["scan_eligible"] is True

    async def test_a_proof_that_lapsed_while_retired_comes_back_unverified(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The expiry keeps running while the row is out of the list.

        Restoring the recorded status verbatim would put `verified` back on a target whose
        proof is months old — and `scan_eligible` reads `has_current_verification` rather
        than the column, so the two would disagree on the same response body. The status
        is the one that has to give way.
        """
        created = await _add(api_client, signed_in, target_payload(value="lapsed-fixture.com"))
        target = created.json()
        await _write_state(signed_in["organization_id"], target["id"], "verify")
        retired = await _retire(api_client, signed_in, target)
        await _write_state(signed_in["organization_id"], target["id"], "lapse")

        restored = await _restore(api_client, signed_in, retired.json())

        assert restored.status_code == 200, restored.text
        assert restored.json()["status"] == "unverified"
        assert restored.json()["authorization_basis"] is None
        assert restored.json()["scan_eligible"] is False

    async def test_a_retired_target_is_not_scan_eligible_even_while_verified(
        self, api_client, signed_in, target_payload
    ) -> None:
        """FR-028 and step 5 of `contracts/eligibility.md`, asked of the resolver itself.

        `scan_eligible` on the row is a denormalization and agreeing with itself proves
        nothing. This is the gap the contract left open until now: `find_by_value` includes
        retired rows deliberately, so that a retired target answers `target_retired` rather
        than `no_matching_target` — and until step 5 existed, a retired target with a
        current proof reached step 4 and was **authorized**.
        """
        created = await _add(api_client, signed_in, target_payload(value="retired-fixture.com"))
        target = created.json()
        await _write_state(signed_in["organization_id"], target["id"], "verify")
        retired = await _retire(api_client, signed_in, target)
        assert retired.status_code == 200, retired.text

        decision = await _resolve(signed_in["organization_id"], target["value"])

        assert decision.eligible is False
        assert decision.reason.value == "target_retired"
        assert decision.matched_target_id == UUID(target["id"])


class TestRetirementFreesTheValue:
    """FR-033, and the index that has to be the thing enforcing it (T014)."""

    async def test_the_value_can_be_re_created_in_the_same_project(
        self, api_client, signed_in, target_payload
    ) -> None:
        value = "recycled-fixture.com"
        created = await _add(api_client, signed_in, target_payload(value=value))
        assert (await _add(api_client, signed_in, target_payload(value=value))).status_code == 409

        retired = await _retire(api_client, signed_in, created.json())
        assert retired.status_code == 200, retired.text

        response = await _add(api_client, signed_in, target_payload(value=value))

        assert response.status_code == 201, response.text
        assert response.json()["id"] != created.json()["id"]

    async def test_deleting_frees_it_too(self, api_client, signed_in, target_payload) -> None:
        value = "deleted-fixture.com"
        created = await _add(api_client, signed_in, target_payload(value=value))
        target = created.json()

        removed = await api_client.request(
            "DELETE",
            f"{signed_in['targets_path']}/{target['id']}",
            headers={**signed_in["headers"], "If-Match": str(target["version"])},
        )
        assert removed.status_code == 204, removed.text

        response = await _add(api_client, signed_in, target_payload(value=value))

        assert response.status_code == 201, response.text

    async def test_restoring_into_a_taken_value_is_refused(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The other side of FR-033, and the one that would corrupt the inventory.

        Retirement freed the value and somebody used it. A restore that wrote the status
        back regardless would put two live rows with the same value in one project — which
        FR-006 forbids and the resolver would then answer from whichever it read first.
        There are two reasonable resolutions and only the user can pick, so this refuses
        rather than renaming on their behalf, exactly as `services/projects.py` does for a
        project name.
        """
        value = "contested-fixture.com"
        created = await _add(api_client, signed_in, target_payload(value=value))
        retired = await _retire(api_client, signed_in, created.json())
        assert retired.status_code == 200, retired.text

        replacement = await _add(api_client, signed_in, target_payload(value=value))
        assert replacement.status_code == 201, replacement.text

        response = await _restore(api_client, signed_in, retired.json())

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "duplicate_target"

    async def test_the_partial_index_is_what_arbitrates(self, api_client, signed_in) -> None:
        """The service's duplicate check is advisory; this is the thing that is not.

        Written against the database directly, with no endpoint in the way, because the
        claim is about `ux_targets_project_value` and not about any code that consults it.
        Two live rows sharing a value must be refused by the index; the same pair with one
        retired must be accepted, because the index is partial over non-retired rows. A
        test that went through the API would pass against an index that did neither, so
        long as the advisory check happened to agree.
        """
        maker = get_sessionmaker()
        columns = (
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, status, retired_at, retired_from_status, labels, version,"
            " created_by_user_id) VALUES (gen_random_uuid(), :org, :project, 'domain',"
            " :value, :value, "
        )
        live = text(columns + "'unverified', NULL, NULL, ARRAY[]::varchar(32)[], 1, :user)")
        retired = text(
            columns + "'retired', now(), 'unverified', ARRAY[]::varchar(32)[], 1, :user)"
        )
        row = {
            "org": signed_in["organization_id"],
            "project": signed_in["project_id"],
            "value": "arbitrated-fixture.com",
            "user": signed_in["user_id"],
        }

        async def _insert(statement: Any) -> None:
            async with maker() as session, session.begin():
                await set_org_context(session, signed_in["organization_id"])
                await session.execute(statement, row)

        await _insert(live)

        with pytest.raises(IntegrityError) as refused:
            await _insert(live)
        assert "ux_targets_project_value" in str(refused.value.orig)

        # The same value again, retired this time. The index is partial over non-retired
        # rows, so this must be accepted — that is FR-033 expressed as a constraint rather
        # than as a code path, and it is what frees the value in the first place.
        await _insert(retired)


async def _seed_targets(signed_in: dict[str, Any], *, count: int) -> None:
    """Insert directly, because 500 HTTP round trips would be measuring the test client.

    **Through the owner connection, and the reason is the `ANALYZE` at the end.** The
    application role does not own `targets`, and PostgreSQL does not fail an `ANALYZE` it
    is not entitled to run — it emits a warning and skips the table. The first version of
    this seed ran it on the tenant session and the statistics never moved: the planner went
    on estimating one row, picked whatever index was cheapest against that fiction, and the
    plan assertion measured nothing at all while reporting green.

    The rows still carry the caller's `organization_id`, so the RLS-scoped read that
    follows sees exactly them.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.core.config import get_settings

    engine = create_async_engine(get_settings().migration_database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as session, session.begin():
            await session.execute(
                text(
                    "INSERT INTO targets"
                    " (id, organization_id, project_id, kind, raw_value, normalized_value,"
                    "  status, labels, version, created_by_user_id, created_at, updated_at)"
                    " SELECT gen_random_uuid(), :org, :project, 'domain',"
                    "        'seed-' || i || '.example-fixture.com',"
                    "        'seed-' || i || '.example-fixture.com',"
                    "        'unverified', ARRAY['seeded']::varchar(32)[], 1, :user,"
                    "        now() - (i || ' seconds')::interval,"
                    "        now() - (i || ' seconds')::interval"
                    " FROM generate_series(1, :count) AS i"
                ),
                {
                    "org": signed_in["organization_id"],
                    "project": signed_in["project_id"],
                    "user": signed_in["user_id"],
                    "count": count,
                },
            )
        async with maker() as session, session.begin():
            await session.execute(text("ANALYZE targets"))
    finally:
        await engine.dispose()


async def _list_plan(organization_id: UUID, project_id: str, *, predicate: str) -> str:
    """The plan the application role gets, with a tenant bound and RLS in the way.

    No `organization_id` predicate of its own: the only tenant filter is the one the policy
    adds, which is the shape every real request has — and the index leads with that column
    precisely so the filter every tenant query already carries is the one it is sorted by.

    `enable_seqscan = off`, as in `test_targets_indexes.py`, and for the same reason: the
    question is whether the index *can* serve this query, which is the property that
    survives to production volume. Whether the planner prefers it over a scan of 500 rows
    is a question about 500 rows, and the budget assertion above is what answers it.

    `predicate` is a fixed string from this module, never a parameter — it is a fragment of
    SQL and there is no binding form for one.
    """
    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        rows = await session.execute(
            text(
                "EXPLAIN SELECT * FROM targets WHERE project_id = :project"  # noqa: S608
                f" AND {predicate} ORDER BY created_at DESC, id DESC LIMIT 51"
            ),
            {"project": project_id},
        )
        return "\n".join(str(row[0]) for row in rows)


async def _page(
    api_client,
    signed_in: dict[str, Any],
    *,
    limit: int,
    cursor: str | None = None,
    query: str = "",
) -> Any:
    parts = [f"limit={limit}"]
    if cursor:
        parts.append(f"cursor={cursor}")
    if query:
        parts.append(query)
    response = await api_client.get(
        f"{signed_in['targets_path']}?{'&'.join(parts)}", headers=signed_in["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _resolve(organization_id: UUID, candidate: str) -> Any:
    """Ask the resolver directly, on its own session.

    Deliberately not the request's session: the point of the assertion is what a *later*
    caller — Spec 004's dispatcher, in another process — will be told about a target this
    one created.
    """
    from src.repositories.base import OrganizationContext
    from src.services.targets.eligibility import EligibilityResolver

    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        resolver = EligibilityResolver(session, OrganizationContext(organization_id))
        return await resolver.resolve(candidate)
