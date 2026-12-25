"""T036, T041a, T043, T044, T051, T052 — a scan run by the worker, inline.

The relay's `run_once()` and the task body run in the test's loop (`InlineEngine` in
conftest), with the preflight resolver replaced by a table. Nothing here touches a broker
or a real name server; `test_celery_roundtrip.py` is the one test that uses a real worker.

**The per-step guard classes are test-first under Principle IV**: they are SC-004 — zero
scans take a step against a target that was not eligible at that moment. Each one arranges
a scan that was eligible when created and is not by the time a worker reaches it, and
asserts the scan ends **Blocked**, with the reason, without an attempt where none should
have started, and with `scan.blocked` in the audit log.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from ipaddress import ip_address
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from src.repositories.base import OrganizationContext
from src.services.scans import execution
from src.services.scans.resolver import Resolution, Resolved, TableResolver, Transient
from src.services.targets.eligibility import Decision, EligibilityResolver, Reason
from tests.conftest import ROUTABLE_IPV4_ADDRESS, InlineEngine, role_sessions

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def _owner(sql: str, **params: Any) -> list[dict[str, Any]]:
    async with role_sessions("migration_database_url")() as session, session.begin():
        result = await session.execute(text(sql), params)
        return [dict(row) for row in result.mappings()] if result.returns_rows else []


async def _start(api_client: Any, engine: InlineEngine, target: dict[str, Any]) -> dict[str, Any]:
    """Create a scan through the API and point the engine at its organization."""
    response = await api_client.post(target["scans_path"], headers=target["headers"])
    assert response.status_code == 202, response.text
    [row] = await _owner("SELECT organization_id FROM targets WHERE id = :t", t=UUID(target["id"]))
    engine.organization_id = row["organization_id"]
    engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS]
    return dict(response.json())


async def _detail(api_client: Any, target: dict[str, Any], scan_id: str) -> dict[str, Any]:
    response = await api_client.get(f"/api/v1/scans/{scan_id}", headers=target["headers"])
    assert response.status_code == 200, response.text
    return dict(response.json())


def _path(detail: dict[str, Any]) -> list[tuple[str | None, str, str | None]]:
    return [(t["from_state"], t["to_state"], t["reason"]) for t in detail["transitions"]]


async def _audits(scan_id: str, action: str) -> list[dict[str, Any]]:
    return await _owner(
        "SELECT actor_user_id, metadata FROM audit_entries WHERE resource_id = :s AND action = :a",
        s=UUID(scan_id),
        a=action,
    )


class TestTheHappyPath:
    """T036 — Queued → Running → Succeeded, with the resolved set on attempt 1."""

    @pytest.mark.parametrize("basis", ["ownership", "grant"])
    async def test_a_scan_runs_to_succeeded(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any, basis: str
    ) -> None:
        target = await scan_eligible_target(basis)
        scan = await _start(api_client, engine, target)
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "succeeded"
        assert _path(detail) == [
            (None, "queued", None),
            ("queued", "running", None),
            ("running", "succeeded", None),
        ]
        [attempt] = detail["attempts"]
        assert attempt["number"] == 1
        assert attempt["outcome"] == "succeeded"
        expected = [ROUTABLE_IPV4_ADDRESS] if basis == "ownership" else [target["value"]]
        assert attempt["resolved_addresses"] == expected
        assert detail["started_at"] and detail["finished_at"]

        [audit] = await _audits(scan["id"], "scan.succeeded")
        assert audit["actor_user_id"] is None, "an outcome is the system's, not the user's"
        assert audit["metadata"]["originating_user_id"] == detail["created_by"]["id"]
        assert audit["metadata"]["basis"] == basis

    async def test_the_take_sets_the_lease_and_deadline_and_arms_a_lease_check(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        [(_, instruction_id, org)] = await engine.relay_mine()

        context = OrganizationContext(org)
        async with execution.tenant_transaction(context) as session:
            from src.repositories.outbox import OutboxRepository

            instruction = await OutboxRepository(session, context).get(instruction_id)
            assert instruction is not None
            taken = await execution._take(session, context, instruction, "worker-under-test")
        assert taken is not None and taken.attempt == 1

        [row] = await _owner(
            "SELECT state, lease_owner, lease_expires_at > now() AS leased,"
            " deadline_at > now() + interval '14 minutes' AS deadline_set, attempt_count"
            " FROM scans WHERE id = :s",
            s=UUID(scan["id"]),
        )
        assert row == {
            "state": "running",
            "lease_owner": "worker-under-test",
            "leased": True,
            "deadline_set": True,
            "attempt_count": 1,
        }
        checks = await _owner(
            "SELECT available_at > now() + interval '45 seconds' AS later FROM outbox_instructions"
            " WHERE subject_id = :s AND kind = 'scan.lease_check'",
            s=UUID(scan["id"]),
        )
        assert checks == [{"later": True}]


class TestDuplicateDelivery:
    """T043, FR-016 — delivering one instruction twice runs one attempt."""

    async def test_sequential_redelivery_does_nothing(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        [(_, instruction_id, org)] = await engine.relay_mine()
        await engine.deliver(instruction_id, org)
        await _owner(
            "UPDATE outbox_instructions SET status = 'dispatched' WHERE id = :i", i=instruction_id
        )
        await engine.deliver(instruction_id, org)

        detail = await _detail(api_client, target, scan["id"])
        assert len(detail["attempts"]) == 1
        assert [t["to_state"] for t in detail["transitions"]].count("succeeded") == 1

    async def test_concurrent_redelivery_runs_one_attempt(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        [(_, instruction_id, org)] = await engine.relay_mine()
        await asyncio.gather(
            engine.deliver(instruction_id, org), engine.deliver(instruction_id, org)
        )

        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "succeeded"
        assert len(detail["attempts"]) == 1
        assert len(await _audits(scan["id"], "scan.succeeded")) == 1


class _HeldResolver(TableResolver):
    """Holds each lookup open for a moment and records how many overlap."""

    def __init__(self, hold: float) -> None:
        super().__init__()
        self.hold = hold
        self.in_flight = 0
        self.max_in_flight = 0

    async def resolve(self, name: str) -> Resolution:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(self.hold)
            return Resolved((ip_address(ROUTABLE_IPV4_ADDRESS),))
        finally:
            self.in_flight -= 1


class TestTheOrganizationLimit:
    """T044, FR-019, SC-011 — at most N Running per organization, and nothing is lost."""

    async def test_six_scans_under_a_limit_of_two(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        scan_settings: Callable[..., None],
    ) -> None:
        scan_settings(SCAN_MAX_RUNNING_PER_ORG=2, SCAN_CAPACITY_WAIT_SECONDS=0.1)
        held = _HeldResolver(hold=0.4)
        from src.services.scans.resolver import set_resolver

        set_resolver(held)
        engine.resolver = held
        targets = [await scan_eligible_target() for _ in range(6)]
        scans = [await _start(api_client, engine, target) for target in targets]
        ids = [UUID(scan["id"]) for scan in scans]

        observed: list[int] = []

        async def observe() -> None:
            while True:
                [row] = await _owner(
                    "SELECT count(*) AS n FROM scans WHERE id = ANY(:ids) AND state = 'running'",
                    ids=ids,
                )
                observed.append(row["n"])
                await asyncio.sleep(0.03)

        watcher = asyncio.create_task(observe())
        try:
            for _ in range(200):
                batch = await engine.relay_mine()
                mine = [b for b in batch if b[2] == engine.organization_id]
                await asyncio.gather(*(engine.deliver(i, o) for _, i, o in mine))
                states = await _owner("SELECT state FROM scans WHERE id = ANY(:ids)", ids=ids)
                if all(s["state"] == "succeeded" for s in states):
                    break
                await asyncio.sleep(0.05)
        finally:
            watcher.cancel()

        states = await _owner("SELECT state FROM scans WHERE id = ANY(:ids)", ids=ids)
        assert [s["state"] for s in states] == ["succeeded"] * 6
        assert held.max_in_flight == 2, "the limit was never reached, so nothing was proven"
        assert max(observed) <= 2


async def _expire_grant(target: dict[str, Any]) -> None:
    await _owner(
        "UPDATE authorization_grants SET effective_from = now() - interval '2 days',"
        " expires_at = now() - interval '1 second' WHERE id = :g",
        g=UUID(target["grant_id"]),
    )


async def _revoke_grant(api_client: Any, target: dict[str, Any]) -> None:
    response = await api_client.delete(
        f"/api/v1/authorization-grants/{target['grant_id']}", headers=target["headers"]
    )
    assert response.status_code == 200, response.text


async def _retire(api_client: Any, target: dict[str, Any]) -> None:
    response = await api_client.put(
        f"/api/v1/projects/{target['project_id']}/targets/{target['id']}/retirement",
        headers={**target["headers"], "If-Match": str(target["version"])},
    )
    assert response.status_code == 200, response.text


async def _archive(api_client: Any, target: dict[str, Any]) -> None:
    response = await api_client.post(
        f"/api/v1/projects/{target['project_id']}/archive", headers=target["headers"]
    )
    assert response.status_code == 200, response.text


async def _change_value(api_client: Any, target: dict[str, Any]) -> None:
    response = await api_client.patch(
        f"/api/v1/projects/{target['project_id']}/targets/{target['id']}",
        headers={**target["headers"], "If-Match": str(target["version"])},
        json={"value": f"changed-{target['value']}"},
    )
    assert response.status_code == 200, response.text


Arrange = Callable[[Any, dict[str, Any]], Awaitable[None]]

#: (basis, what happens while the scan waits, final reason, eligibility reason).
LAPSES: list[tuple[str, str, str, str | None]] = [
    ("grant", "grant_expired", "target_no_longer_eligible", "grant_expired"),
    ("grant", "grant_revoked", "target_no_longer_eligible", "grant_revoked"),
    ("ownership", "target_retired", "target_no_longer_eligible", "target_retired"),
    ("ownership", "project_archived", "target_no_longer_eligible", "project_archived"),
    ("ownership", "value_changed", "target_changed", None),
]

_ARRANGE: dict[str, Arrange] = {
    "grant_expired": lambda client, target: _expire_grant(target),
    "grant_revoked": _revoke_grant,
    "target_retired": _retire,
    "project_archived": _archive,
    "value_changed": _change_value,
}


class TestTheGuardBeforeTheTake:
    """T051, SC-004 — authority lapses while Queued: Blocked, with no attempt."""

    @pytest.mark.parametrize(
        ("basis", "lapse", "reason", "eligibility"), LAPSES, ids=[x[1] for x in LAPSES]
    )
    async def test_a_lapsed_scan_is_blocked_before_it_runs(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        basis: str,
        lapse: str,
        reason: str,
        eligibility: str | None,
    ) -> None:
        target = await scan_eligible_target(basis)
        scan = await _start(api_client, engine, target)
        await _ARRANGE[lapse](api_client, target)
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "blocked"
        assert detail["reason"] == reason
        assert detail["eligibility_reason"] == eligibility
        assert detail["attempts"] == [], "a scan blocked before its take never started"
        assert _path(detail)[-1] == ("queued", "blocked", reason)
        assert engine.resolver.calls == [], "preflight must not run for a blocked scan"
        [audit] = await _audits(scan["id"], "scan.blocked")
        assert audit["metadata"]["reason"] == reason


class TestTheGuardBeforeTheStep:
    """T052 — authority lapses between take and step: no step, Blocked."""

    async def test_a_revocation_after_the_take_stops_the_step(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        target = await scan_eligible_target("grant")
        scan = await _start(api_client, engine, target)
        original = execution.guard
        calls = 0

        async def revoke_before_the_step(session: Any, context: Any, row: Any) -> Any:
            nonlocal calls
            calls += 1
            if calls == 2:
                await _owner(
                    "UPDATE authorization_grants SET revoked_at = now() WHERE id = :g",
                    g=UUID(target["grant_id"]),
                )
            return await original(session, context, row)

        monkeypatch.setattr(execution, "guard", revoke_before_the_step)
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert calls == 2, "the guard must run at the take and again before the step"
        assert (detail["state"], detail["reason"]) == ("blocked", "target_no_longer_eligible")
        assert detail["eligibility_reason"] == "grant_revoked"
        assert _path(detail)[-1] == ("running", "blocked", "target_no_longer_eligible")
        [attempt] = detail["attempts"]
        assert attempt["outcome"] == "blocked"
        assert engine.resolver.calls == []

    async def test_resolution_failed_is_blocked_and_never_retried(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Research R6: retrying an unreadable authorization is how failure becomes permission."""
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)

        async def unreadable(self: Any, candidate: str) -> Decision:
            return Decision.deny(Reason.RESOLUTION_FAILED)

        monkeypatch.setattr(EligibilityResolver, "resolve", unreadable)
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["eligibility_reason"]) == ("blocked", "resolution_failed")
        pending = await _owner(
            "SELECT id FROM outbox_instructions WHERE subject_id = :s AND kind = 'scan.run'"
            " AND status = 'pending'",
            s=UUID(scan["id"]),
        )
        assert pending == [], "a Blocked scan is never retried automatically"


class TestTheLeaseCheck:
    """T041a — what recovers a scan whose whole worker died."""

    async def _take_and_die(self, engine: InlineEngine, scan_id: str) -> None:
        [(_, instruction_id, org)] = await engine.relay_mine()
        context = OrganizationContext(org)
        from src.repositories.outbox import OutboxRepository

        async with execution.tenant_transaction(context) as session:
            instruction = await OutboxRepository(session, context).get(instruction_id)
            assert instruction is not None
            assert await execution._take(session, context, instruction, "doomed-worker")

    async def test_a_lapsed_lease_is_recovered_and_the_scan_finishes(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        await self._take_and_die(engine, scan["id"])
        await _owner(
            "UPDATE scans SET lease_expires_at = now() - interval '1 second' WHERE id = :s",
            s=UUID(scan["id"]),
        )
        await _owner(
            "UPDATE outbox_instructions SET available_at = now()"
            " WHERE subject_id = :s AND kind = 'scan.lease_check'",
            s=UUID(scan["id"]),
        )
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert _path(detail) == [
            (None, "queued", None),
            ("queued", "running", None),
            ("running", "queued", "worker_lost"),
            ("queued", "running", None),
            ("running", "succeeded", None),
        ]
        assert [a["outcome"] for a in detail["attempts"]] == ["lease_lost", "succeeded"]

    async def test_a_renewed_lease_re_arms_the_check(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        await self._take_and_die(engine, scan["id"])
        await _owner(
            "UPDATE outbox_instructions SET available_at = now()"
            " WHERE subject_id = :s AND kind = 'scan.lease_check'",
            s=UUID(scan["id"]),
        )
        await engine.drain()

        [row] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan["id"]))
        assert row["state"] == "running", "a live lease must not be taken over"
        rearmed = await _owner(
            "SELECT id FROM outbox_instructions WHERE subject_id = :s"
            " AND kind = 'scan.lease_check' AND status = 'pending' AND available_at > now()",
            s=UUID(scan["id"]),
        )
        assert len(rearmed) == 1


class TestTheDenylistAtDispatch:
    """T053, FR-020 — a verified domain resolving into reserved space is Blocked."""

    async def test_an_ownership_basis_does_not_exempt_a_reserved_address(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target("ownership")
        scan = await _start(api_client, engine, target)
        engine.resolver.answers[target["value"]] = [ROUTABLE_IPV4_ADDRESS, "169.254.169.254"]
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("blocked", "denied_by_denylist")
        assert detail["basis"]["form"] == "ownership"
        [attempt] = detail["attempts"]
        assert attempt["outcome"] == "blocked"
        assert attempt["resolved_addresses"] == [ROUTABLE_IPV4_ADDRESS, "169.254.169.254"]
        assert _path(detail)[-1] == ("running", "blocked", "denied_by_denylist")


class _FlakyResolver(TableResolver):
    """Transient failures first, then the table's answer."""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    async def resolve(self, name: str) -> Resolution:
        if self.failures > 0:
            self.failures -= 1
            return Transient("servfail")
        return await super().resolve(name)


class TestStepOutcomesBeyondTheHappyPath:
    """The branches `execution.py` needs for every preflight answer.

    Their full stories are US3 and US4 (T060, T065, T067); these pin what the MVP ships.
    """

    async def test_a_name_with_no_records_fails_unresolvable_without_retry(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        engine.resolver.answers.pop(target["value"])
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("failed", "unresolvable")
        assert len(detail["attempts"]) == 1

    async def test_transient_failures_retry_then_succeed(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        scan_settings: Callable[..., None],
    ) -> None:
        scan_settings(SCAN_RETRY_BASE_SECONDS=0.05)
        flaky = _FlakyResolver(failures=2)
        from src.services.scans.resolver import set_resolver

        set_resolver(flaky)
        engine.resolver = flaky
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        for _ in range(40):
            await engine.drain()
            [row] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan["id"]))
            if row["state"] == "succeeded":
                break
            await asyncio.sleep(0.1)

        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "succeeded"
        assert [a["outcome"] for a in detail["attempts"]] == [
            "transient_error",
            "transient_error",
            "succeeded",
        ]
        assert [t["reason"] for t in detail["transitions"]].count("retry_scheduled") == 2

    async def test_a_held_step_renews_its_lease(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        scan_settings: Callable[..., None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        scan_settings(SCAN_LEASE_SECONDS=5, SCAN_LEASE_RENEW_SECONDS=1)
        held = _HeldResolver(hold=2.5)
        from src.services.scans.resolver import set_resolver

        set_resolver(held)
        engine.resolver = held
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        renewals: list[bool] = []
        original = execution.ScanRepository.renew_lease

        async def counting(self: Any, *args: Any) -> bool:
            renewals.append(await original(self, *args))
            return renewals[-1]

        monkeypatch.setattr(execution.ScanRepository, "renew_lease", counting)
        await engine.drain()

        assert renewals and all(renewals), "a step longer than the renewal interval renews"
        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "succeeded"


async def _cancel(api_client: Any, target: dict[str, Any], scan: dict[str, Any]) -> Any:
    return await api_client.post(
        f"/api/v1/scans/{scan['id']}/cancellation", headers=target["headers"]
    )


async def _wait_for_state(scan_id: str, state: str, seconds: float = 10) -> None:
    for _ in range(int(seconds / 0.05)):
        [row] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan_id))
        if row["state"] == state:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"scan never reached {state}")


class TestCancellation:
    """T060, T062, FR-023, SC-005 — a cancelled scan takes no further step."""

    async def test_a_queued_scan_cancelled_after_delivery_never_runs(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        [(_, instruction_id, org)] = await engine.relay_mine()
        assert (await _cancel(api_client, target, scan)).status_code == 200
        await engine.deliver(instruction_id, org)

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["attempts"]) == ("cancelled", [])
        assert engine.resolver.calls == []

    @pytest.mark.parametrize("revoke", [False, True], ids=["plain", "then-ineligible"])
    async def test_a_running_scan_stops_mid_step_within_ten_seconds(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        revoke: bool,
    ) -> None:
        """SC-005 with the step held open. With `revoke`, T008: Cancelled, not Blocked."""
        from src.services.scans.resolver import set_resolver

        held = _HeldResolver(hold=30)
        set_resolver(held)
        engine.resolver = held
        target = await scan_eligible_target("grant" if revoke else "ownership")
        scan = await _start(api_client, engine, target)
        if revoke:
            # An address target is never resolved, so hold the step by the dev switch's
            # mechanism instead: a long preflight sleep. Spec 006 moved the gate inside
            # `run_recon`, which calls `preflight` from the HexStrike step module — so the
            # hold is installed there, where the worker now reaches it.
            import src.services.scans.backends.hexstrike.step as step_module

            original = step_module.preflight

            async def slow(*args: Any) -> Any:
                await asyncio.sleep(30)
                return await original(*args)

            step_module.preflight = slow  # type: ignore[assignment]
        try:
            [(_, instruction_id, org)] = await engine.relay_mine()
            worker = asyncio.create_task(engine.deliver(instruction_id, org))
            await _wait_for_state(scan["id"], "running")
            await asyncio.sleep(0.3)  # into the step

            requested = asyncio.get_running_loop().time()
            assert (await _cancel(api_client, target, scan)).status_code == 202
            if revoke:
                await _revoke_grant(api_client, target)
            await asyncio.wait_for(worker, timeout=10)
            elapsed = asyncio.get_running_loop().time() - requested
        finally:
            if revoke:
                step_module.preflight = original  # type: ignore[assignment]

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("cancelled", "cancelled_by_user")
        assert elapsed < 10, f"SC-005: took {elapsed:.1f}s"
        assert _path(detail)[-2:] == [
            ("running", "cancelling", "cancelled_by_user"),
            ("cancelling", "cancelled", "cancelled_by_user"),
        ]
        assert detail["attempts"][0]["outcome"] == "cancelled"
        [audit] = await _audits(scan["id"], "scan.cancelled")
        assert str(audit["actor_user_id"]) == detail["created_by"]["id"], "the user cancelled it"
        assert await _audits(scan["id"], "scan.blocked") == []

    async def test_cancellation_racing_success_leaves_exactly_one_terminal_state(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        instruction = await engine.take(UUID(scan["id"]))
        context = OrganizationContext(engine.organization_id)  # type: ignore[arg-type]

        async def succeed() -> None:
            async with execution.tenant_transaction(context) as session:
                await execution._record(
                    session,
                    context,
                    instruction,
                    UUID(scan["id"]),
                    "worker-under-test",
                    execution.Clear((ROUTABLE_IPV4_ADDRESS,)),
                )

        response, _ = await asyncio.gather(_cancel(api_client, target, scan), succeed())
        detail = await _detail(api_client, target, scan["id"])
        terminal = [t for t in detail["transitions"] if t["to_state"] in {"succeeded", "cancelled"}]
        assert len(terminal) <= 1
        if detail["state"] == "succeeded":
            assert response.status_code == 409
            assert response.json()["state"] == "succeeded", "the loser is told the result"
        else:
            # The cancel committed first; the worker found Cancelling and completed it.
            assert response.status_code == 202
            assert detail["state"] == "cancelled"
        terminal_audits = await _owner(
            "SELECT action FROM audit_entries WHERE resource_id = :s"
            " AND action IN ('scan.succeeded', 'scan.cancelled')",
            s=UUID(scan["id"]),
        )
        assert len(terminal_audits) == 1


async def _fire(scan_id: str, kind: str) -> None:
    """Make a scan's pending instruction of `kind` due now. It must already exist."""
    rows = await _owner(
        "UPDATE outbox_instructions SET available_at = now() WHERE subject_id = :s"
        " AND kind = :k AND status = 'pending' RETURNING id",
        s=UUID(scan_id),
        k=kind,
    )
    assert rows, f"no pending {kind} instruction for the scan"


class TestTheDeadline:
    """T068, FR-022, SC-007 — written before the `scan.deadline` handler existed."""

    async def test_a_running_scan_past_its_deadline_fails_timed_out(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        held = await engine.take(UUID(scan["id"]), worker="slow-worker")
        await _owner(
            "UPDATE scans SET deadline_at = now() - interval '1 second' WHERE id = :s",
            s=UUID(scan["id"]),
        )
        await _fire(scan["id"], "scan.deadline")
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("failed", "timed_out")
        assert detail["attempts"][0]["outcome"] == "failed"
        assert detail["attempts"][0]["error_code"] == "timed_out"
        assert len(await _audits(scan["id"], "scan.failed")) == 1

        # The slow worker finishes later; its result is discarded.
        context = OrganizationContext(engine.organization_id)  # type: ignore[arg-type]
        async with execution.tenant_transaction(context) as session:
            await execution._record(
                session,
                context,
                held,
                UUID(scan["id"]),
                "slow-worker",
                execution.Clear((ROUTABLE_IPV4_ADDRESS,)),
            )
        assert (await _detail(api_client, target, scan["id"]))["state"] == "failed"

    async def test_a_cancelling_scan_past_its_deadline_fails_timed_out(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        await engine.take(UUID(scan["id"]))
        assert (await _cancel(api_client, target, scan)).status_code == 202
        await _owner(
            "UPDATE scans SET deadline_at = now() - interval '1 second' WHERE id = :s",
            s=UUID(scan["id"]),
        )
        await _fire(scan["id"], "scan.deadline")
        await engine.drain()

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("failed", "timed_out")
        assert _path(detail)[-1] == ("cancelling", "failed", "timed_out")

    async def test_a_queued_scan_is_untouched_by_its_deadline(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        """Between retries a scan is Queued, and FR-010 has no Queued → Failed timed_out."""
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        await engine.take(UUID(scan["id"]))
        await _owner(
            "UPDATE scans SET state = 'queued', lease_owner = NULL, lease_expires_at = NULL,"
            " deadline_at = now() - interval '1 second' WHERE id = :s",
            s=UUID(scan["id"]),
        )
        await _fire(scan["id"], "scan.deadline")
        for _kind, instruction_id, org in await engine.relay_mine():
            if _kind == "scan.deadline":
                await engine.deliver(instruction_id, org)

        [row] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan["id"]))
        assert row["state"] == "queued"

    async def test_only_the_first_take_arms_a_deadline(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        await engine.take(UUID(scan["id"]))
        rows = await _owner(
            "SELECT available_at, (SELECT deadline_at FROM scans WHERE id = :s) AS deadline"
            " FROM outbox_instructions WHERE subject_id = :s AND kind = 'scan.deadline'",
            s=UUID(scan["id"]),
        )
        assert len(rows) == 1
        assert rows[0]["available_at"] == rows[0]["deadline"]


class TestRetriesAndTheDeadLetter:
    """T065, FR-024, FR-025 — growing waits, a ceiling, then a dead letter."""

    async def test_every_attempt_failing_ends_retries_exhausted_and_dead(
        self,
        api_client: Any,
        engine: InlineEngine,
        scan_eligible_target: Any,
        scan_settings: Callable[..., None],
    ) -> None:
        scan_settings(SCAN_RETRY_BASE_SECONDS=0.02, SCAN_MAX_RETRIES=3)
        from src.services.scans.resolver import set_resolver

        failing = TableResolver(fail="servfail")
        set_resolver(failing)
        engine.resolver = failing
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        for _ in range(60):
            await engine.drain()
            [row] = await _owner("SELECT state FROM scans WHERE id = :s", s=UUID(scan["id"]))
            if row["state"] == "failed":
                break
            await asyncio.sleep(0.05)

        detail = await _detail(api_client, target, scan["id"])
        assert (detail["state"], detail["reason"]) == ("failed", "retries_exhausted")
        assert [a["outcome"] for a in detail["attempts"]] == ["transient_error"] * 4
        assert detail["attempts"][-1]["error_code"] == "servfail", "the last attempt's reason"

        runs = await _owner(
            "SELECT status, last_error,"
            " extract(epoch FROM available_at - created_at) AS delay"
            " FROM outbox_instructions WHERE subject_id = :s AND kind = 'scan.run'"
            " ORDER BY created_at",
            s=UUID(scan["id"]),
        )
        delays = [round(float(r["delay"]), 3) for r in runs[1:]]
        assert delays == [0.02, 0.06, 0.18], "base * 3^(n-1), growing each attempt"
        assert (runs[-1]["status"], runs[-1]["last_error"]) == ("dead", "servfail")

    async def test_the_backoff_is_capped(self, scan_settings: Callable[..., None]) -> None:
        scan_settings(SCAN_RETRY_BASE_SECONDS=5, SCAN_RETRY_CAP_SECONDS=300)
        seconds = [execution.retry_delay(n).total_seconds() for n in range(1, 7)]
        assert seconds == [5, 15, 45, 135, 300, 300]

    async def test_a_denylisted_scan_is_never_retried_automatically(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        engine.resolver.answers[target["value"]] = ["10.0.0.1"]
        await engine.drain()
        pending = await _owner(
            "SELECT id FROM outbox_instructions WHERE subject_id = :s AND kind = 'scan.run'"
            " AND status = 'pending'",
            s=UUID(scan["id"]),
        )
        assert pending == []


class TestTakeoverOfASilentWorker:
    """T067, FR-016, FR-012, SC-006 — the lease check, not broker redelivery, recovers it."""

    async def test_another_worker_finishes_and_the_first_result_is_discarded(
        self, api_client: Any, engine: InlineEngine, scan_eligible_target: Any
    ) -> None:
        target = await scan_eligible_target()
        scan = await _start(api_client, engine, target)
        silent = await engine.take(UUID(scan["id"]), worker="silent-worker")
        [timing] = await _owner(
            "SELECT o.available_at - (s.lease_expires_at - make_interval(secs => :lease))"
            " AS after_renewal FROM outbox_instructions o JOIN scans s ON s.id = o.subject_id"
            " WHERE o.subject_id = :s AND o.kind = 'scan.lease_check'",
            s=UUID(scan["id"]),
            lease=45,
        )
        assert timing["after_renewal"].total_seconds() < 60, "SC-006: within a minute"

        await _owner(
            "UPDATE scans SET lease_expires_at = now() - interval '1 second' WHERE id = :s",
            s=UUID(scan["id"]),
        )
        await _fire(scan["id"], "scan.lease_check")
        await engine.drain()

        context = OrganizationContext(engine.organization_id)  # type: ignore[arg-type]
        async with execution.tenant_transaction(context) as session:
            await execution._record(
                session,
                context,
                silent,
                UUID(scan["id"]),
                "silent-worker",
                execution.Denied(("10.0.0.1",), "address_private"),
            )

        detail = await _detail(api_client, target, scan["id"])
        assert detail["state"] == "succeeded", "the silent worker's late result was discarded"
        assert _path(detail)[1:] == [
            ("queued", "running", None),
            ("running", "queued", "worker_lost"),
            ("queued", "running", None),
            ("running", "succeeded", None),
        ]
        assert [a["outcome"] for a in detail["attempts"]] == ["lease_lost", "succeeded"]
