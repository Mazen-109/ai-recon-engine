"""T102 — project listing ordering is stable across pages under concurrent writes.

⚠️ **This is a regression test over a surface that already shipped.** `GET /projects`
paginated with a row-value cursor from Phase 4, and `api/pagination.py` names T102 as the
thing it was built to satisfy. Expect it to pass on the first run — that means Phase 4's
cursor still holds, not that Phase 5 built something.

It belongs to US3 anyway because scenario 3 ("more projects than fit on one screen …
ordering is stable across pages") is written against the dashboard's user journey, and
because the property it protects is invisible until it breaks: with offset pagination a
project created mid-paging shifts every later row, so the user silently sees one item
twice and never sees another. Nothing errors. The list is just wrong.

The dashboard itself is deliberately **not** a paginated surface — its `recent` array is
capped at five — so the assertions here target `GET /projects`, which is where the
journey actually pages.

Spec 004 T073 adds the two scan history lists, whose cursor is the same `Cursor` over
`(created_at, id)`. A scan's `created_at` never changes, so only insertion can disturb
them, and it is exercised between every page.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


async def _create(api_client, auth: dict[str, str], name: str) -> dict[str, Any]:
    created = await api_client.post(PROJECTS, headers=auth, json={"name": name})
    assert created.status_code == 201, created.text
    return dict(created.json())


async def _page(api_client, auth: dict[str, str], *, limit: int, cursor: str | None = None):
    query = f"?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
    response = await api_client.get(f"{PROJECTS}{query}", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


class TestOrderingIsTotal:
    async def test_no_duplicates_or_gaps_walking_every_page(self, api_client, auth) -> None:
        created = {(await _create(api_client, auth, f"Project {i:02d}"))["id"] for i in range(12)}

        seen: list[str] = []
        cursor: str | None = None
        for _ in range(12):  # bounded so a broken cursor cannot loop forever
            page = await _page(api_client, auth, limit=5, cursor=cursor)
            seen.extend(p["id"] for p in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break

        assert cursor is None, "paging did not terminate within the expected number of pages"
        assert len(seen) == len(set(seen)), "a project appeared on more than one page"
        assert set(seen) == created, "walking every page did not return every project"

    async def test_ties_on_updated_at_are_broken_by_id(self, api_client, auth) -> None:
        """Projects created in the same transaction can share `updated_at` to the
        microsecond. Ordering by that column alone is then non-deterministic, and two
        requests can legitimately disagree — which is exactly how a row gets skipped.
        The row-value cursor includes the id to make the ordering total."""
        for i in range(6):
            await _create(api_client, auth, f"Tie {i}")

        first = await _page(api_client, auth, limit=3)
        again = await _page(api_client, auth, limit=3)

        assert [p["id"] for p in first["items"]] == [p["id"] for p in again["items"]], (
            "the same request returned a different first page — the ordering is not total"
        )


class TestConcurrentWrites:
    async def test_a_project_created_mid_paging_does_not_shift_served_pages(
        self, api_client, auth
    ) -> None:
        """The property offset pagination cannot provide.

        A cursor names a position in the ordering, so a row inserted after the first
        page was served cannot displace anything already returned.
        """
        original = [(await _create(api_client, auth, f"Original {i:02d}"))["id"] for i in range(8)]

        first = await _page(api_client, auth, limit=4)
        first_ids = [p["id"] for p in first["items"]]

        # A concurrent write lands between the two page requests.
        await _create(api_client, auth, "Inserted mid-paging")

        second = await _page(api_client, auth, limit=4, cursor=first["next_cursor"])
        second_ids = [p["id"] for p in second["items"]]

        assert not set(first_ids) & set(second_ids), (
            "a project served on page 1 reappeared on page 2 after a concurrent insert"
        )
        assert set(original) <= set(first_ids) | set(second_ids), (
            "a project that existed before paging began was skipped entirely"
        )

    async def test_an_update_mid_paging_does_not_duplicate_a_served_row(
        self, api_client, auth
    ) -> None:
        """Harder than an insert, and the reason the cursor carries `updated_at`.

        Renaming a project pushes it to the front of an `updated_at DESC` ordering. If
        page 2 were computed by offset, the row would slide past the boundary and be
        returned twice.
        """
        created = [(await _create(api_client, auth, f"Row {i:02d}"))["id"] for i in range(8)]

        first = await _page(api_client, auth, limit=4)
        first_ids = [p["id"] for p in first["items"]]

        # Touch something already served, moving it to the head of the ordering.
        renamed = await api_client.patch(
            f"{PROJECTS}/{first_ids[-1]}", headers=auth, json={"name": "Moved to the front"}
        )
        assert renamed.status_code == 200, renamed.text

        second = await _page(api_client, auth, limit=4, cursor=first["next_cursor"])
        second_ids = [p["id"] for p in second["items"]]

        assert not set(first_ids) & set(second_ids), (
            "a row updated after page 1 was served came back on page 2"
        )
        assert len(created) >= len(set(first_ids) | set(second_ids))


class TestCursorIsOpaqueButNotTrusted:
    async def test_a_malformed_cursor_is_rejected_not_ignored(self, api_client, auth) -> None:
        """Ignoring a bad cursor silently restarts from page 1, which looks to the user
        like the list forgot where they were."""
        response = await api_client.get(f"{PROJECTS}?cursor=not-a-cursor", headers=auth)
        assert response.status_code == 400, response.text


# ── Spec 004 T073 — both scan history lists (FR-029, US5 AS4) ───────────────────────


async def _scan(api_client, target: dict[str, Any]) -> str:
    """One ended scan: created, then cancelled while Queued, so the next can start."""
    created = await api_client.post(target["scans_path"], headers=target["headers"])
    assert created.status_code == 202, created.text
    scan_id = str(created.json()["id"])
    cancelled = await api_client.post(
        f"/api/v1/scans/{scan_id}/cancellation", headers=target["headers"]
    )
    assert cancelled.status_code == 200, cancelled.text
    return scan_id


async def _walk(api_client, path: str, headers: dict[str, str], on_page) -> list[str]:
    seen: list[str] = []
    cursor: str | None = None
    for _ in range(12):  # bounded so a broken cursor cannot loop forever
        query = "?limit=3" + (f"&cursor={cursor}" if cursor else "")
        response = await api_client.get(f"{path}{query}", headers=headers)
        assert response.status_code == 200, response.text
        seen.extend(scan["id"] for scan in response.json()["items"])
        cursor = response.json()["next_cursor"]
        if cursor is None:
            return seen
        await on_page()
    raise AssertionError("paging did not terminate")


class TestScanHistoryUnderConcurrentCreation:
    async def test_a_target_history_repeats_and_skips_nothing(
        self, api_client, scan_eligible_target
    ) -> None:
        target = await scan_eligible_target()
        original = [await _scan(api_client, target) for _ in range(8)]
        inserted: list[str] = []

        async def create_one() -> None:
            inserted.append(await _scan(api_client, target))

        seen = await _walk(api_client, target["scans_path"], target["headers"], create_one)

        assert len(seen) == len(set(seen)), "a scan appeared on more than one page"
        assert seen == list(reversed(original)), "an existing scan was skipped or reordered"
        assert inserted and not set(inserted) & set(seen), "newer scans sit before the cursor"

    async def test_a_project_history_across_two_targets_repeats_and_skips_nothing(
        self, api_client, scan_tenant, scan_eligible_target
    ) -> None:
        targets = [await scan_eligible_target(), await scan_eligible_target()]
        original = [await _scan(api_client, targets[i % 2]) for i in range(8)]

        async def create_one() -> None:
            await _scan(api_client, targets[0])

        path = f"/api/v1/projects/{scan_tenant['project_id']}/scans"
        seen = await _walk(api_client, path, scan_tenant["headers"], create_one)

        assert len(seen) == len(set(seen)), "a scan appeared on more than one page"
        assert seen == list(reversed(original)), "an existing scan was skipped or reordered"
