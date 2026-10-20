"""Rate limits on the mail-sending endpoints (spec Edge Cases; contract 429s).

Closes analysis findings N1 and N2. Three public endpoints cause an email to be sent to
an address the caller merely *names*:

* `POST /auth/register` — a confirmation link, or a "someone tried to register your
  address" notice if it already exists;
* `POST /auth/resend-confirmation`;
* `POST /auth/password-reset/request`.

Unthrottled, each is a way to make the platform mail a third party repeatedly. The
per-address limit is the one that matters: a per-source limit alone is walked around by
rotating IPs, and the victim is the address, not the attacker.

The limit must also stay silent about existence. A registered and an unregistered
address have to throttle identically, or the 429 boundary becomes the enumeration
oracle FR-006 closes.

**Counters are flushed inside each test body, not by a fixture.** Fixtures such as
`confirmed_user` register through the real endpoint and therefore consume budget
themselves, and fixture instantiation order relative to a flushing fixture is not
guaranteed — so a fixture-based reset makes these tests quietly order-dependent.
"""

from __future__ import annotations

import pytest

from src.core.config import get_settings
from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REGISTER = "/api/v1/auth/register"
RESEND = "/api/v1/auth/resend-confirmation"
RESET = "/api/v1/auth/password-reset/request"


def _cap() -> int:
    return get_settings().email_dispatch_max_per_address_per_hour


async def _flush() -> None:
    """Clear throttle state, establishing a known baseline for the assertions below."""
    from src.core.rate_limit import get_redis

    await get_redis().flushdb()


class TestPerAddressCap:
    async def test_repeated_registration_of_one_address_is_throttled(
        self, api_client, unique_email, outbox
    ) -> None:
        """The email-bomb vector: each attempt mails the genuine owner."""
        await _flush()

        for i in range(_cap()):
            response = await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )
            assert response.status_code == 202, f"attempt {i + 1} should be accepted"

        blocked = await api_client.post(
            REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers

    async def test_no_further_mail_is_sent_once_throttled(
        self, api_client, unique_email, outbox
    ) -> None:
        await _flush()

        for _ in range(_cap()):
            await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )
        sent_before = len(await outbox.delivered())

        for _ in range(5):
            await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )

        assert len(await outbox.delivered()) == sent_before, (
            "the throttle must stop the send, not merely change the status code — "
            "otherwise the victim still receives the mail"
        )

    async def test_resend_confirmation_is_throttled(self, api_client, unique_email, outbox) -> None:
        await api_client.post(REGISTER, json={"email": unique_email, "password": VALID_PASSWORD})
        await _flush()  # measure the resend endpoint from a clean budget

        for i in range(_cap()):
            response = await api_client.post(RESEND, json={"email": unique_email})
            assert response.status_code == 202, f"resend {i + 1} should be accepted"

        blocked = await api_client.post(RESEND, json={"email": unique_email})
        assert blocked.status_code == 429

    async def test_reset_request_is_throttled(self, api_client, confirmed_user, outbox) -> None:
        await _flush()

        for i in range(_cap()):
            response = await api_client.post(RESET, json={"email": confirmed_user})
            assert response.status_code == 202, f"request {i + 1} should be accepted"

        blocked = await api_client.post(RESET, json={"email": confirmed_user})
        assert blocked.status_code == 429

    async def test_the_budget_is_shared_across_all_three_endpoints(
        self, api_client, confirmed_user, outbox
    ) -> None:
        """Otherwise an attacker gets `cap` sends per endpoint and simply alternates."""
        await _flush()
        assert _cap() == 3, "this test spends exactly three slots, one per endpoint"

        assert (await api_client.post(RESET, json={"email": confirmed_user})).status_code == 202
        assert (await api_client.post(RESEND, json={"email": confirmed_user})).status_code == 202
        assert (
            await api_client.post(
                REGISTER, json={"email": confirmed_user, "password": VALID_PASSWORD}
            )
        ).status_code == 202

        blocked = await api_client.post(RESET, json={"email": confirmed_user})
        assert blocked.status_code == 429, (
            "each endpoint appears to hold its own budget; the cap must be per address"
        )


class TestIsolation:
    async def test_other_addresses_are_unaffected(self, api_client, unique_email, outbox) -> None:
        await _flush()

        for _ in range(_cap() + 2):
            await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )

        other = await api_client.post(
            REGISTER, json={"email": "someone-else@example.com", "password": VALID_PASSWORD}
        )
        assert other.status_code == 202

    async def test_case_variants_share_one_budget(self, api_client, unique_email, outbox) -> None:
        """Keyed on the normalized address — otherwise capitalisation multiplies the
        allowance and the limit is decorative."""
        await _flush()

        for _ in range(_cap()):
            await api_client.post(
                REGISTER, json={"email": unique_email, "password": VALID_PASSWORD}
            )

        blocked = await api_client.post(
            REGISTER, json={"email": unique_email.upper(), "password": VALID_PASSWORD}
        )
        assert blocked.status_code == 429


class TestStillNoEnumeration:
    async def test_registered_and_unregistered_addresses_throttle_identically(
        self, api_client, confirmed_user, outbox
    ) -> None:
        """The 429 boundary must not become the oracle FR-006 closes."""
        await _flush()
        unknown = "definitely-not-registered@example.com"

        for _ in range(_cap()):
            await api_client.post(RESET, json={"email": confirmed_user})
            await api_client.post(RESET, json={"email": unknown})

        known_blocked = await api_client.post(RESET, json={"email": confirmed_user})
        unknown_blocked = await api_client.post(RESET, json={"email": unknown})

        assert known_blocked.status_code == unknown_blocked.status_code == 429
        assert known_blocked.json()["error_code"] == unknown_blocked.json()["error_code"]
        assert known_blocked.json()["detail"] == unknown_blocked.json()["detail"]


class TestPerSourceCap:
    async def test_bulk_registration_from_one_source_is_throttled(self, api_client, outbox) -> None:
        """Distinct addresses each stay under the per-address cap, so only the
        per-source limit catches scripted bulk signup."""
        await _flush()
        limit = get_settings().registration_max_per_source_per_minute

        for i in range(limit):
            response = await api_client.post(
                REGISTER, json={"email": f"bulk-{i}@example.com", "password": VALID_PASSWORD}
            )
            assert response.status_code == 202, f"signup {i + 1} should be accepted"

        blocked = await api_client.post(
            REGISTER, json={"email": "bulk-overflow@example.com", "password": VALID_PASSWORD}
        )
        assert blocked.status_code == 429
