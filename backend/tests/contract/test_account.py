"""T109 — contract tests for the six account operations (FR-025 to FR-028).

`GET`/`PATCH /me`, `POST /me/password`, `GET`/`DELETE /me/sessions`, and
`GET /me/security-activity`. Every one is authenticated, so the first assertion for each
is that an anonymous caller is refused — the shape of the response matters less than the
fact that there is no unauthenticated path to any of them.
"""

from __future__ import annotations

import pytest

from tests.conftest import OTHER_VALID_PASSWORD, VALID_PASSWORD

pytestmark = [pytest.mark.contract, pytest.mark.asyncio]

ME = "/api/v1/me"
PASSWORD = f"{ME}/password"
SESSIONS = f"{ME}/sessions"
ACTIVITY = f"{ME}/security-activity"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


class TestAuthenticationRequired:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("GET", ME),
            ("PATCH", ME),
            ("POST", PASSWORD),
            ("GET", SESSIONS),
            ("DELETE", f"{SESSIONS}/00000000-0000-0000-0000-000000000000"),
            ("GET", ACTIVITY),
        ],
    )
    async def test_anonymous_is_refused(self, api_client, method, path) -> None:
        assert (await api_client.request(method, path, json={})).status_code == 401


class TestCurrentUser:
    async def test_get_returns_the_documented_shape(self, api_client, auth) -> None:
        response = await api_client.get(ME, headers=auth)
        assert response.status_code == 200, response.text

        body = response.json()
        for field in ("id", "email", "status", "timezone", "organization", "created_at"):
            assert field in body, f"{field} missing from CurrentUser"

        for field in ("id", "name", "slug", "role"):
            assert field in body["organization"], f"organization.{field} missing"
        assert body["organization"]["role"] == "owner", "Spec 001 has exactly one role"

    async def test_never_exposes_credential_material(self, api_client, auth) -> None:
        """FR-032. The user row holds `password_hash`; a `from_attributes` model that
        forgot to name its fields would serialize it."""
        body = (await api_client.get(ME, headers=auth)).json()
        forbidden = {"password", "hash", "token", "secret"}
        for key in body:
            assert not any(f in key.lower() for f in forbidden), f"CurrentUser exposes {key}"


class TestUpdateProfile:
    async def test_patch_updates_display_name(self, api_client, auth) -> None:
        response = await api_client.patch(ME, headers=auth, json={"display_name": "Ada"})
        assert response.status_code == 200, response.text
        assert response.json()["display_name"] == "Ada"

    async def test_patch_updates_timezone(self, api_client, auth) -> None:
        response = await api_client.patch(ME, headers=auth, json={"timezone": "Europe/Berlin"})
        assert response.status_code == 200, response.text
        assert response.json()["timezone"] == "Europe/Berlin"

    async def test_the_change_persists(self, api_client, auth) -> None:
        await api_client.patch(ME, headers=auth, json={"display_name": "Grace"})
        assert (await api_client.get(ME, headers=auth)).json()["display_name"] == "Grace"

    async def test_display_name_can_be_cleared(self, api_client, auth) -> None:
        """The contract types it `[string, 'null']`, so null is a value, not an omission."""
        await api_client.patch(ME, headers=auth, json={"display_name": "Temp"})
        response = await api_client.patch(ME, headers=auth, json={"display_name": None})
        assert response.status_code == 200, response.text
        assert response.json()["display_name"] is None

    async def test_an_empty_patch_is_rejected(self, api_client, auth) -> None:
        """`minProperties: 1`. Accepting it returns 200 and an unchanged user, which
        reads as success and is not — the same rule the project PATCH enforces."""
        assert (await api_client.patch(ME, headers=auth, json={})).status_code == 400

    async def test_an_overlong_display_name_is_rejected(self, api_client, auth) -> None:
        response = await api_client.patch(ME, headers=auth, json={"display_name": "x" * 101})
        assert response.status_code == 400, response.text


class TestChangePassword:
    async def test_returns_200_on_success(self, api_client, auth) -> None:
        response = await api_client.post(
            PASSWORD,
            headers=auth,
            json={"current_password": VALID_PASSWORD, "new_password": OTHER_VALID_PASSWORD},
        )
        assert response.status_code == 200, response.text

    async def test_returns_401_for_a_wrong_current_password(self, api_client, auth) -> None:
        response = await api_client.post(
            PASSWORD,
            headers=auth,
            json={"current_password": "Nope!Nope123", "new_password": OTHER_VALID_PASSWORD},
        )
        assert response.status_code == 401, response.text

    async def test_returns_400_for_a_policy_violation(self, api_client, auth) -> None:
        response = await api_client.post(
            PASSWORD, headers=auth, json={"current_password": VALID_PASSWORD, "new_password": "abc"}
        )
        assert response.status_code == 400, response.text

    async def test_requires_both_fields(self, api_client, auth) -> None:
        response = await api_client.post(PASSWORD, headers=auth, json={"new_password": "x"})
        assert response.status_code in {400, 422}, response.text


class TestSessions:
    async def test_list_returns_the_documented_shape(self, api_client, auth) -> None:
        response = await api_client.get(SESSIONS, headers=auth)
        assert response.status_code == 200, response.text

        items = response.json()["items"]
        assert items, "the calling session should be listed"
        for field in ("id", "is_current", "last_active_at", "issued_at", "expires_at"):
            assert field in items[0], f"{field} missing from SessionSummary"

    async def test_exactly_one_session_is_flagged_current(self, api_client, auth) -> None:
        items = (await api_client.get(SESSIONS, headers=auth)).json()["items"]
        assert sum(1 for s in items if s["is_current"]) == 1

    async def test_never_exposes_the_refresh_token_hash(self, api_client, auth) -> None:
        items = (await api_client.get(SESSIONS, headers=auth)).json()["items"]
        forbidden = {"token", "hash", "secret", "family"}
        for key in items[0]:
            assert not any(f in key.lower() for f in forbidden), f"SessionSummary exposes {key}"

    async def test_delete_returns_204(self, api_client, confirmed_user, auth) -> None:
        second = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
        )
        assert second.status_code == 200, second.text

        items = (await api_client.get(SESSIONS, headers=auth)).json()["items"]
        target = next(s["id"] for s in items if not s["is_current"])

        assert (await api_client.delete(f"{SESSIONS}/{target}", headers=auth)).status_code == 204


class TestSecurityActivity:
    async def test_returns_items_and_a_cursor(self, api_client, auth) -> None:
        response = await api_client.get(ACTIVITY, headers=auth)
        assert response.status_code == 200, response.text

        body = response.json()
        assert "items" in body and "next_cursor" in body
        assert body["items"], "signing in should have produced activity"

    async def test_entries_carry_the_documented_fields(self, api_client, auth) -> None:
        items = (await api_client.get(ACTIVITY, headers=auth)).json()["items"]
        for field in ("id", "action", "outcome", "occurred_at"):
            assert field in items[0], f"{field} missing from SecurityActivityEntry"
        assert items[0]["outcome"] in {"success", "failure"}

    async def test_respects_the_limit_parameter(self, api_client, auth) -> None:
        response = await api_client.get(f"{ACTIVITY}?limit=1", headers=auth)
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) <= 1

    async def test_rejects_an_out_of_range_limit(self, api_client, auth) -> None:
        assert (await api_client.get(f"{ACTIVITY}?limit=0", headers=auth)).status_code == 400

    async def test_rejects_a_malformed_cursor(self, api_client, auth) -> None:
        response = await api_client.get(f"{ACTIVITY}?cursor=nonsense", headers=auth)
        assert response.status_code == 400, response.text
