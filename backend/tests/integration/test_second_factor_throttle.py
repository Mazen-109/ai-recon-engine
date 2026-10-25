"""Spec 005 T023 — guessing codes with a stolen password (FR-012, FR-013).

Someone who reaches the second step has the password. The throttle is all that stands
between them and a million six-digit guesses, so the properties asserted are the ones that
make it a throttle and not a delay:

* the **fifth** wrong code trips it, and the answer is `429` with `Retry-After`;
* the **source** limit counts across accounts, so spreading guesses over stolen
  passwords does not multiply the budget (research R5);
* once tripped, a **correct** code is refused too, because the check runs before the
  comparison, which is the same rule the password throttle keeps (Spec 001 FR-010);
* the owner is told **once** per trip, by email (FR-013), not once per attempt;
* each failure is audited, and the audit survives the `401` that rolls the request back.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import (
    VALID_PASSWORD,
    VERIFY,
    enroll_totp,
    sign_in_password,
    totp_now,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _wrong(secret: str) -> str:
    """A code that is valid for no step in the drift window."""
    window = {totp_now(secret, offset) for offset in (-1, 0, 1)}
    candidate = 0
    while f"{candidate:06d}" in window:
        candidate += 1
    return f"{candidate:06d}"


async def _guess_five_times(api_client: Any, user: dict[str, Any]) -> list[Any]:
    await sign_in_password(api_client, user["email"])
    return [
        await api_client.post(VERIFY, json={"method": "totp", "code": _wrong(user["secret"])})
        for _ in range(5)
    ]


class TestTheThrottle:
    async def test_the_fifth_wrong_code_trips_it(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        responses = await _guess_five_times(api_client, enrolled_user)
        assert [r.status_code for r in responses] == [401, 401, 401, 401, 429]
        assert int(responses[-1].headers["Retry-After"]) > 0

    async def test_a_correct_code_is_refused_once_it_has_tripped(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        await _guess_five_times(api_client, enrolled_user)
        challenged = await sign_in_password(api_client, enrolled_user["email"])
        assert challenged.json()["second_factor_required"] is True
        response = await api_client.post(
            VERIFY, json={"method": "totp", "code": totp_now(enrolled_user["secret"])}
        )
        assert response.status_code == 429, "a correct code got through a tripped throttle"

    async def test_the_password_budget_is_untouched(
        self, api_client: Any, enrolled_user: dict[str, Any]
    ) -> None:
        """Separate counters (research R5): guessing codes must not lock the owner out of
        the password step they need to get back in."""
        await _guess_five_times(api_client, enrolled_user)
        assert (await sign_in_password(api_client, enrolled_user["email"])).status_code == 200


class TestTheSourceLimit:
    async def test_it_counts_across_accounts(
        self, api_client: Any, enrolled_user: dict[str, Any], outbox: Any
    ) -> None:
        """Three wrong codes for one account and two for another, from one source: neither
        account has reached its own five, but the source has.

        Added after Phase 3 was committed: T023 asked for this through the API, and only
        `test_mfa_throttle.py` asserted it, against the throttle directly."""
        source = {"X-Forwarded-For": "198.51.100.23"}
        other = await _second_enrolled_user(api_client, outbox)

        await sign_in_password(api_client, enrolled_user["email"])
        for _ in range(3):
            await api_client.post(
                VERIFY,
                json={"method": "totp", "code": _wrong(enrolled_user["secret"])},
                headers=source,
            )
        await sign_in_password(api_client, other["email"])
        for _ in range(2):
            await api_client.post(
                VERIFY, json={"method": "totp", "code": _wrong(other["secret"])}, headers=source
            )

        right = {"method": "totp", "code": totp_now(other["secret"])}
        refused = await api_client.post(VERIFY, json=right, headers=source)
        assert refused.status_code == 429, refused.text
        # The throttled attempt voided that pending sign-in (research R5), so the password
        # comes first again; from another source the same account is then let through.
        await sign_in_password(api_client, other["email"])
        elsewhere = await api_client.post(
            VERIFY, json=right, headers={"X-Forwarded-For": "198.51.100.24"}
        )
        assert elsewhere.status_code == 200, elsewhere.text


async def _second_enrolled_user(api_client: Any, outbox: Any) -> dict[str, Any]:
    email = f"user-{uuid4().hex[:12]}@example.com"
    await api_client.post(
        "/api/v1/auth/register", json={"email": email, "password": VALID_PASSWORD}
    )
    confirmed = await api_client.post(
        "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(email)}
    )
    assert confirmed.status_code == 200, confirmed.text
    token = str((await sign_in_password(api_client, email)).json()["access_token"])
    return {"email": email, **(await enroll_totp(api_client, token))}


class TestTheOwnerIsTold:
    async def test_one_email_per_trip(
        self, api_client: Any, enrolled_user: dict[str, Any], outbox: Any
    ) -> None:
        # Deliver what enrollment queued (its "factor added" notice) before clearing, or it
        # is delivered later and counted as if this test had sent it.
        await outbox.delivered()
        outbox.clear()
        await _guess_five_times(api_client, enrolled_user)
        await sign_in_password(api_client, enrolled_user["email"])
        for _ in range(3):
            await api_client.post(VERIFY, json={"method": "totp", "code": "000000"})
        notices = [m for m in await outbox.delivered() if m.to.lower() == enrolled_user["email"]]
        assert len(notices) == 1, [m.subject for m in notices]
        assert enrolled_user["secret"] not in notices[0].text_body


class TestTheAuditSurvivesTheRollback:
    async def test_each_failure_and_the_trip_are_recorded(
        self, api_client: Any, enrolled_user: dict[str, Any], owner_session: AsyncSession
    ) -> None:
        await _guess_five_times(api_client, enrolled_user)
        counts = dict(
            (
                await owner_session.execute(
                    text(
                        "SELECT a.action::text, count(*) FROM audit_entries a"
                        " JOIN users u ON u.id = a.actor_user_id"
                        " WHERE u.email_normalized = :e"
                        " AND a.action IN ('mfa.challenge_failed', 'mfa.throttled')"
                        " GROUP BY a.action"
                    ),
                    {"e": enrolled_user["email"].lower()},
                )
            ).all()
        )
        assert counts == {"mfa.challenge_failed": 5, "mfa.throttled": 1}
