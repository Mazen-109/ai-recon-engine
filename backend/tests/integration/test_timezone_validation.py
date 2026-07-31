"""T113 — the time zone must be a real IANA identifier (FR-025).

Validated against the system tz database rather than a regex, because the field is not
decorative: FR-025 says the change is "reflected wherever timestamps are shown", so an
unrecognised value either crashes the formatter or silently falls back to UTC, and the
user sees every timestamp in the wrong zone with nothing on screen explaining why.

`Etc/GMT+5` is the trap worth pinning. It is valid, it is in the database, and its sign is
**inverted** relative to the offset it names — POSIX convention, not a typo. Rejecting it
for looking wrong would refuse a legitimate value; accepting it is correct precisely
because the tz database, not this code, is the authority.
"""

from __future__ import annotations

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ME = "/api/v1/me"


@pytest.fixture
async def auth(api_client, confirmed_user, clean_redis) -> dict[str, str]:
    signed_in = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"Authorization": f"Bearer {signed_in.json()['access_token']}"}


class TestAccepted:
    @pytest.mark.parametrize(
        "identifier",
        [
            "UTC",
            "Europe/London",
            "America/New_York",
            "Asia/Tokyo",
            "Australia/Adelaide",  # half-hour offset
            "Pacific/Chatham",  # 45-minute offset
            "Etc/GMT+5",  # valid, and its sign is inverted by design
        ],
    )
    async def test_valid_identifiers_are_stored(self, api_client, auth, identifier: str) -> None:
        response = await api_client.patch(ME, headers=auth, json={"timezone": identifier})
        assert response.status_code == 200, response.text
        assert response.json()["timezone"] == identifier


class TestRejected:
    @pytest.mark.parametrize(
        "identifier",
        [
            "Mars/Olympus_Mons",
            "europe/london",  # identifiers are case-sensitive
            "GMT+5",  # an offset, not a zone
            "+05:00",
            "",
            " ",
            "Europe/London; DROP TABLE users",
        ],
    )
    async def test_invalid_identifiers_are_refused(self, api_client, auth, identifier: str) -> None:
        response = await api_client.patch(ME, headers=auth, json={"timezone": identifier})
        assert response.status_code == 400, (
            f"{identifier!r} was accepted as a time zone; every timestamp this user sees "
            f"would then be wrong or fall back to UTC without explanation"
        )

    async def test_a_rejected_value_leaves_the_previous_one_intact(self, api_client, auth) -> None:
        await api_client.patch(ME, headers=auth, json={"timezone": "Europe/Berlin"})
        await api_client.patch(ME, headers=auth, json={"timezone": "Mars/Olympus_Mons"})

        assert (await api_client.get(ME, headers=auth)).json()["timezone"] == "Europe/Berlin"

    async def test_an_overlong_value_is_refused_before_the_column_limit(
        self, api_client, auth
    ) -> None:
        """The column is `String(64)`. A longer value must fail validation rather than
        reach the database and raise a driver error the user sees as a 500."""
        response = await api_client.patch(ME, headers=auth, json={"timezone": "A/" + "x" * 200})
        assert response.status_code == 400, response.text


class TestDefault:
    async def test_a_new_account_starts_in_utc(self, api_client, auth) -> None:
        """Nullable-with-a-default would let a formatter receive `None`; the column is
        non-null with `UTC`, so there is always something to format against."""
        assert (await api_client.get(ME, headers=auth)).json()["timezone"] == "UTC"
