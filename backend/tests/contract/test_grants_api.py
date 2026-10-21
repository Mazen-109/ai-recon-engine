"""T077, T082 — the grant endpoints' contract, and the three refusals that define a grant.

**The first class in this file is the point of the whole phase.** A grant that can be
recorded without a scope, without an evidence artifact, or without an expiry is an
attestation with extra fields — which is precisely what constitution v1.1.0 amended the
product *away* from. FR-040, FR-041 and FR-042 are NON-NEGOTIABLE in the spec, and each
one has its own named rule here rather than a shared `validation_error`, because a user
told "invalid" has to guess which of the three fields they left out.

`grant_scope_entry_in_reserved_space` is the fourth assertion in that family and the one
that is easiest to get wrong. Scope entries go through `validate_target` — the *same*
function `POST /targets` calls — so a published program scope naming `127.0.0.1` is
refused by the rule that refuses it as a target. Written the plausible way, with a
lighter validator on the scope path, a tenant could declare the loopback in scope and
then attach a target to it: the denylist is a property of the address, not of the basis.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from tests.conftest import ROUTABLE_IPV4_ADDRESS, ROUTABLE_IPV4_RANGE, VALID_PASSWORD

pytestmark = pytest.mark.contract

GRANTS = "/api/v1/authorization-grants"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


async def _record(api_client, auth: dict[str, str], payload: Any) -> dict[str, Any]:
    created = await api_client.post(GRANTS, headers=auth, json=payload)
    assert created.status_code == 201, created.text
    return dict(created.json())


class TestTheThreeFieldsThatMakeAGrantAGrant:
    """FR-040, FR-041, FR-042 — NON-NEGOTIABLE, each refused by its own name."""

    async def test_a_grant_without_evidence_is_refused_by_name(
        self, api_client, auth, grant_payload
    ) -> None:
        payload = grant_payload()
        payload.pop("evidence")

        response = await api_client.post(GRANTS, headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_evidence_missing"

    async def test_evidence_satisfied_by_whitespace_is_still_missing(
        self, api_client, auth, grant_payload
    ) -> None:
        """A tab is not an artifact.

        `ck_grants_evidence_present` trims `space, tab, CR, LF` explicitly, because
        single-argument `btrim` trims spaces only — so the obvious spelling of that
        constraint admits an invisible character as a satisfied required field. The
        service strips the same set, and this is the assertion that keeps the two
        agreeing: a value refused by the constraint must be refused *here*, with a
        sentence, rather than arriving as a 500 from the database.
        """
        payload = grant_payload(evidence={"kind": "url", "ref": "\t \r\n"})

        response = await api_client.post(GRANTS, headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_evidence_missing"

    async def test_a_grant_without_scope_is_refused_by_name(
        self, api_client, auth, grant_payload
    ) -> None:
        """The scope *statement* is not a scope. FR-042 cannot be enforced against prose."""
        payload = grant_payload(scope=[], scope_statement="Everything at acme, obviously.")

        response = await api_client.post(GRANTS, headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_scope_empty"

    async def test_a_grant_without_an_expiry_is_refused_by_name(
        self, api_client, auth, grant_payload
    ) -> None:
        payload = grant_payload()
        payload.pop("expires_at")

        response = await api_client.post(GRANTS, headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_expiry_missing"

    async def test_a_window_that_closes_as_it_opens_is_refused(
        self, api_client, auth, grant_payload
    ) -> None:
        """`ck_grants_window_ordered` uses `>` and not `>=`, and so does this.

        A grant whose expiry equals its start authorizes nothing and still reads as
        authority to anyone comparing timestamps with the wrong operator later.
        """
        moment = datetime.now(UTC).isoformat()
        payload = grant_payload(effective_from=moment, expires_at=moment)

        response = await api_client.post(GRANTS, headers=auth, json=payload)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_window_invalid"

    async def test_all_three_present_is_recorded(self, api_client, auth, grant_payload) -> None:
        """The control. Without it, an endpoint that refuses everything passes the four above."""
        grant = await _record(api_client, auth, grant_payload())

        assert grant["state"] == "live"
        assert grant["scope_count"] == 2
        assert grant["attached_target_count"] == 0
        assert grant["revoked_at"] is None


class TestScopeEntriesAreValidatedAsTargetsAre:
    """T082, FR-039 — the denylist applies regardless of basis."""

    @pytest.mark.parametrize(
        ("value", "rule"),
        [
            ("127.0.0.1", "address_loopback"),
            ("192.168.1.1", "address_private"),
            ("10.0.0.0/8", "address_private"),
            ("100.64.0.1", "address_cgnat"),
            ("224.0.0.1", "address_multicast"),
            ("203.0.113.9", "address_documentation"),
            ("203.0.112.0/23", "range_overlaps_reserved"),
            ("co.uk", "domain_public_suffix"),
            ("localhost", "domain_single_label"),
            ("test.local", "domain_reserved_use"),
        ],
    )
    async def test_a_scope_entry_in_reserved_space_is_refused(
        self, api_client, auth, grant_payload, value: str, rule: str
    ) -> None:
        """**A published scope cannot unlock reserved space.**

        This is the assertion that would pass vacuously against a scope path with its own
        lighter validation, which is why it names the rule rather than only the status:
        `grant_scope_empty` for a list of one refused entry would be a 400 arrived at for
        entirely the wrong reason.
        """
        response = await api_client.post(GRANTS, headers=auth, json=grant_payload(scope=[value]))

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == rule

    @pytest.mark.parametrize("method", ["record", "amend"])
    async def test_a_refusal_names_the_entry_it_is_about(
        self, api_client, auth, grant_payload, routable_domain, method: str
    ) -> None:
        """Open item, closed 2026-10-21: a forty-line scope refused with the private-use
        sentence alone left the user to find the line. The refusal now carries the entry,
        as typed, as `entry`, and its sentence begins with it."""
        scope = [routable_domain(), routable_domain(), "  10.0.0.0/24  ", routable_domain()]
        if method == "record":
            response = await api_client.post(
                GRANTS, headers=auth, json=grant_payload(scope=scope)
            )
        else:
            grant = await _record(api_client, auth, grant_payload())
            response = await api_client.request(
                "PATCH", f"{GRANTS}/{grant['id']}", headers=auth, json={"scope": scope}
            )

        assert response.status_code == 400, response.text
        body = response.json()
        assert body["rule"] == "address_private"
        assert body["field"] == "scope"
        assert body["entry"] == "10.0.0.0/24", "the entry, trimmed, exactly as typed"
        assert body["detail"].startswith("Scope entry “10.0.0.0/24”: "), body["detail"]

    async def test_a_refused_entry_leaves_no_grant_behind(
        self, api_client, auth, grant_payload
    ) -> None:
        """The scope and the grant share one transaction.

        Witnessed through the list rather than by reading the code: a grant written before
        its scope was validated would be visible here, holding whichever entries happened
        to pass.
        """
        payload = grant_payload(name="Half-written", scope=["acme-fixture.com", "127.0.0.1"])
        refused = await api_client.post(GRANTS, headers=auth, json=payload)
        assert refused.status_code == 400

        listed = await api_client.get(f"{GRANTS}?state=all", headers=auth)
        assert listed.status_code == 200, listed.text
        assert [g for g in listed.json()["items"] if g["name"] == "Half-written"] == []

    async def test_the_kind_of_each_entry_is_inferred_and_reported(
        self, api_client, auth, grant_payload, routable_domain
    ) -> None:
        """A scope is pasted out of a program page, so the kind is read from the shape.

        `POST /targets` asks for the kind and refuses to guess, because there the kind
        decides the column, the CHECK and the uniqueness scope. Here the shapes are
        unambiguous and a form demanding a kind per line is one nobody fills in correctly.
        Every entry still goes through the same validator either way.
        """
        domain = routable_domain()
        grant = await _record(
            api_client,
            auth,
            grant_payload(scope=[domain, ROUTABLE_IPV4_ADDRESS, ROUTABLE_IPV4_RANGE]),
        )

        detail = await api_client.get(f"{GRANTS}/{grant['id']}", headers=auth)
        assert detail.status_code == 200, detail.text
        by_value = {entry["value"]: entry["kind"] for entry in detail.json()["scope"]}

        assert by_value == {
            domain: "domain",
            # Rendered back as the user typed it, not as the `/32` it is stored as.
            ROUTABLE_IPV4_ADDRESS: "address",
            ROUTABLE_IPV4_RANGE: "range",
        }


class TestStateIsDerivedRatherThanStored:
    async def test_a_window_already_closed_reports_expired(
        self, api_client, auth, grant_payload
    ) -> None:
        past = datetime.now(UTC) - timedelta(days=10)
        grant = await _record(
            api_client,
            auth,
            grant_payload(
                effective_from=past.isoformat(),
                expires_at=(past + timedelta(days=1)).isoformat(),
            ),
        )

        assert grant["state"] == "expired"
        assert grant["revoked_at"] is None

    async def test_revocation_outranks_the_window(self, api_client, auth, grant_payload) -> None:
        """A grant revoked inside its window reports `revoked`, never `live`.

        The order is the answer rather than a tidy-up: "it ran its course" and "it was
        pulled" are different facts and are fixed by different conversations.
        """
        grant = await _record(api_client, auth, grant_payload())

        revoked = await api_client.request("DELETE", f"{GRANTS}/{grant['id']}", headers=auth)

        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["state"] == "revoked"
        assert revoked.json()["revoked_at"] is not None

    async def test_revoking_twice_does_not_move_the_timestamp(
        self, api_client, auth, grant_payload
    ) -> None:
        """The moment authorization was withdrawn is a fact about the first call."""
        grant = await _record(api_client, auth, grant_payload())

        first = await api_client.request("DELETE", f"{GRANTS}/{grant['id']}", headers=auth)
        second = await api_client.request("DELETE", f"{GRANTS}/{grant['id']}", headers=auth)

        assert first.status_code == second.status_code == 200
        assert first.json()["revoked_at"] == second.json()["revoked_at"]

    async def test_the_list_filters_on_derived_state(self, api_client, auth, grant_payload) -> None:
        past = datetime.now(UTC) - timedelta(days=10)
        live = await _record(api_client, auth, grant_payload(name="Live program"))
        expired = await _record(
            api_client,
            auth,
            grant_payload(
                name="Finished engagement",
                effective_from=past.isoformat(),
                expires_at=(past + timedelta(days=1)).isoformat(),
            ),
        )
        revoked = await _record(api_client, auth, grant_payload(name="Withdrawn"))
        await api_client.request("DELETE", f"{GRANTS}/{revoked['id']}", headers=auth)

        async def _ids(state: str) -> set[str]:
            response = await api_client.get(f"{GRANTS}?state={state}", headers=auth)
            assert response.status_code == 200, response.text
            return {item["id"] for item in response.json()["items"]}

        assert await _ids("live") == {live["id"]}
        assert await _ids("expired") == {expired["id"]}
        assert await _ids("revoked") == {revoked["id"]}
        assert await _ids("all") == {live["id"], expired["id"], revoked["id"]}

    async def test_the_default_list_is_live_only(self, api_client, auth, grant_payload) -> None:
        live = await _record(api_client, auth, grant_payload(name="Current"))
        revoked = await _record(api_client, auth, grant_payload(name="Gone"))
        await api_client.request("DELETE", f"{GRANTS}/{revoked['id']}", headers=auth)

        response = await api_client.get(GRANTS, headers=auth)

        assert response.status_code == 200, response.text
        assert {item["id"] for item in response.json()["items"]} == {live["id"]}


class TestAmendment:
    async def test_narrowing_the_scope_replaces_it_wholesale(
        self, api_client, auth, grant_payload, routable_domain
    ) -> None:
        kept = routable_domain()
        grant = await _record(
            api_client, auth, grant_payload(scope=[kept, routable_domain(), ROUTABLE_IPV4_RANGE])
        )

        amended = await api_client.request(
            "PATCH", f"{GRANTS}/{grant['id']}", headers=auth, json={"scope": [kept]}
        )

        assert amended.status_code == 200, amended.text
        assert [entry["value"] for entry in amended.json()["scope"]] == [kept]
        assert amended.json()["scope_count"] == 1

    async def test_an_amendment_reports_orphans_even_when_there_are_none(
        self, api_client, auth, grant_payload
    ) -> None:
        """Present and empty, never absent.

        A client cannot tell a missing key from "nothing was orphaned", and the field's
        whole purpose is to be read after a scope change — a UI treating absence as
        safety would stay silent on exactly the request that needed to speak.
        """
        grant = await _record(api_client, auth, grant_payload())

        amended = await api_client.request(
            "PATCH", f"{GRANTS}/{grant['id']}", headers=auth, json={"name": "Renamed"}
        )

        assert amended.status_code == 200, amended.text
        assert amended.json()["orphaned_target_ids"] == []
        assert amended.json()["name"] == "Renamed"

    async def test_an_amended_scope_is_validated_the_same_way(
        self, api_client, auth, grant_payload
    ) -> None:
        """Otherwise the amendment path is the way around FR-039."""
        grant = await _record(api_client, auth, grant_payload())

        amended = await api_client.request(
            "PATCH", f"{GRANTS}/{grant['id']}", headers=auth, json={"scope": ["127.0.0.1"]}
        )

        assert amended.status_code == 400, amended.text
        assert amended.json()["rule"] == "address_loopback"

    async def test_an_amended_expiry_still_has_to_be_after_the_start(
        self, api_client, auth, grant_payload
    ) -> None:
        grant = await _record(api_client, auth, grant_payload())

        amended = await api_client.request(
            "PATCH",
            f"{GRANTS}/{grant['id']}",
            headers=auth,
            json={"expires_at": (datetime.now(UTC) - timedelta(days=365)).isoformat()},
        )

        assert amended.status_code == 400, amended.text
        assert amended.json()["rule"] == "grant_window_invalid"


class TestUnknownGrantsAreNotFound:
    async def test_reading_a_grant_that_does_not_exist(self, api_client, auth) -> None:
        response = await api_client.get(f"{GRANTS}/{uuid4()}", headers=auth)
        assert response.status_code == 404

    async def test_revoking_a_grant_that_does_not_exist(self, api_client, auth) -> None:
        response = await api_client.request("DELETE", f"{GRANTS}/{uuid4()}", headers=auth)
        assert response.status_code == 404


class TestAttachRefusals:
    """T127 — the three refusals `PUT .../authorization` documents, at the endpoint.

    All three were raised by `services/targets/grants.py` from Phase 6 and asserted only in
    integration tests, so no contract test had ever seen one come back from the endpoint
    the contract documents them on. `grant_revoked` and `grant_expired` put the target
    inside the grant's scope, so the only thing refusing it is the grant's state;
    `outside_grant_scope` is the converse.
    """

    async def _attach(self, api_client, auth, target_payload, domain: str, grant_id: str) -> Any:
        project = await api_client.post("/api/v1/projects", headers=auth, json={"name": "Attach"})
        targets = f"/api/v1/projects/{project.json()['id']}/targets"
        target = await api_client.post(targets, headers=auth, json=target_payload(value=domain))
        assert target.status_code == 201, target.text
        return await api_client.put(
            f"{targets}/{target.json()['id']}/authorization",
            headers={**auth, "If-Match": str(target.json()["version"])},
            json={"grant_id": grant_id},
        )

    async def test_a_revoked_grant_is_refused_as_revoked(
        self, api_client, auth, grant_payload, target_payload, routable_domain
    ) -> None:
        domain = routable_domain()
        grant = await _record(api_client, auth, grant_payload(scope=[domain]))
        await api_client.request("DELETE", f"{GRANTS}/{grant['id']}", headers=auth)

        response = await self._attach(api_client, auth, target_payload, domain, grant["id"])

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_revoked"

    async def test_an_expired_grant_is_refused_as_expired(
        self, api_client, auth, grant_payload, target_payload, routable_domain
    ) -> None:
        domain = routable_domain()
        past = datetime.now(UTC) - timedelta(days=10)
        grant = await _record(
            api_client,
            auth,
            grant_payload(
                scope=[domain],
                effective_from=past.isoformat(),
                expires_at=(past + timedelta(days=1)).isoformat(),
            ),
        )

        response = await self._attach(api_client, auth, target_payload, domain, grant["id"])

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "grant_expired"

    async def test_a_target_outside_the_declared_scope_is_refused(
        self, api_client, auth, grant_payload, target_payload, routable_domain
    ) -> None:
        grant = await _record(api_client, auth, grant_payload(scope=[routable_domain()]))

        response = await self._attach(
            api_client, auth, target_payload, routable_domain(), grant["id"]
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "outside_grant_scope"
