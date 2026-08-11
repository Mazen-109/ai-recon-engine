"""T031, T033 — the create-target contract, and every rule it can reach by name.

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
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.conftest import VALID_PASSWORD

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
    "verification_not_applicable": "T072 (US3)",
    "challenge_already_live": "T068 (US3)",
    "version_conflict": "T106 (US6)",
    "grant_evidence_missing": "T077 (US4)",
    "grant_scope_empty": "T077 (US4)",
    "grant_expiry_missing": "T077 (US4)",
    "grant_window_invalid": "T077 (US4)",
    "grant_expired": "T089 (US4)",
    "grant_revoked": "T089 (US4)",
    "outside_grant_scope": "T078 (US4)",
    "no_authorization_basis": "T035 — the resolver's answer, not a request's",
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
