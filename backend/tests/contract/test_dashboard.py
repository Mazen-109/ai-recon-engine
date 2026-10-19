"""T099 — contract test for `GET /dashboard/summary` (FR-022).

One operation, so the surface is small; the interesting assertions are about *shape*
rather than status codes. The response is the only place in Spec 001 where two panels
deliberately report an absence rather than a value, and the contract spells out that
they carry no counts.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

SUMMARY = "/api/v1/dashboard/summary"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


class TestAuthenticationRequired:
    async def test_anonymous_is_refused(self, api_client) -> None:
        assert (await api_client.get(SUMMARY)).status_code == 401


class TestDocumentedShape:
    async def test_returns_200_and_the_four_documented_panels(self, api_client, auth) -> None:
        response = await api_client.get(SUMMARY, headers=auth)
        assert response.status_code == 200, response.text

        body = response.json()
        assert set(body) == {"projects", "recent_activity", "scans", "findings"}

    async def test_projects_panel_carries_the_documented_fields(self, api_client, auth) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        projects = body["projects"]

        assert set(projects) == {"state", "total", "active", "archived", "recent"}
        assert projects["state"] == "available"
        assert isinstance(projects["total"], int)
        assert isinstance(projects["active"], int)
        assert isinstance(projects["archived"], int)
        assert isinstance(projects["recent"], list)

    async def test_recent_projects_are_capped_at_five(self, api_client, auth) -> None:
        """`maxItems: 5` in the contract. The dashboard is a summary, not a listing —
        `GET /projects` is the paginated surface."""
        for i in range(7):
            created = await api_client.post(
                "/api/v1/projects", headers=auth, json={"name": f"Engagement {i}"}
            )
            assert created.status_code == 201, created.text

        body = (await api_client.get(SUMMARY, headers=auth)).json()
        assert len(body["projects"]["recent"]) <= 5

    async def test_recent_activity_is_capped_at_ten(self, api_client, auth) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        assert isinstance(body["recent_activity"], list)
        assert len(body["recent_activity"]) <= 10

    async def test_activity_entries_carry_the_documented_fields(self, api_client, auth) -> None:
        """Signing in produced at least one audited event, so this is never empty."""
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        assert body["recent_activity"], "signing in should have produced an audit entry"

        entry = body["recent_activity"][0]
        for field in ("id", "action", "outcome", "occurred_at"):
            assert field in entry, f"{field} missing from a security activity entry"
        assert entry["outcome"] in {"success", "failure"}

    async def test_the_findings_panel_is_still_unavailable(self, api_client, auth) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        assert body["findings"]["state"] == "unavailable"
        assert body["findings"]["reason"] == "not_yet_implemented"

    async def test_the_scans_panel_carries_the_spec_004_fields(self, api_client, auth) -> None:
        """Spec 004 T074, FR-031 — the panel Spec 001 reserved is live.

        Blocked and Failed are separate fields, never one "unsuccessful" sum.
        """
        scans = (await api_client.get(SUMMARY, headers=auth)).json()["scans"]
        assert set(scans) == {
            "state",
            "active_count",
            "recent",
            "blocked_count_30d",
            "failed_count_30d",
        }
        assert scans["state"] == "available"


class TestNoCredentialLeak:
    async def test_activity_entries_carry_no_credential_shaped_fields(
        self, api_client, auth
    ) -> None:
        """FR-032. The dashboard reads the audit trail, which is allowlisted at write
        time — this asserts the read side did not widen it."""
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        forbidden = {"password", "token", "secret", "hash", "authorization", "cookie"}

        for entry in body["recent_activity"]:
            for key in entry:
                assert not any(f in key.lower() for f in forbidden), (
                    f"security activity entry exposes a credential-shaped field: {key}"
                )
