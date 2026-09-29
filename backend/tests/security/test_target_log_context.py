"""T125 — Spec 003's log lines carry who, where and which, and never the secret.

Principle VI asks two things of a log line and they pull in opposite directions: enough
context to trace one request end to end (`correlation_id`, the `X-Request-ID` echoed on
every response, plus `organization_id`, `user_id` and the target or grant it touched),
and nothing that is itself an authorization — the verification token, which the expected
DNS record *contains*, and a grant's evidence reference.

Asserted on **rendered stdout**, for the reason `test_log_leakage.py` gives: it is the only
place "after redaction" and "what an operator can read" are the same thing. The secrets
are the actual values this test was handed, not patterns.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.integration.test_verification import FakeResolver

pytestmark = [pytest.mark.security, pytest.mark.asyncio]

DISTINCTIVE_EVIDENCE = "https://acme.example/security/bounty-evidence-7f3q"


def _records(out: str) -> list[dict[str, Any]]:
    records = []
    for line in out.splitlines():
        if line.startswith("{"):
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def _audited(records: list[dict[str, Any]], action: str) -> dict[str, Any]:
    matches = [r for r in records if r.get("event") == "audit_recorded" and r["action"] == action]
    assert len(matches) == 1, f"expected one {action} line, found {len(matches)}"
    return matches[0]


async def test_each_state_change_is_traceable_and_carries_no_secret(
    tenant_client_factory: Any,
    target_payload: Any,
    grant_payload: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from src.services.targets import checkers

    client, _ = await tenant_client_factory()
    capsys.readouterr()  # registration and sign-in are test_log_leakage's subject

    project = await client.post("/api/v1/projects", json={"name": "Log context"})
    project_id = project.json()["id"]
    created = await client.post(f"/api/v1/projects/{project_id}/targets", json=target_payload())
    target_id = created.json()["id"]
    path = f"/api/v1/projects/{project_id}/targets/{target_id}/verification"

    issued = await client.post(path, json={"method": "dns_txt"})
    assert issued.status_code == 201, issued.text
    expected_record = issued.json()["expected_record"]
    token = expected_record.partition("=")[2]
    resolver = FakeResolver(txt=[expected_record])
    monkeypatch.setattr(checkers, "dns_resolver", lambda: resolver)
    checked = await client.request("PUT", path)
    assert checked.json()["outcome"] == "succeeded", checked.text

    grant = await client.post(
        "/api/v1/authorization-grants",
        json=grant_payload(evidence={"kind": "url", "ref": DISTINCTIVE_EVIDENCE}),
    )
    assert grant.status_code == 201, grant.text
    grant_id = grant.json()["id"]

    out = capsys.readouterr().out
    records = _records(out)
    assert records, "no JSON log lines were rendered — the assertions below would be vacuous"

    for action, resource_id in (
        ("target.created", target_id),
        ("target.verification_issued", target_id),
        ("target.verification_attempted", target_id),
        ("grant.recorded", grant_id),
    ):
        line = _audited(records, action)
        assert line["resource_id"] == resource_id
        assert line["organization_id"] == str(client.organization_id), action
        assert line["user_id"], action
        assert line["correlation_id"], action

    assert token and token not in out, "the verification token reached the logs"
    assert DISTINCTIVE_EVIDENCE not in out, "the grant's evidence reference reached the logs"


async def test_each_request_logs_under_its_own_request_id(
    tenant_client_factory: Any, target_payload: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """The id in the log is the one the caller was handed, so a support ticket quoting
    `X-Request-ID` finds exactly the lines for that request."""
    client, _ = await tenant_client_factory()
    project = await client.post("/api/v1/projects", json={"name": "Request ids"})
    capsys.readouterr()

    created = await client.post(
        f"/api/v1/projects/{project.json()['id']}/targets", json=target_payload()
    )

    line = _audited(_records(capsys.readouterr().out), "target.created")
    assert line["correlation_id"] == created.headers["X-Request-ID"]
