"""Spec 006 T018 — the HexStrike API surface: `profile` on creation, and observations.

Two additions to the Spec 004 scan surface, asserted at the HTTP boundary:

* `POST .../scans` accepts an optional `{ "profile": ... }`, echoes it on the scan body, and
  refuses an unknown profile at creation with `422 scan_profile_unknown` — never a worker
  crash later. The gate-then-tools ordering itself is `test_hexstrike_step.py`'s; here we
  assert only that the boundary carries the profile through.
* `GET /scans/{scan_id}/observations` returns a recon scan's stored findings, each carrying
  the basis in force at dispatch, and is `404` for a foreign scan. The store-side behaviour
  is `test_recon_happy_path.py`'s; here we assert the read surface and its tenant scoping.

The recon run uses the same recorded HexStrike double as the happy path, so no live
offensive host is ever contacted (constitution Principle IV).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest

from src.services.scans.backends.hexstrike.step import set_client_factory
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, organization_id_from_token
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = pytest.mark.contract


@pytest.fixture
def hexstrike() -> Iterator[HexStrikeDouble]:
    double = HexStrikeDouble()
    set_client_factory(double.client_factory())
    yield double
    set_client_factory(None)


async def test_profile_is_accepted_and_echoed_on_the_scan(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    response = await api_client.post(
        target["scans_path"], headers=target["headers"], json={"profile": "recon"}
    )
    assert response.status_code == 202, response.text
    assert response.json()["profile"] == "recon"


async def test_no_body_is_the_profileless_path(api_client: Any, scan_eligible_target: Any) -> None:
    """The pre-006 behaviour is unchanged: no body, no profile, nothing stored."""
    target = await scan_eligible_target()
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    assert response.json()["profile"] is None


async def test_an_unknown_profile_is_422_scan_profile_unknown(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    response = await api_client.post(
        target["scans_path"], headers=target["headers"], json={"profile": "nowhere"}
    )
    assert response.status_code == 422, response.text
    assert response.json()["rule"] == "scan_profile_unknown"


async def test_observations_of_a_fresh_scan_are_an_empty_list(
    api_client: Any, scan_eligible_target: Any
) -> None:
    """A scan that has run nothing yet has no observations — an empty list, not a 404."""
    target = await scan_eligible_target()
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    response = await api_client.get(
        f"/api/v1/scans/{created.json()['id']}/observations", headers=target["headers"]
    )
    assert response.status_code == 200, response.text
    assert response.json() == []


async def test_a_recon_scan_lists_its_attributed_observations(
    api_client: Any, engine: InlineEngine, hexstrike: HexStrikeDouble, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target("ownership")
    created = await api_client.post(
        target["scans_path"], headers=target["headers"], json={"profile": "recon"}
    )
    assert created.status_code == 202, created.text
    scan = created.json()

    engine.organization_id = organization_id_from_token(
        target["headers"]["Authorization"].removeprefix("Bearer ")
    )
    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    await engine.drain()

    response = await api_client.get(
        f"/api/v1/scans/{scan['id']}/observations", headers=target["headers"]
    )
    assert response.status_code == 200, response.text
    rows = response.json()
    assert {row["tool"] for row in rows} == {"subfinder", "dnsx", "httpx", "naabu"}
    assert all(row["basis"] == "ownership" for row in rows), "every observation names its basis"
    assert all(row["scan_id"] == scan["id"] for row in rows)


async def test_observations_require_authentication_and_are_404_for_unknown_scans(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    """Cross-tenant access (a real scan of another organization) is covered by the
    cross-tenant matrix, which discovers this route from the OpenAPI schema; here we pin
    the unknown-id and unauthenticated boundaries."""
    unknown = await api_client.get(
        f"/api/v1/scans/{uuid4()}/observations", headers=scan_tenant["headers"]
    )
    anonymous = await api_client.get(f"/api/v1/scans/{uuid4()}/observations")
    assert (unknown.status_code, anonymous.status_code) == (404, 401)
