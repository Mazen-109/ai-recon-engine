"""T033 — the scan endpoints' contract (Spec 004 `contracts/openapi.yaml`).

The MVP shipped creating a scan under its target and reading it; US3 added cancellation,
US4 retry, and US5 the two history lists (T072). The bodies are checked against the
contract's `required` lists rather than against a copy of them written here, so a field
the contract adds and the app forgets fails by name.

The refusal statuses this file asserts — `422 scan_target_ineligible` and
`409 scan_already_active` — are asserted once each at the HTTP boundary. Their behaviour
(which reasons, what gets audited, what is left behind) is `test_scan_dispatch.py`'s.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import yaml

pytestmark = pytest.mark.contract

CONTRACT_PATH = (
    Path(__file__).resolve().parents[3] / "specs" / "004-scan-engine" / "contracts" / "openapi.yaml"
)


@pytest.fixture(scope="module")
def schemas() -> dict[str, Any]:
    with CONTRACT_PATH.open(encoding="utf-8") as fh:
        return dict(yaml.safe_load(fh)["components"]["schemas"])


def _required(schemas: dict[str, Any], name: str) -> set[str]:
    """`required`, following `allOf` the way the contract composes `ScanDetail`."""
    schema = schemas[name]
    required = set(schema.get("required", []))
    for part in schema.get("allOf", []):
        if "$ref" in part:
            required |= _required(schemas, part["$ref"].rsplit("/", 1)[-1])
        required |= set(part.get("required", []))
    return required


async def test_create_answers_202_with_location_and_a_queued_scan(
    api_client: Any, scan_eligible_target: Any, schemas: dict[str, Any]
) -> None:
    target = await scan_eligible_target()
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    body = response.json()
    assert response.headers["Location"] == f"/api/v1/scans/{body['id']}"
    assert _required(schemas, "Scan") <= set(body)
    assert body["state"] == "queued"
    assert body["target_id"] == target["id"]
    assert body["target_value"] == target["value"]
    assert body["basis"] == {"form": "ownership", "grant_id": None}
    assert body["attempt_count"] == 0
    assert UUID(body["correlation_id"]) == UUID(response.headers["X-Request-ID"])


async def test_detail_carries_transitions_and_attempts(
    api_client: Any, scan_eligible_target: Any, schemas: dict[str, Any]
) -> None:
    target = await scan_eligible_target()
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    detail = await api_client.get(created.headers["Location"], headers=target["headers"])
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert _required(schemas, "ScanDetail") <= set(body)
    assert body["transitions"] == [
        {
            "from_state": None,
            "to_state": "queued",
            "reason": None,
            "attempt": None,
            "occurred_at": body["transitions"][0]["occurred_at"],
        }
    ]
    assert body["attempts"] == []
    assert body["retried_by_scan_id"] is None


async def test_a_repeated_idempotency_key_answers_200_with_the_same_scan(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    headers = {**target["headers"], "Idempotency-Key": f"key-{uuid4().hex}"}
    first = await api_client.post(target["scans_path"], headers=headers)
    again = await api_client.post(target["scans_path"], headers=headers)
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["id"] == first.json()["id"]


async def test_an_ineligible_target_is_422_scan_target_ineligible(
    api_client: Any, scan_tenant: dict[str, Any], target_payload: Any
) -> None:
    created = await api_client.post(
        scan_tenant["targets_path"], headers=scan_tenant["headers"], json=target_payload()
    )
    response = await api_client.post(
        f"{scan_tenant['targets_path']}/{created.json()['id']}/scans",
        headers=scan_tenant["headers"],
    )
    assert response.status_code == 422, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["rule"] == "scan_target_ineligible"
    assert response.json()["eligibility_reason"] == "no_authorization_basis"


async def test_a_second_active_scan_is_409_naming_the_first(
    api_client: Any, scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    first = await api_client.post(target["scans_path"], headers=target["headers"])
    second = await api_client.post(target["scans_path"], headers=target["headers"])
    assert second.status_code == 409, second.text
    assert second.json()["rule"] == "scan_already_active"
    assert second.json()["active_scan_id"] == first.json()["id"]


async def test_both_operations_require_authentication(api_client: Any) -> None:
    project_id, target_id, scan_id = uuid4(), uuid4(), uuid4()
    create = await api_client.post(f"/api/v1/projects/{project_id}/targets/{target_id}/scans")
    read = await api_client.get(f"/api/v1/scans/{scan_id}")
    assert (create.status_code, read.status_code) == (401, 401)


async def test_unknown_ids_are_404(api_client: Any, scan_tenant: dict[str, Any]) -> None:
    headers = scan_tenant["headers"]
    unknown_target = await api_client.post(
        f"{scan_tenant['targets_path']}/{uuid4()}/scans", headers=headers
    )
    unknown_project = await api_client.post(
        f"/api/v1/projects/{uuid4()}/targets/{uuid4()}/scans", headers=headers
    )
    unknown_scan = await api_client.get(f"/api/v1/scans/{uuid4()}", headers=headers)
    assert {unknown_target.status_code, unknown_project.status_code, unknown_scan.status_code} == {
        404
    }


async def test_a_target_under_a_different_project_of_the_same_tenant_is_404(
    api_client: Any, scan_tenant: dict[str, Any], scan_eligible_target: Any
) -> None:
    """The pair is resolved together: a real target named under the wrong project."""
    target = await scan_eligible_target()
    other = await api_client.post(
        "/api/v1/projects", headers=scan_tenant["headers"], json={"name": "Elsewhere"}
    )
    response = await api_client.post(
        f"/api/v1/projects/{other.json()['id']}/targets/{target['id']}/scans",
        headers=scan_tenant["headers"],
    )
    assert response.status_code == 404, response.text


# ── T059 — POST /scans/{scan_id}/cancellation ─────────────────────────────────────


async def _started(api_client: Any, target: dict[str, Any], engine: Any) -> dict[str, Any]:
    from tests.conftest import organization_id_from_token

    response = await api_client.post(target["scans_path"], headers=target["headers"])
    engine.organization_id = organization_id_from_token(
        target["headers"]["Authorization"].removeprefix("Bearer ")
    )
    return dict(response.json())


def _cancel_path(scan: dict[str, Any]) -> str:
    return f"/api/v1/scans/{scan['id']}/cancellation"


async def test_cancelling_a_queued_scan_is_200_cancelled(
    api_client: Any, scan_eligible_target: Any, engine: Any, schemas: dict[str, Any]
) -> None:
    target = await scan_eligible_target()
    scan = await _started(api_client, target, engine)
    response = await api_client.post(_cancel_path(scan), headers=target["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert _required(schemas, "Scan") <= set(body)
    assert (body["state"], body["reason"]) == ("cancelled", "cancelled_by_user")
    assert body["cancelled_by"]["id"] == body["created_by"]["id"]


async def test_cancelling_a_running_scan_is_202_cancelling_and_a_repeat_changes_nothing(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    target = await scan_eligible_target()
    scan = await _started(api_client, target, engine)
    await engine.take(UUID(scan["id"]))

    first = await api_client.post(_cancel_path(scan), headers=target["headers"])
    again = await api_client.post(_cancel_path(scan), headers=target["headers"])
    assert (first.status_code, again.status_code) == (202, 202)
    assert first.json()["state"] == again.json()["state"] == "cancelling"


async def test_cancelling_an_ended_scan_is_409_naming_the_state(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    target = await scan_eligible_target()
    scan = await _started(api_client, target, engine)
    engine.resolver.answers[target["value"]] = ["1.0.0.1"]
    await engine.drain()
    response = await api_client.post(_cancel_path(scan), headers=target["headers"])
    assert response.status_code == 409, response.text
    assert response.json()["rule"] == "scan_terminal"
    assert response.json()["state"] == "succeeded"


async def test_cancelling_an_unknown_scan_is_404(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    response = await api_client.post(
        f"/api/v1/scans/{uuid4()}/cancellation", headers=scan_tenant["headers"]
    )
    unauthenticated = await api_client.post(f"/api/v1/scans/{uuid4()}/cancellation")
    assert (response.status_code, unauthenticated.status_code) == (404, 401)


# ── T069 — POST /scans/{scan_id}/retry (test-first) ───────────────────────────────


def _retry_path(scan: dict[str, Any]) -> str:
    return f"/api/v1/scans/{scan['id']}/retry"


async def _ended(
    api_client: Any, target: dict[str, Any], engine: Any, *, answers: list[str] | None
) -> dict[str, Any]:
    """A scan that ran to a terminal state: Succeeded, or Failed when `answers` is None."""
    scan = await _started(api_client, target, engine)
    if answers is None:
        engine.resolver.answers.pop(target["value"], None)
    else:
        engine.resolver.answers[target["value"]] = answers
    await engine.drain()
    return scan


async def test_retrying_a_failed_scan_is_202_with_a_linked_new_scan(
    api_client: Any, scan_eligible_target: Any, engine: Any, schemas: dict[str, Any]
) -> None:
    target = await scan_eligible_target()
    failed = await _ended(api_client, target, engine, answers=None)

    response = await api_client.post(_retry_path(failed), headers=target["headers"])

    assert response.status_code == 202, response.text
    body = response.json()
    assert _required(schemas, "Scan") <= set(body)
    assert body["id"] != failed["id"]
    assert (body["state"], body["retry_of_scan_id"]) == ("queued", failed["id"])
    original = await api_client.get(f"/api/v1/scans/{failed['id']}", headers=target["headers"])
    assert original.json()["state"] == "failed", "the retried scan is unchanged"
    assert original.json()["retried_by_scan_id"] == body["id"]


async def test_retrying_a_blocked_scan_is_202(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    target = await scan_eligible_target()
    blocked = await _ended(api_client, target, engine, answers=["1.0.0.1", "10.0.0.1"])
    response = await api_client.post(_retry_path(blocked), headers=target["headers"])
    assert response.status_code == 202, response.text


@pytest.mark.parametrize("outcome", ["succeeded", "cancelled"])
async def test_only_failed_and_blocked_are_retryable(
    api_client: Any, scan_eligible_target: Any, engine: Any, outcome: str
) -> None:
    target = await scan_eligible_target()
    if outcome == "succeeded":
        scan = await _ended(api_client, target, engine, answers=["1.0.0.1"])
    else:
        scan = await _started(api_client, target, engine)
        await api_client.post(_cancel_path(scan), headers=target["headers"])
    response = await api_client.post(_retry_path(scan), headers=target["headers"])
    assert response.status_code == 409, response.text
    assert response.json()["rule"] == "scan_not_retryable"


async def test_a_retry_of_a_now_ineligible_target_is_422(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    """Eligibility is asked again: the retry is a new scan, not a resumption."""
    target = await scan_eligible_target()
    failed = await _ended(api_client, target, engine, answers=None)
    detail_path = target["scans_path"].removesuffix("/scans")
    current = (await api_client.get(detail_path, headers=target["headers"])).json()
    retired = await api_client.put(
        f"{detail_path}/retirement",
        headers={**target["headers"], "If-Match": str(current["version"])},
    )
    assert retired.status_code == 200, retired.text

    response = await api_client.post(_retry_path(failed), headers=target["headers"])
    assert response.status_code == 422, response.text
    assert response.json()["rule"] == "scan_target_ineligible"
    assert response.json()["eligibility_reason"] == "target_retired"


async def test_a_retry_while_the_target_has_an_active_scan_is_409(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    target = await scan_eligible_target()
    failed = await _ended(api_client, target, engine, answers=None)
    active = await api_client.post(target["scans_path"], headers=target["headers"])
    response = await api_client.post(_retry_path(failed), headers=target["headers"])
    assert response.status_code == 409, response.text
    assert response.json()["rule"] == "scan_already_active"
    assert response.json()["active_scan_id"] == active.json()["id"]


async def test_retrying_an_unknown_scan_is_404(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    response = await api_client.post(
        f"/api/v1/scans/{uuid4()}/retry", headers=scan_tenant["headers"]
    )
    assert response.status_code == 404


# ── T072 — the two history lists (US5, FR-029) ────────────────────────────────────


def _project_scans_path(scan_tenant: dict[str, Any]) -> str:
    return f"/api/v1/projects/{scan_tenant['project_id']}/scans"


async def _cancelled(api_client: Any, target: dict[str, Any]) -> dict[str, Any]:
    """A scan that ended at once: created Queued, then cancelled before any worker ran."""
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    assert created.status_code == 202, created.text
    cancelled = await api_client.post(_cancel_path(created.json()), headers=target["headers"])
    assert cancelled.status_code == 200, cancelled.text
    return dict(cancelled.json())


async def test_a_target_lists_its_scans_newest_first(
    api_client: Any, scan_eligible_target: Any, schemas: dict[str, Any]
) -> None:
    target = await scan_eligible_target()
    first = await _cancelled(api_client, target)
    second = await _cancelled(api_client, target)

    response = await api_client.get(target["scans_path"], headers=target["headers"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert _required(schemas, "ScanPage") <= set(body)
    assert [scan["id"] for scan in body["items"]] == [second["id"], first["id"]]
    assert all(_required(schemas, "Scan") <= set(scan) for scan in body["items"])
    assert body["items"][0]["created_by"]["display_name"]
    assert body["next_cursor"] is None


async def test_the_state_filter_is_repeatable_and_returns_the_union(
    api_client: Any, scan_eligible_target: Any, engine: Any
) -> None:
    target = await scan_eligible_target()
    cancelled = await _cancelled(api_client, target)
    failed = await _ended(api_client, target, engine, answers=None)
    succeeded = await _ended(api_client, target, engine, answers=["1.0.0.1"])
    path, headers = target["scans_path"], target["headers"]

    one = await api_client.get(f"{path}?state=failed", headers=headers)
    both = await api_client.get(f"{path}?state=failed&state=cancelled", headers=headers)
    every = await api_client.get(path, headers=headers)

    assert [scan["id"] for scan in one.json()["items"]] == [failed["id"]]
    assert {scan["id"] for scan in both.json()["items"]} == {failed["id"], cancelled["id"]}
    assert len(every.json()["items"]) == 3
    assert succeeded["id"] in {scan["id"] for scan in every.json()["items"]}


async def test_an_unknown_state_is_refused(api_client: Any, scan_eligible_target: Any) -> None:
    target = await scan_eligible_target()
    response = await api_client.get(
        f"{target['scans_path']}?state=paused", headers=target["headers"]
    )
    assert response.status_code in {400, 422}, response.text


async def test_a_project_lists_every_targets_scans_including_a_retired_ones(
    api_client: Any, scan_tenant: dict[str, Any], scan_eligible_target: Any
) -> None:
    """US5 AS2: retiring a target takes it out of scope, not out of the record."""
    kept = await scan_eligible_target()
    retiring = await scan_eligible_target()
    kept_scan = await _cancelled(api_client, kept)
    retired_scan = await _cancelled(api_client, retiring)
    detail_path = retiring["scans_path"].removesuffix("/scans")
    current = (await api_client.get(detail_path, headers=retiring["headers"])).json()
    retired = await api_client.put(
        f"{detail_path}/retirement",
        headers={**retiring["headers"], "If-Match": str(current["version"])},
    )
    assert retired.status_code == 200, retired.text

    project = await api_client.get(_project_scans_path(scan_tenant), headers=scan_tenant["headers"])
    retired_history = await api_client.get(retiring["scans_path"], headers=retiring["headers"])

    assert project.status_code == 200, project.text
    assert [scan["id"] for scan in project.json()["items"]] == [retired_scan["id"], kept_scan["id"]]
    assert [scan["id"] for scan in retired_history.json()["items"]] == [retired_scan["id"]]


async def test_each_target_lists_only_its_own_scans(
    api_client: Any, scan_eligible_target: Any
) -> None:
    one = await scan_eligible_target()
    other = await scan_eligible_target()
    mine = await _cancelled(api_client, one)
    await _cancelled(api_client, other)

    response = await api_client.get(one["scans_path"], headers=one["headers"])

    assert [scan["id"] for scan in response.json()["items"]] == [mine["id"]]


async def test_both_lists_page_with_a_cursor(
    api_client: Any, scan_tenant: dict[str, Any], scan_eligible_target: Any
) -> None:
    target = await scan_eligible_target()
    created = [(await _cancelled(api_client, target))["id"] for _ in range(3)]

    for path in (target["scans_path"], _project_scans_path(scan_tenant)):
        first = (await api_client.get(f"{path}?limit=2", headers=target["headers"])).json()
        rest = await api_client.get(
            f"{path}?limit=2&cursor={first['next_cursor']}", headers=target["headers"]
        )
        seen = [scan["id"] for scan in first["items"] + rest.json()["items"]]
        assert seen == list(reversed(created)), path
        assert rest.json()["next_cursor"] is None


async def test_a_malformed_cursor_and_an_out_of_range_limit_are_400(
    api_client: Any, scan_tenant: dict[str, Any]
) -> None:
    path, headers = _project_scans_path(scan_tenant), scan_tenant["headers"]
    cursor = await api_client.get(f"{path}?cursor=not-a-cursor", headers=headers)
    limit = await api_client.get(f"{path}?limit=101", headers=headers)
    assert (cursor.status_code, limit.status_code) == (400, 400)


async def test_the_lists_require_authentication_and_answer_404_for_unknown_owners(
    api_client: Any, scan_tenant: dict[str, Any], scan_eligible_target: Any
) -> None:
    headers = scan_tenant["headers"]
    target = await scan_eligible_target()
    other = await api_client.post("/api/v1/projects", headers=headers, json={"name": "Elsewhere"})

    anonymous = await api_client.get(_project_scans_path(scan_tenant))
    unknown_project = await api_client.get(f"/api/v1/projects/{uuid4()}/scans", headers=headers)
    unknown_target = await api_client.get(
        f"{scan_tenant['targets_path']}/{uuid4()}/scans", headers=headers
    )
    wrong_project = await api_client.get(
        f"/api/v1/projects/{other.json()['id']}/targets/{target['id']}/scans", headers=headers
    )

    assert anonymous.status_code == 401
    assert {
        unknown_project.status_code,
        unknown_target.status_code,
        wrong_project.status_code,
    } == {404}
