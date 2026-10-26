"""T108 — what outlives a deleted target, and what a derived host loses with its parent.

Two properties that look unrelated and are the same one seen from either end: **a target
row is not the record**. Delete it and the audit entries stay, because FR-032 makes them
the append-only evidence that the target existed, was attested to, was checked, and was
removed — by whom, and when. Retire it and every host that hung off it stops being
scannable, because FR-011 makes inheritance only inheritance.

Asserted against the enumerated action set from the model rather than a count, for the
reason `test_audit_projects.py` gives: a count passes when one action is dropped and
another duplicated.

**The derived rows here are inserted by the fixture, and that is deliberate rather than a
shortcut.** Spec 003 has no producer for `derived_targets` — Spec 006 does — and T124
asserts that no production path writes one. The assertion T124 makes is about `src/`; a
rule whose producer ships two specs later can only be tested by arranging the row it acts
on, and the alternative is to ship the inheritance rule with nothing exercising it until
the discovery engine arrives to find out whether it was ever right.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.core.db import get_sessionmaker, set_org_context
from src.models.audit_entry import AuditAction
from tests.conftest import VALID_PASSWORD, organization_id_from_token

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"

#: The five in `TARGET_ACTIONS` that a target's own lifecycle produces. Verification and
#: exclusion actions have their own suites and their own preconditions; listing them here
#: would make this file fail for something happening elsewhere.
LIFECYCLE_ACTIONS: tuple[AuditAction, ...] = (
    AuditAction.TARGET_CREATED,
    AuditAction.TARGET_UPDATED,
    AuditAction.TARGET_RETIRED,
    AuditAction.TARGET_RESTORED,
    AuditAction.TARGET_DELETED,
)


@pytest.fixture
async def signed_in(api_client, confirmed_user, clean_redis) -> dict[str, Any]:
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}

    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Audited targets"})
    assert created.status_code == 201, created.text

    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": str(created.json()["id"]),
        "targets_path": f"{PROJECTS}/{created.json()['id']}/targets",
    }


async def _add(api_client, signed_in: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    created = await api_client.post(
        signed_in["targets_path"], headers=signed_in["headers"], json=payload
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def _guarded(signed_in: dict[str, Any], version: Any) -> dict[str, str]:
    return {**signed_in["headers"], "If-Match": str(version)}


async def _walk_the_whole_lifecycle(api_client, signed_in, target_payload) -> str:
    """Create, edit, retire, restore, delete — the five transitions, in order.

    Chained through each response's `version` rather than through a counter, because that
    is what a client has to do and a test that guessed the sequence would keep passing if
    the increment stopped happening.
    """
    target = await _add(api_client, signed_in, target_payload(value="audited-fixture.com"))
    path = f"{signed_in['targets_path']}/{target['id']}"

    edited = await api_client.patch(
        path, headers=_guarded(signed_in, target["version"]), json={"labels": ["audited"]}
    )
    assert edited.status_code == 200, edited.text

    retired = await api_client.request(
        "PUT", f"{path}/retirement", headers=_guarded(signed_in, edited.json()["version"])
    )
    assert retired.status_code == 200, retired.text

    restored = await api_client.request(
        "DELETE", f"{path}/retirement", headers=_guarded(signed_in, retired.json()["version"])
    )
    assert restored.status_code == 200, restored.text

    removed = await api_client.request(
        "DELETE", path, headers=_guarded(signed_in, restored.json()["version"])
    )
    assert removed.status_code == 204, removed.text

    return str(target["id"])


class TestTheAuditTrailOutlivesTheTarget:
    async def test_every_lifecycle_action_is_written(
        self, api_client, owner_session, signed_in, target_payload
    ) -> None:
        target_id = await _walk_the_whole_lifecycle(api_client, signed_in, target_payload)

        rows = (
            await owner_session.execute(
                text("SELECT DISTINCT action FROM audit_entries WHERE resource_id = :id"),
                {"id": target_id},
            )
        ).scalars()
        written = {str(row) for row in rows}
        missing = {action.value for action in LIFECYCLE_ACTIONS} - written

        assert not missing, (
            f"{len(missing)} of the 5 target lifecycle actions were never written: "
            f"{sorted(missing)}"
        )

    async def test_the_entries_survive_the_row_they_describe(
        self, api_client, owner_session, signed_in, target_payload
    ) -> None:
        """FR-032, and the reason `target_attestations` cascades while this does not.

        The attestation is deleted with the target on purpose — the audit log is the
        append-only record that survives, and duplicating that guarantee across two tables
        invites the two to disagree about a target nobody can look at any more.
        """
        target_id = await _walk_the_whole_lifecycle(api_client, signed_in, target_payload)

        gone = (
            await owner_session.execute(
                text("SELECT count(*) FROM targets WHERE id = :id"), {"id": target_id}
            )
        ).scalar_one()
        assert int(gone) == 0

        surviving = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE resource_id = :id"),
                {"id": target_id},
            )
        ).scalar_one()

        assert int(surviving) >= len(LIFECYCLE_ACTIONS), (
            "the target is gone and so is the evidence it ever existed — the deletion "
            "entry is the only remaining record of who removed it (FR-032)"
        )

    async def test_the_deletion_entry_names_the_actor_and_what_was_removed(
        self, api_client, owner_session, signed_in, target_payload
    ) -> None:
        """The one entry that has to be self-contained, because nothing else survives.

        T025 allowlisted `normalized_value` here and nowhere else, on the argument
        `project.deleted` makes for carrying the name: an entry that says only "a target
        was deleted" is unreviewable the moment the row it pointed at is gone. The
        *normalized* value, not the raw one — a confusable is worth showing beside the
        original in the UI and is not worth preserving forever in a record an incident
        responder reads under pressure.
        """
        target_id = await _walk_the_whole_lifecycle(api_client, signed_in, target_payload)

        row = (
            await owner_session.execute(
                text(
                    "SELECT actor_user_id, metadata FROM audit_entries"
                    " WHERE resource_id = :id AND action = :action"
                ),
                {"id": target_id, "action": AuditAction.TARGET_DELETED.value},
            )
        ).one()

        assert row.actor_user_id is not None
        assert row.metadata["normalized_value"] == "audited-fixture.com"
        assert row.metadata["target_kind"] == "domain"


class TestADerivedHostFallsWithItsParent:
    """FR-011 — a derived row carries no authorization of its own, in both directions."""

    async def _parent_with_a_discovered_host(
        self, api_client, signed_in, target_payload, *, value: str, discovered: str
    ) -> dict[str, Any]:
        """A verified parent and one host hanging off it, outside the parent's ancestry.

        Outside on purpose: a discovered name *inside* the parent's own domain would be
        authorized by D1 ancestry whether or not the derived path existed, so the test
        would pass with the inheritance rule deleted.
        """
        target = await _add(api_client, signed_in, target_payload(value=value))

        maker = get_sessionmaker()
        async with maker() as session, session.begin():
            await set_org_context(session, signed_in["organization_id"])
            await session.execute(
                text(
                    "UPDATE targets SET status = 'verified', verified_at = now(),"
                    " verification_expires_at = now() + interval '90 days' WHERE id = :id"
                ),
                {"id": target["id"]},
            )
            await session.execute(
                text(
                    "INSERT INTO derived_targets (id, organization_id, parent_target_id,"
                    " normalized_value, discovered_by, first_seen_at, last_seen_at)"
                    " VALUES (gen_random_uuid(), :org, :parent, :value, 'fixture', now(), now())"
                ),
                {
                    "org": signed_in["organization_id"],
                    "parent": UUID(target["id"]),
                    "value": discovered,
                },
            )
        return target

    async def test_it_is_eligible_while_the_parent_is(
        self, api_client, signed_in, target_payload
    ) -> None:
        """The control. Both assertions below hold against a resolver that denies always."""
        await self._parent_with_a_discovered_host(
            api_client,
            signed_in,
            target_payload,
            value="live-parent-fixture.com",
            discovered="discovered-under-live.net",
        )

        decision = await _resolve(signed_in["organization_id"], "discovered-under-live.net")

        assert decision.eligible is True
        assert decision.reason.value == "verified_domain"

    async def test_retiring_the_parent_takes_the_derived_host_with_it(
        self, api_client, signed_in, target_payload
    ) -> None:
        """Nothing touches the derived row, and that is the point.

        Retirement writes one column on one target. If the derived host stayed eligible,
        the inheritance would be a snapshot taken at discovery time rather than a question
        asked at dispatch time — and a host would go on being scanned because of a target
        the user had already taken out of scope.
        """
        parent = await self._parent_with_a_discovered_host(
            api_client,
            signed_in,
            target_payload,
            value="retiring-parent-fixture.com",
            discovered="discovered-under-retiring.net",
        )

        retired = await api_client.request(
            "PUT",
            f"{signed_in['targets_path']}/{parent['id']}/retirement",
            headers=_guarded(signed_in, parent["version"]),
        )
        assert retired.status_code == 200, retired.text

        decision = await _resolve(signed_in["organization_id"], "discovered-under-retiring.net")

        assert decision.eligible is False
        assert decision.reason.value == "target_retired"

    async def test_deleting_the_parent_takes_the_derived_row_with_it(
        self, api_client, owner_session, signed_in, target_payload
    ) -> None:
        """`ON DELETE CASCADE` closes the one case code cannot.

        A deleted parent leaves nothing for the resolver to read, so the answer is
        `no_matching_target` rather than `target_retired` — the organization no longer
        claims the host at all, which is a different fact and a different next action.
        """
        parent = await self._parent_with_a_discovered_host(
            api_client,
            signed_in,
            target_payload,
            value="deleted-parent-fixture.com",
            discovered="discovered-under-deleted.net",
        )

        removed = await api_client.request(
            "DELETE",
            f"{signed_in['targets_path']}/{parent['id']}",
            headers=_guarded(signed_in, parent["version"]),
        )
        assert removed.status_code == 204, removed.text

        orphans = (
            await owner_session.execute(
                text("SELECT count(*) FROM derived_targets WHERE parent_target_id = :id"),
                {"id": parent["id"]},
            )
        ).scalar_one()
        assert int(orphans) == 0

        decision = await _resolve(signed_in["organization_id"], "discovered-under-deleted.net")

        assert decision.eligible is False
        assert decision.reason.value == "no_matching_target"


async def _resolve(organization_id: UUID, candidate: str) -> Any:
    """Ask the resolver directly, on a session of its own.

    Deliberately not the request's session: the claim is about what a *later* caller —
    Spec 004's dispatcher, in another process — is told about a target this one changed.
    """
    from src.repositories.base import OrganizationContext
    from src.services.targets.eligibility import EligibilityResolver

    maker = get_sessionmaker()
    async with maker() as session, session.begin():
        await set_org_context(session, organization_id)
        return await EligibilityResolver(session, OrganizationContext(organization_id)).resolve(
            candidate
        )
