"""Spec 006 US4 (T028) — the payload endpoints' contract.

`POST /payloads` generates, `GET /payloads` lists, `GET /payloads/{id}` downloads. The HTTP
surface is asserted here: the created body's shape, the download carrying the bytes the list
omits, and the tenant-scoping and authentication failure modes. The gating behaviour itself
(basis refusal, backend-unavailable) is `test_payload_generation.py`'s.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest

from src.services.scans.backends.hexstrike.step import set_client_factory
from tests.doubles.hexstrike_double import HexStrikeDouble

pytestmark = pytest.mark.contract

_PAYLOAD = {"payload": "linux/x64/shell_reverse_tcp", "format": "elf"}
_FIELDS = {
    "id",
    "engagement_target_id",
    "project_id",
    "kind",
    "format",
    "basis",
    "basis_grant_id",
    "byte_size",
    "created_at",
}


@pytest.fixture
def _backend() -> Iterator[HexStrikeDouble]:
    double = HexStrikeDouble()
    set_client_factory(double.client_factory())
    yield double
    set_client_factory(None)


async def test_generating_a_payload_returns_the_artifact(
    api_client: Any, scan_eligible_target: Any, _backend: HexStrikeDouble
) -> None:
    target = await scan_eligible_target("grant")
    response = await api_client.post(
        "/api/v1/payloads",
        headers=target["headers"],
        json={"engagement_target_id": target["id"], **_PAYLOAD},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) >= _FIELDS
    assert body["kind"] == "msfvenom_payload"
    assert body["basis"] in {"ownership", "grant"}
    assert "content" not in body


async def test_the_download_carries_the_bytes_the_list_omits(
    api_client: Any, scan_eligible_target: Any, _backend: HexStrikeDouble
) -> None:
    target = await scan_eligible_target("grant")
    created = await api_client.post(
        "/api/v1/payloads",
        headers=target["headers"],
        json={"engagement_target_id": target["id"], **_PAYLOAD},
    )
    artifact_id = created.json()["id"]

    download = await api_client.get(f"/api/v1/payloads/{artifact_id}", headers=target["headers"])
    assert download.status_code == 200, download.text
    assert download.json()["content"], "the single-artifact read is the download"

    listed = await api_client.get("/api/v1/payloads", headers=target["headers"])
    assert listed.status_code == 200, listed.text
    [row] = [r for r in listed.json() if r["id"] == artifact_id]
    assert "content" not in row, "the list never carries the bytes"


async def test_an_unknown_engagement_is_404(
    api_client: Any, scan_tenant: dict[str, Any], _backend: HexStrikeDouble
) -> None:
    response = await api_client.post(
        "/api/v1/payloads",
        headers=scan_tenant["headers"],
        json={"engagement_target_id": str(uuid4()), **_PAYLOAD},
    )
    assert response.status_code == 404, response.text


async def test_an_unknown_artifact_is_404(api_client: Any, scan_tenant: dict[str, Any]) -> None:
    response = await api_client.get(f"/api/v1/payloads/{uuid4()}", headers=scan_tenant["headers"])
    assert response.status_code == 404, response.text


async def test_authentication_is_required(api_client: Any) -> None:
    created = await api_client.post(
        "/api/v1/payloads", json={"engagement_target_id": str(uuid4()), **_PAYLOAD}
    )
    listed = await api_client.get("/api/v1/payloads")
    one = await api_client.get(f"/api/v1/payloads/{uuid4()}")
    assert created.status_code == 401
    assert listed.status_code == 401
    assert one.status_code == 401
