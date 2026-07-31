"""T082 — contract tests for all seven project operations.

Every operation is authenticated, so the first assertion for each is that it refuses an
anonymous caller. After that: documented status codes, response shape, and the two
codes that are easy to get wrong — `409` for a duplicate name and `400` for a
`confirm_name` that does not match.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


@pytest.fixture
async def project(api_client, auth) -> dict[str, object]:
    created = await api_client.post(
        PROJECTS, headers=auth, json={"name": "Acme Corp Engagement", "description": "Q3"}
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


class TestAuthenticationRequired:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("GET", PROJECTS),
            ("POST", PROJECTS),
            ("GET", f"{PROJECTS}/00000000-0000-0000-0000-000000000000"),
            ("PATCH", f"{PROJECTS}/00000000-0000-0000-0000-000000000000"),
            ("DELETE", f"{PROJECTS}/00000000-0000-0000-0000-000000000000"),
            ("POST", f"{PROJECTS}/00000000-0000-0000-0000-000000000000/archive"),
            ("POST", f"{PROJECTS}/00000000-0000-0000-0000-000000000000/restore"),
        ],
    )
    async def test_anonymous_is_refused(self, api_client, method, path) -> None:
        response = await api_client.request(method, path, json={})
        assert response.status_code == 401


class TestCreate:
    async def test_create_returns_201_and_the_documented_shape(self, api_client, auth) -> None:
        response = await api_client.post(
            PROJECTS, headers=auth, json={"name": "Bug bounty", "description": "public"}
        )
        assert response.status_code == 201
        body = response.json()
        assert set(body) >= {"id", "name", "status", "created_at", "updated_at"}
        assert body["name"] == "Bug bounty"
        assert body["status"] == "active"
        assert body["archived_at"] is None

    async def test_description_is_optional(self, api_client, auth) -> None:
        response = await api_client.post(PROJECTS, headers=auth, json={"name": "Minimal"})
        assert response.status_code == 201
        assert response.json()["description"] is None

    async def test_duplicate_name_is_409(self, api_client, auth, project) -> None:
        response = await api_client.post(
            PROJECTS, headers=auth, json={"name": str(project["name"])}
        )
        assert response.status_code == 409
        assert response.json()["error_code"] == "conflict"

    @pytest.mark.parametrize("bad", ["", "   ", "a" * 65])
    async def test_invalid_name_is_400(self, api_client, auth, bad) -> None:
        response = await api_client.post(PROJECTS, headers=auth, json={"name": bad})
        assert response.status_code == 400

    async def test_records_who_created_it(self, api_client, auth) -> None:
        """FR-021 — creator and timestamps are part of the documented response."""
        response = await api_client.post(PROJECTS, headers=auth, json={"name": "Attributed"})
        body = response.json()
        assert body.get("created_by", {}).get("id"), "created_by is required by FR-021"


class TestList:
    async def test_list_returns_a_paginated_envelope(self, api_client, auth, project) -> None:
        response = await api_client.get(PROJECTS, headers=auth)
        assert response.status_code == 200
        body = response.json()
        assert "items" in body
        assert any(item["id"] == project["id"] for item in body["items"])

    async def test_archived_are_excluded_by_default(self, api_client, auth, project) -> None:
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        response = await api_client.get(PROJECTS, headers=auth)
        assert all(item["id"] != project["id"] for item in response.json()["items"])

    async def test_status_filter_selects_archived(self, api_client, auth, project) -> None:
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        response = await api_client.get(f"{PROJECTS}?status=archived", headers=auth)
        assert any(item["id"] == project["id"] for item in response.json()["items"])

    async def test_search_filter_is_accepted(self, api_client, auth, project) -> None:
        response = await api_client.get(f"{PROJECTS}?q=acme", headers=auth)
        assert response.status_code == 200
        assert any(item["id"] == project["id"] for item in response.json()["items"])


class TestGet:
    async def test_get_returns_the_project(self, api_client, auth, project) -> None:
        response = await api_client.get(f"{PROJECTS}/{project['id']}", headers=auth)
        assert response.status_code == 200
        assert response.json()["id"] == project["id"]

    async def test_unknown_id_is_404(self, api_client, auth) -> None:
        response = await api_client.get(
            f"{PROJECTS}/00000000-0000-0000-0000-000000000000", headers=auth
        )
        assert response.status_code == 404

    async def test_malformed_id_is_refused(self, api_client, auth) -> None:
        response = await api_client.get(f"{PROJECTS}/not-a-uuid", headers=auth)
        assert response.status_code in {400, 404, 422}


class TestUpdate:
    async def test_rename_returns_200(self, api_client, auth, project) -> None:
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": "Acme Corp — Q3"}
        )
        assert response.status_code == 200
        assert response.json()["name"] == "Acme Corp — Q3"

    async def test_description_only_update(self, api_client, auth, project) -> None:
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"description": "revised"}
        )
        assert response.status_code == 200
        assert response.json()["name"] == project["name"]

    async def test_empty_patch_is_refused(self, api_client, auth, project) -> None:
        response = await api_client.patch(f"{PROJECTS}/{project['id']}", headers=auth, json={})
        assert response.status_code == 400

    async def test_rename_onto_an_existing_name_is_409(self, api_client, auth, project) -> None:
        await api_client.post(PROJECTS, headers=auth, json={"name": "Occupied"})
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": "Occupied"}
        )
        assert response.status_code == 409

    async def test_renaming_to_its_own_name_is_not_a_conflict(
        self, api_client, auth, project
    ) -> None:
        """A no-op rename must not collide with itself."""
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": str(project["name"])}
        )
        assert response.status_code == 200

    async def test_updated_at_moves(self, api_client, auth, project) -> None:
        response = await api_client.patch(
            f"{PROJECTS}/{project['id']}", headers=auth, json={"name": "Touched"}
        )
        assert response.json()["updated_at"] >= str(project["updated_at"])


class TestArchiveAndRestore:
    async def test_archive_returns_200_and_sets_state(self, api_client, auth, project) -> None:
        response = await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "archived"
        assert body["archived_at"] is not None

    async def test_restore_returns_200_and_clears_state(self, api_client, auth, project) -> None:
        await api_client.post(f"{PROJECTS}/{project['id']}/archive", headers=auth)
        response = await api_client.post(f"{PROJECTS}/{project['id']}/restore", headers=auth)
        assert response.status_code == 200
        assert response.json()["status"] == "active"
        assert response.json()["archived_at"] is None


class TestDelete:
    async def test_correct_confirm_name_returns_204(self, api_client, auth, project) -> None:
        response = await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": str(project["name"])},
        )
        assert response.status_code == 204

    async def test_mismatched_confirm_name_is_400(self, api_client, auth, project) -> None:
        response = await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": "wrong name"},
        )
        assert response.status_code == 400

    async def test_missing_confirm_name_is_400(self, api_client, auth, project) -> None:
        response = await api_client.request(
            "DELETE", f"{PROJECTS}/{project['id']}", headers=auth, json={}
        )
        assert response.status_code == 400

    async def test_deleted_project_is_gone(self, api_client, auth, project) -> None:
        await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project['id']}",
            headers=auth,
            json={"confirm_name": str(project["name"])},
        )
        response = await api_client.get(f"{PROJECTS}/{project['id']}", headers=auth)
        assert response.status_code == 404
