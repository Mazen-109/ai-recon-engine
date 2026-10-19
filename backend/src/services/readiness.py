"""T040 / T020 — readiness and the schema-revision guard.

FR-030: readiness reports dependency *classes* only. No hostname, port, credential,
or driver error reaches the response — an unauthenticated probe endpoint that echoes
a connection error is a free reconnaissance surface on our own infrastructure.

FR-033 / research.md R9: the schema check is why this module also knows about
Alembic. If the database revision does not match what the code expects, the service
reports not-ready rather than operating on a schema it does not understand.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import redis.asyncio as redis
import structlog
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from src.core.config import get_settings
from src.core.db import get_engine
from src.core.rate_limit import get_redis

log = structlog.get_logger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parents[2]


class DependencyStatus(StrEnum):
    OK = "ok"
    FAILING = "failing"


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    ready: bool
    dependencies: dict[str, DependencyStatus]

    def as_dict(self) -> dict[str, object]:
        return {
            "status": "ready" if self.ready else "not_ready",
            "dependencies": {k: {"status": v.value} for k, v in self.dependencies.items()},
        }


def expected_head_revision() -> str | None:
    """The migration head this build of the code was written against."""
    try:
        cfg = Config(str(_BACKEND_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(_BACKEND_ROOT / "migrations"))
        return ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:
        log.exception("alembic_head_unreadable")
        return None


async def current_db_revision() -> str | None:
    engine = get_engine()
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT version_num FROM alembic_version"
                if await _has_alembic_table(conn)
                else "SELECT NULL"
            )
        )
        return result.scalar_one_or_none()


async def _has_alembic_table(conn: object) -> bool:
    from sqlalchemy.ext.asyncio import AsyncConnection

    assert isinstance(conn, AsyncConnection)
    result = await conn.execute(text("SELECT to_regclass('public.alembic_version')"))
    return result.scalar_one_or_none() is not None


async def check_database() -> DependencyStatus:
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        log.warning("readiness_database_failing")
        return DependencyStatus.FAILING
    return DependencyStatus.OK


async def check_cache() -> DependencyStatus:
    try:
        await get_redis().ping()
    except Exception:
        log.warning("readiness_cache_failing")
        return DependencyStatus.FAILING
    return DependencyStatus.OK


_broker: redis.Redis | None = None


def get_broker() -> redis.Redis:
    """A client on Celery's broker URL, held only for this check (Spec 004 T088).

    The broker defaults to the cache's Redis, but a deployment may split them, and then
    the cache answering says nothing about the queue. So the check pings what
    `BROKER_URL` names, with timeouts short enough that an outage fails the probe instead
    of stalling it.
    """
    global _broker
    if _broker is None:
        _broker = redis.from_url(  # type: ignore[no-untyped-call]  # see rate_limit.get_redis
            get_settings().effective_broker_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
    return _broker


async def check_broker() -> DependencyStatus:
    """FR-039. Without the broker no scan runs and no account email is delivered."""
    try:
        await get_broker().ping()
    except Exception:
        log.warning("readiness_broker_failing")
        return DependencyStatus.FAILING
    return DependencyStatus.OK


async def check_schema_version() -> DependencyStatus:
    """Refuse readiness when the database schema is not the one the code expects."""
    expected = expected_head_revision()
    if expected is None:
        return DependencyStatus.FAILING
    try:
        actual = await current_db_revision()
    except Exception:
        log.warning("readiness_schema_unreadable")
        return DependencyStatus.FAILING

    if actual != expected:
        # Log the detail; the response body says only "schema_version: failing".
        log.error("schema_revision_mismatch", expected=expected, actual=actual)
        return DependencyStatus.FAILING
    return DependencyStatus.OK


async def evaluate_readiness() -> ReadinessReport:
    dependencies = {
        "database": await check_database(),
        "cache": await check_cache(),
        "schema_version": await check_schema_version(),
        "broker": await check_broker(),
    }
    ready = all(v is DependencyStatus.OK for v in dependencies.values())
    return ReadinessReport(ready=ready, dependencies=dependencies)
