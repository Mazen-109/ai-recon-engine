"""T101 — dashboard counts are accurate, ordered, and scoped to the caller's tenant.

**Why this exists alongside the generated cross-tenant matrix.** The matrix in
`tests/security/test_cross_tenant.py` enumerates the FastAPI route table, so
`/dashboard/summary` joins it automatically and one tenant cannot read another's *rows*
through it. That is not the risk here.

The risk is that a **count** leaks. `SELECT count(*) FROM projects` with a forgotten
tenant predicate returns a number, not a row: the matrix sees a 200 with no foreign id
in it and passes, while the response quietly tells the caller how many projects the rest
of the platform holds. An aggregate is the one shape where "no rows leaked" and "nothing
leaked" are different statements.

So this test builds two organizations with deliberately different totals and asserts
each sees only its own — and asserts the same for `recent_activity`, which reads the
audit trail and is the other aggregate on this endpoint.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

SUMMARY = "/api/v1/dashboard/summary"
PROJECTS = "/api/v1/projects"


async def _register_and_sign_in(api_client, outbox, email: str) -> dict[str, str]:
    registered = await api_client.post(
        "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
    )
    assert registered.status_code == 202, registered.text

    confirmed = await api_client.post(
        "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(email)}
    )
    assert confirmed.status_code == 200, confirmed.text

    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": email, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


async def _create(api_client, auth: dict[str, str], name: str) -> dict[str, Any]:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": name})
    assert created.status_code == 201, created.text
    return dict(created.json())


class TestCountsAreAccurate:
    async def test_totals_reflect_active_and_archived_separately(
        self, api_client, confirmed_user, clean_redis, outbox
    ) -> None:
        auth = await _register_and_sign_in(api_client, outbox, "counts-owner@example.com")

        for name in ("Alpha", "Bravo", "Charlie"):
            await _create(api_client, auth, name)
        archived = await _create(api_client, auth, "Delta")
        assert (
            await api_client.post(f"{PROJECTS}/{archived['id']}/archive", headers=auth)
        ).status_code == 200

        panel = (await api_client.get(SUMMARY, headers=auth)).json()["projects"]

        assert panel["total"] == 4, "total must count archived projects too"
        assert panel["active"] == 3
        assert panel["archived"] == 1
        assert panel["active"] + panel["archived"] == panel["total"], (
            "the two states must partition the total — a project is one or the other"
        )

    async def test_recent_is_newest_first_and_capped(
        self, api_client, confirmed_user, clean_redis, outbox
    ) -> None:
        """Ordering is `updated_at DESC`, which the composite index already serves.

        Asserted by *touching* an old project rather than by creation order: a rename
        must move it to the front, which distinguishes ordering by `updated_at` from
        ordering by `created_at` — the two agree until something is edited.
        """
        auth = await _register_and_sign_in(api_client, outbox, "recent-owner@example.com")

        created = [await _create(api_client, auth, f"Project {i}") for i in range(6)]
        oldest = created[0]

        renamed = await api_client.patch(
            f"{PROJECTS}/{oldest['id']}", headers=auth, json={"name": "Project 0 renamed"}
        )
        assert renamed.status_code == 200, renamed.text

        panel = (await api_client.get(SUMMARY, headers=auth)).json()["projects"]
        recent = panel["recent"]

        assert len(recent) == 5, "the contract caps `recent` at 5"
        assert recent[0]["id"] == oldest["id"], (
            "the most recently *updated* project must lead, not the most recently created"
        )

    async def test_archived_projects_are_excluded_from_recent(
        self, api_client, confirmed_user, clean_redis, outbox
    ) -> None:
        """Archiving removes a project from the default view (FR-019). A dashboard that
        still surfaced it would contradict the list the user just filtered it out of."""
        auth = await _register_and_sign_in(api_client, outbox, "archived-owner@example.com")

        kept = await _create(api_client, auth, "Kept")
        hidden = await _create(api_client, auth, "Hidden")
        await api_client.post(f"{PROJECTS}/{hidden['id']}/archive", headers=auth)

        panel = (await api_client.get(SUMMARY, headers=auth)).json()["projects"]
        ids = {p["id"] for p in panel["recent"]}

        assert kept["id"] in ids
        assert hidden["id"] not in ids
        assert panel["archived"] == 1, "it still counts, it just does not show"


class TestTenantScoping:
    async def test_counts_do_not_include_another_organizations_projects(
        self, api_client, clean_redis, outbox
    ) -> None:
        """The core assertion of this file. Two tenants, different totals, no bleed."""
        alice = await _register_and_sign_in(api_client, outbox, "alice-counts@example.com")
        bob = await _register_and_sign_in(api_client, outbox, "bob-counts@example.com")

        for name in ("A1", "A2", "A3", "A4", "A5", "A6"):
            await _create(api_client, alice, name)
        await _create(api_client, bob, "B1")

        alice_panel = (await api_client.get(SUMMARY, headers=alice)).json()["projects"]
        bob_panel = (await api_client.get(SUMMARY, headers=bob)).json()["projects"]

        assert alice_panel["total"] == 6
        assert bob_panel["total"] == 1, (
            f"Bob's dashboard reports {bob_panel['total']} projects but he owns 1 — "
            f"the count is not tenant-scoped"
        )

    async def test_recent_projects_contain_no_foreign_rows(
        self, api_client, clean_redis, outbox
    ) -> None:
        alice = await _register_and_sign_in(api_client, outbox, "alice-recent@example.com")
        bob = await _register_and_sign_in(api_client, outbox, "bob-recent@example.com")

        alice_ids = {(await _create(api_client, alice, f"A{i}"))["id"] for i in range(3)}
        await _create(api_client, bob, "B1")

        bob_recent = (await api_client.get(SUMMARY, headers=bob)).json()["projects"]["recent"]
        bob_ids = {p["id"] for p in bob_recent}

        assert not (bob_ids & alice_ids), "Bob's dashboard surfaced Alice's projects"
        assert len(bob_ids) == 1

    async def test_recent_activity_is_scoped_to_the_caller(
        self, api_client, clean_redis, outbox
    ) -> None:
        """The other aggregate on this endpoint reads `audit_entries`.

        Scoped to the calling **user**, not merely the organization: the dashboard shows
        "your recent activity", and in a multi-user organization one member's sign-ins
        are not another's to read.
        """
        alice = await _register_and_sign_in(api_client, outbox, "alice-activity@example.com")
        bob = await _register_and_sign_in(api_client, outbox, "bob-activity@example.com")

        await _create(api_client, alice, "Alice project")

        bob_activity = (await api_client.get(SUMMARY, headers=bob)).json()["recent_activity"]
        actions = [entry["action"] for entry in bob_activity]

        assert actions, "Bob signed in, so he has activity of his own"
        assert not any(a.startswith("project.") for a in actions), (
            f"Bob's activity feed contains project events he did not cause: {actions}"
        )


# ── Spec 004 T074 — the scans panel (FR-031) ────────────────────────────────────────


async def _seed_scans(
    api_client, scan_tenant: dict[str, Any], target_payload, rows: list[tuple[str, str | None, int]]
) -> list[UUID]:
    """`(state, reason, ended_days_ago)` per row, newest first, each on its own target.

    Written through the owner role because the states the panel counts — Blocked, and
    Failed more than 30 days ago — take a worker and a calendar to reach through the API.
    One target per row, so two active rows never meet `uq_scans_active_target`.
    """
    from tests.conftest import insert_scan, role_sessions

    tenant = {
        "organization_id": UUID(str(scan_tenant["organization_id"])),
        "project_id": UUID(scan_tenant["project_id"]),
    }
    target_ids = []
    for _ in rows:
        created = await api_client.post(
            scan_tenant["targets_path"], headers=scan_tenant["headers"], json=target_payload()
        )
        assert created.status_code == 201, created.text
        target_ids.append(UUID(created.json()["id"]))

    scan_ids = []
    async with role_sessions("migration_database_url")() as session, session.begin():
        tenant["user_id"] = (
            await session.execute(
                text("SELECT id FROM users WHERE organization_id = :o LIMIT 1"),
                {"o": tenant["organization_id"]},
            )
        ).scalar_one()
        for position, ((state, reason, ended_days_ago), target_id) in enumerate(
            zip(rows, target_ids, strict=True)
        ):
            scan_id = await insert_scan(
                session, {**tenant, "target_id": target_id}, state=state, reason=reason
            )
            await session.execute(
                text(
                    "UPDATE scans"
                    " SET created_at = now() - make_interval(mins => CAST(:age AS int)),"
                    " finished_at = now() - make_interval(days => CAST(:ended AS int))"
                    " WHERE id = :id"
                ),
                {"age": position, "ended": ended_days_ago, "id": scan_id},
            )
            scan_ids.append(scan_id)
    return scan_ids


class TestScansPanel:
    async def test_active_recent_and_the_30_day_counts_kept_apart(
        self, api_client, scan_tenant, target_payload
    ) -> None:
        ids = await _seed_scans(
            api_client,
            scan_tenant,
            target_payload,
            [
                ("running", None, None),
                ("queued", None, None),
                ("blocked", "denied_by_denylist", 0),
                ("blocked", "target_changed", 2),
                ("failed", "retries_exhausted", 1),
                ("succeeded", None, 0),
                ("failed", "timed_out", 31),
            ],
        )

        panel = (await api_client.get(SUMMARY, headers=scan_tenant["headers"])).json()["scans"]

        assert panel["active_count"] == 2
        assert [scan["id"] for scan in panel["recent"]] == [str(i) for i in ids[:5]]
        assert panel["blocked_count_30d"] == 2
        assert panel["failed_count_30d"] == 1, "a failure 31 days ago is outside the window"

    async def test_another_organizations_scans_are_not_counted(
        self, api_client, scan_tenant, target_payload
    ) -> None:
        """A count, not a row: the leak the generated matrix cannot see (see the docstring)."""
        from tests.conftest import insert_scan, role_sessions, seed_scan_tenant

        async with role_sessions("migration_database_url")() as session, session.begin():
            other = await seed_scan_tenant(session, label="foreign-dashboard")
            foreign = await insert_scan(session, other, state="blocked", reason="target_changed")
            await session.execute(
                text("UPDATE scans SET finished_at = now() WHERE id = :id"), {"id": foreign}
            )
        await _seed_scans(api_client, scan_tenant, target_payload, [("failed", "timed_out", 0)])

        panel = (await api_client.get(SUMMARY, headers=scan_tenant["headers"])).json()["scans"]

        assert panel["blocked_count_30d"] == 0
        assert panel["failed_count_30d"] == 1
        assert str(foreign) not in {scan["id"] for scan in panel["recent"]}
