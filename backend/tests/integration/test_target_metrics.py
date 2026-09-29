"""T126 — Spec 003's operating metrics, observed through the requests that move them.

Two kinds, asserted two ways. The counters live in the in-process registry, so they are
read back from `metrics.snapshot()` as a delta across the request. The gauges are log-only
by design (see `metrics.gauge`), so they are read from the rendered log stream — which is
also the only place the organization dimension exists, and asserting it there is the
point: a per-tenant level that did not carry its tenant would be one number for everyone.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.core import metrics
from src.services.targets import checkers
from tests.conftest import VALID_PASSWORD, organization_id_from_token
from tests.integration.test_verification import (
    PROJECTS,
    FakeResolver,
    _add,
    _issue,
    _resolve,
    _verification_path,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
async def signed_in(api_client: Any, confirmed_user: str, clean_redis: None) -> dict[str, Any]:
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}
    created = await api_client.post(PROJECTS, headers=headers, json={"name": "Metrics"})
    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "targets_path": f"{PROJECTS}/{created.json()['id']}/targets",
    }


def _gauges(out: str, name: str) -> list[dict[str, Any]]:
    records = []
    for line in out.splitlines():
        if line.startswith("{"):
            record = json.loads(line)
            if record.get("event") == "metric_gauge" and record.get("metric") == name:
                records.append(record)
    return records


def _counter(name: str, **labels: str) -> int:
    rendered = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
    return int(metrics.snapshot()["counters"].get(f"{name}{{{rendered}}}", 0))


async def test_the_inventory_gauge_follows_each_change(
    api_client: Any, signed_in: dict[str, Any], target_payload: Any, capsys: Any
) -> None:
    capsys.readouterr()
    target = await _add(api_client, signed_in, target_payload)

    after_create = {
        r["status"]: r["value"] for r in _gauges(capsys.readouterr().out, "targets_by_status")
    }
    assert after_create["unverified"] == 1
    assert after_create["retired"] == 0, "a zero must be reported, or it never goes back down"

    retired = await api_client.put(
        f"{signed_in['targets_path']}/{target['id']}/retirement",
        headers={**signed_in["headers"], "If-Match": str(target["version"])},
    )
    assert retired.status_code == 200, retired.text

    records = _gauges(capsys.readouterr().out, "targets_by_status")
    assert {r["status"]: r["value"] for r in records} == {
        **dict.fromkeys(after_create, 0),
        "retired": 1,
    }
    assert {r["organization_id"] for r in records} == {str(signed_in["organization_id"])}


async def test_verification_outcomes_are_counted_by_method_and_outcome(
    api_client: Any,
    signed_in: dict[str, Any],
    target_payload: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = await _add(api_client, signed_in, target_payload)
    await _issue(api_client, signed_in, target["id"])
    resolver = FakeResolver(txt=["recon-verify=not-the-token"])
    monkeypatch.setattr(checkers, "dns_resolver", lambda: resolver)
    labels = {"method": "dns_txt", "outcome": "record_mismatch"}
    before = _counter(metrics.VERIFICATION_ATTEMPTS, **labels)

    checked = await api_client.put(
        _verification_path(signed_in, target["id"]), headers=signed_in["headers"]
    )

    assert checked.json()["outcome"] == "record_mismatch", checked.text
    assert _counter(metrics.VERIFICATION_ATTEMPTS, **labels) == before + 1


async def test_every_eligibility_answer_is_counted_by_reason(
    api_client: Any, signed_in: dict[str, Any], target_payload: Any
) -> None:
    target = await _add(api_client, signed_in, target_payload)
    refused = {"eligible": "false", "reason": "no_authorization_basis"}
    unmatched = {"eligible": "false", "reason": "no_matching_target"}
    before = (
        _counter(metrics.ELIGIBILITY_DECISIONS, **refused),
        _counter(metrics.ELIGIBILITY_DECISIONS, **unmatched),
    )

    await _resolve(signed_in["organization_id"], target["value"])
    await _resolve(signed_in["organization_id"], "not a host at all")

    assert _counter(metrics.ELIGIBILITY_DECISIONS, **refused) == before[0] + 1
    assert _counter(metrics.ELIGIBILITY_DECISIONS, **unmatched) == before[1] + 1


async def test_the_grant_horizon_is_reported_and_clears_on_revocation(
    api_client: Any, signed_in: dict[str, Any], grant_payload: Any, capsys: Any
) -> None:
    capsys.readouterr()
    recorded = await api_client.post(
        "/api/v1/authorization-grants", headers=signed_in["headers"], json=grant_payload()
    )
    assert recorded.status_code == 201, recorded.text

    (live,) = _gauges(capsys.readouterr().out, "grant_expiry_horizon_seconds")
    assert live["state"] == "live"
    assert 89 * 86400 < live["value"] <= 90 * 86400

    revoked = await api_client.delete(
        f"/api/v1/authorization-grants/{recorded.json()['id']}", headers=signed_in["headers"]
    )
    assert revoked.status_code == 200, revoked.text

    (after,) = _gauges(capsys.readouterr().out, "grant_expiry_horizon_seconds")
    assert (after["state"], after["value"]) == ("none_live", 0)
