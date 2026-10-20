"""T084 — project name uniqueness (FR-017, data-model.md).

Three deliberate choices, each pinned here because each is a plausible thing to
"simplify" later:

* **Scoped to the organization** — two tenants may both have an "Acme Corp" project.
* **Case- and whitespace-insensitive** — "Acme " and "acme" collide, which is what a
  user expects when they cannot see the difference.
* **Restricted to active projects** — archiving frees the name. Otherwise an archived
  project the user can no longer see permanently squats a name they want back.
"""

from __future__ import annotations

from uuid import uuid4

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


class TestWithinOneOrganization:
    async def test_exact_duplicate_collides(self, api_client, auth) -> None:
        assert (
            await api_client.post(PROJECTS, headers=auth, json={"name": "Acme"})
        ).status_code == 201
        assert (
            await api_client.post(PROJECTS, headers=auth, json={"name": "Acme"})
        ).status_code == 409

    @pytest.mark.parametrize("variant", ["acme", "ACME", "AcMe"])
    async def test_case_variants_collide(self, api_client, auth, variant) -> None:
        await api_client.post(PROJECTS, headers=auth, json={"name": "Acme"})
        response = await api_client.post(PROJECTS, headers=auth, json={"name": variant})
        assert response.status_code == 409

    @pytest.mark.parametrize("variant", ["  Acme", "Acme  ", "  Acme  "])
    async def test_whitespace_variants_collide(self, api_client, auth, variant) -> None:
        await api_client.post(PROJECTS, headers=auth, json={"name": "Acme"})
        response = await api_client.post(PROJECTS, headers=auth, json={"name": variant})
        assert response.status_code == 409

    async def test_case_and_whitespace_together_collide(self, api_client, auth) -> None:
        await api_client.post(PROJECTS, headers=auth, json={"name": "Acme Corp Engagement"})
        response = await api_client.post(
            PROJECTS, headers=auth, json={"name": "  acme corp engagement  "}
        )
        assert response.status_code == 409

    async def test_genuinely_different_names_do_not_collide(self, api_client, auth) -> None:
        """Interior whitespace is significant — collapsing it would over-collide."""
        assert (
            await api_client.post(PROJECTS, headers=auth, json={"name": "Acme Corp"})
        ).status_code == 201
        assert (
            await api_client.post(PROJECTS, headers=auth, json={"name": "Acme  Corp"})
        ).status_code == 201


class TestAcrossOrganizations:
    async def test_the_same_name_is_free_in_another_organization(
        self, api_client, outbox, auth
    ) -> None:
        await api_client.post(PROJECTS, headers=auth, json={"name": "Shared Name"})

        other = f"uniq-{uuid4().hex[:10]}@example.com"
        await api_client.post(
            "/api/v1/auth/register", json={"email": other, "password": VALID_PASSWORD}
        )
        await api_client.post(
            "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(other)}
        )
        signed_in = await api_client.post(
            "/api/v1/auth/login", json={"email": other, "password": VALID_PASSWORD}
        )
        other_auth = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}

        response = await api_client.post(PROJECTS, headers=other_auth, json={"name": "Shared Name"})
        assert response.status_code == 201, (
            "the unique index must be scoped to the organization — a global one would "
            "also leak that the name is taken elsewhere"
        )


class TestArchivingFreesTheName:
    async def test_archived_name_becomes_available(self, api_client, auth) -> None:
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Reusable"})
        await api_client.post(f"{PROJECTS}/{created.json()['id']}/archive", headers=auth)

        response = await api_client.post(PROJECTS, headers=auth, json={"name": "Reusable"})
        assert response.status_code == 201, (
            "an archived project is invisible to the user; if it still held the name "
            "they could neither use it nor find out why"
        )

    async def test_two_archived_projects_may_share_a_name(self, api_client, auth) -> None:
        """The partial index only covers active rows, so history can repeat."""
        first = await api_client.post(PROJECTS, headers=auth, json={"name": "Recurring"})
        await api_client.post(f"{PROJECTS}/{first.json()['id']}/archive", headers=auth)

        second = await api_client.post(PROJECTS, headers=auth, json={"name": "Recurring"})
        archived_second = await api_client.post(
            f"{PROJECTS}/{second.json()['id']}/archive", headers=auth
        )
        assert archived_second.status_code == 200

    async def test_deleting_also_frees_the_name(self, api_client, auth) -> None:
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Transient"})
        await api_client.request(
            "DELETE",
            f"{PROJECTS}/{created.json()['id']}",
            headers=auth,
            json={"confirm_name": "Transient"},
        )
        response = await api_client.post(PROJECTS, headers=auth, json={"name": "Transient"})
        assert response.status_code == 201
