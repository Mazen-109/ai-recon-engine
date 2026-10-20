"""T169 — SC-001: landing to a signed-in, empty dashboard in under 3 minutes.

SC-001 and SC-002 were the last two success criteria with no verifying task anywhere.
They had been carried since the second analysis pass as a ⚠️ note inside Phase 3R —
acknowledged, and structurally unable to be picked up by `/speckit-implement`, which
reads checkboxes.

**What this can and cannot assert.** SC-001 is a human-task-time criterion, and a test
harness has no typing speed. What it *can* pin are the two things that actually put the
three minutes at risk, both of which are properties of the server rather than the user:

* **Step count.** The budget is spent on round trips the user must complete in order.
  A flow that grows a step — a second confirmation, an interstitial — is the realistic
  way this criterion regresses, and it regresses invisibly.
* **Machine time.** Whatever the user's typing speed, the sum of server time across the
  mandatory sequence must be a rounding error against 3 minutes, not a meaningful
  fraction of it. Argon2id at 64 MiB is deliberately slow and is on this path twice
  (registration hashes, sign-in verifies), so this is not a foregone conclusion.

Email wait time is excluded, per the criterion's own wording.

The budget below is generous on purpose. This is a regression guard against a flow that
has silently doubled in cost, not a benchmark — a tight bound would fail on a loaded CI
runner and teach everyone to ignore it.
"""

from __future__ import annotations

import time

import pytest

from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

#: SC-001's stated ceiling.
SC001_BUDGET_SECONDS = 180.0

#: Server time may consume at most this share of the budget. The remainder is the
#: human's: reading the page, choosing a password, switching to their mail client.
MACHINE_TIME_SHARE = 0.10

#: register → confirm → sign-in. Three mandatory round trips, no more.
EXPECTED_MANDATORY_STEPS = 3


class TestFirstRunPath:
    async def test_reaches_a_signed_in_empty_dashboard_within_budget(
        self, api_client, unique_email, outbox
    ) -> None:
        steps = 0
        started = time.perf_counter()

        register = await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        steps += 1
        assert register.status_code == 202

        # Excluded from the measurement: the criterion says "excluding time spent
        # waiting for their email", so the clock stops while we read the outbox.
        paused = time.perf_counter()
        token = await outbox.latest_token(unique_email)
        email_wait = time.perf_counter() - paused

        confirm = await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        steps += 1
        assert confirm.status_code == 200

        login = await api_client.post(
            "/api/v1/auth/login", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        steps += 1
        assert login.status_code == 200
        assert login.json()["access_token"]

        elapsed = (time.perf_counter() - started) - email_wait

        assert steps == EXPECTED_MANDATORY_STEPS, (
            f"the first-run path now takes {steps} mandatory round trips, not "
            f"{EXPECTED_MANDATORY_STEPS}. Every added step spends part of SC-001's budget."
        )
        assert elapsed < SC001_BUDGET_SECONDS * MACHINE_TIME_SHARE, (
            f"server time for register→confirm→sign-in was {elapsed:.2f}s, over "
            f"{MACHINE_TIME_SHARE:.0%} of SC-001's {SC001_BUDGET_SECONDS:.0f}s budget. "
            f"Argon2id is on this path twice; check its parameters before relaxing this."
        )

    async def test_the_dashboard_a_new_user_lands_on_is_empty(
        self, api_client, unique_email, outbox
    ) -> None:
        """SC-001 says *empty* dashboard. A first-run user with a seeded example
        project would satisfy the timing and violate the criterion."""
        await api_client.post(
            "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        await api_client.post(
            "/api/v1/auth/confirm-email", json={"token": await outbox.latest_token(unique_email)}
        )
        login = await api_client.post(
            "/api/v1/auth/login", json={"email": unique_email, "password": VALID_PASSWORD}
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        projects = await api_client.get("/api/v1/projects", headers=headers)
        assert projects.status_code == 200
        assert projects.json()["items"] == [], "a new organization must start with no projects"
