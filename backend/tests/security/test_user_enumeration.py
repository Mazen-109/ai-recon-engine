"""T058 — the account-enumeration surface (FR-006, research.md R4).

Every public endpoint that takes an email address is an oracle if it behaves
differently for a registered one. Identical bodies are necessary but not sufficient:
timing leaks the same fact, which is why sign-in verifies against a dummy hash when the
address is unknown.
"""

from __future__ import annotations

import time
from uuid import uuid4

import pytest

from src.core.security import get_password_service
from tests.conftest import VALID_PASSWORD

pytestmark = [pytest.mark.security, pytest.mark.asyncio]


@pytest.fixture
def unregistered_email() -> str:
    """An address that is genuinely not in the database.

    Unique per test, and that is not tidiness. This file used one shared constant,
    `nobody-here@example.com`, as its stand-in for "unknown" — and the first test in it
    **registers that address**. Every later test in the file was therefore comparing a
    known address against another known address, including the timing test whose entire
    subject is the unknown-address path. It passed throughout, because the two paths it
    was accidentally comparing really are identical.

    Found by asserting the mechanism instead of the clock; a wall-clock comparison of two
    identical paths cannot tell you that you are comparing two identical paths.
    """
    return f"never-registered-{uuid4().hex[:12]}@example.com"


class TestResponseParity:
    async def test_registration_parity(
        self, api_client, confirmed_user, outbox, unregistered_email
    ) -> None:
        known = await api_client.post(
            "/api/v1/auth/register",
            json={"email": confirmed_user, "password": VALID_PASSWORD},
        )
        unknown = await api_client.post(
            "/api/v1/auth/register",
            json={"email": unregistered_email, "password": VALID_PASSWORD},
        )
        assert known.status_code == unknown.status_code
        assert known.json() == unknown.json()

    async def test_reset_request_parity(
        self, api_client, confirmed_user, clean_redis, unregistered_email
    ) -> None:
        known = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": confirmed_user}
        )
        unknown = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": unregistered_email}
        )
        assert known.status_code == unknown.status_code
        assert known.json() == unknown.json()

    async def test_login_parity(
        self, api_client, confirmed_user, clean_redis, unregistered_email
    ) -> None:
        wrong = await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": "Wrong!Pass9"}
        )
        unknown = await api_client.post(
            "/api/v1/auth/login",
            json={"email": unregistered_email, "password": "Wrong!Pass9"},
        )
        assert wrong.status_code == unknown.status_code
        assert wrong.json()["detail"] == unknown.json()["detail"]
        assert wrong.json()["error_code"] == unknown.json()["error_code"]


def _argon2_parameters(phc_hash: str) -> tuple[str, ...]:
    """The cost half of a PHC string — `$argon2id$v=19$m=8192,t=1,p=4$…` — without the salt.

    Two hashes with the same parameters cost the same to verify, which is the property
    timing equalization actually depends on.
    """
    fields = phc_hash.split("$")
    return tuple(fields[1:4])


class TestTimingParity:
    """FR-006: an unregistered address must not be cheaper than a registered one.

    **The requirement is enforced by the first test here, not by the clock.** Wall-clock
    comparison is how this was originally written, and it failed once in CI for a reason
    that had nothing to do with the code: the two measurements were taken in different
    load windows, a contended `known` sample read 0.16s against an uncontended `unknown`
    at 0.036s, and a correct implementation looked like a leak. A test that fails when
    the machine is busy is not measuring the machine's behaviour, and the usual repair —
    widening the tolerance until it stops — weakens the guard until it catches nothing.

    So the property is asserted where it is actually decided: the unknown-address path
    performs a real Argon2 verification, against a hash with the *same cost parameters*
    as a real user's. That is deterministic, immune to load, and strictly stronger than
    the timing check — a count alone would still pass if the dummy hash were made cheap.
    The timing test below is kept as end-to-end corroboration and is allowed to abstain
    when the environment is too noisy to measure, because it is no longer the guard.

    **Both claims were measured, by deleting the `verify_dummy` call and re-running.**
    The equivalent-verification test failed. The timing test **passed** — under the test
    suite's Argon2 parameters (`t=1`, `m=8 MiB`) the hash is small next to the database
    and audit work in the same request, so removing it does not move the ratio. That is
    the honest status of the wall-clock check: it corroborates at production cost and it
    cannot catch this regression at test cost, which is precisely why it is no longer
    the thing being relied on.
    """

    async def test_the_unknown_address_path_performs_an_equivalent_verification(
        self, api_client, confirmed_user, clean_redis, monkeypatch, unregistered_email
    ) -> None:
        service = get_password_service()
        observed: list[tuple[str, str]] = []

        real_verify = service.verify
        real_verify_dummy = service.verify_dummy

        async def spy_verify(stored_hash: str, password: str):  # type: ignore[no-untyped-def]
            observed.append(("verify", stored_hash))
            return await real_verify(stored_hash, password)

        async def spy_verify_dummy(password: str) -> None:
            observed.append(("verify_dummy", service._dummy_hash))
            await real_verify_dummy(password)

        monkeypatch.setattr(service, "verify", spy_verify)
        monkeypatch.setattr(service, "verify_dummy", spy_verify_dummy)

        await api_client.post(
            "/api/v1/auth/login", json={"email": confirmed_user, "password": "Wrong!Pass9"}
        )
        await api_client.post(
            "/api/v1/auth/login",
            json={"email": unregistered_email, "password": "Wrong!Pass9"},
        )

        # One verification each. Skipping the dummy — the structural mistake this whole
        # class exists for — shows up here as a single entry rather than two.
        assert [kind for kind, _ in observed] == ["verify", "verify_dummy"], observed

        known_hash, unknown_hash = observed[0][1], observed[1][1]
        assert _argon2_parameters(known_hash) == _argon2_parameters(unknown_hash), (
            f"the dummy hash costs {_argon2_parameters(unknown_hash)} against "
            f"{_argon2_parameters(known_hash)} for a real user — the unknown-address path "
            "still verifies, but no longer for the same price"
        )

    async def test_unknown_address_is_not_measurably_faster(
        self, api_client, confirmed_user, clean_redis, unregistered_email
    ) -> None:
        """End-to-end corroboration of the test above, sampled to survive a busy machine.

        Two things make this reliable where the original was not. Samples are
        **interleaved**, so neither address is systematically measured in a busier window
        than the other; and each side is reduced by **minimum**, because contention only
        ever makes a sample slower — the minimum is the closest thing to an uncontended
        reading that a shared runner offers.

        When even that is not measurable, it abstains rather than failing. The property
        is already proven above, so a skip here costs nothing; a spurious red costs the
        next person an hour.
        """

        async def timed(email: str) -> float:
            start = time.perf_counter()
            await api_client.post(
                "/api/v1/auth/login", json={"email": email, "password": "Wrong!Pass9"}
            )
            return time.perf_counter() - start

        # Warm the hasher and the connection pool so the first call does not dominate.
        await timed(confirmed_user)

        known_samples: list[float] = []
        unknown_samples: list[float] = []
        for _ in range(5):
            known_samples.append(await timed(confirmed_user))
            unknown_samples.append(await timed(unregistered_email))

        known, unknown = min(known_samples), min(unknown_samples)

        # The gate is on whether a measurement is meaningful, not on how large a
        # difference counts as a leak — the 0.25 ratio below is untouched. Set at 6x
        # after 4x abstained on an ordinary developer machine (spread 4.1x): a check
        # that skips whenever anything else is running is a check that never runs, and
        # min-of-5 stays sound well past this much jitter.
        spread = max(known_samples) / known
        if spread > 6:
            pytest.skip(
                f"the machine is too contended to time anything: known-address samples "
                f"spread {spread:.1f}x ({min(known_samples):.4f}s to "
                f"{max(known_samples):.4f}s). The equivalent-verification test above is "
                "what enforces FR-006."
            )

        assert unknown > known * 0.25, (
            f"unknown-address sign-in returned in {unknown:.4f}s versus {known:.4f}s for a "
            "known address — the dummy-hash verification is probably being skipped"
        )


class TestOutboxParity:
    """Spec 004 US6, T084 (FR-037) — moving mail to the outbox changed no observable answer.

    Before US6 both registration branches waited on SMTP inside the request, and that wait
    was most of their response time. Now neither does, so the question is whether the two
    branches still do the *same kind of work*. Asserted as mechanism, for the reason
    `TestTimingParity` gives: one message row and one instruction each, and no provider
    call on the request path in either. A wall-clock comparison of the two could not tell
    a branch that skipped its write from one that did it quickly.
    """

    @staticmethod
    async def _recorded_for(address: str) -> list[tuple[str, int]]:
        from sqlalchemy import text

        from src.services.email.outbox import recipient_hash
        from tests.conftest import role_sessions

        async with role_sessions("migration_database_url")() as session:
            rows = await session.execute(
                text(
                    "SELECT m.kind, count(o.id) FROM outbound_messages m"
                    " JOIN outbox_instructions o ON o.subject_id = m.id"
                    " AND o.kind = 'message.deliver'"
                    " WHERE m.recipient_hash = :h GROUP BY m.id, m.kind ORDER BY min(m.created_at)"
                ),
                {"h": recipient_hash(address)},
            )
            return [(str(kind), int(n)) for kind, n in rows]

    async def test_new_and_duplicate_registration_do_the_same_work(
        self, api_client, unregistered_email
    ) -> None:
        from src.services.email.adapters import set_email_sender

        calls: list[object] = []

        class CountingSender:
            async def send(self, message: object) -> None:
                calls.append(message)

        set_email_sender(CountingSender())  # type: ignore[arg-type]
        try:
            new = await api_client.post(
                "/api/v1/auth/register",
                json={"email": unregistered_email, "password": VALID_PASSWORD},
            )
            duplicate = await api_client.post(
                "/api/v1/auth/register",
                json={"email": unregistered_email, "password": VALID_PASSWORD},
            )
        finally:
            set_email_sender(None)

        assert calls == [], "a provider was called on the request path"
        assert (new.status_code, new.json()) == (duplicate.status_code, duplicate.json())
        assert await self._recorded_for(unregistered_email) == [
            ("confirmation", 1),
            ("duplicate_registration", 1),
        ]

    async def test_the_five_endpoints_answer_exactly_as_before(
        self, api_client, unregistered_email, outbox
    ) -> None:
        """Bodies and codes pinned as literals: FR-037 says *unchanged*, not *consistent*."""
        accepted = {
            "status": "accepted",
            "message": "If that address is eligible, we have sent a message to it.",
        }
        address = unregistered_email
        register = await api_client.post(
            "/api/v1/auth/register", json={"email": address, "password": VALID_PASSWORD}
        )
        resend = await api_client.post("/api/v1/auth/resend-confirmation", json={"email": address})
        duplicate = await api_client.post(
            "/api/v1/auth/register", json={"email": address, "password": VALID_PASSWORD}
        )
        for response in (register, resend, duplicate):
            assert (response.status_code, response.json()) == (202, accepted)

        token = await outbox.latest_token(address)
        await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
        await _flush_throttles()
        reset = await api_client.post(
            "/api/v1/auth/password-reset/request", json={"email": address}
        )
        assert (reset.status_code, reset.json()) == (202, accepted)

        reset_token = await outbox.latest_token(address)
        changed = await api_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": reset_token, "new_password": "Brand!New7Pass"},
        )
        assert (changed.status_code, changed.json()) == (
            200,
            {"message": "Your password is updated and every session has been signed out."},
        )
        notices = [m for m in await outbox.delivered() if m.subject == "Your password was changed"]
        assert len(notices) == 1


async def _flush_throttles() -> None:
    """The per-address dispatch budget is three an hour; this test needs four sends."""
    from src.core.rate_limit import get_redis

    await get_redis().flushdb()
