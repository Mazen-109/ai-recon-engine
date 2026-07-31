"""T089 — audit coverage for CR-Audit items 12-16 (created, renamed, archived, restored,
deleted).

Asserted against the enumerated list from the model, never a count — the same reason as
the identity actions in `test_audit_auth.py`. A count passes when one action is dropped
and another duplicated.

Project deletion is the one irreversible operation a user can perform in Spec 001, so its
entry is the only remaining evidence that the project ever existed. It has to survive the
row it describes.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from src.models.audit_entry import PROJECT_ACTIONS
from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


async def _exercise_every_project_action(api_client, auth) -> str:
    """Walk all five transitions that should each produce an audit entry."""
    created = await api_client.post(PROJECTS, headers=auth, json={"name": "Audited"})
    assert created.status_code == 201, created.text
    project_id = str(created.json()["id"])

    await api_client.patch(
        f"{PROJECTS}/{project_id}", headers=auth, json={"name": "Audited Renamed"}
    )
    await api_client.post(f"{PROJECTS}/{project_id}/archive", headers=auth)
    await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
    await api_client.request(
        "DELETE",
        f"{PROJECTS}/{project_id}",
        headers=auth,
        json={"confirm_name": "Audited Renamed"},
    )
    return project_id


async def _actions_written(session) -> set[str]:
    rows = (await session.execute(text("SELECT DISTINCT action FROM audit_entries"))).scalars()
    return {str(r) for r in rows}


class TestProjectAuditCoverage:
    async def test_every_project_action_is_emitted(self, api_client, owner_session, auth) -> None:
        await _exercise_every_project_action(api_client, auth)

        written = await _actions_written(owner_session)
        expected = {a.value for a in PROJECT_ACTIONS}
        missing = expected - written

        assert not missing, (
            f"{len(missing)} of the 5 project actions in CR-Audit were never written: "
            f"{sorted(missing)}"
        )

    async def test_the_deletion_entry_outlives_the_project(
        self, api_client, owner_session, auth
    ) -> None:
        """The row is hard-deleted, so this entry is the only trace left."""
        project_id = await _exercise_every_project_action(api_client, auth)

        gone = (
            await owner_session.execute(
                text("SELECT count(*) FROM projects WHERE id = :id"), {"id": project_id}
            )
        ).scalar_one()
        assert int(gone) == 0

        entry = (
            await owner_session.execute(
                text("SELECT count(*) FROM audit_entries WHERE action = :a AND resource_id = :id"),
                {"a": "project.deleted", "id": project_id},
            )
        ).scalar_one()
        assert int(entry) >= 1, (
            "the audit entry must survive the hard delete — nothing else records that "
            "this project existed"
        )


class TestAuditContent:
    async def test_entries_identify_the_resource(self, api_client, owner_session, auth) -> None:
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Identified"})
        project_id = created.json()["id"]

        row = (
            await owner_session.execute(
                text(
                    "SELECT resource_type, resource_id FROM audit_entries "
                    "WHERE action = :a AND resource_id = :id"
                ),
                {"a": "project.created", "id": project_id},
            )
        ).first()
        assert row is not None
        assert row[0] == "project"

    async def test_rename_records_both_names(self, api_client, owner_session, auth) -> None:
        """`previous_name` and `project_name` are both allowlisted, and a rename entry
        that records only the new name cannot answer "what was it called before"."""
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Before"})
        await api_client.patch(
            f"{PROJECTS}/{created.json()['id']}", headers=auth, json={"name": "After"}
        )

        metadata = (
            await owner_session.execute(
                text("SELECT metadata FROM audit_entries WHERE action = :a AND resource_id = :id"),
                {"a": "project.renamed", "id": created.json()["id"]},
            )
        ).scalar_one()
        assert metadata.get("previous_name") == "Before"
        assert metadata.get("project_name") == "After"

    async def test_entries_are_attributed_to_the_acting_user(
        self, api_client, owner_session, auth
    ) -> None:
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Attributed Audit"})
        actor = (
            await owner_session.execute(
                text(
                    "SELECT actor_user_id FROM audit_entries "
                    "WHERE action = :a AND resource_id = :id"
                ),
                {"a": "project.created", "id": created.json()["id"]},
            )
        ).scalar_one()
        assert actor is not None

    async def test_no_credential_shaped_keys_reach_metadata(
        self, api_client, owner_session, auth
    ) -> None:
        await _exercise_every_project_action(api_client, auth)

        rows = (
            (
                await owner_session.execute(
                    # `action` is a PostgreSQL enum, so LIKE needs an explicit cast.
                    text("SELECT metadata FROM audit_entries WHERE action::text LIKE 'project.%'")
                )
            )
            .scalars()
            .all()
        )
        forbidden = ("password", "token", "secret", "credential", "authorization", "hash")
        for metadata in rows:
            for key in metadata or {}:
                assert not any(f in key.lower() for f in forbidden), (
                    f"credential-shaped key {key!r} reached audit metadata"
                )
