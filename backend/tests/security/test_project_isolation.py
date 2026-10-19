"""T083 — cross-tenant isolation for every project route (FR-012, FR-015, SC-005).

**404, never 403.** A 403 says "this exists and is not yours", which tells an attacker
that an identifier is real — enough to enumerate another organization's projects by
probing ids and reading status codes. The response must be indistinguishable from a
project that never existed.

This is the boundary Spec 001 exists to establish, and projects are the first
user-owned data to cross it, so the assertions here are deliberately exhaustive: every
verb, and the write paths as well as the reads. A write that returns 404 but *mutates*
would be worse than a 403.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


async def _signed_in_org(api_client, outbox, email: str) -> str:
    """Register, confirm, and sign in a brand-new organization. Returns its token."""
    await api_client.post(
        "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
    )
    token = await outbox.latest_token(email)
    await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": email, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200
    return str(signed_in.json()["access_token"])


@pytest.fixture
async def two_organizations(api_client, outbox) -> tuple[str, str, str]:
    """Two independent tenants, plus one project id belonging to the first."""
    from uuid import uuid4

    marker = uuid4().hex[:10]
    token_a = await _signed_in_org(api_client, outbox, f"iso-a-{marker}@example.com")
    created = await api_client.post(
        PROJECTS,
        headers={"Authorization": f"Bearer {token_a}"},
        json={"name": "Tenant A engagement", "description": "not yours"},
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    token_b = await _signed_in_org(api_client, outbox, f"iso-b-{marker}@example.com")
    return token_a, token_b, project_id


class TestReadsAreInvisible:
    async def test_get_returns_404_not_403(self, api_client, two_organizations) -> None:
        _, token_b, project_id = two_organizations
        response = await api_client.get(
            f"{PROJECTS}/{project_id}", headers={"Authorization": f"Bearer {token_b}"}
        )
        assert response.status_code == 404, (
            f"got {response.status_code}; a 403 confirms the project exists"
        )
        assert response.json()["error_code"] == "not_found"

    async def test_the_other_tenant_sees_an_empty_list(self, api_client, two_organizations) -> None:
        _, token_b, _ = two_organizations
        response = await api_client.get(PROJECTS, headers={"Authorization": f"Bearer {token_b}"})
        assert response.status_code == 200
        assert response.json()["items"] == []

    async def test_no_response_body_leaks_the_name(self, api_client, two_organizations) -> None:
        """Even an error body must not echo anything about the other tenant's row."""
        _, token_b, project_id = two_organizations
        response = await api_client.get(
            f"{PROJECTS}/{project_id}", headers={"Authorization": f"Bearer {token_b}"}
        )
        assert "Tenant A" not in response.text
        assert "not yours" not in response.text


class TestWritesNeitherSucceedNorAdmit:
    async def test_patch_returns_404(self, api_client, two_organizations) -> None:
        _, token_b, project_id = two_organizations
        response = await api_client.patch(
            f"{PROJECTS}/{project_id}",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"name": "hijacked"},
        )
        assert response.status_code == 404

    async def test_archive_returns_404(self, api_client, two_organizations) -> None:
        _, token_b, project_id = two_organizations
        response = await api_client.post(
            f"{PROJECTS}/{project_id}/archive",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404

    async def test_restore_returns_404(self, api_client, two_organizations) -> None:
        _, token_b, project_id = two_organizations
        response = await api_client.post(
            f"{PROJECTS}/{project_id}/restore",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404

    async def test_delete_returns_404(self, api_client, two_organizations) -> None:
        _, token_b, project_id = two_organizations
        response = await api_client.request(
            "DELETE",
            f"{PROJECTS}/{project_id}",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"confirm_name": "Tenant A engagement"},
        )
        assert response.status_code == 404

    async def test_the_project_is_untouched_afterwards(self, api_client, two_organizations) -> None:
        """The point of the whole file: a refused write must also be a *no* write.

        Knowing the exact name is not authority — the delete above supplied a correct
        `confirm_name` and must still have changed nothing.
        """
        token_a, token_b, project_id = two_organizations

        for call in (
            api_client.patch(
                f"{PROJECTS}/{project_id}",
                headers={"Authorization": f"Bearer {token_b}"},
                json={"name": "hijacked"},
            ),
            api_client.post(
                f"{PROJECTS}/{project_id}/archive",
                headers={"Authorization": f"Bearer {token_b}"},
            ),
            api_client.request(
                "DELETE",
                f"{PROJECTS}/{project_id}",
                headers={"Authorization": f"Bearer {token_b}"},
                json={"confirm_name": "Tenant A engagement"},
            ),
        ):
            await call

        owner_view = await api_client.get(
            f"{PROJECTS}/{project_id}", headers={"Authorization": f"Bearer {token_a}"}
        )
        assert owner_view.status_code == 200
        body = owner_view.json()
        assert body["name"] == "Tenant A engagement"
        assert body["status"] == "active"


class TestNamesDoNotCollideAcrossTenants:
    async def test_the_same_name_is_available_to_another_organization(
        self, api_client, two_organizations
    ) -> None:
        """Uniqueness is scoped to the organization, so a 409 here would itself leak
        that the name is taken somewhere else."""
        _, token_b, _ = two_organizations
        response = await api_client.post(
            PROJECTS,
            headers={"Authorization": f"Bearer {token_b}"},
            json={"name": "Tenant A engagement"},
        )
        assert response.status_code == 201
