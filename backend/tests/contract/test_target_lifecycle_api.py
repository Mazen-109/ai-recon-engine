"""T106 — the four mutation routes, and the precondition all four share (FR-034, R10).

Split from `test_targets_api.py` for the reason `test_exclusions_api.py` was: that file is
the contract of *creating and reading* a target and the rule table that goes with it, and
these are four operations with one cross-cutting property of their own. The property is
the precondition, so it is tested once per route rather than once: a guard honoured on
three routes out of four is worse than none, because a client that saw a `428` anywhere
would reasonably conclude the whole resource is guarded.

**The `409` and the `428` are different facts and the split is the whole of R10.** An
absent `If-Match` is a client that never read the row — it cannot have seen the state it
is overwriting, and no version it could send would make its request safe. A stale one is a
client that read *a* state and lost the race. The first is fixed by sending the header, the
second by re-reading and deciding again, and a single status for both would tell a UI to do
one of those when it needed the other.

`If-Match: *` is refused rather than honoured, and that is a deliberate departure from
RFC 9110, where `*` means "if the resource exists at all". Accepting it here would hand
every client a documented way to opt out of FR-034 — the requirement is that concurrent
modification be *detected*, and a wildcard precondition detects nothing.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.conftest import (
    ROUTABLE_IPV4_ADDRESS,
    VALID_PASSWORD,
    organization_id_from_token,
)

pytestmark = pytest.mark.contract

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


@pytest.fixture
async def project(api_client, auth) -> dict[str, Any]:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": "Lifecycle Contract"})
    assert created.status_code == 201, created.text
    return dict(created.json())


@pytest.fixture
async def target(api_client, auth, project, target_payload) -> dict[str, Any]:
    created = await api_client.post(
        f"{PROJECTS}/{project['id']}/targets", headers=auth, json=target_payload()
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def _path(project: dict[str, Any], target: dict[str, Any]) -> str:
    return f"{PROJECTS}/{project['id']}/targets/{target['id']}"


def _guarded(auth: dict[str, str], version: Any) -> dict[str, str]:
    return {**auth, "If-Match": str(version)}


#: Every operation the precondition guards, as `(method, path suffix, body)`. Parametrized
#: rather than looped so a route that stops enforcing it is named by the failing test id
#: instead of hiding inside one assertion over four.
GUARDED: tuple[tuple[str, str, dict[str, Any] | None], ...] = (
    ("PATCH", "", {"labels": ["edited"]}),
    ("DELETE", "", None),
    ("PUT", "/retirement", None),
    ("DELETE", "/retirement", None),
)


@pytest.mark.parametrize(("method", "suffix", "body"), GUARDED, ids=lambda v: str(v))
class TestThePreconditionGuardsEveryMutation:
    async def test_an_absent_if_match_is_428(
        self, api_client, auth, project, target, method, suffix, body
    ) -> None:
        """428 rather than 400: the request is well-formed and simply not conditional.

        RFC 9110 reserves this status for exactly the case where a server requires the
        request to carry a precondition, and it is the only answer that tells a client
        *what to add* rather than that something about its body was wrong.
        """
        response = await api_client.request(
            method, f"{_path(project, target)}{suffix}", headers=auth, json=body
        )

        assert response.status_code == 428, response.text
        assert response.json()["error_code"] == "precondition_required"

    async def test_a_stale_if_match_is_409_version_conflict(
        self, api_client, auth, project, target, method, suffix, body
    ) -> None:
        """The version the client holds is real and no longer current.

        `version + 1` is used rather than `0` because a value that could never have been
        issued would also be caught by a comparison that got the direction wrong. A
        version one step ahead is the state a *later* read would return, so only a genuine
        equality test refuses it.
        """
        response = await api_client.request(
            method,
            f"{_path(project, target)}{suffix}",
            headers=_guarded(auth, target["version"] + 1),
            json=body,
        )

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "version_conflict"

    async def test_a_wildcard_if_match_is_refused(
        self, api_client, auth, project, target, method, suffix, body
    ) -> None:
        """`*` would be an opt-out of FR-034 that every client could read about."""
        response = await api_client.request(
            method,
            f"{_path(project, target)}{suffix}",
            headers={**auth, "If-Match": "*"},
            json=body,
        )

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "version_conflict"

    async def test_an_unparseable_if_match_is_refused_rather_than_ignored(
        self, api_client, auth, project, target, method, suffix, body
    ) -> None:
        """Ignoring it would make a typo in the header a silent last-write-wins."""
        response = await api_client.request(
            method,
            f"{_path(project, target)}{suffix}",
            headers={**auth, "If-Match": "not-a-version"},
            json=body,
        )

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "version_conflict"

    async def test_a_quoted_version_is_accepted(
        self, api_client, auth, project, target, method, suffix, body
    ) -> None:
        """`If-Match` is an entity-tag field, and entity-tags are quoted.

        A client built against the HTTP spec rather than against this contract will send
        `"3"`, and refusing it would be refusing the correct spelling. The quotes are
        stripped; the value inside still has to be the current version.
        """
        response = await api_client.request(
            method,
            f"{_path(project, target)}{suffix}",
            headers={**auth, "If-Match": f'"{target["version"]}"'},
            json=body,
        )

        assert response.status_code != 409, response.text
        assert response.status_code != 428, response.text


class TestEditing:
    """FR-030 — the same validation and duplicate rules as creation, plus FR-025."""

    async def test_a_successful_edit_increments_the_version(
        self, api_client, auth, project, target
    ) -> None:
        """The precondition is only as good as the thing it compares against.

        An edit that left `version` alone would make every subsequent `If-Match` pass, so
        the header would be enforced and enforce nothing — the failure mode R10 exists to
        rule out, arrived at from the other side.
        """
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"note": "Edited."},
        )

        assert response.status_code == 200, response.text
        assert response.json()["version"] == target["version"] + 1
        assert response.json()["note"] == "Edited."

    async def test_the_same_precondition_cannot_be_used_twice(
        self, api_client, auth, project, target
    ) -> None:
        """The property the increment exists for, asserted as a sequence rather than a
        field: replaying a request that succeeded must not succeed again."""
        first = await api_client.patch(
            _path(project, target), headers=_guarded(auth, target["version"]), json={"note": "One."}
        )
        assert first.status_code == 200, first.text

        replay = await api_client.patch(
            _path(project, target), headers=_guarded(auth, target["version"]), json={"note": "Two."}
        )

        assert replay.status_code == 409, replay.text
        assert replay.json()["rule"] == "version_conflict"

    async def test_the_detail_response_carries_the_attestation(
        self, api_client, auth, project, target
    ) -> None:
        """`TargetDetail`, not `Target` — the contract's response for this route.

        The claim is what makes the row legitimate, and an edit is the moment a reader is
        most likely to want it: the value on screen may no longer be the value that was
        attested to.
        """
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"labels": ["prod", "external"]},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["labels"] == ["prod", "external"]
        assert body["attestation"]["statement_version"] != ""
        assert set(body) >= {"raw_value", "note", "attestation", "verification", "exclusions"}

    async def test_a_new_value_is_normalized_like_a_created_one(
        self, api_client, auth, project, target
    ) -> None:
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"value": "Edited-Fixture.COM."},
        )

        assert response.status_code == 200, response.text
        assert response.json()["value"] == "edited-fixture.com"
        assert response.json()["raw_value"] == "Edited-Fixture.COM."

    @pytest.mark.parametrize(
        ("value", "rule"),
        [
            ("not a domain!", "domain_malformed"),
            ("localhost", "domain_single_label"),
            ("co.uk", "domain_public_suffix"),
            ("test.local", "domain_reserved_use"),
            ("https://example.com/admin", "value_carries_scheme_or_path"),
        ],
    )
    async def test_a_refused_value_names_its_rule(
        self, api_client, auth, project, target, value, rule
    ) -> None:
        """FR-030 says "the same validation rules", and this is what that has to mean.

        An edit path with its own weaker validation would be a way to *reach* a value
        creation refuses — the row would then hold something no endpoint would accept, and
        the refusal list would be true only of targets nobody had touched since.
        """
        response = await api_client.patch(
            _path(project, target), headers=_guarded(auth, target["version"]), json={"value": value}
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == rule

    async def test_a_value_another_target_holds_is_a_duplicate(
        self, api_client, auth, project, target, target_payload
    ) -> None:
        other = await api_client.post(
            f"{PROJECTS}/{project['id']}/targets", headers=auth, json=target_payload()
        )
        assert other.status_code == 201, other.text

        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"value": other.json()["value"]},
        )

        assert response.status_code == 409, response.text
        assert response.json()["rule"] == "duplicate_target"

    async def test_editing_a_target_to_its_own_value_is_not_a_self_conflict(
        self, api_client, auth, project, target
    ) -> None:
        """The duplicate check has to exclude the row being edited.

        Without it, re-submitting an unchanged value — which is what a form does when the
        user only touched the note beside it — refuses the edit as a collision with
        itself.
        """
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"value": target["value"], "note": "Only the note changed."},
        )

        assert response.status_code == 200, response.text

    async def test_the_kind_is_not_editable(self, api_client, auth, project, target) -> None:
        """An address submitted to a domain target is refused as a malformed domain.

        The contract's PATCH body carries no `kind`, so the stored one decides which rules
        run. A body that could change it would let one row's value column move between
        `normalized_value` and `address`, which `ck_targets_kind_value_consistent` exists
        to make impossible and would surface as a 500 rather than a refusal.
        """
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"kind": "address", "value": ROUTABLE_IPV4_ADDRESS},
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == "domain_malformed"

    @pytest.mark.parametrize(
        ("labels", "rule"),
        [
            ([f"label-{index}" for index in range(17)], "label_count_exceeded"),
            (["x" * 33], "label_too_long"),
        ],
    )
    async def test_the_label_bounds_are_the_same_ones_creation_applies(
        self, api_client, auth, project, target, labels, rule
    ) -> None:
        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"labels": labels},
        )

        assert response.status_code == 400, response.text
        assert response.json()["rule"] == rule

    async def test_a_null_note_clears_it_and_an_absent_one_leaves_it(
        self, api_client, auth, project, target
    ) -> None:
        """The distinction a partial update exists to make, and the one it usually loses.

        `{"note": null}` and `{}` are different requests and only a client that can tell
        them apart can offer a "clear this field" control. Read off the model's set fields
        rather than off the value, exactly as `services/projects.py` does for a
        description.
        """
        written = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"note": "Kept."},
        )
        assert written.status_code == 200, written.text

        untouched = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, written.json()["version"]),
            json={"labels": ["prod"]},
        )
        assert untouched.status_code == 200, untouched.text
        assert untouched.json()["note"] == "Kept."

        cleared = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, untouched.json()["version"]),
            json={"note": None},
        )

        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["note"] is None

    async def test_an_empty_body_is_refused(self, api_client, auth, project, target) -> None:
        """`minProperties: 1`. An accepted empty patch would increment the version and
        change nothing, which is a conflict manufactured out of a request that asked for
        nothing."""
        response = await api_client.patch(
            _path(project, target), headers=_guarded(auth, target["version"]), json={}
        )

        assert response.status_code == 400, response.text

    async def test_an_unknown_target_is_not_found(self, api_client, auth, project) -> None:
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}/targets/{uuid4()}",
            headers=_guarded(auth, 1),
            json={"note": "x"},
        )

        assert response.status_code == 404, response.text


class TestEditingDiscardsTheProof:
    """FR-025 — a proof is bound to the value that was proven."""

    @pytest.fixture
    def verify(self, auth: dict[str, str]):
        """Move a target to `verified` without a challenge, the way `set_status` does.

        The whole consistent column set, because `ck_targets_verified_at_consistent` will
        not hold `verified_at` without the status that justifies it. Verification through
        the real endpoint needs a faked resolver and belongs to the integration tier —
        here the *starting state* is the fixture and the edit is the subject.
        """
        from src.core.db import get_sessionmaker, set_org_context

        organization_id = organization_id_from_token(auth["Authorization"].removeprefix("Bearer "))

        async def _apply(target_id: str) -> None:
            maker = get_sessionmaker()
            async with maker() as session, session.begin():
                await set_org_context(session, organization_id)
                result = await session.execute(
                    text(
                        "UPDATE targets SET status = 'verified', verified_at = now(),"
                        " verification_expires_at = now() + interval '90 days'"
                        " WHERE id = :id"
                    ),
                    {"id": target_id},
                )
                assert result.rowcount == 1, f"{target_id} was not visible to the tenant session"

        return _apply

    async def test_a_changed_value_returns_the_target_to_unverified(
        self, api_client, auth, project, target, verify
    ) -> None:
        await verify(target["id"])

        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"value": "reproven-fixture.com"},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "unverified"
        assert body["authorization_basis"] is None
        assert body["scan_eligible"] is False
        assert body["verification"] is None

    async def test_editing_only_the_labels_keeps_the_proof(
        self, api_client, auth, project, target, verify
    ) -> None:
        """The other half, and the one that makes the first mean something.

        A rule that discarded verification on *any* edit would pass the test above and be
        wrong: renaming a label would cost the user a DNS round trip and a wait, and the
        obvious workaround is to stop labelling things.
        """
        await verify(target["id"])

        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"labels": ["prod"], "note": "Still ours."},
        )

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "verified"
        assert response.json()["authorization_basis"]["form"] == "ownership"

    async def test_resubmitting_the_same_value_keeps_the_proof(
        self, api_client, auth, project, target, verify
    ) -> None:
        """A form posts every field it displays, including the ones nobody touched.

        FR-025 says *editing the value* discards the proof, and a submitted value that
        normalizes to the stored one is not an edit. Comparing the strings the client sent
        rather than the values they mean would make a trailing dot or a capital letter
        cost a re-verification.
        """
        await verify(target["id"])

        response = await api_client.patch(
            _path(project, target),
            headers=_guarded(auth, target["version"]),
            json={"value": target["value"].upper() + "."},
        )

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "verified"


class TestRetiringAndRestoring:
    """FR-031 — out of the default list and out of eligibility, still retrievable."""

    async def test_retirement_returns_the_row_in_its_new_state(
        self, api_client, auth, project, target
    ) -> None:
        response = await api_client.request(
            "PUT", f"{_path(project, target)}/retirement", headers=_guarded(auth, target["version"])
        )

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "retired"
        assert response.json()["scan_eligible"] is False
        assert response.json()["version"] == target["version"] + 1

    async def test_a_retired_target_leaves_the_default_list_and_is_still_readable(
        self, api_client, auth, project, target
    ) -> None:
        """Both halves of FR-031 in one test, because either alone is a different feature.

        Gone from the list and gone entirely is a delete; present in the list and marked
        is not a retirement. The detail route is what makes the state reversible by
        someone who has to look at the row before deciding.
        """
        await api_client.request(
            "PUT", f"{_path(project, target)}/retirement", headers=_guarded(auth, target["version"])
        )

        listed = await api_client.get(f"{PROJECTS}/{project['id']}/targets", headers=auth)
        explicit = await api_client.get(
            f"{PROJECTS}/{project['id']}/targets?status=retired", headers=auth
        )
        detail = await api_client.get(_path(project, target), headers=auth)

        assert [row["id"] for row in listed.json()["items"]] == []
        assert [row["id"] for row in explicit.json()["items"]] == [target["id"]]
        assert detail.status_code == 200, detail.text

    async def test_restoring_returns_it_to_the_default_list(
        self, api_client, auth, project, target
    ) -> None:
        retired = await api_client.request(
            "PUT", f"{_path(project, target)}/retirement", headers=_guarded(auth, target["version"])
        )

        response = await api_client.request(
            "DELETE",
            f"{_path(project, target)}/retirement",
            headers=_guarded(auth, retired.json()["version"]),
        )

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "unverified"
        listed = await api_client.get(f"{PROJECTS}/{project['id']}/targets", headers=auth)
        assert [row["id"] for row in listed.json()["items"]] == [target["id"]]

    async def test_restoring_a_live_target_changes_nothing(
        self, api_client, auth, project, target
    ) -> None:
        """Idempotent, and therefore not a version bump.

        The alternative — treating it as a mutation — would invalidate every other tab's
        precondition for an operation that did nothing, which is a conflict the system
        manufactured rather than one it detected.
        """
        response = await api_client.request(
            "DELETE",
            f"{_path(project, target)}/retirement",
            headers=_guarded(auth, target["version"]),
        )

        assert response.status_code == 200, response.text
        assert response.json()["version"] == target["version"]
        assert response.json()["status"] == "unverified"

    async def test_retiring_a_retired_target_changes_nothing(
        self, api_client, auth, project, target
    ) -> None:
        retired = await api_client.request(
            "PUT", f"{_path(project, target)}/retirement", headers=_guarded(auth, target["version"])
        )

        response = await api_client.request(
            "PUT",
            f"{_path(project, target)}/retirement",
            headers=_guarded(auth, retired.json()["version"]),
        )

        assert response.status_code == 200, response.text
        assert response.json()["version"] == retired.json()["version"]


class TestDeleting:
    """FR-032 — gone, and the audit entries that outlive it are the integration tier's."""

    async def test_a_deleted_target_is_204_and_then_absent(
        self, api_client, auth, project, target
    ) -> None:
        response = await api_client.request(
            "DELETE", _path(project, target), headers=_guarded(auth, target["version"])
        )

        assert response.status_code == 204, response.text
        assert not response.content
        assert (await api_client.get(_path(project, target), headers=auth)).status_code == 404

    async def test_deleting_twice_is_not_found_the_second_time(
        self, api_client, auth, project, target
    ) -> None:
        """Two tabs, one row. The database decides which call removed it.

        An ORM delete of an already-removed row succeeds silently, which would tell both
        callers they deleted it — the same finding `services/projects.py` records, on the
        resource where a second "deleted" reads as a second row having been destroyed.
        """
        first = await api_client.request(
            "DELETE", _path(project, target), headers=_guarded(auth, target["version"])
        )
        assert first.status_code == 204, first.text

        second = await api_client.request(
            "DELETE", _path(project, target), headers=_guarded(auth, target["version"])
        )

        assert second.status_code == 404, second.text

    async def test_a_retired_target_can_still_be_deleted(
        self, api_client, auth, project, target
    ) -> None:
        """Retirement is reversible and deletion is the way to make it final.

        A delete that only accepted live rows would leave a retired target unremovable
        without first restoring it — restoring it into the list the user retired it from,
        and into a value collision if somebody has since taken the name.
        """
        retired = await api_client.request(
            "PUT", f"{_path(project, target)}/retirement", headers=_guarded(auth, target["version"])
        )

        response = await api_client.request(
            "DELETE", _path(project, target), headers=_guarded(auth, retired.json()["version"])
        )

        assert response.status_code == 204, response.text

    async def test_deleting_a_target_that_stands_on_a_grant_is_permitted(
        self, api_client, auth, project, target, grant_payload
    ) -> None:
        """T111's premise, checked rather than assumed — and it is the wrong way round.

        `ON DELETE RESTRICT` on `targets.authorization_grant_id` protects the **grant**
        from being deleted while a target stands on it. Nothing about it refuses the
        target's own deletion, and `repositories/target.py` recorded that at T026. The
        task text describes an orphan this schema cannot produce; the honest
        implementation is a delete that converts any integrity failure into a refusal
        rather than a 500, and this is the case that would have gone the other way.
        """
        grant = await api_client.post(
            "/api/v1/authorization-grants",
            headers=auth,
            json=grant_payload(scope=[target["value"]]),
        )
        assert grant.status_code == 201, grant.text
        attached = await api_client.request(
            "PUT",
            f"{_path(project, target)}/authorization",
            headers=_guarded(auth, target["version"]),
            json={"grant_id": grant.json()["id"]},
        )
        assert attached.status_code == 200, attached.text

        response = await api_client.request(
            "DELETE", _path(project, target), headers=_guarded(auth, attached.json()["version"])
        )

        assert response.status_code == 204, response.text
        assert (
            await api_client.get(f"/api/v1/authorization-grants/{grant.json()['id']}", headers=auth)
        ).status_code == 200
