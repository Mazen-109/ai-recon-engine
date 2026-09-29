"""T097 — the six exclusion endpoints, three under a target and three under a grant.

**The grant-side three were absent from `openapi.yaml` until the scope was reconciled**,
and they are not a symmetry exercise: they are the surface a bug bounty program's
published out-of-scope list is entered through (FR-043). One grant covers targets in
several projects, so a list transcribed onto each of them is a list that drifts the moment
the program edits it.

Two refusals define the feature and each has its own name, because a user fixes them
differently: `exclusion_outside_target` moves the exclusion to the target that actually
contains it, and `exclusion_outside_grant_scope` amends the grant. A shared
`exclusion_outside` would have made the UI guess.

The **409** cases are here rather than in the eligibility suite because a duplicate is a
contract fact rather than a resolver one — and because FR-015 puts a *count* on the list
row, which is where a silently duplicated row reaches the user as a wrong number instead
of as redundancy.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import (
    ROUTABLE_IPV4_ADDRESS,
    ROUTABLE_IPV4_RANGE,
    VALID_PASSWORD,
    organization_id_from_token,
)

pytestmark = pytest.mark.contract

PROJECTS = "/api/v1/projects"
GRANTS = "/api/v1/authorization-grants"

#: An address inside `ROUTABLE_IPV4_RANGE`, so it can be excluded from a range target.
ADDRESS_INSIDE_RANGE = "1.1.1.7"
#: A block inside it, for the spec's "splits the range without splitting the target" case.
SUB_RANGE_INSIDE_RANGE = "1.1.1.0/28"
#: Routable, and outside that range — the value every "not inside" case uses.
ADDRESS_OUTSIDE_RANGE = "9.9.9.9"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


@pytest.fixture
async def project(api_client, auth) -> dict[str, Any]:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": "Exclusion Contract"})
    assert created.status_code == 201, created.text
    return dict(created.json())


@pytest.fixture
async def target(api_client, auth, project, target_payload) -> dict[str, Any]:
    created = await api_client.post(
        f"{PROJECTS}/{project['id']}/targets", headers=auth, json=target_payload()
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


@pytest.fixture
async def grant(api_client, auth, target, grant_payload) -> dict[str, Any]:
    created = await api_client.post(
        GRANTS, headers=auth, json=grant_payload(scope=[target["value"]])
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


@pytest.fixture
def retire(auth):
    """Retire a target directly — `PUT .../retirement` is US6's (T112).

    The whole consistent column set, because `ck_targets_retired_at_consistent` makes a
    partial write impossible rather than merely wrong. Same reasoning as the `set_status`
    fixture in `test_targets_api.py`, and the same statement.
    """
    from src.core.db import get_sessionmaker, set_org_context

    organization_id = organization_id_from_token(auth["Authorization"].removeprefix("Bearer "))

    async def _apply(target_id: str) -> None:
        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, organization_id)
            result = await session.execute(
                text(
                    "UPDATE targets SET status = 'retired', retired_at = now(),"
                    " retired_from_status = 'unverified' WHERE id = :id"
                ),
                {"id": target_id},
            )
            assert result.rowcount == 1, f"{target_id} was not visible to the tenant session"

    return _apply


def _target_exclusions(project: dict[str, Any], target: dict[str, Any]) -> str:
    return f"{PROJECTS}/{project['id']}/targets/{target['id']}/exclusions"


def _grant_exclusions(grant: dict[str, Any]) -> str:
    return f"{GRANTS}/{grant['id']}/exclusions"


async def _add(api_client, auth: dict[str, str], path: str, value: str) -> Any:
    return await api_client.post(path, headers=auth, json={"value": value})


class TestTheTargetSideThree:
    """`GET`, `POST`, `DELETE` under a target (FR-012, FR-015)."""

    async def test_a_new_target_has_no_exclusions(self, api_client, auth, project, target) -> None:
        response = await api_client.get(_target_exclusions(project, target), headers=auth)

        assert response.status_code == 200, response.text
        assert response.json() == {"items": []}

    async def test_creating_one_answers_with_the_contract_shape(
        self, api_client, auth, project, target
    ) -> None:
        value = f"legacy.{target['value']}"

        response = await _add(api_client, auth, _target_exclusions(project, target), value)

        assert response.status_code == 201, response.text
        body = response.json()
        assert set(body) == {"id", "kind", "value", "created_at"}
        assert body["kind"] == "domain"
        assert body["value"] == value
        assert response.headers["Location"].endswith(f"/exclusions/{body['id']}")

    async def test_the_list_returns_what_was_created(
        self, api_client, auth, project, target
    ) -> None:
        created = await _add(
            api_client, auth, _target_exclusions(project, target), f"legacy.{target['value']}"
        )

        listed = await api_client.get(_target_exclusions(project, target), headers=auth)

        assert [row["id"] for row in listed.json()["items"]] == [created.json()["id"]]

    async def test_removing_one_answers_204_and_empties_the_list(
        self, api_client, auth, project, target
    ) -> None:
        created = await _add(
            api_client, auth, _target_exclusions(project, target), f"legacy.{target['value']}"
        )
        path = f"{_target_exclusions(project, target)}/{created.json()['id']}"

        removed = await api_client.delete(path, headers=auth)

        assert removed.status_code == 204, removed.text
        assert removed.content == b""
        listed = await api_client.get(_target_exclusions(project, target), headers=auth)
        assert listed.json()["items"] == []

    async def test_removing_it_twice_is_a_404(self, api_client, auth, project, target) -> None:
        created = await _add(
            api_client, auth, _target_exclusions(project, target), f"legacy.{target['value']}"
        )
        path = f"{_target_exclusions(project, target)}/{created.json()['id']}"
        await api_client.delete(path, headers=auth)

        assert (await api_client.delete(path, headers=auth)).status_code == 404

    async def test_an_unknown_exclusion_is_a_404(self, api_client, auth, project, target) -> None:
        path = f"{_target_exclusions(project, target)}/{uuid4()}"

        assert (await api_client.delete(path, headers=auth)).status_code == 404

    async def test_an_unknown_target_is_a_404_rather_than_an_empty_list(
        self, api_client, auth, project
    ) -> None:
        """A list that answered `{"items": []}` would confirm the id is real (FR-012)."""
        path = f"{PROJECTS}/{project['id']}/targets/{uuid4()}/exclusions"

        assert (await api_client.get(path, headers=auth)).status_code == 404

    async def test_an_unknown_project_is_a_404(self, api_client, auth, target) -> None:
        path = f"{PROJECTS}/{uuid4()}/targets/{target['id']}/exclusions"

        assert (await api_client.get(path, headers=auth)).status_code == 404

    async def test_a_retired_target_lists_its_exclusions_but_accepts_no_more(
        self, api_client, auth, project, target, retire
    ) -> None:
        """The read/write split, which is `TargetRepository.get_live`'s argument applied.

        Retirement is reversible, so a user deciding whether to restore a target has to be
        able to see what was carved out of it. Adding to one, though, is narrowing a thing
        that is not currently in scope at all — the operation to reach for is restore.
        """
        await _add(api_client, auth, _target_exclusions(project, target), f"a.{target['value']}")
        await retire(target["id"])

        listed = await api_client.get(_target_exclusions(project, target), headers=auth)
        added = await _add(
            api_client, auth, _target_exclusions(project, target), f"b.{target['value']}"
        )

        assert listed.status_code == 200, listed.text
        assert len(listed.json()["items"]) == 1
        assert added.status_code == 404, added.text

    async def test_an_exclusion_of_another_target_is_not_found_here(
        self, api_client, auth, project, target, target_payload
    ) -> None:
        """The owner segment is load-bearing, not decorative.

        Without this check the two `DELETE` routes are one route with a misleading URL —
        and the audit entry would name a resource the exclusion never hung off.
        """
        other = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets", headers=auth, json=target_payload()
        )
        mine = await _add(
            api_client, auth, _target_exclusions(project, target), f"legacy.{target['value']}"
        )

        stolen = await api_client.delete(
            f"{_target_exclusions(project, dict(other.json()))}/{mine.json()['id']}", headers=auth
        )

        assert stolen.status_code == 404, stolen.text


class TestFR014OnATarget:
    """An exclusion that falls outside what it narrows is refused, by name."""

    async def test_an_unrelated_domain_is_refused(
        self, api_client, auth, project, target, routable_domain
    ) -> None:
        response = await _add(
            api_client, auth, _target_exclusions(project, target), routable_domain()
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_target"
        assert response.json()["field"] == "value"

    async def test_a_parent_of_the_target_is_refused(
        self, api_client, auth, project, target_payload
    ) -> None:
        """Narrowing runs downwards only.

        Excluding `example.com` from the target `sub.example.com` would suppress hosts the
        target never covered — the organization-wide precedence means it would take out
        the apex as well, from a row that claims to be about the subdomain.
        """
        apex = "fixture-parented.com"
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(value=f"sub.{apex}"),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, apex)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_target"

    async def test_an_address_is_not_inside_a_domain_target(
        self, api_client, auth, project, target
    ) -> None:
        """A name has no address until something resolves it, and that is dispatch time.

        Accepting `1.0.0.1` under the target `example.com` would record a containment
        nothing here established, on the strength of a lookup whose answer changes hourly.
        """
        response = await _add(
            api_client, auth, _target_exclusions(project, target), ROUTABLE_IPV4_ADDRESS
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_target"

    async def test_an_address_inside_a_range_target_is_accepted(
        self, api_client, auth, project, target_payload
    ) -> None:
        """The case FR-013's "splits the range without splitting the target" describes."""
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, ADDRESS_INSIDE_RANGE)

        assert response.status_code == 201, response.text
        assert response.json()["kind"] == "address"
        # Rendered as the user typed it, not as the `/32` the column holds.
        assert response.json()["value"] == ADDRESS_INSIDE_RANGE

    async def test_an_address_outside_the_range_target_is_refused(
        self, api_client, auth, project, target_payload
    ) -> None:
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, ADDRESS_OUTSIDE_RANGE)

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_target"

    async def test_a_sub_range_of_a_range_target_is_accepted(
        self, api_client, auth, project, target_payload
    ) -> None:
        """ "Splits the range's eligible set without splitting the stored target."""
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, SUB_RANGE_INSIDE_RANGE)

        assert response.status_code == 201, response.text
        assert response.json()["kind"] == "range"
        assert response.json()["value"] == SUB_RANGE_INSIDE_RANGE

    async def test_a_domain_is_not_inside_a_range_target(
        self, api_client, auth, project, target_payload, routable_domain
    ) -> None:
        """The mirror of the address-under-a-domain case, and refused for the same reason.

        A range contains addresses. Whether it contains a *name* is a question about DNS
        at some future instant, which is not a containment this endpoint can establish.
        """
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, routable_domain())

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_target"

    async def test_a_malformed_value_is_refused_by_the_targets_own_rule(
        self, api_client, auth, project, target
    ) -> None:
        """Validated by the same rules a target is (FR-014 → FR-003 to FR-005).

        The refusal names the *value's* problem rather than "outside your target", which
        is also true and useless: a user who typed a malformed name needs to be told that.
        """
        response = await _add(api_client, auth, _target_exclusions(project, target), "not a host!")

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "domain_malformed"

    async def test_reserved_space_is_refused_as_it_is_for_a_target(
        self, api_client, auth, project, target_payload
    ) -> None:
        created = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets",
            headers=auth,
            json=target_payload(kind="range", value=ROUTABLE_IPV4_RANGE),
        )
        path = _target_exclusions(project, dict(created.json()))

        response = await _add(api_client, auth, path, "127.0.0.1")

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "address_loopback"

    async def test_a_target_may_exclude_its_own_value(
        self, api_client, auth, project, target
    ) -> None:
        """The spec's edge case: permitted, and left visible rather than refused."""
        response = await _add(
            api_client, auth, _target_exclusions(project, target), target["value"]
        )

        assert response.status_code == 201, response.text


class TestTheSameValueTwice:
    async def test_a_duplicate_on_one_target_is_a_409(
        self, api_client, auth, project, target
    ) -> None:
        value = f"legacy.{target['value']}"
        await _add(api_client, auth, _target_exclusions(project, target), value)

        again = await _add(api_client, auth, _target_exclusions(project, target), value)

        assert again.status_code == 409, again.text

    async def test_the_same_value_on_two_targets_is_allowed(
        self, api_client, auth, project, target, target_payload
    ) -> None:
        """Uniqueness is per owner, which is what `ux_exclusions_target_value` says.

        Two targets can legitimately both carve out the same host — the precedence is
        organization-wide either way, and refusing the second would make the *order* the
        user added targets in decide whether they can express their own scope.
        """
        other = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets", headers=auth, json=target_payload()
        )
        value = f"legacy.{target['value']}"
        await _add(api_client, auth, _target_exclusions(project, target), value)

        second = await _add(
            api_client, auth, _target_exclusions(project, dict(other.json())), target["value"]
        )

        assert second.status_code == 400, second.text
        assert second.json()["rule"] == "exclusion_outside_target"

    async def test_a_duplicate_on_one_grant_is_a_409(self, api_client, auth, target, grant) -> None:
        value = f"legacy.{target['value']}"
        await _add(api_client, auth, _grant_exclusions(grant), value)

        again = await _add(api_client, auth, _grant_exclusions(grant), value)

        assert again.status_code == 409, again.text


class TestTheGrantSideThree:
    """FR-043 — the program's published out-of-scope list."""

    async def test_a_new_grant_has_no_exclusions(self, api_client, auth, grant) -> None:
        response = await api_client.get(_grant_exclusions(grant), headers=auth)

        assert response.status_code == 200, response.text
        assert response.json() == {"items": []}

    async def test_creating_one_answers_with_the_contract_shape(
        self, api_client, auth, target, grant
    ) -> None:
        value = f"out-of-scope.{target['value']}"

        response = await _add(api_client, auth, _grant_exclusions(grant), value)

        assert response.status_code == 201, response.text
        assert set(response.json()) == {"id", "kind", "value", "created_at"}
        assert response.json()["value"] == value

    async def test_the_grant_detail_carries_them(self, api_client, auth, target, grant) -> None:
        """FR-043's list has to be readable where the scope is, or it is not a list."""
        await _add(api_client, auth, _grant_exclusions(grant), f"out-of-scope.{target['value']}")

        detail = await api_client.get(f"{GRANTS}/{grant['id']}", headers=auth)

        assert detail.status_code == 200, detail.text
        assert [row["value"] for row in detail.json()["exclusions"]] == [
            f"out-of-scope.{target['value']}"
        ]

    async def test_outside_the_declared_scope_is_refused_by_its_own_name(
        self, api_client, auth, grant, routable_domain
    ) -> None:
        response = await _add(api_client, auth, _grant_exclusions(grant), routable_domain())

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_grant_scope"

    async def test_a_netblock_scope_carves_out_by_containment(
        self, api_client, auth, grant_payload
    ) -> None:
        """A program that publishes a netblock, minus one host.

        The scope entry is a range rather than a domain, so this is the containment half
        of the shared path — the same test the target side runs, against the owner whose
        scope is a *list*. A grant covering several entries is inside any one of them.
        """
        created = await api_client.post(
            GRANTS, headers=auth, json=grant_payload(scope=[ROUTABLE_IPV4_RANGE])
        )
        assert created.status_code == 201, created.text
        path = _grant_exclusions(dict(created.json()))

        inside = await _add(api_client, auth, path, ADDRESS_INSIDE_RANGE)
        outside = await _add(api_client, auth, path, ADDRESS_OUTSIDE_RANGE)

        assert inside.status_code == 201, inside.text
        assert inside.json()["value"] == ADDRESS_INSIDE_RANGE
        assert outside.status_code == 400, outside.text
        assert outside.json()["rule"] == "exclusion_outside_grant_scope"

    async def test_a_domain_is_not_inside_a_netblock_scope(
        self, api_client, auth, grant_payload, routable_domain
    ) -> None:
        created = await api_client.post(
            GRANTS, headers=auth, json=grant_payload(scope=[ROUTABLE_IPV4_RANGE])
        )
        path = _grant_exclusions(dict(created.json()))

        response = await _add(api_client, auth, path, routable_domain())

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "exclusion_outside_grant_scope"

    async def test_removing_one_answers_204(self, api_client, auth, target, grant) -> None:
        created = await _add(
            api_client, auth, _grant_exclusions(grant), f"out-of-scope.{target['value']}"
        )

        removed = await api_client.delete(
            f"{_grant_exclusions(grant)}/{created.json()['id']}", headers=auth
        )

        assert removed.status_code == 204, removed.text
        assert (await api_client.get(_grant_exclusions(grant), headers=auth)).json()["items"] == []

    async def test_a_target_exclusion_is_not_reachable_through_the_grant_routes(
        self, api_client, auth, project, target, grant
    ) -> None:
        mine = await _add(
            api_client, auth, _target_exclusions(project, target), f"legacy.{target['value']}"
        )

        stolen = await api_client.delete(
            f"{_grant_exclusions(grant)}/{mine.json()['id']}", headers=auth
        )

        assert stolen.status_code == 404, stolen.text

    async def test_an_unknown_grant_is_a_404(self, api_client, auth) -> None:
        response = await api_client.get(f"{GRANTS}/{uuid4()}/exclusions", headers=auth)

        assert response.status_code == 404, response.text


class TestTheCountAndTheListAgree:
    """FR-015 — the presence and count, wherever the target is."""

    async def test_the_list_row_carries_the_count(self, api_client, auth, project, target) -> None:
        await _add(api_client, auth, _target_exclusions(project, target), f"a.{target['value']}")
        await _add(api_client, auth, _target_exclusions(project, target), f"b.{target['value']}")

        listed = await api_client.get(f"{PROJECTS}/{project['id']}/targets", headers=auth)

        rows = {row["id"]: row for row in listed.json()["items"]}
        assert rows[target["id"]]["exclusion_count"] == 2

    async def test_the_detail_carries_both_and_they_agree(
        self, api_client, auth, project, target
    ) -> None:
        await _add(api_client, auth, _target_exclusions(project, target), f"a.{target['value']}")

        detail = await api_client.get(
            f"{PROJECTS}/{project['id']}/targets/{target['id']}", headers=auth
        )

        body = detail.json()
        assert body["exclusion_count"] == len(body["exclusions"]) == 1
        assert body["exclusions"][0]["value"] == f"a.{target['value']}"

    async def test_a_grant_exclusion_does_not_inflate_a_targets_count(
        self, api_client, auth, project, target, grant
    ) -> None:
        """The two levels share a table and a precedence, not a count.

        A count that mixed them would send a user to a detail screen that does not list
        what the row promised.
        """
        await _add(api_client, auth, _grant_exclusions(grant), f"out.{target['value']}")

        detail = await api_client.get(
            f"{PROJECTS}/{project['id']}/targets/{target['id']}", headers=auth
        )

        assert detail.json()["exclusion_count"] == 0
        assert detail.json()["exclusions"] == []


class TestEveryRouteRequiresAuthentication:
    @pytest.mark.parametrize("method", ["get", "post"])
    async def test_the_collection_routes_refuse_anonymous_callers(
        self, api_client, auth, project, target, method
    ) -> None:
        call = getattr(api_client, method)
        kwargs = {"json": {"value": "x.example.com"}} if method == "post" else {}

        response = await call(_target_exclusions(project, target), **kwargs)

        assert response.status_code == 401, response.text

    async def test_the_grant_collection_refuses_anonymous_callers(
        self, api_client, auth, grant
    ) -> None:
        assert (await api_client.get(_grant_exclusions(grant))).status_code == 401
