"""T085 — two browser tabs doing the same thing at once (spec Edge Cases).

The user-visible symptom of getting this wrong is mild — a duplicate project, or a
confusing 500 — but the cause is a check-then-act race, and the fix is to let the
database arbitrate. The partial unique index is the arbiter for creation; the row
disappearing is the arbiter for deletion.

What must **not** happen is two successes, or a raw `IntegrityError` reaching the client
as a 500. A 409 is the honest answer to "someone else got there first".
"""

from __future__ import annotations

import asyncio

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PROJECTS = "/api/v1/projects"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


class TestConcurrentCreate:
    async def test_two_simultaneous_creates_yield_one_201_and_one_409(
        self, api_client, auth
    ) -> None:
        results = await asyncio.gather(
            *(
                api_client.post(PROJECTS, headers=auth, json={"name": "Race Condition"})
                for _ in range(2)
            )
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [201, 409], f"expected one create and one conflict, got {codes}"

    async def test_no_raw_database_error_reaches_the_client(self, api_client, auth) -> None:
        """A unique-violation must be translated, not leaked. FR-034 forbids exposing
        internals, and a 500 here would also tell the user to retry something that can
        never succeed."""
        results = await asyncio.gather(
            *(
                api_client.post(PROJECTS, headers=auth, json={"name": "No Five Hundred"})
                for _ in range(4)
            )
        )
        assert all(r.status_code in {201, 409} for r in results), (
            f"unexpected statuses: {sorted(r.status_code for r in results)}"
        )
        for response in results:
            assert "IntegrityError" not in response.text
            assert "psycopg" not in response.text.lower()
            assert "asyncpg" not in response.text.lower()

    async def test_only_one_row_exists_afterwards(self, api_client, auth) -> None:
        await asyncio.gather(
            *(
                api_client.post(PROJECTS, headers=auth, json={"name": "Exactly One"})
                for _ in range(5)
            )
        )
        listing = await api_client.get(f"{PROJECTS}?q=Exactly One", headers=auth)
        matches = [i for i in listing.json()["items"] if i["name"] == "Exactly One"]
        assert len(matches) == 1, f"{len(matches)} rows survived a concurrent create"

    async def test_concurrent_creates_of_different_names_all_succeed(
        self, api_client, auth
    ) -> None:
        """The guard must be the name, not a coarse lock on the table."""
        results = await asyncio.gather(
            *(
                api_client.post(PROJECTS, headers=auth, json={"name": f"Distinct {i}"})
                for i in range(5)
            )
        )
        assert all(r.status_code == 201 for r in results)


class TestConcurrentDelete:
    async def test_two_simultaneous_deletes_yield_one_204_and_one_404(
        self, api_client, auth
    ) -> None:
        created = await api_client.post(PROJECTS, headers=auth, json={"name": "Delete Race"})
        project_id = created.json()["id"]

        results = await asyncio.gather(
            *(
                api_client.request(
                    "DELETE",
                    f"{PROJECTS}/{project_id}",
                    headers=auth,
                    json={"confirm_name": "Delete Race"},
                )
                for _ in range(2)
            )
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [204, 404], f"expected one delete and one miss, got {codes}"


class TestConcurrentRename:
    async def test_two_projects_cannot_be_renamed_onto_the_same_name(
        self, api_client, auth
    ) -> None:
        first = await api_client.post(PROJECTS, headers=auth, json={"name": "Rename Source A"})
        second = await api_client.post(PROJECTS, headers=auth, json={"name": "Rename Source B"})

        results = await asyncio.gather(
            api_client.patch(
                f"{PROJECTS}/{first.json()['id']}", headers=auth, json={"name": "Converged"}
            ),
            api_client.patch(
                f"{PROJECTS}/{second.json()['id']}", headers=auth, json={"name": "Converged"}
            ),
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [200, 409], f"expected one rename and one conflict, got {codes}"
