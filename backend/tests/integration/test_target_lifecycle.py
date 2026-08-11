"""T034, T035, T044 — creation end to end: one value, one row, and no authority.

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
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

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
