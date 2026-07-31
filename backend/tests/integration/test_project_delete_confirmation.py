"""T088 — deletion requires the exact current name (FR-020).

Deletion is hard and unrecoverable, so the confirmation is not a modal to click through:
the user must reproduce the name. That makes the destructive action deliberate rather
than merely acknowledged.

Exact means exact. A mismatch deletes nothing and returns `400` — never a partial apply,
and never a 404, which would leave the user unsure whether it worked.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


@pytest.fixture
async def project(api_client, auth) -> dict:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": "Acme Corp Q3"})
    assert created.status_code == 201
    return dict(created.json())


async def _delete(api_client, auth, project_id: str, confirm: str | None):
    body: dict[str, str] = {} if confirm is None else {"confirm_name": confirm}
    return await api_client.request("DELETE", f"{PROJECTS}/{project_id}", headers=auth, json=body)


class TestMismatchDeletesNothing:
    @pytest.mark.parametrize(
        ("wrong", "why"),
        [
            ("acme corp q3", "case differs"),
            ("Acme Corp Q4", "one character differs"),
            ("Acme Corp", "prefix only"),
            ("", "empty"),
        ],
    )
    async def test_wrong_confirmation_is_400(self, api_client, auth, project, wrong, why) -> None:
        response = await _delete(api_client, auth, str(project["id"]), wrong)
        assert response.status_code == 400, f"{why}: {wrong!r} must not authorise deletion"

    async def test_missing_confirmation_is_400(self, api_client, auth, project) -> None:
        response = await _delete(api_client, auth, str(project["id"]), None)
        assert response.status_code == 400

    async def test_the_project_survives_every_failed_attempt(
        self, api_client, owner_session, auth, project
    ) -> None:
        for wrong in ("acme corp q3", "Acme Corp", "", "Acme Corp Q4"):
            await _delete(api_client, auth, str(project["id"]), wrong)

        remaining = (
            await owner_session.execute(
                text("SELECT count(*) FROM projects WHERE id = :id"), {"id": project["id"]}
            )
        ).scalar_one()
        assert int(remaining) == 1, "a refused delete must not remove the row"

    async def test_no_audit_entry_is_written_for_a_refused_delete(
        self, api_client, owner_session, auth, project
    ) -> None:
        """Otherwise the trail shows deletions that never happened."""

        async def deleted_count() -> int:
            value = (
                await owner_session.execute(
                    text("SELECT count(*) FROM audit_entries WHERE action = :a"),
                    {"a": "project.deleted"},
                )
            ).scalar_one()
            return int(value)

        before = await deleted_count()
        await _delete(api_client, auth, str(project["id"]), "wrong name")
        assert await deleted_count() == before


class TestExactMatchDeletes:
    async def test_exact_name_returns_204(self, api_client, auth, project) -> None:
        response = await _delete(api_client, auth, str(project["id"]), str(project["name"]))
        assert response.status_code == 204

    async def test_trailing_whitespace_in_the_confirmation_is_tolerated(
        self, api_client, auth, project
    ) -> None:
        """The stored name is trimmed, so the comparison trims too — otherwise a user
        who double-clicks to select the name and copies a trailing space is told their
        correct answer is wrong, with nothing visible to explain it."""
        response = await _delete(api_client, auth, str(project["id"]), f"  {project['name']}  ")
        assert response.status_code == 204

    async def test_confirmation_matches_the_current_name_not_the_original(
        self, api_client, auth, project
    ) -> None:
        """After a rename the old name must stop working — the field exists to prove the
        user is looking at the project they think they are."""
        await api_client.patch(
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"name": "Renamed Before Delete"},
        )

        stale = await _delete(api_client, auth, str(project["id"]), str(project["name"]))
        assert stale.status_code == 400

        current = await _delete(api_client, auth, str(project["id"]), "Renamed Before Delete")
        assert current.status_code == 204

    async def test_an_archived_project_still_needs_confirmation(
        self, api_client, auth, project
    ) -> None:
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)

        refused = await _delete(api_client, auth, str(project["id"]), "wrong")
        assert refused.status_code == 400

        allowed = await _delete(api_client, auth, str(project["id"]), str(project["name"]))
        assert allowed.status_code == 204
