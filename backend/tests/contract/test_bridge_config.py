"""Spec 006 US3 (T025) — the bridge-configuration endpoints' contract.

`PUT /scans/{id}/bridge` and `PUT /bridge-default` set the Burp proxy bridge. The HTTP
surface is asserted here: the body shape, upsert semantics, the endpoint validation, and the
tenant-scoping failure modes. The proxy-routing behaviour itself is `test_burp_bridge.py`'s.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

pytestmark = pytest.mark.contract

_BURP = "http://burp.internal:8080"
_FIELDS = {"id", "scope", "scan_id", "kind", "upstream_endpoint", "enabled", "created_at"}


async def test_setting_a_scan_bridge_returns_the_config(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    scan_id = created.json()["id"]

    response = await api_client.put(
        f"/api/v1/scans/{scan_id}/bridge",
        headers=target["headers"],
        json={"kind": "burp", "upstream_endpoint": _BURP, "enabled": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) >= _FIELDS
    assert (body["scope"], body["scan_id"], body["enabled"]) == ("scan", scan_id, True)
    assert body["upstream_endpoint"] == _BURP


async def test_a_second_put_updates_the_same_bridge(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    scan_id = created.json()["id"]
    path = f"/api/v1/scans/{scan_id}/bridge"

    first = await api_client.put(
        path, headers=target["headers"], json={"upstream_endpoint": _BURP, "enabled": True}
    )
    second = await api_client.put(
        path,
        headers=target["headers"],
        json={"upstream_endpoint": "http://burp.internal:9090", "enabled": False},
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"], "upsert, not a second row"
    assert second.json()["enabled"] is False
    assert second.json()["upstream_endpoint"] == "http://burp.internal:9090"


async def test_setting_the_tenant_default(api_client: Any, scan_tenant: dict[str, Any]) -> None:
    response = await api_client.put(
        "/api/v1/bridge-default",
        headers=scan_tenant["headers"],
        json={"upstream_endpoint": _BURP},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scope"] == "tenant_default"
    assert body["scan_id"] is None
    assert body["enabled"] is True, "enabled defaults to true"


async def test_a_malformed_endpoint_is_422(api_client: Any, scan_tenant: dict[str, Any]) -> None:
    response = await api_client.put(
        "/api/v1/bridge-default",
        headers=scan_tenant["headers"],
        json={"upstream_endpoint": "burp.internal:8080"},  # no scheme
    )
    assert response.status_code == 422, response.text


async def test_tenant_scoping_and_authentication(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    unknown_scan = await api_client.put(
        f"/api/v1/scans/{uuid4()}/bridge",
        headers=scan_tenant["headers"],
        json={"upstream_endpoint": _BURP},
    )
    anonymous = await api_client.put(
        f"/api/v1/scans/{uuid4()}/bridge", json={"upstream_endpoint": _BURP}
    )
    anonymous_default = await api_client.put(
        "/api/v1/bridge-default", json={"upstream_endpoint": _BURP}
    )
    assert unknown_scan.status_code == 404, unknown_scan.text
    assert anonymous.status_code == 401
    assert anonymous_default.status_code == 401
