"""T045 — test fixtures.

Two tiers, deliberately separated:

* ``_baseline_env`` (autouse) sets just enough configuration for modules to import
  and for the app factory to build. **No Docker.** Unit and contract tests run on it
  alone, so the fastest tests in the suite stay fast and runnable anywhere.
* ``configured_environment`` (opt-in) starts real PostgreSQL and Redis containers and
  migrates through Alembic. Only tests that request it pay that cost.

That split matters more than it looks: an autouse container fixture silently skips
*every* test when Docker is unavailable, including the ones that never needed it —
a green-looking run that asserted nothing.

**SQLite is not an option for the DB tier.** Row-level security is the isolation
mechanism (research.md R2) and SQLite has no equivalent, so a SQLite-backed suite
would pass while the actual defense went untested — worse than no tests, because it
produces confidence instead of doubt. The schema is migrated exactly as production
migrates it, through Alembic as the owner role, so the tests exercise real grants,
policies, and triggers rather than a ``create_all()`` approximation.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def organization_id_from_token(access_token: str) -> UUID:
    """Read the `org` claim without verifying it — test-side introspection, not auth.

    Lives here rather than in one tier's conftest because two tiers need it: the security
    suite builds clients per tenant, and the integration suite needs the same id to bind a
    tenant context on a session of its own. A second copy would be a second thing to fix
    when the claim is renamed.
    """
    import base64
    import json

    payload = access_token.split(".")[1]
    padded = payload + "=" * (-len(payload) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    return UUID(str(claims["org"]))


APP_ROLE_PW = "recon_app_pw"
AUTH_ROLE_PW = "recon_auth_pw"
MAINT_ROLE_PW = "recon_maint_pw"
#: Spec 004 (T013) — the outbox relay. Same derivation: 0013 reads it from RELAY_DATABASE_URL.
RELAY_ROLE_PW = "recon_relay_pw"


@pytest.fixture(scope="session", autouse=True)
def _baseline_env() -> Iterator[None]:
    """Minimal configuration so imports and the app factory work without Docker."""
    os.environ.setdefault("ENVIRONMENT", "test")
    os.environ.setdefault("DEBUG", "false")
    os.environ.setdefault("SECRET_KEY", "test-secret-key-not-used-anywhere-real")
    os.environ.setdefault("EMAIL_ADAPTER", "console")
    os.environ.setdefault("HIBP_ENABLED", "false")
    # Placeholders — never connected to unless a test opts into containers.
    os.environ.setdefault(
        "DATABASE_URL", "postgresql+asyncpg://recon_app:x@127.0.0.1:1/placeholder"
    )
    os.environ.setdefault(
        "AUTH_DATABASE_URL", "postgresql+asyncpg://recon_auth:x@127.0.0.1:1/placeholder"
    )
    os.environ.setdefault(
        "MIGRATION_DATABASE_URL", "postgresql+asyncpg://postgres:x@127.0.0.1:1/placeholder"
    )
    yield


def refresh_cookie(token: str) -> dict[str, str]:
    """The `Cookie` header a browser would send with exactly this refresh token.

    Not httpx's per-request `cookies=`, which is deprecated and was ambiguous here: it
    *adds* to the client's jar, and the jar already holds the refresh cookie from sign-in,
    so the request carried two `refresh_token` values and the test's meaning depended on
    Starlette keeping the last. An explicit header replaces the jar for that request —
    one value, the one the test names (2026-09-30).
    """
    return {"Cookie": f"refresh_token={token}"}


def _require_docker() -> None:
    """Skip on a developer machine without Docker; **fail** in CI.

    A skip exits 0. A run with no daemon therefore passes with the whole integration and
    security tiers unexecuted, and its coverage figure describes a different suite — the
    2026-09-27 run in a fresh container read 54.55% that way before anyone counted skips.
    Locally that is a convenience; in CI (GitHub sets `CI=true`) it is a green check that
    tested nothing that touches a database.
    """
    try:
        subprocess.run(["docker", "info"], capture_output=True, check=True, timeout=20)
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        reason = "Docker is required for database-backed tests"
        if os.environ.get("CI"):
            pytest.fail(f"{reason}, and CI must not skip them", pytrace=False)
        pytest.skip(reason, allow_module_level=True)


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[object]:
    _require_docker()
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine", driver="asyncpg") as container:
        yield container


@pytest.fixture(scope="session")
def redis_container() -> Iterator[object]:
    _require_docker()
    # A generic container rather than testcontainers' `RedisContainer` (Spec 004, T001).
    # That class lives behind the `redis` extra, which requires redis-py >= 7 for its
    # readiness probe, while Celery's broker transport (kombu[redis]) caps redis-py
    # below 6.5. Both cannot be installed; the probe is the one that can go. Waiting on
    # the server's own ready line is the same signal without a client.
    from testcontainers.core.container import DockerContainer
    from testcontainers.core.wait_strategies import LogMessageWaitStrategy

    container = (
        DockerContainer("redis:7-alpine")
        .with_exposed_ports(6379)
        .waiting_for(LogMessageWaitStrategy("Ready to accept connections"))
    )
    with container:
        yield container


def _ipv4_loopback(host: str) -> str:
    """`localhost` as 127.0.0.1, for every container URL the suite builds.

    testcontainers reports `localhost` on Docker Desktop, which Windows resolves to ::1
    first, and Docker Desktop can accept on the IPv6 side of a published port and then
    never answer. redis-py stops there and times out. asyncpg does fall back to IPv4 —
    but only after Windows' 21-second TCP connect timeout, so every *new* database
    connection cost 21s: measured as three `owner_session` tests at 21.2s each while their
    neighbours took under half a second. See PROJECT-LOG.md, 2026-10-17.
    """
    return "127.0.0.1" if host == "localhost" else host


@pytest.fixture(scope="session")
def database_urls(postgres_container: object) -> dict[str, str]:
    from sqlalchemy.engine import make_url

    host = _ipv4_loopback(postgres_container.get_container_host_ip())  # type: ignore[attr-defined]
    port = postgres_container.get_exposed_port(5432)  # type: ignore[attr-defined]
    db = postgres_container.dbname  # type: ignore[attr-defined]
    owner = make_url(postgres_container.get_connection_url()).set(host=host)  # type: ignore[attr-defined]
    return {
        "owner": owner.render_as_string(hide_password=False),
        "app": f"postgresql+asyncpg://recon_app:{APP_ROLE_PW}@{host}:{port}/{db}",
        "auth": f"postgresql+asyncpg://recon_auth:{AUTH_ROLE_PW}@{host}:{port}/{db}",
        # T134 — the retention purge role. Present here so migration 0007 derives the
        # same password the tests connect with, exactly as 0001 does for the other two.
        "maintenance": f"postgresql+asyncpg://recon_maint:{MAINT_ROLE_PW}@{host}:{port}/{db}",
        "relay": f"postgresql+asyncpg://recon_relay:{RELAY_ROLE_PW}@{host}:{port}/{db}",
    }


@pytest.fixture(scope="session")
def configured_environment(
    database_urls: dict[str, str], redis_container: object
) -> Iterator[None]:
    """Point settings at real containers, then migrate exactly as production does."""
    # Without the IPv4 loopback every database-backed test errored on a Redis timeout.
    redis_host = _ipv4_loopback(redis_container.get_container_host_ip())  # type: ignore[attr-defined]
    redis_url = (
        f"redis://{redis_host}:"
        f"{redis_container.get_exposed_port(6379)}/0"  # type: ignore[attr-defined]
    )

    os.environ.update(
        {
            "MIGRATION_DATABASE_URL": database_urls["owner"],
            "DATABASE_URL": database_urls["app"],
            "AUTH_DATABASE_URL": database_urls["auth"],
            "MAINTENANCE_DATABASE_URL": database_urls["maintenance"],
            "RELAY_DATABASE_URL": database_urls["relay"],
            "REDIS_URL": redis_url,
            # Keep the suite fast. Argon2 parameters are exercised for correctness
            # here, not for cost; T136 load-tests the production values separately.
            "ARGON2_MEMORY_COST_KIB": "8192",
            "ARGON2_TIME_COST": "1",
        }
    )

    from src.core.config import get_settings

    get_settings.cache_clear()

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(f"alembic upgrade head failed:\n{result.stdout}\n{result.stderr}")

    yield

    get_settings.cache_clear()


@pytest_asyncio.fixture
async def owner_session(database_urls: dict[str, str]) -> AsyncIterator[AsyncSession]:
    """Owner connection — arranges fixtures that predate a tenant context."""
    engine = create_async_engine(database_urls["owner"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def app_session(configured_environment: None) -> AsyncIterator[AsyncSession]:
    """Application-role session with **no** tenant context bound.

    RLS therefore matches nothing on tenant tables. Tests that need scoping call
    ``set_org_context`` explicitly, which keeps the binding visible in the test rather
    than hidden in a fixture.
    """
    from src.core.db import get_sessionmaker

    maker = get_sessionmaker()
    async with maker() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def auth_role_session(configured_environment: None) -> AsyncIterator[AsyncSession]:
    """Session on the narrowly-privileged pre-authentication role (T034)."""
    from src.core.db import get_auth_sessionmaker

    maker = get_auth_sessionmaker()
    async with maker() as session:
        yield session
        await session.rollback()


@pytest.fixture
def organization_a() -> UUID:
    return uuid4()


# ── Phase 3 (US1) — HTTP-level fixtures ───────────────────────────────────────


@pytest_asyncio.fixture
async def api_client(configured_environment: None) -> AsyncIterator[Any]:
    """HTTP client bound to the ASGI app, exercising the real middleware stack.

    In-process rather than over a socket: the correlation, error-handling, and
    authentication middleware all run, which is what the contract tests are actually
    asserting about, without the flakiness of binding a port.

    **Throttle state is cleared per test.** Every in-process request resolves to the
    same client address, so the per-source limits would otherwise accumulate across the
    whole session and start failing tests that have nothing to do with rate limiting —
    a test failing because of what an earlier test did is worse than no test. Cases
    that exercise throttling deliberately flush and count within their own body.
    """
    import httpx

    from src.core.rate_limit import get_redis
    from src.main import create_app

    await get_redis().flushdb()

    app = create_app(run_startup_checks=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def clean_redis(configured_environment: None) -> AsyncIterator[None]:
    """Flush throttle and revocation state between tests.

    Throttle counters are the one piece of state that survives a database rollback,
    so without this a test that trips a lockout silently poisons the next one.
    """
    from src.core.rate_limit import get_redis

    await get_redis().flushdb()
    yield
    await get_redis().flushdb()


@pytest.fixture
def unique_email() -> str:
    return f"user-{uuid4().hex[:12]}@example.com"


#: A password satisfying the clarified composition policy (FR-002). Centralised so a
#: future policy change is one edit rather than a hunt through every test file.
VALID_PASSWORD = "Recon!Engine7"
OTHER_VALID_PASSWORD = "Different!Pass8"

#: Matches the 256-bit URL-safe tokens minted by ``core.security.generate_token``.
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{40,}")
#: A sent second-factor code: six digits standing alone (Spec 005 FR-005).
SENT_CODE_PATTERN = re.compile(r"(?<![0-9])[0-9]{6}(?![0-9])")


async def deliver_pending_messages() -> int:
    """Deliver every due `message.deliver` instruction: what the relay and a worker do, inline.

    Since US6 (T086) no endpoint sends mail; it records a sealed message and an
    instruction, and delivery happens after commit. Tests that follow an emailed link
    therefore deliver first. Instructions are found as the owner and run through the
    worker's own entry point, `tasks.execute`, so the handler runs tenant-bound exactly
    as it does in a worker. `dispatched` is included because an `InlineEngine` relay pass
    in an earlier test may have claimed one without delivering it.

    Only `message.deliver` rows are touched: a scan instruction run here would make a
    test's outcome depend on whatever an earlier test left behind.
    """
    from sqlalchemy import text

    from src.workers import tasks

    async with role_sessions("migration_database_url")() as session:
        due = (
            await session.execute(
                text(
                    "SELECT id, organization_id FROM outbox_instructions"
                    " WHERE kind = 'message.deliver' AND status IN ('pending', 'dispatched')"
                    " AND available_at <= now() ORDER BY available_at, id"
                )
            )
        ).all()
    for instruction_id, organization_id in due:
        await tasks.execute(instruction_id, organization_id)
    return len(due)


class RecordingEmailSender:
    """Captures outbound mail so tests can follow a link the way a user would.

    Preferred over reaching into ``one_time_tokens`` directly: tokens are stored as
    digests, so the database cannot yield the plaintext, and asserting against the
    *email* is what actually proves the user can complete the flow.

    The readers are async because reading delivers first (`deliver_pending_messages`).
    ``outbox`` is what has been delivered so far, without delivering anything more.
    """

    def __init__(self) -> None:
        self.outbox: list[Any] = []

    async def send(self, message: Any) -> None:
        self.outbox.append(message)

    async def delivered(self) -> list[Any]:
        await deliver_pending_messages()
        return list(self.outbox)

    async def tokens_for(self, address: str) -> list[str]:
        found: list[str] = []
        for message in await self.delivered():
            if message.to.lower() == address.lower():
                found.extend(TOKEN_PATTERN.findall(message.text_body))
        return found

    async def latest_token(self, address: str) -> str:
        tokens = await self.tokens_for(address)
        if not tokens:
            raise AssertionError(f"no token was emailed to {address}")
        return tokens[-1]

    def clear(self) -> None:
        self.outbox.clear()


class RecordingSmsSender:
    """Captures texts, as `RecordingEmailSender` captures mail. ``sent`` is what has been
    delivered so far; `codes_for` delivers first."""

    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def send(self, message: Any) -> None:
        self.sent.append(message)

    async def codes_for(self, number: str) -> list[str]:
        await deliver_pending_messages()
        found: list[str] = []
        for message in self.sent:
            if message.to == number:
                found.extend(SENT_CODE_PATTERN.findall(message.body))
        return found


@pytest.fixture
def texts(configured_environment: None) -> Iterator[RecordingSmsSender]:
    from src.services.sms.adapters import set_sms_sender

    sender = RecordingSmsSender()
    set_sms_sender(sender)  # type: ignore[arg-type]
    yield sender
    set_sms_sender(None)


@pytest.fixture
def outbox(configured_environment: None) -> Iterator[RecordingEmailSender]:
    from src.services.email.adapters import set_email_sender

    sender = RecordingEmailSender()
    set_email_sender(sender)  # type: ignore[arg-type]
    yield sender
    set_email_sender(None)


@pytest_asyncio.fixture
async def confirmed_user(api_client: Any, outbox: RecordingEmailSender, unique_email: str) -> str:
    """A registered, email-confirmed account, created through the public endpoints.

    Going through the real flow rather than seeding rows means a fixture cannot
    accidentally construct a user state the application itself can never produce.
    """
    await api_client.post(
        "/api/v1/auth/register", json={"email": unique_email, "password": VALID_PASSWORD}
    )
    token = await outbox.latest_token(unique_email)
    response = await api_client.post("/api/v1/auth/confirm-email", json={"token": token})
    assert response.status_code == 200, f"confirmation failed: {response.text}"
    outbox.clear()
    return unique_email


@pytest.fixture
def organization_b() -> UUID:
    return uuid4()


# ── Spec 003 (T004) — target and grant fixtures ───────────────────────────────
#
# **Happy-path values are globally routable, and that is a finding rather than a
# preference** (research R9, measured). Every range reserved for use in examples —
# 192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24, 2001:db8::/32 — reports
# `is_global=False`, so FR-005 must refuse all of them. The obvious fixture for "a
# valid CIDR" is therefore one the validator is required to reject, and Spec 003's own
# User Story 7 narrated `203.0.113.0/24` as a *valid* range while FR-005 named it a
# refusal. A happy-path test written from the examples fails, and the cheap-looking fix
# is to weaken the validator — which is the trap this block exists to close.
#
# The consequence is unavoidable and worth stating: every globally routable value
# belongs to a real network. **Nothing in the suite may send traffic to these.** They
# are parsed, classified, and stored; verification tests fake DNS and HTTP, exactly as
# quickstart Scenario 5 requires, and Principle IV forbids a test touching a real
# third-party host.

#: Routable IPv4 — Cloudflare resolver space. `is_global=True`, not multicast, and the
#: range holds 256 addresses, comfortably inside the 1,024 cap so it never doubles as a
#: size test.
#:
#: **The default address is deliberately outside the default range.** A test that adds
#: both would otherwise create a target the resolver considers covered by a *different*
#: target, and an eligibility assertion could then pass for a reason the test never
#: named. Containment is a thing to test on purpose, which is what the pair below is for.
ROUTABLE_IPV4_ADDRESS = "1.0.0.1"
ROUTABLE_IPV4_RANGE = "1.1.1.0/24"
ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE = "1.1.1.1"

#: Routable IPv6. A /48 is a real allocation size and clears the /32 minimum prefix;
#: research R8 is why this is bounded by prefix length and never by address count. Same
#: inside/outside split as IPv4, for the same reason.
ROUTABLE_IPV6_ADDRESS = "2606:4700:4700::1111"
ROUTABLE_IPV6_RANGE = "2606:4700::/48"
ROUTABLE_IPV6_ADDRESS_INSIDE_RANGE = "2606:4700::1111"

#: The IDN pair for FR-006's duplicate check, under a **registrable** suffix — **ruling
#: D6**, and now the pair every artifact uses.
#:
#: Four artifacts previously illustrated this with `münchen.example`, and `.example` is
#: on FR-003's reserved-use refusal list, so the canonical example of a name that must
#: round-trip was a name that must be refused. That is research R9's trap one layer up:
#: the most quotable example is the one reserved for being an example, which is exactly
#: what disqualifies it from standing in for a value the validator accepts.
IDN_DOMAIN_U_LABEL = "münchen-fixture.com"
IDN_DOMAIN_A_LABEL = "xn--mnchen-fixture-gsb.com"

#: Values every one of which must be **refused**, with the `rule` that must be named
#: (FR-007). Kept beside the happy-path values on purpose: the two lists are the same
#: distinction R9 is about, and splitting them across files is how a documentation
#: range ends up in a success case. Sourced from quickstart Scenarios 2 and 4.
#:
#: Two of these defeat a single-flag implementation and are the reason the address gate
#: is `is_global AND NOT is_multicast` plus a category table (research R2): `100.64.0.1`
#: is CGNAT and reports `is_private=False`; `224.0.0.1` is multicast and reports
#: `is_global=True`. The third, `203.0.112.0/23`, reports `is_global=True` and
#: `is_private=False` while containing the whole of TEST-NET-3 — network flags describe
#: the network's own address, not its contents, which is why FR-005 is answered with
#: `overlaps()` (research R3).
REFUSED_TARGET_VALUES: tuple[tuple[str, str], ...] = (
    ("192.168.1.1", "address_private"),
    ("10.0.0.5", "address_private"),
    ("127.0.0.1", "address_loopback"),
    ("169.254.1.1", "address_link_local"),
    ("100.64.0.1", "address_cgnat"),
    ("224.0.0.1", "address_multicast"),
    ("ff02::1", "address_multicast"),
    ("203.0.113.9", "address_documentation"),
    ("203.0.113.0/24", "address_documentation"),
    ("203.0.112.0/23", "range_overlaps_reserved"),
    ("localhost", "domain_single_label"),
    ("test.local", "domain_reserved_use"),
    ("co.uk", "domain_public_suffix"),
)


@pytest.fixture
def routable_domain() -> Callable[[], str]:
    """Mint a fresh registrable domain per call.

    Unique rather than constant because FR-006 makes the value unique per project over
    non-retired rows, so two tests sharing a project would collide on a fixed name and
    the second would fail as a duplicate — a failure that looks like a validation bug.
    Tests that *want* the collision ask for one value twice.
    """

    def _mint() -> str:
        return f"fixture-{uuid4().hex[:12]}.com"

    return _mint


@pytest.fixture
def target_payload(routable_domain: Callable[[], str]) -> Callable[..., dict[str, Any]]:
    """A `POST /projects/{id}/targets` body that is expected to succeed.

    The attestation is affirmed by default because an unaffirmed one is refused outright
    (FR-002), so a factory that omitted it would produce a body no happy-path test can
    use. Tests asserting the refusal pass ``attestation=None`` or override ``affirmed``
    explicitly, which keeps the omission visible in the test that depends on it.
    """

    def _build(
        kind: str = "domain",
        value: str | None = None,
        **overrides: Any,
    ) -> dict[str, Any]:
        from src.core.config import get_settings

        if value is None:
            value = {
                "domain": routable_domain(),
                "address": ROUTABLE_IPV4_ADDRESS,
                "range": ROUTABLE_IPV4_RANGE,
            }[kind]

        body: dict[str, Any] = {
            "kind": kind,
            "value": value,
            "attestation": {
                "affirmed": True,
                "statement_version": get_settings().attestation_statement_version,
            },
        }
        body.update(overrides)
        return body

    return _build


@pytest.fixture
def grant_payload(routable_domain: Callable[[], str]) -> Callable[..., dict[str, Any]]:
    """A `POST /grants` body that is expected to succeed.

    All three of scope, evidence, and expiry are populated, because each one missing is
    its own 400 (FR-040, FR-041) and a factory that shipped a grant without them would
    make the negative tests pass for the wrong reason.

    Scope entries are validated by the **same rules as targets** (FR-039), so they are
    routable here for the reason the block above gives. The evidence reference is not —
    it is a URL to a program page, never a scan candidate, so a documentation domain is
    the correct thing to put there.
    """

    def _build(**overrides: Any) -> dict[str, Any]:
        effective_from = datetime.now(UTC)
        body: dict[str, Any] = {
            "kind": "bounty_program",
            "name": "Acme Public Bug Bounty",
            "evidence": {"kind": "url", "ref": "https://acme.example/security/bounty"},
            "scope_statement": "*.acme domains and the published netblock are in scope.",
            "scope": [routable_domain(), ROUTABLE_IPV4_RANGE],
            "effective_from": effective_from.isoformat(),
            "expires_at": (effective_from + timedelta(days=90)).isoformat(),
        }
        body.update(overrides)
        return body

    return _build


# ── Spec 004 (T004) — scan engine factories ───────────────────────────────────
#
# Rows written as the **owner**, for tests that are about the schema, the relay, or the
# worker's binding rather than about how a scan comes to exist. Tests about creation go
# through the API (US1 onwards), because that is the only path that asks the eligibility
# resolver — a factory that wrote an `ownership` basis onto a scan of an unverified target
# would be manufacturing exactly the state FR-002 exists to make unreachable, so these
# rows are fixtures for mechanism tests and never evidence that a scan was authorized.


async def seed_scan_tenant(session: AsyncSession, *, label: str = "scan") -> dict[str, UUID]:
    """One organization, user, project and domain target. `session` must be the owner's."""
    from sqlalchemy import text

    ids = {key: uuid4() for key in ("organization_id", "user_id", "project_id", "target_id")}
    marker = f"{label}-{ids['organization_id'].hex[:8]}"
    await session.execute(
        text("INSERT INTO organizations (id, name, slug, owner_user_id) VALUES (:id, :n, :n, :o)"),
        {"id": ids["organization_id"], "n": marker, "o": ids["user_id"]},
    )
    await session.execute(
        text(
            "INSERT INTO users (id, organization_id, email, email_normalized,"
            " password_hash, status, timezone)"
            " VALUES (:id, :org, :e, :e, 'not-a-real-hash', 'active', 'UTC')"
        ),
        {"id": ids["user_id"], "org": ids["organization_id"], "e": f"{marker}@example.com"},
    )
    await session.execute(
        text(
            "INSERT INTO projects (id, organization_id, name, status,"
            " created_by_user_id, created_at, updated_at)"
            " VALUES (:id, :org, :n, 'active', :u, now(), now())"
        ),
        {"id": ids["project_id"], "org": ids["organization_id"], "n": marker, "u": ids["user_id"]},
    )
    await session.execute(
        text(
            "INSERT INTO targets (id, organization_id, project_id, kind, raw_value,"
            " normalized_value, status, labels, created_by_user_id, created_at, updated_at)"
            " VALUES (:id, :org, :p, 'domain', :v, :v, 'unverified', '{}', :u, now(), now())"
        ),
        {
            "id": ids["target_id"],
            "org": ids["organization_id"],
            "p": ids["project_id"],
            "v": f"{marker}.example-fixture.com",
            "u": ids["user_id"],
        },
    )
    return ids


async def insert_scan(
    session: AsyncSession,
    tenant: dict[str, UUID],
    *,
    state: str = "queued",
    reason: str | None = None,
) -> UUID:
    """A scan row in any state. Owner session; see the block comment for what this is not."""
    from sqlalchemy import text

    scan_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO scans (id, organization_id, project_id, target_id, target_value,"
            " target_kind, state, reason, basis, created_by_user_id, correlation_id)"
            " VALUES (:id, :org, :p, :t, 'fixture.example-fixture.com', 'domain', :s, :r,"
            " 'ownership', :u, :c)"
        ),
        {
            "id": scan_id,
            "org": tenant["organization_id"],
            "p": tenant["project_id"],
            "t": tenant["target_id"],
            "s": state,
            "r": reason,
            "u": tenant["user_id"],
            "c": uuid4(),
        },
    )
    return scan_id


async def insert_instruction(
    session: AsyncSession,
    organization_id: UUID,
    subject_id: UUID,
    *,
    kind: str = "scan.run",
    available_in_seconds: float = 0,
) -> UUID:
    from sqlalchemy import text

    instruction_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO outbox_instructions (id, organization_id, kind, subject_id,"
            " correlation_id, available_at)"
            " VALUES (:id, :org, :k, :s, :c, now() + make_interval(secs => :d))"
        ),
        {
            "id": instruction_id,
            "org": organization_id,
            "k": kind,
            "s": subject_id,
            "c": uuid4(),
            "d": available_in_seconds,
        },
    )
    return instruction_id


@functools.cache
def sessionmaker_for(url: str) -> async_sessionmaker[AsyncSession]:
    """One engine per URL for the whole session — the event loop is session-scoped too.

    Spec 004's tests connect as three roles (owner, app, relay); building an engine per
    call would leave one undisposed pool behind every assertion.
    """
    return async_sessionmaker(create_async_engine(url), expire_on_commit=False)


def role_sessions(setting: str) -> async_sessionmaker[AsyncSession]:
    """`role_sessions("relay_database_url")` — a sessionmaker for the URL a setting names."""
    from src.core.config import get_settings

    url = getattr(get_settings(), setting)
    assert url, f"{setting} is not configured"
    return sessionmaker_for(url)


# ── Spec 004 (T033, moved from T004) — a target that may really be scanned ────────────
#
# **Eligibility is reached through Spec 003's own API**, never by writing `status` or
# `verified_at` directly: an ownership proof is a challenge issued and checked against a
# faked TXT answer, and a grant basis is a grant recorded and attached. A fixture that
# set the columns would manufacture a basis the resolver might not agree with, and every
# scan test built on it would be proving the scan engine against a state the product
# cannot produce.


class _TxtRecord:
    def __init__(self, value: str) -> None:
        self.strings = (value.encode(),)


class _ChallengeDns:
    """Answers the verification checker's TXT lookup with the published challenge."""

    def __init__(self, record: str) -> None:
        self.record = record

    async def resolve(self, name: str, rdtype: str) -> list[Any]:
        import dns.resolver

        if rdtype != "TXT":
            raise dns.resolver.NoAnswer
        return [_TxtRecord(self.record)]


@pytest_asyncio.fixture
async def scan_tenant(api_client: Any, confirmed_user: str, clean_redis: None) -> dict[str, Any]:
    """A signed-in user with one project, as the scan tests' starting point."""
    login = await api_client.post(
        "/api/v1/auth/login", json={"email": confirmed_user, "password": VALID_PASSWORD}
    )
    assert login.status_code == 200, login.text
    token = str(login.json()["access_token"])
    headers = {"Authorization": f"Bearer {token}"}
    created = await api_client.post("/api/v1/projects", headers=headers, json={"name": "Scans"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    return {
        "headers": headers,
        "organization_id": organization_id_from_token(token),
        "project_id": project_id,
        "targets_path": f"/api/v1/projects/{project_id}/targets",
    }


@pytest.fixture
def scan_eligible_target(
    api_client: Any,
    scan_tenant: dict[str, Any],
    target_payload: Callable[..., dict[str, Any]],
    grant_payload: Callable[..., dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., Any]:
    """`await scan_eligible_target("ownership" | "grant")` — an eligible target, as JSON.

    ``ownership`` is a verified domain; ``grant`` is an address inside a live grant's
    scope, attached to it. The returned dict also carries ``scans_path``, the tenant's
    ``headers`` and, for a grant, ``grant_id``.
    """

    async def _make(basis: str = "ownership", **target_overrides: Any) -> dict[str, Any]:
        from src.services.targets import checkers

        headers = scan_tenant["headers"]
        if basis == "ownership":
            body = target_payload(**target_overrides)
            created = await api_client.post(scan_tenant["targets_path"], headers=headers, json=body)
            assert created.status_code == 201, created.text
            target = dict(created.json())
            path = f"{scan_tenant['targets_path']}/{target['id']}/verification"
            challenge = await api_client.post(path, headers=headers, json={"method": "dns_txt"})
            assert challenge.status_code == 201, challenge.text
            monkeypatch.setattr(
                checkers,
                "dns_resolver",
                lambda: _ChallengeDns(challenge.json()["expected_record"]),
            )
            checked = await api_client.put(path, headers=headers)
            assert checked.json().get("outcome") == "succeeded", checked.text
        elif basis == "grant":
            grant = await api_client.post(
                "/api/v1/authorization-grants",
                headers=headers,
                json=grant_payload(scope=[ROUTABLE_IPV4_RANGE]),
            )
            assert grant.status_code == 201, grant.text
            body = target_payload(
                kind="address", value=ROUTABLE_IPV4_ADDRESS_INSIDE_RANGE, **target_overrides
            )
            created = await api_client.post(scan_tenant["targets_path"], headers=headers, json=body)
            assert created.status_code == 201, created.text
            target = dict(created.json())
            attached = await api_client.put(
                f"{scan_tenant['targets_path']}/{target['id']}/authorization",
                headers={**headers, "If-Match": str(target["version"])},
                json={"grant_id": grant.json()["id"]},
            )
            assert attached.status_code == 200, attached.text
            target["grant_id"] = grant.json()["id"]
        else:  # pragma: no cover - a typo in a test
            raise ValueError(basis)

        detail = await api_client.get(
            f"{scan_tenant['targets_path']}/{target['id']}", headers=headers
        )
        assert detail.json()["scan_eligible"] is True, detail.text
        return {
            **detail.json(),
            **({"grant_id": target["grant_id"]} if "grant_id" in target else {}),
            "scans_path": f"{scan_tenant['targets_path']}/{target['id']}/scans",
            "headers": headers,
        }

    return _make


@pytest.fixture
def scan_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., None]]:
    """Override scan engine settings for one test: `scan_settings(SCAN_LEASE_SECONDS=5)`."""
    from src.core.config import get_settings

    def _set(**values: Any) -> None:
        for key, value in values.items():
            monkeypatch.setenv(key, str(value))
        get_settings.cache_clear()

    yield _set
    monkeypatch.undo()
    get_settings.cache_clear()


class InlineEngine:
    """The relay and the worker, run one pass at a time in the test's own loop.

    `drain()` repeats relay pass → handle every published instruction until nothing is
    due, which is what a relay and a worker fleet do, minus the broker. Published
    instructions are kept in `published` so a test can deliver one twice.

    **Only the test's own organization is delivered.** The relay is cross-tenant by
    design, so a pass also claims rows an earlier test left pending; running those would
    make one test's outcome depend on another's leftovers.
    """

    def __init__(self, resolver: Any) -> None:
        self.resolver = resolver
        self.published: list[tuple[Any, UUID, UUID]] = []
        self.organization_id: UUID | None = None

    def publish(self, kind: Any, instruction_id: UUID, organization_id: UUID) -> None:
        self.published.append((kind, instruction_id, organization_id))

    async def relay_once(self) -> list[tuple[Any, UUID, UUID]]:
        from src.workers.relay import run_once

        before = len(self.published)
        await run_once(role_sessions("relay_database_url"), self.publish)
        return self.published[before:]

    async def relay_mine(self) -> list[tuple[Any, UUID, UUID]]:
        """One relay pass, keeping only this test's organization's instructions."""
        return [b for b in await self.relay_once() if b[2] == self.organization_id]

    async def take(self, scan_id: UUID, worker: str = "worker-under-test") -> Any:
        """Relay, then take `scan_id` as `worker` and stop: a Running scan, held, no step.

        Returns the `scan.run` instruction, so a test can finish the attempt itself.
        """
        from src.repositories.base import OrganizationContext
        from src.services.scans import execution

        assert self.organization_id is not None
        await self.relay_mine()
        context = OrganizationContext(self.organization_id)
        async with execution.tenant_transaction(context) as session:
            from sqlalchemy import select

            from src.models.outbox import OutboxInstruction

            instruction = (
                await session.execute(
                    select(OutboxInstruction).where(
                        OutboxInstruction.subject_id == scan_id,
                        OutboxInstruction.kind == "scan.run",
                        OutboxInstruction.status == "dispatched",
                    )
                )
            ).scalar_one()
            taken = await execution._take(session, context, instruction, worker)
            assert taken is not None, "the scan was not taken"
            session.expunge(instruction)
        return instruction

    async def deliver(self, instruction_id: UUID, organization_id: UUID) -> None:
        from src.workers import tasks

        await tasks.execute(instruction_id, organization_id)

    async def drain(self, *, rounds: int = 20) -> None:
        for _ in range(rounds):
            batch = await self.relay_once()
            if not batch:
                return
            mine = [
                (instruction_id, organization_id)
                for _kind, instruction_id, organization_id in batch
                if self.organization_id is None or organization_id == self.organization_id
            ]
            for instruction_id, organization_id in mine:
                await self.deliver(instruction_id, organization_id)


@pytest.fixture
def scan_resolver() -> Iterator[Any]:
    """A `TableResolver` installed as the preflight resolver. No test reaches real DNS."""
    from src.services.scans.resolver import TableResolver, set_resolver

    resolver = TableResolver()
    set_resolver(resolver)
    yield resolver
    set_resolver(None)


@pytest.fixture
def engine(scan_resolver: Any, configured_environment: None) -> InlineEngine:
    return InlineEngine(scan_resolver)


# ── Spec 005 — second factors ──────────────────────────────────────────────────

LOGIN = "/api/v1/auth/login"
VERIFY = "/api/v1/auth/second-factor/verify"
FACTORS = "/api/v1/me/second-factors"
REAUTHENTICATE = "/api/v1/me/reauthenticate"
SEND = "/api/v1/auth/second-factor/send"
REAUTHENTICATE_SEND = "/api/v1/me/reauthenticate/send"
#: A number in the range reserved for fiction (Ofcom's drama numbers), so no test can
#: text a real phone even if a real adapter were wired in by mistake.
TEST_PHONE = "+447700900123"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def totp_now(secret_b32: str, offset: int = 0) -> str:
    """The code an authenticator would show now, `offset` steps away.

    A step can be used once (FR-010), and drift tolerance accepts one step either side
    (FR-011), so a test that needs several codes inside one thirty-second window uses
    offsets -1, 0, +1 in that order: each is a later step than the one before.
    """
    import base64
    import time

    from src.core.otp import step_at, totp_at

    padded = secret_b32 + "=" * (-len(secret_b32) % 8)
    return totp_at(base64.b32decode(padded), step_at(time.time()) + offset)


async def clear_of_step_boundary(margin: float = 4.0) -> None:
    """Wait until at least `margin` seconds remain in the current step.

    For assertions about *which* step is accepted: a code computed here and verified a
    moment later must be checked against the same step, or a drift test can pass or fail
    by the clock rather than by the code.
    """
    import asyncio
    import time

    from src.core.otp import STEP_SECONDS

    remaining = STEP_SECONDS - (time.time() % STEP_SECONDS)
    if remaining < margin:
        await asyncio.sleep(remaining + 0.1)


async def sign_in_password(api_client: Any, email: str, password: str = VALID_PASSWORD) -> Any:
    response = await api_client.post(LOGIN, json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response


async def enroll_totp(api_client: Any, access_token: str) -> dict[str, Any]:
    """Enroll an authenticator through the API. Proves with the step *before* now, so the
    current and next steps stay available to the test (see `totp_now`)."""
    started = await api_client.post(FACTORS, headers=bearer(access_token), json={"kind": "totp"})
    assert started.status_code == 201, started.text
    secret = str(started.json()["totp_secret"])
    proved = await api_client.post(
        f"{FACTORS}/totp/proof",
        headers=bearer(access_token),
        json={"code": totp_now(secret, -1), "acknowledged_recovery_terms": True},
    )
    assert proved.status_code == 200, proved.text
    return {"secret": secret, "recovery_codes": proved.json()["recovery_codes"]}


@pytest_asyncio.fixture
async def enrolled_user(api_client: Any, confirmed_user: str, clean_redis: None) -> dict[str, Any]:
    """A confirmed account with an active authenticator, enrolled through the real API.

    Returns the address, the base32 secret, the recovery codes shown once, and the access
    token of the session that enrolled (still signed in, FR-020).
    """
    await clear_of_step_boundary(margin=10.0)
    signed_in = await sign_in_password(api_client, confirmed_user)
    token = str(signed_in.json()["access_token"])
    enrolled = await enroll_totp(api_client, token)
    return {"email": confirmed_user, "access_token": token, **enrolled}


async def latest_emailed_code(outbox: RecordingEmailSender, address: str) -> str:
    codes: list[str] = []
    for message in await outbox.delivered():
        if message.to.lower() == address.lower():
            codes.extend(SENT_CODE_PATTERN.findall(message.text_body))
    if not codes:
        raise AssertionError(f"no code was emailed to {address}")
    return codes[-1]


async def latest_texted_code(texts: RecordingSmsSender, number: str) -> str:
    codes = await texts.codes_for(number)
    if not codes:
        raise AssertionError(f"no code was texted to {number}")
    return codes[-1]


@pytest.fixture
def sms_enabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """SMS on, through the console adapter; tests capture texts with `texts`."""
    from src.core.config import get_settings

    monkeypatch.setenv("MFA_SMS_ENABLED", "true")
    monkeypatch.setenv("SMS_PROVIDER", "console")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


async def enroll_email_code(
    api_client: Any, access_token: str, address: str, outbox: RecordingEmailSender
) -> dict[str, Any]:
    """Enroll an emailed code through the API. Needs another active factor (FR-032)."""
    started = await api_client.post(
        FACTORS, headers=bearer(access_token), json={"kind": "email_code"}
    )
    assert started.status_code == 201, started.text
    proved = await api_client.post(
        f"{FACTORS}/email_code/proof",
        headers=bearer(access_token),
        json={
            "code": await latest_emailed_code(outbox, address),
            "acknowledged_recovery_terms": True,
        },
    )
    assert proved.status_code == 200, proved.text
    return dict(proved.json())


@pytest_asyncio.fixture
async def email_enrolled_user(
    api_client: Any, enrolled_user: dict[str, Any], outbox: RecordingEmailSender
) -> dict[str, Any]:
    """`enrolled_user`, with an emailed code enrolled beside the authenticator."""
    await enroll_email_code(
        api_client, enrolled_user["access_token"], enrolled_user["email"], outbox
    )
    outbox.clear()
    return enrolled_user


async def enroll_sms_code(
    api_client: Any, access_token: str, phone: str, texts: RecordingSmsSender
) -> dict[str, Any]:
    """Enroll a texted code through the API. Needs SMS on (`sms_enabled`)."""
    started = await api_client.post(
        FACTORS, headers=bearer(access_token), json={"kind": "sms_code", "phone": phone}
    )
    assert started.status_code == 201, started.text
    proved = await api_client.post(
        f"{FACTORS}/sms_code/proof",
        headers=bearer(access_token),
        json={
            "code": await latest_texted_code(texts, phone),
            "acknowledged_recovery_terms": True,
        },
    )
    assert proved.status_code == 200, proved.text
    return dict(proved.json())


# ── Spec 005 Phase 5: recovery ────────────────────────────────────────────────────

RECOVERY = "/api/v1/auth/recovery"
RECOVERY_CANCEL = "/api/v1/auth/recovery/cancel"
RECOVERY_CODES = "/api/v1/me/recovery-codes"
MY_RECOVERY = "/api/v1/me/recovery"
#: The cancel link in a recovery announcement; the token is `<organization_id>.<secret>`.
CANCEL_LINK_PATTERN = re.compile(r"/recovery/cancel\?token=([A-Za-z0-9._-]+)")


async def start_recovery(api_client: Any, email: str) -> Any:
    """The password step, then a delayed recovery from its pending sign-in."""
    await sign_in_password(api_client, email)
    return await api_client.post(RECOVERY)


async def latest_cancel_token(outbox: RecordingEmailSender, address: str) -> str:
    tokens: list[str] = []
    for message in await outbox.delivered():
        if message.to.lower() == address.lower():
            tokens.extend(CANCEL_LINK_PATTERN.findall(message.text_body))
    if not tokens:
        raise AssertionError(f"no cancel link was emailed to {address}")
    return tokens[-1]


async def run_recovery_instruction(
    session: AsyncSession, kind: str, recovery_id: Any, organization_id: Any
) -> None:
    """Make a recovery's `kind` instruction due now, and run it through the worker's own
    entry point, as the relay would once its `available_at` passed."""
    from sqlalchemy import text

    from src.workers import tasks

    (instruction_id,) = (
        await session.execute(
            text(
                "UPDATE outbox_instructions SET available_at = now() - interval '1 second'"
                " WHERE subject_id = :r AND kind = :k RETURNING id"
            ),
            {"r": recovery_id, "k": kind},
        )
    ).one()
    await session.commit()
    await tasks.execute(instruction_id, organization_id)
