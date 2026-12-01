"""Spec 006 (US1) — the HexStrike recon step, run inside the scan worker's lease.

This is the step the worker runs *after* `preflight(...)` returns `Clear` (the DNS +
denylist gate). The order is the whole point (constitution Principle II): a tool is only
ever pointed at a target whose every resolved address has already cleared the denylist, for
an engagement that resolved to a valid basis. The gate is not a formality the step may skip.

Three outcomes come back to the caller, which records them in its own transaction (network
I/O never holds a database transaction open):

* a `PreflightResult` other than `Clear` — the gate stopped the scan; the caller maps it
  exactly as it did before this spec (Blocked/Failed/retry). **No backend call was made.**
* a `Clear` — the scan has no profile (the preflight-only path, unchanged), so there is
  nothing for HexStrike to do; the caller records success with the resolved addresses.
* a `ReconResult` — the profile's tools ran. It carries the normalized observations and
  per-tool outcomes to persist, or `backend_unavailable` when the backend itself could not
  be used, which the caller maps to the existing transient-retry path.

The client talks only to the allow-listed, target-bound routes in `profiles.py`; nothing
here can construct `/api/command` (asserted by the client's own contract test).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass

import httpx
import structlog

from src.core.config import Settings
from src.models.target import TargetKind
from src.services.scans.backends.hexstrike.client import HexStrikeClient
from src.services.scans.backends.hexstrike.normalize import Normalized, normalize
from src.services.scans.backends.hexstrike.profiles import (
    ScanProfile,
    ToolRoute,
    tools_for,
)
from src.services.scans.preflight import Clear, PreflightResult, preflight
from src.services.scans.resolver import PreflightResolver

log = structlog.get_logger(__name__)

#: The attempt error code a backend-unavailable recon records; drives the retry path.
BACKEND_UNAVAILABLE_CODE = "hexstrike_unavailable"


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """Whether one named tool ran to a usable result, for the attempt's record (T015)."""

    tool: str
    ok: bool


@dataclass(frozen=True, slots=True)
class ReconResult:
    """A profile's tools ran. The caller persists `normalized` and records the rest."""

    profile: str
    addresses: tuple[str, ...]
    normalized: tuple[Normalized, ...] = ()
    tool_outcomes: tuple[ToolOutcome, ...] = ()
    #: The backend as a whole could not be used (health down, or every tool failed). The
    #: caller maps this to a transient retry so the Spec 004 lifecycle governs — never to a
    #: silent success that stored nothing.
    backend_unavailable: bool = False


#: What `run_recon` returns: the gate's own result, or the recon it ran after a clear gate.
ReconStepResult = PreflightResult | ReconResult

#: A factory yielding a ready HexStrikeClient; the async-context seam tests inject a
#: transport double through (no live offensive host is ever contacted — Principle IV).
ClientFactory = Callable[[], AbstractAsyncContextManager[HexStrikeClient]]


def capped_tools(profile: ScanProfile, settings: Settings) -> tuple[ToolRoute, ...]:
    """The profile's tools, truncated to the per-scan intensity cap (T017, FR-019).

    The cap is enforced in the worker, before dispatch, not by passing a flag to a tool:
    the platform decides how hard a single scan may press a target, and a backend that
    ignored a flag could not weaken that. Pure, so `test_intensity_cap.py` pins it.
    """
    limit = settings.hexstrike_max_tools_per_scan
    return tools_for(profile)[:limit]


#: A process-wide client-factory override, mirroring `resolver.set_resolver`. The worker
#: reaches for it when no factory is passed, which is how a test installs a contract double
#: in place of a real HexStrike client without a live host (Principle IV).
_CLIENT_FACTORY_OVERRIDE: ClientFactory | None = None


def set_client_factory(factory: ClientFactory | None) -> None:
    """Install (or clear) the process-wide HexStrike client factory, for tests."""
    global _CLIENT_FACTORY_OVERRIDE
    _CLIENT_FACTORY_OVERRIDE = factory


def get_client_factory() -> ClientFactory | None:
    """The installed override, or None to fall back to the real client."""
    return _CLIENT_FACTORY_OVERRIDE


def default_client_factory(settings: Settings) -> ClientFactory:
    """Build real HexStrike clients bound to the isolated backend (research R2).

    The base URL and token come from settings and are never logged. One `httpx.AsyncClient`
    per step, closed when the step ends.
    """

    @asynccontextmanager
    async def factory() -> AsyncIterator[HexStrikeClient]:
        headers = {}
        token = settings.hexstrike_token
        if token is not None:
            headers["Authorization"] = f"Bearer {token.get_secret_value()}"
        async with httpx.AsyncClient(base_url=settings.hexstrike_base_url, headers=headers) as http:
            yield HexStrikeClient(http, tool_timeout=settings.hexstrike_tool_timeout_seconds)

    return factory


async def _run_profile(
    client: HexStrikeClient,
    profile: ScanProfile,
    target: str,
    addresses: tuple[str, ...],
    settings: Settings,
) -> ReconResult:
    if not await client.health(timeout=settings.hexstrike_health_timeout_seconds):
        log.warning("hexstrike.health_down", profile=profile.value)
        return ReconResult(profile=profile.value, addresses=addresses, backend_unavailable=True)

    normalized: list[Normalized] = []
    outcomes: list[ToolOutcome] = []
    for route in capped_tools(profile, settings):
        result = await client.run_tool(route, target)
        outcomes.append(ToolOutcome(tool=route.tool, ok=result.ok))
        if result.ok:
            normalized.append(
                normalize(
                    route.tool,
                    result.payload,
                    evidence_cap=settings.hexstrike_evidence_max_bytes,
                )
            )

    if outcomes and not any(outcome.ok for outcome in outcomes):
        # Every tool failed though the backend answered its health probe: treat the whole
        # attempt as transient rather than recording an empty success.
        return ReconResult(
            profile=profile.value,
            addresses=addresses,
            tool_outcomes=tuple(outcomes),
            backend_unavailable=True,
        )
    return ReconResult(
        profile=profile.value,
        addresses=addresses,
        normalized=tuple(normalized),
        tool_outcomes=tuple(outcomes),
    )


async def run_recon(
    kind: TargetKind,
    value: str,
    resolver: PreflightResolver,
    *,
    profile: str | None,
    settings: Settings,
    client_factory: ClientFactory,
) -> ReconStepResult:
    """Gate, then — only on a clear gate and a set profile — run the profile's tools."""
    gate = await preflight(kind, value, resolver)
    if not isinstance(gate, Clear) or profile is None:
        # Gate stopped the scan, or there is no profile to run: unchanged preflight path.
        return gate

    scan_profile = ScanProfile(profile)
    async with client_factory() as client:
        return await _run_profile(client, scan_profile, value, gate.addresses, settings)
