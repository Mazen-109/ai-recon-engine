"""T100 — the unavailable panels carry no count of any kind (FR-023, US3 scenario 4).

This is the one assertion in Phase 5 that is about a *missing* field, and it is worth
its own file because the failure mode is silent and severe.

Rendering `0` for findings does not read as "this capability does not exist yet". It
reads as **"we looked and found no vulnerabilities"** — a security claim the platform
has not earned and cannot support, on a product whose entire value is telling the truth
about attack surface. An absent capability and an empty result must not be
representable by the same value.

So the test does not check that the count is zero, or absent-or-zero. It walks the panel
and asserts **no numeric value exists anywhere in it**, including nested and
string-encoded numbers, because a later `"count": "0"` would satisfy a laxer check and
render identically.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

SUMMARY = "/api/v1/dashboard/summary"

#: Everything the contract permits in an unavailable panel. Anything else is a leak of
#: fabricated data into a panel whose whole purpose is to report absence.
ALLOWED_KEYS = frozenset({"state", "reason", "available_in"})


def _numeric_values(node: Any, path: str = "") -> list[str]:
    """Every numeric-looking value reachable in `node`, with its path."""
    found: list[str] = []
    if isinstance(node, bool):
        return found
    if isinstance(node, (int, float)):
        found.append(f"{path} = {node!r}")
    elif isinstance(node, str):
        if node.strip().lstrip("+-").replace(".", "", 1).isdigit():
            found.append(f"{path} = {node!r} (string-encoded)")
    elif isinstance(node, dict):
        for key, value in node.items():
            found.extend(_numeric_values(value, f"{path}.{key}" if path else key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found.extend(_numeric_values(value, f"{path}[{i}]"))
    return found


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


class TestUnavailablePanels:
    @pytest.mark.parametrize("panel", ["scans", "findings"])
    async def test_panel_reports_unavailable(self, api_client, auth, panel: str) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        assert body[panel]["state"] == "unavailable"
        assert body[panel]["reason"] == "not_yet_implemented"

    @pytest.mark.parametrize("panel", ["scans", "findings"])
    async def test_panel_contains_no_number_at_all(self, api_client, auth, panel: str) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        numbers = _numeric_values(body[panel], panel)
        assert not numbers, (
            f"the {panel} panel contains numeric values: {numbers}. A zero here reads as "
            f'"we looked and found none", which is false — the capability does not exist yet.'
        )

    @pytest.mark.parametrize("panel", ["scans", "findings"])
    async def test_panel_carries_no_unexpected_keys(self, api_client, auth, panel: str) -> None:
        body = (await api_client.get(SUMMARY, headers=auth)).json()
        extra = set(body[panel]) - ALLOWED_KEYS
        assert not extra, f"the {panel} panel carries undocumented keys: {sorted(extra)}"


class TestFirstRunProjectsPanel:
    async def test_a_new_organization_reports_zero_projects_explicitly(
        self, api_client, auth
    ) -> None:
        """The contrast that makes FR-023 coherent.

        Projects **are** implemented, so zero projects is a real, measured answer and
        the panel says `0`. The scans panel says `unavailable` instead. Both are honest;
        they are honest about different things, and the difference must be visible in
        the response rather than left to the client to infer.
        """
        body = (await api_client.get(SUMMARY, headers=auth)).json()

        assert body["projects"]["state"] == "available"
        assert body["projects"]["total"] == 0
        assert body["projects"]["active"] == 0
        assert body["projects"]["archived"] == 0
        assert body["projects"]["recent"] == []

        assert "state" in body["scans"] and body["scans"]["state"] == "unavailable"
        assert "total" not in body["scans"]
