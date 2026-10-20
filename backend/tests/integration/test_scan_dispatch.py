"""T035, T038, T050, T054 — creating a scan, and refusing to (FR-002 to FR-008).

**The basis path, so every class here is test-first under Principle IV.** What each one
holds:

* a created scan carries the basis the eligibility answer named, for both bases, and its
  scan, creation transition, instruction and audit entry commit together or not at all;
* a refusal — for **every** ineligible reason Spec 003 defines — creates nothing, answers
  `422` with the reason verbatim, and leaves a `scan.refused` entry that survives the
  request's rollback;
* FR-007 and FR-008 hold under concurrency, because the database decides them.

Rows are read back as the owner, so an assertion that nothing exists cannot be satisfied
by RLS hiding something that does.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from src.services.scans import dispatch
from src.services.targets.eligibility import ELIGIBLE_REASONS, Decision, EligibilityResolver, Reason
from tests.conftest import role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _owner_rows(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session:
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()]


async def _scans_of(target_id: str) -> list[dict[str, Any]]:
    return await _owner_rows("SELECT * FROM scans WHERE target_id = :t", t=UUID(target_id))


async def _instructions_for(scan_ids: list[UUID]) -> list[dict[str, Any]]:
    if not scan_ids:
        return []
    return await _owner_rows(
        "SELECT * FROM outbox_instructions WHERE subject_id = ANY(:ids)", ids=scan_ids
    )


async def _refusals(target_id: str) -> list[dict[str, Any]]:
    return await _owner_rows(
        "SELECT * FROM audit_entries WHERE action = 'scan.refused'"
        " AND metadata->>'target_id' = :t ORDER BY occurred_at",
        t=target_id,
    )


class TestACreatedScanCarriesItsBasis:
    """T035, FR-003 — the snapshot, for both of Principle II's bases."""

    @pytest.mark.parametrize("basis", ["ownership", "grant"])
    async def test_the_basis_is_snapshotted_from_the_eligibility_answer(
        self, api_client: Any, scan_eligible_target: Any, basis: str
    ) -> None:
        target = await scan_eligible_target(basis)
        response = await api_client.post(target["scans_path"], headers=target["headers"])
        assert response.status_code == 202, response.text

        [scan] = await _scans_of(target["id"])
        assert scan["basis"] == basis
        assert scan["basis_target_id"] == UUID(target["id"])
        expected_grant = UUID(target["grant_id"]) if basis == "grant" else None
        assert scan["basis_grant_id"] == expected_grant
        assert response.json()["basis"]["grant_id"] == (
            str(expected_grant) if expected_grant else None
        )

    async def test_scan_transition_instruction_and_audit_commit_together(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        response = await api_client.post(target["scans_path"], headers=target["headers"])
        scan_id = UUID(response.json()["id"])

        transitions = await _owner_rows(
            "SELECT from_state, to_state FROM scan_transitions WHERE scan_id = :s", s=scan_id
        )
        [instruction] = await _instructions_for([scan_id])
        audits = await _owner_rows(
            "SELECT actor_user_id, metadata, correlation_id FROM audit_entries"
            " WHERE action = 'scan.created' AND resource_id = :s",
            s=scan_id,
        )
        assert transitions == [{"from_state": None, "to_state": "queued"}]
        assert (instruction["kind"], instruction["status"]) == ("scan.run", "pending")
        assert instruction["correlation_id"] == UUID(response.json()["correlation_id"])
        [audit] = audits
        assert audit["actor_user_id"] is not None
        assert audit["metadata"]["basis"] == "ownership"
        assert audit["metadata"]["target_id"] == target["id"]
        assert audit["correlation_id"] == instruction["correlation_id"]

    async def test_a_failure_before_commit_leaves_no_scan_and_no_instruction(
        self, api_client: Any, scan_eligible_target: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """FR-004, US1 AS6 — the scan is flushed, then the transaction fails."""
        target = await scan_eligible_target()

        async def explode(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("injected after flush")

        monkeypatch.setattr(dispatch, "record_scan_audit", explode)
        # The in-process transport re-raises an unhandled error rather than rendering the
        # 500 a real server would send; what matters is what the database kept.
        with pytest.raises(RuntimeError, match="injected after flush"):
            await api_client.post(target["scans_path"], headers=target["headers"])

        assert await _scans_of(target["id"]) == []
        orphaned = await _owner_rows(
            "SELECT o.id FROM outbox_instructions o LEFT JOIN scans s ON s.id = o.subject_id"
            " WHERE o.kind = 'scan.run' AND s.id IS NULL AND o.organization_id = :org",
            org=UUID(await _org_of(target["id"])),
        )
        assert orphaned == []


async def _org_of(target_id: str) -> str:
    [row] = await _owner_rows(
        "SELECT organization_id FROM targets WHERE id = :t", t=UUID(target_id)
    )
    return str(row["organization_id"])


class TestIdempotency:
    """T038, FR-007 — one key, one scan, for 24 hours."""

    async def test_concurrent_requests_with_one_key_produce_one_scan(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        headers = {**target["headers"], "Idempotency-Key": f"race-{uuid4().hex}"}
        first, second = await asyncio.gather(
            api_client.post(target["scans_path"], headers=headers),
            api_client.post(target["scans_path"], headers=headers),
        )
        assert sorted((first.status_code, second.status_code)) == [200, 202]
        assert first.json()["id"] == second.json()["id"]
        assert len(await _scans_of(target["id"])) == 1
        assert await _refusals(target["id"]) == [], "a key replay is not a refusal"

    async def test_a_key_older_than_24_hours_names_a_new_scan(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        key = f"old-{uuid4().hex}"
        headers = {**target["headers"], "Idempotency-Key": key}
        first = await api_client.post(target["scans_path"], headers=headers)
        async with role_sessions("migration_database_url")() as session, session.begin():
            # End it and age it: a scan a day old has long since finished.
            await session.execute(
                text(
                    "UPDATE scans SET state = 'cancelled', reason = 'cancelled_by_user',"
                    " finished_at = now(), created_at = now() - interval '25 hours'"
                    " WHERE id = :s"
                ),
                {"s": UUID(first.json()["id"])},
            )
        again = await api_client.post(target["scans_path"], headers=headers)
        assert again.status_code == 202, again.text
        assert again.json()["id"] != first.json()["id"]


#: Every reason the resolver can refuse with. Derived from Spec 003's enum, so a reason
#: added there joins this table without anyone editing it (T050).
REFUSALS = sorted(reason.value for reason in Reason if reason not in ELIGIBLE_REASONS)


class TestEveryIneligibleReasonIsRefused:
    """T050, FR-002, FR-006, SC-002 — refused before a scan exists, and audited."""

    @pytest.mark.parametrize("reason", REFUSALS)
    async def test_the_reason_is_returned_verbatim_and_nothing_is_created(
        self,
        api_client: Any,
        scan_eligible_target: Any,
        monkeypatch: pytest.MonkeyPatch,
        reason: str,
    ) -> None:
        """An eligible target, then the resolver says *no* with `reason`.

        Starting from an eligible target is the point: the refusal must come from the
        answer, not from anything else about the row.
        """
        target = await scan_eligible_target()

        async def refuse(self: Any, candidate: str) -> Decision:
            return Decision.deny(Reason(reason))

        monkeypatch.setattr(EligibilityResolver, "resolve", refuse)
        response = await api_client.post(target["scans_path"], headers=target["headers"])

        assert response.status_code == 422, response.text
        assert response.json()["rule"] == "scan_target_ineligible"
        assert response.json()["eligibility_reason"] == reason
        assert await _scans_of(target["id"]) == []
        [refusal] = await _refusals(target["id"])
        assert refusal["resource_id"] is None
        assert refusal["outcome"] == "failure"
        assert refusal["metadata"]["eligibility_reason"] == reason

    async def test_an_attested_target_is_refused_for_having_no_basis(
        self, api_client: Any, scan_tenant: dict[str, Any], target_payload: Any
    ) -> None:
        """FR-046 through the real resolver: a claim is never a basis."""
        created = await api_client.post(
            scan_tenant["targets_path"], headers=scan_tenant["headers"], json=target_payload()
        )
        target_id = created.json()["id"]
        response = await api_client.post(
            f"{scan_tenant['targets_path']}/{target_id}/scans", headers=scan_tenant["headers"]
        )
        assert response.json()["eligibility_reason"] == "no_authorization_basis"
        assert await _scans_of(target_id) == []
        assert len(await _refusals(target_id)) == 1

    async def test_a_revoked_grant_is_refused_through_the_real_resolver(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target("grant")
        revoked = await api_client.delete(
            f"/api/v1/authorization-grants/{target['grant_id']}", headers=target["headers"]
        )
        assert revoked.status_code == 200, revoked.text
        response = await api_client.post(target["scans_path"], headers=target["headers"])
        assert response.status_code == 422
        assert response.json()["eligibility_reason"] == "grant_revoked"
        assert await _scans_of(target["id"]) == []


class TestOneActiveScanPerTarget:
    """T054, FR-008, research R9 — the partial unique index decides."""

    async def test_a_second_request_is_409_and_audited(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        first = await api_client.post(target["scans_path"], headers=target["headers"])
        second = await api_client.post(target["scans_path"], headers=target["headers"])
        assert second.status_code == 409
        assert second.json()["active_scan_id"] == first.json()["id"]
        [refusal] = await _refusals(target["id"])
        assert refusal["metadata"]["reason"] == "scan_already_active"

    async def test_two_concurrent_creates_produce_exactly_one_scan(
        self, api_client: Any, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        responses = await asyncio.gather(
            *(api_client.post(target["scans_path"], headers=target["headers"]) for _ in range(2))
        )
        assert sorted(r.status_code for r in responses) == [202, 409]
        [scan] = await _scans_of(target["id"])
        loser = next(r for r in responses if r.status_code == 409)
        assert loser.json()["active_scan_id"] == str(scan["id"])


class TestUserRetry:
    """T070, FR-026 — a retry is a new scan, linked, and audited as one."""

    async def test_a_retry_is_audited_naming_both_scans(
        self, api_client: Any, scan_eligible_target: Any, engine: Any
    ) -> None:
        target = await scan_eligible_target()
        failed = await api_client.post(target["scans_path"], headers=target["headers"])
        [row] = await _owner_rows(
            "SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"])
        )
        engine.organization_id = row["organization_id"]
        await engine.drain()  # no resolver answer: Failed `unresolvable`

        retried = await api_client.post(
            f"/api/v1/scans/{failed.json()['id']}/retry", headers=target["headers"]
        )
        assert retried.status_code == 202, retried.text
        [audit] = await _owner_rows(
            "SELECT actor_user_id, metadata FROM audit_entries"
            " WHERE action = 'scan.retried' AND resource_id = :s",
            s=UUID(retried.json()["id"]),
        )
        assert audit["actor_user_id"] is not None
        assert audit["metadata"]["retry_of_scan_id"] == failed.json()["id"]
        [created] = await _owner_rows(
            "SELECT id FROM audit_entries WHERE action = 'scan.created' AND resource_id = :s",
            s=UUID(retried.json()["id"]),
        )
        assert created, "a retry is also an ordinary creation"
