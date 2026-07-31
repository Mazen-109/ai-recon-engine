"""T087 — restoring into an occupied name (FR-019).

Archiving frees a name, so a user can archive "Acme" and create a new "Acme". Restoring
the old one would then produce two active projects with the same name — which the partial
unique index forbids, and which the user could not tell apart anyway.

`409` rather than silently renaming or refusing without explanation: there are two
reasonable resolutions here (rename either project) and only the user can choose.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


async def _archive_then_reuse(api_client, auth, name: str) -> str:
    """Archive a project called `name`, then create a new active one with that name."""
    original = await api_client.post(PROJECTS, headers=auth, json={"name": name})
    assert original.status_code == 201
    project_id = str(original.json()["id"])
    await api_client.post(f"{PROJECTS}/{project_id}/archive", headers=auth)
    replacement = await api_client.post(PROJECTS, headers=auth, json={"name": name})
    assert replacement.status_code == 201
    return project_id


class TestRestoreConflict:
    async def test_restore_is_409_when_the_name_was_taken(self, api_client, auth) -> None:
        project_id = await _archive_then_reuse(api_client, auth, "Contested")
        response = await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
        assert response.status_code == 409
        assert response.json()["error_code"] == "conflict"

    async def test_the_archived_project_stays_archived(self, api_client, auth) -> None:
        """A refused restore must not half-apply."""
        project_id = await _archive_then_reuse(api_client, auth, "Still Archived")
        await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)

        after = await api_client.get(f"{PROJECTS}/{project_id}", headers=auth)
        assert after.json()["status"] == "archived"
        assert after.json()["archived_at"] is not None

    async def test_the_replacement_is_untouched(self, api_client, auth) -> None:
        project_id = await _archive_then_reuse(api_client, auth, "Untouched")
        await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)

        listing = await api_client.get(f"{PROJECTS}?q=Untouched", headers=auth)
        active = [i for i in listing.json()["items"] if i["name"] == "Untouched"]
        assert len(active) == 1
        assert active[0]["id"] != project_id

    async def test_case_insensitive_occupation_also_conflicts(self, api_client, auth) -> None:
        original = await api_client.post(PROJECTS, headers=auth, json={"name": "Case Contest"})
        project_id = original.json()["id"]
        await api_client.post(f"{PROJECTS}/{project_id}/archive", headers=auth)
        await api_client.post(PROJECTS, headers=auth, json={"name": "  case contest  "})

        response = await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
        assert response.status_code == 409


class TestTheWayOut:
    async def test_restore_succeeds_once_the_name_is_freed(self, api_client, auth) -> None:
        """The documented resolution: move the occupant aside, then restore."""
        project_id = await _archive_then_reuse(api_client, auth, "Eventually")

        blocked = await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
        assert blocked.status_code == 409

        listing = await api_client.get(f"{PROJECTS}?q=Eventually", headers=auth)
        occupant = next(i for i in listing.json()["items"] if i["name"] == "Eventually")
        await api_client.patch(
            f"{PROJECTS}/{occupant['id']}", headers=auth, json={"name": "Moved Aside"}
        )

        freed = await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
        assert freed.status_code == 200
        assert freed.json()["status"] == "active"

    async def test_deleting_the_occupant_also_frees_the_name(self, api_client, auth) -> None:
        project_id = await _archive_then_reuse(api_client, auth, "Vacated")

        listing = await api_client.get(f"{PROJECTS}?q=Vacated", headers=auth)
        occupant = next(i for i in listing.json()["items"] if i["name"] == "Vacated")
        await api_client.request(
            "DELETE",
            f"{PROJECTS}/{occupant['id']}",
            headers=auth,
            json={"confirm_name": "Vacated"},
        )

        freed = await api_client.post(f"{PROJECTS}/{project_id}/restore", headers=auth)
        assert freed.status_code == 200
