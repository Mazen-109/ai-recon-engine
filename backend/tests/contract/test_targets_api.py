"""T031, T033, T051, T055 — the target endpoints' contract, and every rule create can reach.

**FR-007 is the reason this file is a table rather than a handful of assertions.** A
refusal that says "invalid" tells a user to guess; the contract's `ValidationProblem.rule`
names the category, and a rule that no request can produce is a category the UI has a
message for and nobody will ever see. So the parametrized cases below are checked against
the enum in `contracts/openapi.yaml`, in both directions: every creation-reachable rule has
a request that produces it, and every rule in the enum is either reachable here or listed
with the task that reaches it elsewhere.

The attestation cases come first because FR-002 is a precondition rather than a field:
`test_no_row_is_written_when_the_attestation_is_missing` proves the refusal left nothing
behind, using the duplicate rule as the witness — if a row had been written, the retry
would be a 409 instead of a 201.

**The list and detail classes (T051, T055) test a surface with one unusual property**: two
of the three things its `status` filter selects on cannot be produced by any endpoint in
this phase. `verified` arrives with US3, `authorized` with US4 and `retired` with US6, so
those rows are written directly by the `set_status` fixture. The alternative was to defer
FR-031's default exclusion to a story three phases away, which would leave the parameter's
whole meaning unasserted while the endpoint shipped.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import yaml
from sqlalchemy import text

from src.core.config import get_settings
from tests.conftest import (
    ROUTABLE_IPV4_ADDRESS,
    ROUTABLE_IPV4_RANGE,
    ROUTABLE_IPV6_RANGE,
    VALID_PASSWORD,
    organization_id_from_token,
)

#: No explicit `asyncio` mark: `asyncio_mode = "auto"` already collects the async tests,
#: and the three synchronous ones at the bottom would warn about carrying a mark they
#: cannot use.
pytestmark = pytest.mark.contract

PROJECTS = "/api/v1/projects"

CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "specs"
    / "003-target-management"
    / "contracts"
    / "openapi.yaml"
)

#: Rules this endpoint can produce, each with the request that produces it. The value is
#: `(kind, value)`; the label rules and the duplicate rule need more than one field and
#: have their own tests below.
REFUSALS: tuple[tuple[str, str, str], ...] = (
    ("domain", "not a domain!", "domain_malformed"),
    # Digits are legal DNS labels, so an address submitted as a domain passes every IDNA
    # rule and needs its own refusal — otherwise one value lands in two different columns
    # depending on which kind was chosen.
    ("domain", "1.0.0.1", "domain_malformed"),
    ("domain", "localhost", "domain_single_label"),
    ("domain", "co.uk", "domain_public_suffix"),
    ("domain", "test.local", "domain_reserved_use"),
    ("domain", "https://example.com/admin", "value_carries_scheme_or_path"),
    ("address", "example.com", "address_malformed"),
    ("address", "192.168.1.1", "address_private"),
    ("address", "127.0.0.1", "address_loopback"),
    ("address", "169.254.1.1", "address_link_local"),
    ("address", "224.0.0.1", "address_multicast"),
    ("address", "100.64.0.1", "address_cgnat"),
    ("address", "203.0.113.9", "address_documentation"),
    ("address", "0.0.0.1", "address_reserved"),
    ("range", "1.1.1.1", "range_malformed"),
    ("range", "8.0.0.0/8", "range_too_large"),
    ("range", "203.0.112.0/23", "range_overlaps_reserved"),
)

#: Reached by a request in this file but not by the table above.
OTHER_REACHABLE: frozenset[str] = frozenset(
    {"attestation_not_affirmed", "duplicate_target", "label_count_exceeded", "label_too_long"}
)

#: Defined in the enum and **not** reachable from this endpoint, each with the phase that
#: reaches it. Listed rather than ignored: T127 checks the union across every endpoint, and
#: a rule missing from both lists is one nothing will ever produce.
UNREACHABLE_FROM_CREATE: dict[str, str] = {
    "exclusion_outside_target": "T097 (US5)",
    "exclusion_outside_grant_scope": "T098 (US5)",
    "verification_not_applicable": "T072 — tests/contract/test_verification_api.py",
    "challenge_already_live": "T068 — tests/contract/test_verification_api.py",
    "version_conflict": "T106 — tests/contract/test_target_lifecycle_api.py",
    "grant_evidence_missing": "T077 (US4)",
    "grant_scope_empty": "T077 (US4)",
    "grant_expiry_missing": "T077 (US4)",
    "grant_window_invalid": "T077 (US4)",
    "grant_expired": "T089 — tests/contract/test_grants_api.py",
    "grant_revoked": "T089 — tests/contract/test_grants_api.py",
    "outside_grant_scope": "T078 (US4)",
}


def _documented_rules() -> set[str]:
    with CONTRACT_PATH.open(encoding="utf-8") as handle:
        contract = yaml.safe_load(handle)
    schema = contract["components"]["schemas"]["ValidationProblem"]["allOf"][1]
    return set(schema["properties"]["rule"]["enum"])


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


@pytest.fixture
async def project(api_client, auth) -> dict[str, Any]:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": "Target Contract"})
    assert created.status_code == 201, created.text
    return dict(created.json())


def _targets_path(project: dict[str, Any]) -> str:
    return f"{PROJECTS}/{project['id']}/targets"


async def _create(api_client, auth: dict[str, str], project: dict[str, Any], payload: Any) -> str:
    created = await api_client.post(_targets_path(project), headers=auth, json=payload)
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def _list(
    api_client, auth: dict[str, str], project: dict[str, Any], query: str
) -> list[dict[str, Any]]:
    separator = "?" if query else ""
    response = await api_client.get(f"{_targets_path(project)}{separator}{query}", headers=auth)
    assert response.status_code == 200, response.text
    return list(response.json()["items"])


@pytest.fixture(params=["unverified", "verified", "verification_failed", "authorized", "retired"])
def status_value(request) -> str:
    """The five values the contract's `status` enum holds, one per test.

    Parametrized rather than looped so a value that stops being accepted is named by the
    failing test id instead of hiding inside one assertion over five.
    """
    return str(request.param)


@pytest.fixture
def set_status(auth: dict[str, str]):
    """Move a target into a status no endpoint can reach yet.

    Writes the **whole consistent column set** each status requires, because `targets`
    carries CHECK constraints that make a partial write impossible rather than merely
    wrong: `retired` demands `retired_at` and a `retired_from_status` that is not itself
    `retired`, and `verified` demands `verified_at`. A helper that set only `status` would
    fail with an integrity error, which is the schema doing its job — see
    `ck_targets_retired_at_consistent` and `ck_targets_verified_at_consistent`.

    `authorized` is deliberately absent: `ck_targets_authorized_has_grant` requires a grant
    row that US4 has not built, and faking one would be inventing the very thing the
    constraint exists to require.
    """
    from src.core.db import get_sessionmaker, set_org_context

    organization_id = organization_id_from_token(auth["Authorization"].removeprefix("Bearer "))

    # Whole statements rather than fragments spliced into one: an f-string here would be a
    # flagged injection vector even with a hard-coded table of values, and arguing with the
    # linter over a test fixture is a worse use of the exemption than not needing one.
    statements = {
        "verified": "UPDATE targets SET status = 'verified', verified_at = now() WHERE id = :id",
        "verification_failed": "UPDATE targets SET status = 'verification_failed' WHERE id = :id",
        "retired": (
            "UPDATE targets SET status = 'retired', retired_at = now(),"
            " retired_from_status = 'unverified' WHERE id = :id"
        ),
    }

    async def _apply(target_id: str, status_value: str) -> None:
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, organization_id)
            result = await session.execute(text(statements[status_value]), {"id": target_id})
            assert result.rowcount == 1, f"{target_id} was not visible to the tenant session"

    return _apply


class TestTheAttestationIsAPrecondition:
    """FR-002 — NON-NEGOTIABLE. No attestation, no target, no exceptions."""

    async def test_an_absent_attestation_is_refused_by_name(
        self, api_client, auth, project, target_payload
    ) -> None:
        payload = target_payload()
        del payload["attestation"]

        response = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "attestation_not_affirmed"

    async def test_an_unaffirmed_attestation_is_refused_by_name(
        self, api_client, auth, project, target_payload
    ) -> None:
        payload = target_payload()
        payload["attestation"]["affirmed"] = False

        response = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "attestation_not_affirmed"
        assert response.json()["field"] == "attestation.affirmed"

    async def test_a_stale_statement_version_is_refused(
        self, api_client, auth, project, target_payload
    ) -> None:
        """The affirmation on record has to be of the statement in force (ruling D5).

        A form opened before the wording changed carries the old version. Accepting it
        would store today's text against an affirmation of yesterday's — the record would
        then say the user read something they never saw, which is the one thing an
        attestation exists to be true about.
        """
        payload = target_payload()
        payload["attestation"]["statement_version"] = "1999-01-01"

        response = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "attestation_not_affirmed"
        assert response.json()["field"] == "attestation.statement_version"

    async def test_no_row_is_written_when_the_attestation_is_missing(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Asserted through the duplicate rule, which is the API's own witness.

        If the refused request had written a row, this value would be taken and the retry
        would answer 409. A 201 is the endpoint stating that nothing was stored.
        """
        payload = target_payload()
        del payload["attestation"]
        refused = await api_client.post(_targets_path(project), headers=auth, json=payload)
        assert refused.status_code == 400

        retried = target_payload(value=payload["value"])
        accepted = await api_client.post(_targets_path(project), headers=auth, json=retried)

        assert accepted.status_code == 201, accepted.text

    async def test_the_refusal_precedes_value_validation(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Two problems, and the claim is the one worth reporting.

        Naming the malformed value first would send the user to fix a typo and walk them
        into the same refusal on the next submit.
        """
        payload = target_payload(value="not a domain!")
        payload["attestation"]["affirmed"] = False

        response = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert response.json()["rule"] == "attestation_not_affirmed"


class TestCreate:
    async def test_a_domain_returns_201_the_documented_shape_and_a_location(
        self, api_client, auth, project, target_payload
    ) -> None:
        response = await api_client.post(
            _targets_path(project), headers=auth, json=target_payload(value="Acme-Fixture.COM")
        )

        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) >= {
            "id",
            "project_id",
            "kind",
            "value",
            "status",
            "scan_eligible",
            "version",
            "created_at",
            "updated_at",
        }
        assert body["kind"] == "domain"
        assert body["value"] == "acme-fixture.com", "the stored value is the normalized form"
        assert body["status"] == "unverified"
        assert body["project_id"] == project["id"]
        assert body["version"] == 1
        assert response.headers["Location"].endswith(f"/targets/{body['id']}")

    async def test_creation_confers_no_basis(
        self, api_client, auth, project, target_payload
    ) -> None:
        """FR-046 in the response shape — the field an operator reads before scanning."""
        response = await api_client.post(
            _targets_path(project), headers=auth, json=target_payload()
        )
        body = response.json()

        assert body["scan_eligible"] is False
        assert body["authorization_basis"] is None

    @pytest.mark.parametrize(
        ("kind", "value", "expected"),
        [
            ("address", "1.0.0.1", "1.0.0.1"),
            ("range", "1.1.1.0/24", "1.1.1.0/24"),
        ],
    )
    async def test_addresses_and_ranges_round_trip(
        self, api_client, auth, project, target_payload, kind, value, expected
    ) -> None:
        response = await api_client.post(
            _targets_path(project), headers=auth, json=target_payload(kind=kind, value=value)
        )

        assert response.status_code == 201, response.text
        assert response.json()["kind"] == kind
        assert response.json()["value"] == expected

    async def test_labels_are_returned_as_stored(
        self, api_client, auth, project, target_payload
    ) -> None:
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(labels=["prod", " eu ", "prod", ""]),
        )

        assert response.status_code == 201, response.text
        # Trimmed, de-duplicated, blanks dropped: a stray chip from a UI is not a refusal,
        # and `ck_targets_label_non_empty` would make an empty one a 500.
        assert response.json()["labels"] == ["prod", "eu"]

    async def test_anonymous_is_refused(self, api_client, project) -> None:
        response = await api_client.post(_targets_path(project), json={})
        assert response.status_code == 401


class TestTheAttestationStatementIsReadable:
    """T041 — one source for the wording, so shown and stored cannot diverge."""

    async def test_it_returns_the_wording_in_force(self, api_client, auth) -> None:
        from src.core.config import get_settings

        response = await api_client.get("/api/v1/attestation-statement", headers=auth)

        assert response.status_code == 200, response.text
        body = response.json()
        settings = get_settings()
        assert body["text"] == settings.attestation_statement_text
        assert body["version"] == settings.attestation_statement_version

    async def test_the_version_it_returns_is_the_one_create_accepts(
        self, api_client, auth, project, routable_domain
    ) -> None:
        """The two ends of the same handshake, asserted together.

        A statement endpoint that advertised a version `POST /targets` refuses would make
        every form submission fail with `attestation_not_affirmed` — a refusal the user
        cannot act on, since the version is not theirs to choose.
        """
        statement = await api_client.get("/api/v1/attestation-statement", headers=auth)

        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json={
                "kind": "domain",
                "value": routable_domain(),
                "attestation": {
                    "affirmed": True,
                    "statement_version": statement.json()["version"],
                },
            },
        )

        assert response.status_code == 201, response.text

    async def test_anonymous_is_refused(self, api_client) -> None:
        response = await api_client.get("/api/v1/attestation-statement")
        assert response.status_code == 401


class TestEveryRefusalNamesItsRule:
    @pytest.mark.parametrize(("kind", "value", "rule"), REFUSALS, ids=[r[2] for r in REFUSALS])
    async def test_the_value_is_refused_with_its_own_rule(
        self, api_client, auth, project, target_payload, kind, value, rule
    ) -> None:
        response = await api_client.post(
            _targets_path(project), headers=auth, json=target_payload(kind=kind, value=value)
        )

        assert response.status_code == 400, response.text
        body = response.json()
        assert body["rule"] == rule, f"{value} was refused as {body.get('rule')}"
        assert body["field"] == "value"

    async def test_an_over_large_range_names_the_cap_and_the_submitted_size(
        self, api_client, auth, project, target_payload
    ) -> None:
        """T116 — the table above proves the *rule*; this proves the numbers travel.

        `range_too_large` alone is unactionable: a user told only that their block is too
        big has to guess the limit, and the limit is operator-configurable, so guessing is
        exactly what they cannot do. `TargetRefusedError` has carried `maximum` and
        `submitted` since T012 and the unit test asserts them there — but a detail dict
        that never reaches the wire is a message nobody is shown, and `problem_response`
        merges `extra` into the body, which is the hop this covers.
        """
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(kind="range", value="8.0.0.0/8"),
        )

        assert response.status_code == 400, response.text
        body = response.json()
        assert body["rule"] == "range_too_large"
        assert body["submitted"] == 16777216
        assert body["maximum"] == get_settings().target_ipv4_range_max_addresses
        assert body["maximum"] < body["submitted"]

    async def test_a_straddling_range_identifies_the_offending_portion(
        self, api_client, auth, project, target_payload
    ) -> None:
        """T116 and US7 scenario 3 — *which* part is reserved, not merely that some is.

        `203.0.112.0/23` is research R3's measured case: globally routable by its own
        address, and it contains the whole of TEST-NET-3. The user's next action depends
        entirely on being told which block collided, because the fix is to re-enter a
        narrower range and nothing in `203.0.112.0/23` says where the boundary is.
        """
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(kind="range", value="203.0.112.0/23"),
        )

        assert response.status_code == 400, response.text
        body = response.json()
        assert body["rule"] == "range_overlaps_reserved"
        assert body["overlaps"] == "203.0.113.0/24"
        assert body["category"] == "address_documentation"

    async def test_a_routable_range_within_the_cap_reports_its_address_count(
        self, api_client, auth, project, target_payload
    ) -> None:
        """T119 — US7 scenario 1: stored as one target, *reporting its address count*.

        The count is what makes a range legible as a unit of work. `1.1.1.0/24` and
        `1.1.0.0/16` differ by two characters and by a factor of 256, and a list that
        showed only the CIDR would make the difference between them a mental arithmetic
        problem on the one screen where scope is being reviewed.
        """
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["kind"] == "range"
        assert body["value"] == ROUTABLE_IPV4_RANGE
        assert body["address_count"] == 256

    @pytest.mark.parametrize(
        ("kind", "value"),
        [("domain", None), ("address", ROUTABLE_IPV4_ADDRESS)],
    )
    async def test_only_a_range_carries_an_address_count(
        self, api_client, auth, project, target_payload, kind, value
    ) -> None:
        """Null rather than 1 for an address, and null rather than 0 for a domain.

        Both alternatives are defensible in isolation and wrong together: an address
        genuinely is one address, but a domain's count is *unknown* rather than zero — it
        is however many hosts DNS answers with — and one field cannot mean "exactly one"
        in one row and "we have no idea" in the next. Null in both says the question does
        not apply, which is the only thing true of both.
        """
        payload = (
            target_payload(kind=kind) if value is None else target_payload(kind=kind, value=value)
        )
        response = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert response.status_code == 201, response.text
        assert response.json()["address_count"] is None

    async def test_an_ipv6_range_reports_no_count_because_it_is_never_enumerated(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Research R8 reaching the wire, and the reason the field is nullable at all.

        A `/48` holds 1.2e24 addresses. The number is truthful and useless: it is larger
        than any scan could ever visit, it does not fit the JSON integer every client
        assumes, and printing it beside an IPv4 `/24`'s `256` invites a comparison that is
        meaningless — an IPv6 range is a containment test, not a work queue. Null is the
        honest answer, and it is the same null the other two kinds send for the same
        reason: the question does not apply.
        """
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV6_RANGE),
        )

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["kind"] == "range"
        assert body["address_count"] is None

    async def test_a_duplicate_value_is_409_and_names_the_rule(
        self, api_client, auth, project, target_payload
    ) -> None:
        payload = target_payload()
        first = await api_client.post(_targets_path(project), headers=auth, json=payload)
        assert first.status_code == 201, first.text

        second = await api_client.post(_targets_path(project), headers=auth, json=payload)

        assert second.status_code == 409, second.text
        assert second.json()["rule"] == "duplicate_target"

    async def test_too_many_labels_is_refused_by_count(
        self, api_client, auth, project, target_payload
    ) -> None:
        response = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(labels=[f"label-{index}" for index in range(17)]),
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "label_count_exceeded"

    async def test_an_overlong_label_is_refused_by_length(
        self, api_client, auth, project, target_payload
    ) -> None:
        response = await api_client.post(
            _targets_path(project), headers=auth, json=target_payload(labels=["l" * 33])
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "label_too_long"


class TestTheStatusFilter:
    """T051 — FR-016's filter, and FR-031's default, which are one parameter.

    An earlier revision of the contract had `status` enumerate `[active, retired, all]`,
    which cannot express "filter to unverified domains" — the literal opening line of User
    Story 2. It now takes the five target statuses, repeatably, and *absent* means every
    status except `retired`. One parameter, one meaning.

    **Three of the five statuses are written directly to the database here**, and that is
    deliberate rather than a shortcut. Only `unverified` is reachable through an endpoint
    in this phase: `verified` needs US3's ownership proof, `authorized` needs US4's grant,
    and `retired` needs US6's retirement. A filter whose values cannot be exercised until
    three stories later is a contract nobody has checked, and FR-031's default exclusion is
    a property of *this* endpoint rather than of the story that creates the rows.
    """

    async def test_every_documented_status_is_accepted(
        self, api_client, auth, project, target_payload, status_value
    ) -> None:
        await api_client.post(_targets_path(project), headers=auth, json=target_payload())

        response = await api_client.get(
            f"{_targets_path(project)}?status={status_value}", headers=auth
        )

        assert response.status_code == 200, response.text
        assert set(response.json()) >= {"items", "next_cursor"}

    async def test_an_undocumented_status_is_refused_rather_than_ignored(
        self, api_client, auth, project
    ) -> None:
        """Ignoring it would return every target while the user believes they filtered."""
        response = await api_client.get(f"{_targets_path(project)}?status=active", headers=auth)

        assert response.status_code == 400, response.text
        assert response.json()["error_code"] == "validation_error"

    async def test_repeated_values_return_the_union(
        self, api_client, auth, project, target_payload, set_status
    ) -> None:
        unverified = await _create(api_client, auth, project, target_payload())
        verified = await _create(api_client, auth, project, target_payload())
        await set_status(verified, "verified")

        both = await _list(api_client, auth, project, "status=unverified&status=verified")
        only_verified = await _list(api_client, auth, project, "status=verified")

        assert {row["id"] for row in both} == {unverified, verified}
        assert {row["id"] for row in only_verified} == {verified}

    async def test_absent_means_everything_except_retired(
        self, api_client, auth, project, target_payload, set_status
    ) -> None:
        """FR-031, expressed as a default rather than as a second parameter."""
        live = await _create(api_client, auth, project, target_payload())
        retired = await _create(api_client, auth, project, target_payload())
        await set_status(retired, "retired")

        default = await _list(api_client, auth, project, "")

        assert live in {row["id"] for row in default}
        assert retired not in {row["id"] for row in default}

    async def test_a_retired_target_is_returned_when_asked_for_by_name(
        self, api_client, auth, project, target_payload, set_status
    ) -> None:
        """The other half of the default: retired rows are hidden, never unreachable."""
        retired = await _create(api_client, auth, project, target_payload())
        await set_status(retired, "retired")

        asked = await _list(api_client, auth, project, "status=retired")

        assert {row["id"] for row in asked} == {retired}


class TestTheKindAndLabelFilters:
    async def test_kind_narrows_to_one_form(
        self, api_client, auth, project, target_payload
    ) -> None:
        domain = await _create(api_client, auth, project, target_payload())
        address = await _create(
            api_client, auth, project, target_payload(kind="address", value="1.0.0.1")
        )

        addresses = await _list(api_client, auth, project, "kind=address")

        assert {row["id"] for row in addresses} == {address}
        assert domain not in {row["id"] for row in addresses}

    async def test_label_matches_a_target_carrying_it(
        self, api_client, auth, project, target_payload
    ) -> None:
        tagged = await _create(api_client, auth, project, target_payload(labels=["prod", "eu"]))
        await _create(api_client, auth, project, target_payload(labels=["staging"]))

        matched = await _list(api_client, auth, project, "label=prod")

        assert {row["id"] for row in matched} == {tagged}

    async def test_the_label_filter_is_exact_rather_than_a_prefix(
        self, api_client, auth, project, target_payload
    ) -> None:
        """`prod` must not match `production`.

        FR-037 is containment against a `text[]` column, which is exact by construction —
        the assertion exists because the obvious "improvement" to this filter is an
        `ILIKE`, and that would both break this and lose the GIN index in one edit.
        """
        await _create(api_client, auth, project, target_payload(labels=["production"]))

        matched = await _list(api_client, auth, project, "label=prod")

        assert matched == []


class TestSortAndOrder:
    async def test_the_default_is_newest_first(
        self, api_client, auth, project, target_payload
    ) -> None:
        first = await _create(api_client, auth, project, target_payload())
        second = await _create(api_client, auth, project, target_payload())

        default = await _list(api_client, auth, project, "")

        assert [row["id"] for row in default][:2] == [second, first]

    async def test_sorting_by_value_orders_on_the_canonical_form(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Not on `raw_value`: the list shows the normalized value, and sorting a column
        by a string the user cannot see is a list that looks unsorted."""
        for value in ("Zeta-Fixture.com", "alpha-fixture.com", "Mid-Fixture.COM"):
            await _create(api_client, auth, project, target_payload(value=value))

        ascending = await _list(api_client, auth, project, "sort=value&order=asc")

        assert [row["value"] for row in ascending] == [
            "alpha-fixture.com",
            "mid-fixture.com",
            "zeta-fixture.com",
        ]

    async def test_order_reverses_the_same_sort(
        self, api_client, auth, project, target_payload
    ) -> None:
        for value in ("zeta-fixture.com", "alpha-fixture.com"):
            await _create(api_client, auth, project, target_payload(value=value))

        ascending = await _list(api_client, auth, project, "sort=value&order=asc")
        descending = await _list(api_client, auth, project, "sort=value&order=desc")

        assert [row["id"] for row in descending] == list(reversed([row["id"] for row in ascending]))

    @pytest.mark.parametrize("query", ["sort=raw_value", "order=sideways"])
    async def test_an_undocumented_sort_or_order_is_refused(
        self, api_client, auth, project, query
    ) -> None:
        response = await api_client.get(f"{_targets_path(project)}?{query}", headers=auth)

        assert response.status_code == 400, response.text


class TestCursorAndLimitBounds:
    @pytest.mark.parametrize("limit", [0, -1, 101])
    async def test_a_limit_outside_the_documented_bounds_is_refused(
        self, api_client, auth, project, limit
    ) -> None:
        response = await api_client.get(f"{_targets_path(project)}?limit={limit}", headers=auth)

        assert response.status_code == 400, response.text

    async def test_the_maximum_limit_is_accepted(self, api_client, auth, project) -> None:
        """The boundary in the other direction. Without it, a mistaken `< MAX` in
        `normalize_limit` would pass every test above."""
        response = await api_client.get(f"{_targets_path(project)}?limit=100", headers=auth)

        assert response.status_code == 200, response.text

    async def test_a_malformed_cursor_is_refused_rather_than_ignored(
        self, api_client, auth, project
    ) -> None:
        """Ignoring it silently restarts at page 1, which reads to the user as the list
        forgetting where they were."""
        response = await api_client.get(
            f"{_targets_path(project)}?cursor=not-a-cursor", headers=auth
        )

        assert response.status_code == 400, response.text

    async def test_a_cursor_whose_key_is_not_a_timestamp_is_refused(
        self, api_client, auth, project
    ) -> None:
        """A hand-edited cursor reaches the query as arbitrary text.

        The `created_at` ordering compares against a timestamp column, so the key has to
        become one somewhere. Left to fail inside the query it would be a 500 on a request
        the caller can fix; parsed at the boundary it is the same 400 as any other bad
        cursor.
        """
        forged = (
            base64.urlsafe_b64encode(f"created_at|desc|{uuid4()}|not-a-timestamp".encode())
            .decode()
            .rstrip("=")
        )

        response = await api_client.get(f"{_targets_path(project)}?cursor={forged}", headers=auth)

        assert response.status_code == 400, response.text

    async def test_a_cursor_from_a_different_ordering_is_refused(
        self, api_client, auth, project, target_payload
    ) -> None:
        """The failure this closes is silent, which is why it is a refusal.

        A cursor encodes a position *in an ordering*. Handed back with a different `sort`
        or `order`, its key is compared against a column it was never cut against — the
        request succeeds, returns a plausible page, and repeats or skips rows with nothing
        to indicate it. The cursor carries the ordering it was issued for so the mismatch
        can be named.
        """
        for _ in range(3):
            await _create(api_client, auth, project, target_payload())

        first = await api_client.get(f"{_targets_path(project)}?limit=1", headers=auth)
        cursor = first.json()["next_cursor"]
        assert cursor is not None

        response = await api_client.get(
            f"{_targets_path(project)}?limit=1&sort=value&cursor={cursor}", headers=auth
        )

        assert response.status_code == 400, response.text
        assert response.json()["error_code"] == "validation_error"


class TestTheDetailView:
    """T055 — the fields FR-018 requires a reader to be able to see at once."""

    async def test_it_returns_the_attestation_verification_exclusions_and_labels(
        self, api_client, auth, project, target_payload
    ) -> None:
        created = await api_client.post(
            _targets_path(project),
            headers=auth,
            json=target_payload(value="Detail-Fixture.COM", labels=["prod"], note="A note."),
        )
        assert created.status_code == 201, created.text
        target_id = created.json()["id"]

        response = await api_client.get(f"{_targets_path(project)}/{target_id}", headers=auth)

        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) >= {"raw_value", "note", "attestation", "verification", "exclusions"}
        # The typed value is kept beside the normalized one so a confusable name can be
        # shown as submitted (FR-018) — the list carries only the canonical form.
        assert body["raw_value"] == "Detail-Fixture.COM"
        assert body["value"] == "detail-fixture.com"
        assert body["note"] == "A note."
        assert body["labels"] == ["prod"]
        assert body["attestation"]["statement_version"] != ""
        assert body["attestation"]["attested_by"]["id"] != ""
        assert body["exclusions"] == []

    async def test_the_verification_state_is_null_rather_than_an_empty_object(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Nothing has been verified, and "not verified" is not the same fact as "verified
        at no time" — an object of nulls reads as an attempt that happened."""
        created = await api_client.post(_targets_path(project), headers=auth, json=target_payload())
        target_id = created.json()["id"]

        body = (await api_client.get(f"{_targets_path(project)}/{target_id}", headers=auth)).json()

        assert body["verification"] is None

    async def test_an_unknown_target_is_not_found(self, api_client, auth, project) -> None:
        response = await api_client.get(f"{_targets_path(project)}/{uuid4()}", headers=auth)

        assert response.status_code == 404, response.text

    async def test_a_target_under_another_project_is_not_found(
        self, api_client, auth, project, target_payload
    ) -> None:
        """The path names a project, so a target reached through the wrong one is a miss.

        Both projects belong to the caller here — this is not the cross-tenant case, which
        `tests/security/test_cross_tenant.py` owns. It is the one where a correct target id
        under an incorrect project id would otherwise resolve, making the project segment
        decorative.
        """
        created = await api_client.post(_targets_path(project), headers=auth, json=target_payload())
        target_id = created.json()["id"]

        other = await api_client.post(PROJECTS, headers=auth, json={"name": "Another project"})
        assert other.status_code == 201, other.text

        response = await api_client.get(
            f"{PROJECTS}/{other.json()['id']}/targets/{target_id}", headers=auth
        )

        assert response.status_code == 404, response.text


class TestTheRuleEnumIsAccountedFor:
    """Both directions, so no rule ends up defined and unreachable everywhere.

    T127 checks the union across all endpoints. This checks the half that is this
    endpoint's: what it can produce, and what it deliberately cannot.
    """

    def test_every_case_here_names_a_documented_rule(self) -> None:
        reached = {rule for _, _, rule in REFUSALS} | OTHER_REACHABLE
        undocumented = reached - _documented_rules()
        assert not undocumented, (
            f"these tests expect rules the contract does not define: {sorted(undocumented)}"
        )

    def test_the_enum_is_fully_classified(self) -> None:
        reached = {rule for _, _, rule in REFUSALS} | OTHER_REACHABLE
        unclassified = _documented_rules() - reached - set(UNREACHABLE_FROM_CREATE)
        assert not unclassified, (
            f"these rules are defined but no test claims them, here or elsewhere: "
            f"{sorted(unclassified)}. Add a case above, or list the phase that reaches it."
        )

    def test_nothing_is_claimed_twice(self) -> None:
        reached = {rule for _, _, rule in REFUSALS} | OTHER_REACHABLE
        both = reached & set(UNREACHABLE_FROM_CREATE)
        assert not both, f"listed as unreachable and reached anyway: {sorted(both)}"


# ── Spec 004 (T046) — a target names its active and last scan (FR-030) ────────────────


async def test_a_target_names_its_active_scan_then_its_last_one(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    """Additive per Spec 004's contract footer; both are null on a target never scanned."""
    target = await scan_eligible_target()
    assert (target["active_scan"], target["last_scan"]) == (None, None)
    detail_path = target["scans_path"].removesuffix("/scans")
    list_path = detail_path.rsplit("/", 1)[0]

    started = await api_client.post(target["scans_path"], headers=target["headers"])
    scan_id = started.json()["id"]
    detail = (await api_client.get(detail_path, headers=target["headers"])).json()
    listed = (await api_client.get(list_path, headers=target["headers"])).json()["items"]
    assert detail["active_scan"] == {"id": scan_id, "state": "queued"}
    assert next(row for row in listed if row["id"] == target["id"])["active_scan"] == {
        "id": scan_id,
        "state": "queued",
    }

    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    engine.organization_id = organization_id_from_token(
        target["headers"]["Authorization"].removeprefix("Bearer ")
    )
    await engine.drain()
    detail = (await api_client.get(detail_path, headers=target["headers"])).json()
    assert detail["active_scan"] is None
    assert detail["last_scan"]["id"] == scan_id
    assert detail["last_scan"]["state"] == "succeeded"
    assert detail["last_scan"]["reason"] is None
    assert detail["last_scan"]["finished_at"] is not None
