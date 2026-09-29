"""T136 — the Argon2id semaphore under 100 concurrent sign-ins.

research.md's risk register flags the arithmetic: Argon2id is configured at 64 MiB per
verification, so 100 concurrent sign-ins against an unbounded hasher would ask for
**6.4 GB** of memory at once. That is not a slow endpoint, it is an OOM kill — and the
attacker's cost to trigger it is 100 HTTP requests with wrong passwords.

`PasswordHashService` bounds it with an `asyncio.Semaphore`. This file exists because a
semaphore is exactly the kind of control that keeps working after it stops working: swap
`async with self._semaphore` for a plain call during a refactor and every functional test
still passes, every password still verifies, and the memory ceiling is simply gone. The
first sign would be a production restart under load.

So the load assertion here is **not** "it was fast". It is *peak concurrent hashes never
exceeded the configured limit*, measured by instrumenting the hasher itself. Timing is
recorded and reported, but deliberately not asserted on — see `TestThroughput`.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

import pytest

from src.core.config import get_settings
from src.core.security import PasswordHashService
from tests.conftest import BACKEND_ROOT, VALID_PASSWORD

pytestmark = pytest.mark.integration

#: The concurrency T136 names.
CONCURRENT_SIGN_INS = 100

DOCKERFILE = BACKEND_ROOT / "Dockerfile"

_WORKERS = re.compile(r"--workers[\s\"',]+(\d+)")


def _uvicorn_workers_from_dockerfile() -> int:
    """How many API processes the shipped image starts.

    Each one gets its own `PasswordHashService` and therefore its own semaphore, so
    this is a factor in the container's Argon2id memory ceiling. Parsed rather than
    duplicated: a hardcoded 4 here would keep passing after someone edited the
    Dockerfile, which is the failure this test was written to stop having.
    """
    match = _WORKERS.search(DOCKERFILE.read_text(encoding="utf-8"))
    assert match is not None, (
        f"no `--workers N` found in {DOCKERFILE}. If the image stopped passing an "
        "explicit worker count, uvicorn defaults to 1 — update this parser and the "
        "memory budget below rather than deleting the assertion."
    )
    return int(match.group(1))


class CountingHasher:
    """Delegating proxy that records how many verifications run at once.

    A proxy rather than a patched method: `argon2.PasswordHasher` defines `verify` as
    a read-only attribute, so `service._hasher.verify = ...` raises. Replacing the
    whole `_hasher` is also the more honest instrumentation — it measures what
    `PasswordHashService` actually calls rather than what the test hopes it calls.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.current = 0
        self.peak = 0
        self.completed = 0

    def verify(self, *args: Any, **kwargs: Any) -> Any:
        # Runs on a worker thread via asyncio.to_thread. The counter updates are
        # plain integer operations under the GIL and the peak only moves upward,
        # so no lock is needed for this reading to be sound.
        self.current += 1
        self.peak = max(self.peak, self.current)
        try:
            return self._inner.verify(*args, **kwargs)
        finally:
            self.current -= 1
            self.completed += 1

    def hash(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.hash(*args, **kwargs)

    def check_needs_rehash(self, *args: Any, **kwargs: Any) -> Any:
        return self._inner.check_needs_rehash(*args, **kwargs)


@pytest.fixture
def hash_service() -> PasswordHashService:
    """A service built from the *ambient* settings.

    Not the containerised ones: `configured_environment` lowers Argon2id to 8 MiB and
    t=1 so the rest of the suite stays fast. Load-testing those numbers would measure
    a configuration that never ships. This fixture is why the file does not request
    that environment.
    """
    return PasswordHashService()


class TestTheSemaphoreActuallyBounds:
    async def test_peak_concurrency_never_exceeds_the_configured_limit(
        self, hash_service: PasswordHashService
    ) -> None:
        limit = get_settings().argon2_max_concurrent
        stored = await hash_service.hash(VALID_PASSWORD)
        recorder = CountingHasher(hash_service._hasher)
        hash_service._hasher = recorder  # type: ignore[assignment]

        results = await asyncio.gather(
            *(hash_service.verify(stored, VALID_PASSWORD) for _ in range(CONCURRENT_SIGN_INS))
        )

        assert all(r.ok for r in results)
        assert recorder.completed == CONCURRENT_SIGN_INS
        assert recorder.peak <= limit, (
            f"{recorder.peak} Argon2id verifications ran concurrently against a limit of "
            f"{limit}. At {get_settings().argon2_memory_cost_kib // 1024} MiB each that is "
            f"{recorder.peak * get_settings().argon2_memory_cost_kib // 1024} MiB of peak "
            "memory from one burst of sign-ins — the semaphore is not bounding anything."
        )
        assert recorder.peak > 1, (
            "peak concurrency of 1 means the work serialised completely. That bounds "
            "memory but throws away every core, so sign-in latency now scales linearly "
            "with load — check the semaphore was not accidentally set to 1."
        )

    async def test_a_failed_verification_still_releases_the_semaphore(
        self, hash_service: PasswordHashService
    ) -> None:
        """The wrong-password path is the one an attacker drives.

        `verify` raises inside the `async with`, so release depends on the context
        manager rather than on reaching the end of the function. If a future refactor
        moves to manual acquire/release without a `finally`, the pool leaks one permit
        per failed sign-in and authentication wedges permanently after
        `argon2_max_concurrent` bad passwords — a self-inflicted denial of service
        triggered by ordinary user error.
        """
        stored = await hash_service.hash(VALID_PASSWORD)

        wrong = await asyncio.gather(
            *(hash_service.verify(stored, "Wrong!Password9") for _ in range(20))
        )
        assert not any(r.ok for r in wrong)

        # If permits leaked, this never resolves.
        recovered = await asyncio.wait_for(hash_service.verify(stored, VALID_PASSWORD), timeout=30)
        assert recovered.ok

    async def test_the_dummy_verification_shares_the_same_ceiling(
        self, hash_service: PasswordHashService
    ) -> None:
        """`verify_dummy` runs for addresses that do not exist — the cheapest request
        for an attacker to generate, since it needs no valid account. It must draw from
        the same semaphore, or the unknown-user path becomes an unbounded one."""
        limit = get_settings().argon2_max_concurrent
        recorder = CountingHasher(hash_service._hasher)
        hash_service._hasher = recorder  # type: ignore[assignment]

        await asyncio.gather(
            *(hash_service.verify_dummy("whatever") for _ in range(CONCURRENT_SIGN_INS))
        )

        assert recorder.peak <= limit


class TestThroughput:
    async def test_one_hundred_concurrent_sign_ins_all_complete(
        self, hash_service: PasswordHashService
    ) -> None:
        """Reports the shape of the queue rather than asserting a deadline.

        A wall-clock threshold here would be a flaky test: this runs on developer
        laptops, in CI containers, and under other tests' load, and Argon2id is
        deliberately expensive. What *is* worth pinning is that the queue drains at
        all — that 100 simultaneous sign-ins finish rather than deadlocking or
        starving one another.

        SC-003 ("95% of sign-in attempts complete without a perceptible wait") is a
        production-latency criterion and cannot be settled in this environment; the
        numbers printed below are the input to that conversation, not a substitute
        for it.
        """
        settings = get_settings()
        stored = await hash_service.hash(VALID_PASSWORD)

        started = time.perf_counter()
        results = await asyncio.gather(
            *(hash_service.verify(stored, VALID_PASSWORD) for _ in range(CONCURRENT_SIGN_INS))
        )
        elapsed = time.perf_counter() - started

        assert all(r.ok for r in results)

        from src.core.config import Settings

        shipped_memory = int(Settings.model_fields["argon2_memory_cost_kib"].default)
        # Say so when the numbers below were produced under the fast test parameters
        # rather than the ones that ship. Reported unqualified, they would understate
        # the real cost by 8x and quietly become the figure someone cites.
        provenance = (
            "production defaults"
            if settings.argon2_memory_cost_kib == shipped_memory
            else f"TEST parameters — shipped default is {shipped_memory // 1024} MiB, "
            "so these timings are optimistic"
        )

        per_verification = elapsed / CONCURRENT_SIGN_INS
        theoretical_batches = -(-CONCURRENT_SIGN_INS // settings.argon2_max_concurrent)
        print(  # noqa: T201 — this is the measurement the task asks for
            "\n"
            f"  Argon2id load: {CONCURRENT_SIGN_INS} concurrent verifications\n"
            f"    measured under      : {provenance}\n"
            f"    memory/verification : {settings.argon2_memory_cost_kib // 1024} MiB\n"
            f"    time cost           : {settings.argon2_time_cost}\n"
            f"    semaphore limit     : {settings.argon2_max_concurrent}\n"
            f"    peak memory ceiling : "
            f"{settings.argon2_max_concurrent * settings.argon2_memory_cost_kib // 1024} MiB\n"
            f"    batches (ceil)      : {theoretical_batches}\n"
            f"    wall clock          : {elapsed:.2f}s\n"
            f"    mean per sign-in    : {per_verification * 1000:.0f}ms\n"
        )

    async def test_the_shipped_defaults_stay_within_a_sane_memory_budget(self) -> None:
        """The semaphore is only a control if the number behind it was chosen.

        The quantity that matters is the one the *container* experiences:

            uvicorn workers x `argon2_max_concurrent` x `argon2_memory_cost_kib`

        The semaphore is per process. This assertion used to omit the worker count and
        so described a single process — it passed at 512 MiB while `--workers 4` made
        the real ceiling 2 GiB, which is precisely the outage it exists to prevent. An
        assertion that cannot fail for the condition it names is worse than none.

        The worker count is read out of the Dockerfile rather than restated here, for
        the same reason `test_audit_completeness.py` parses `spec.md`: a number copied
        into a test stops tracking the thing it claims to check.

        Read from the **declared defaults** rather than `get_settings()`. The test
        fixture lowers Argon2id to 8 MiB / t=1 so the suite stays fast, so asserting
        the ambient values would check the test configuration — it would pass in
        isolation, fail in the full suite, and never once look at what ships.
        """
        from src.core.config import Settings

        defaults = Settings.model_fields
        memory_kib = int(defaults["argon2_memory_cost_kib"].default)
        max_concurrent = int(defaults["argon2_max_concurrent"].default)
        workers = _uvicorn_workers_from_dockerfile()
        ceiling_mib = workers * max_concurrent * memory_kib // 1024

        assert ceiling_mib <= 1024, (
            f"{workers} uvicorn workers x {max_concurrent} concurrent verifications x "
            f"{memory_kib // 1024} MiB = {ceiling_mib} MiB of Argon2id memory in one "
            "container. The API container is sized for a web service, not a hashing "
            "farm — lower argon2_max_concurrent, lower the worker count, or raise the "
            "container's memory limit deliberately."
        )
        assert memory_kib >= 19 * 1024, (
            "Argon2id below the 19 MiB OWASP floor is cheap to attack offline; the "
            "semaphore bounds our cost, not the attacker's (research.md R3)"
        )
