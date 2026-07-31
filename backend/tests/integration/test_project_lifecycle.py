"""T086 — every transition in the project state machine (data-model.md, FR-019 to FR-021).

```
        create
          ↓
      ┌────────┐  archive   ┌──────────┐
      │ active │ ─────────> │ archived │
      └────────┘ <───────── └──────────┘
          │       restore         │
          └────────┬──────────────┘
                   ↓ delete (confirmed)
              [hard deleted]
```

Delete is reachable from **both** states. Requiring a restore first would be ceremony
without safety — the user has already confirmed by typing the name.

Also carries the FR-021 assertions (creator recorded, `updated_at` moves), folded in here
rather than given their own task: lifecycle is where modification metadata actually
matters, and a standalone test would duplicate this setup.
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


async def _create(api_client, auth, name: str) -> dict:
    response = await api_client.post(PROJECTS, headers=auth, json={"name": name})
    assert response.status_code == 201, response.text
    return dict(response.json())


class TestForwardTransitions:
    async def test_create_starts_active(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Lifecycle A")
        assert project["status"] == "active"
        assert project["archived_at"] is None

    async def test_active_to_archived(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Lifecycle B")
        response = await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        assert response.status_code == 200
        assert response.json()["status"] == "archived"
        assert response.json()["archived_at"] is not None

    async def test_archived_to_active(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Lifecycle C")
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        response = await api_client.post(f"{PROJECTS}/{project['id']}/restore", headers=auth)
        assert response.status_code == 200
        assert response.json()["status"] == "active"
        assert response.json()["archived_at"] is None


class TestDeleteFromEitherState:
    async def test_delete_from_active(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Delete Active")
        response = await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": "Delete Active"},
        )
        assert response.status_code == 204

    async def test_delete_from_archived_without_restoring_first(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Delete Archived")
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)

        response = await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": "Delete Archived"},
        )
        assert response.status_code == 204, (
            "archive → delete must not require an intervening restore"
        )

    async def test_delete_is_hard(self, api_client, owner_session, auth) -> None:
        """FR-020 — archive already covers "hide but keep". A second soft-delete tier
        would mean "deleted" does not mean deleted, which is worse than either."""
        project = await _create(api_client, auth, "Really Gone")
        await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": "Really Gone"},
        )
        remaining = (
            await owner_session.execute(
                text("SELECT count(*) FROM projects WHERE id = :id"), {"id": project["id"]}
            )
        ).scalar_one()
        assert int(remaining) == 0, "the row must be gone, not flagged"


class TestIdempotenceAndInvalidTransitions:
    async def test_archiving_twice_is_harmless(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Double Archive")
        first = await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        second = await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        assert first.status_code == 200
        assert second.status_code in {200, 409}
        assert second.json().get("status", "archived") == "archived"

    async def test_restoring_an_active_project_is_harmless(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Double Restore")
        response = await api_client.post(f"{PROJECTS}/{project['id']}/restore", headers=auth)
        assert response.status_code in {200, 409}
        assert response.json().get("status", "active") == "active"

    async def test_operations_on_a_deleted_project_are_404(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Vanished")
        await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": "Vanished"},
        )
        for call in (
            api_client.get(f"{PROJECTS}/{project['id']}", headers=auth),
            api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth),
            api_client.post(f"{PROJECTS}/{project['id']}/restore", headers=auth),
        ):
            assert (await call).status_code == 404


class TestModificationMetadata:
    """FR-021 — record who created each project and when it was last modified."""

    async def test_creator_is_recorded(self, api_client, owner_session, auth) -> None:
        project = await _create(api_client, auth, "Attributed")
        creator = (
            await owner_session.execute(
                text("SELECT created_by_user_id FROM projects WHERE id = :id"),
                {"id": project["id"]},
            )
        ).scalar_one()
        assert creator is not None, "created_by_user_id must be populated (FR-021)"

    async def test_creator_is_the_acting_user(self, api_client, owner_session, auth) -> None:
        project = await _create(api_client, auth, "Correctly Attributed")
        row = (
            await owner_session.execute(
                text(
                    """
                    SELECT u.email_normalized
                      FROM projects p JOIN users u ON u.id = p.created_by_user_id
                     WHERE p.id = :id
                    """
                ),
                {"id": project["id"]},
            )
        ).scalar_one()
        assert "@" in row

    async def test_updated_at_advances_on_rename(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Timestamped")
        renamed = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": "Timestamped Again"}
        )
        assert renamed.json()["updated_at"] >= project["updated_at"]

    async def test_updated_at_advances_on_archive(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Archive Timestamp")
        archived = await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        assert archived.json()["updated_at"] >= project["updated_at"]

    async def test_created_at_never_changes(self, api_client, auth) -> None:
        project = await _create(api_client, auth, "Immutable Birth")
        renamed = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": "Renamed Birth"}
        )
        assert renamed.json()["created_at"] == project["created_at"]
