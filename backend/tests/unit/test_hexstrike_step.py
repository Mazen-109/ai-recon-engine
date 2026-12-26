"""Spec 006 (US1) — `run_recon`: the gate runs first, then the profile's tools.

The seam is the transport (a recorded `httpx.MockTransport`) and an injected resolver, so
no live host is touched (Principle IV) and the ordering guarantee is observable: a gate that
does not return `Clear` makes no backend request at all.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from ipaddress import ip_address

import httpx

from src.core.config import Settings
from src.models.target import TargetKind
from src.services.scans.backends.hexstrike.client import HexStrikeClient
from src.services.scans.backends.hexstrike.step import (
    ReconResult,
    default_client_factory,
    run_recon,
)
from src.services.scans.preflight import Clear, Denied
from src.services.scans.resolver import Resolved, Transient, Unresolvable


def _settings(**overrides: object) -> Settings:
    base = {
        "database_url": "postgresql+asyncpg://recon_app:x@127.0.0.1:1/x",
        "auth_database_url": "postgresql+asyncpg://recon_auth:x@127.0.0.1:1/x",
        "migration_database_url": "postgresql+asyncpg://postgres:x@127.0.0.1:1/x",
        "secret_key": "ci-only-insecure-key-never-used-outside-tests",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


class _Recorder:
    def __init__(self, handler: object = None) -> None:
        self.paths: list[str] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if callable(self._handler):
            return self._handler(request)
        return httpx.Response(200, json={"results": [{"host": "a.example.com"}]})


def _factory(recorder: _Recorder):
    @asynccontextmanager
    async def factory() -> AsyncIterator[HexStrikeClient]:
        http = httpx.AsyncClient(
            base_url="http://hexstrike.internal:8888",
            transport=httpx.MockTransport(recorder),
        )
        async with http:
            yield HexStrikeClient(http, tool_timeout=5.0)

    return factory


class _Resolver:
    """A preflight resolver double: one public address, or a canned failure."""

    def __init__(self, answer: object) -> None:
        self._answer = answer

    async def resolve(self, value: str) -> object:
        return self._answer


async def test_ineligible_gate_makes_no_backend_call() -> None:
    # A domain resolving to a reserved address is Denied by the denylist in preflight.
    rec = _Recorder()
    result = await run_recon(
        TargetKind.DOMAIN,
        "internal.example.com",
        _Resolver(Resolved(addresses=[ip_address("127.0.0.1")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, Denied)
    assert rec.paths == []  # the gate stopped before any tool ran


async def test_no_profile_returns_clear_without_calling_backend() -> None:
    rec = _Recorder()
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile=None,
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, Clear)
    assert rec.paths == []


async def test_clear_gate_runs_profile_and_normalizes() -> None:
    rec = _Recorder()
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert result.profile == "recon"
    assert not result.backend_unavailable
    # Every recon tool ran (health probe + 4 tools), each produced an observation.
    assert [o.tool for o in result.tool_outcomes] == ["subfinder", "dnsx", "httpx", "naabu"]
    assert all(o.ok for o in result.tool_outcomes)
    assert len(result.normalized) == 4


async def test_subfinder_is_skipped_for_an_address_target() -> None:
    """subfinder enumerates a domain's subdomains; against an IP it only ever runs to an empty
    result (observed: 40s, no output). For an ADDRESS target it is dropped before dispatch, so
    the recon profile runs dnsx/httpx/naabu only — and subfinder is never even requested."""
    rec = _Recorder()
    result = await run_recon(
        TargetKind.ADDRESS,
        "93.184.216.34",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert [o.tool for o in result.tool_outcomes] == ["dnsx", "httpx", "naabu"]
    assert "/api/tools/subfinder" not in rec.paths


async def test_subfinder_runs_for_a_domain_target() -> None:
    """The complement: a DOMAIN target keeps subfinder (it has subdomains to enumerate)."""
    rec = _Recorder()
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert next(o.tool for o in result.tool_outcomes) == "subfinder"


async def test_web_profile_runs_only_the_selected_tools() -> None:
    """US2 — the web profile narrows to the intelligence layer's selection.

    The handler selects two of the profile's tools and names one path outside it; only the
    two named profile tools run, the out-of-profile name is refused, and the selection is
    recorded on the result.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200)
        if request.url.path == "/api/intelligence/select-tools":
            return httpx.Response(200, json={"selected_tools": ["httpx", "nuclei", "/api/command"]})
        return httpx.Response(200, json={"results": [{"host": "a.example.com"}]})

    rec = _Recorder(handler)
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="web",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert [o.tool for o in result.tool_outcomes] == ["httpx", "nuclei"]
    assert result.selected_tools == ("httpx", "nuclei")
    assert result.refused_selections == ("/api/command",)
    assert not any(p.startswith("/api/command") for p in rec.paths)


async def test_a_failed_selection_falls_back_to_the_whole_profile() -> None:
    """A malformed selection must not fail the scan: the profile's full list runs."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200)
        if request.url.path == "/api/intelligence/select-tools":
            return httpx.Response(200, json={"selected_tools": "not-a-list"})
        return httpx.Response(200, json={"results": [{"host": "a.example.com"}]})

    rec = _Recorder(handler)
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="web",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert [o.tool for o in result.tool_outcomes] == [
        "subfinder",
        "dnsx",
        "httpx",
        "naabu",
        "katana",
        "nuclei",
    ]


async def test_health_down_is_backend_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(503, text="starting")
        return httpx.Response(200, json={"results": []})

    rec = _Recorder(handler)
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert result.backend_unavailable
    assert result.normalized == ()  # nothing stored when the backend is down


async def test_every_tool_failing_is_backend_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200)
        return httpx.Response(502, text="bad gateway")

    rec = _Recorder(handler)
    result = await run_recon(
        TargetKind.DOMAIN,
        "example.com",
        _Resolver(Resolved(addresses=[ip_address("93.184.216.34")])),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, ReconResult)
    assert result.backend_unavailable
    assert all(not o.ok for o in result.tool_outcomes)
    # Each failure records *why*: a non-2xx from the backend is a failed call, not a result.
    assert all(o.reason == "request_failed" for o in result.tool_outcomes)


async def test_unresolvable_gate_short_circuits() -> None:
    rec = _Recorder()
    from src.services.scans.preflight import NoAddresses

    result = await run_recon(
        TargetKind.DOMAIN,
        "nxdomain.example",
        _Resolver(Unresolvable()),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, NoAddresses)
    assert rec.paths == []


async def test_transient_gate_short_circuits() -> None:
    rec = _Recorder()
    from src.services.scans.preflight import TryAgain

    result = await run_recon(
        TargetKind.DOMAIN,
        "flaky.example",
        _Resolver(Transient(code="timeout")),
        profile="recon",
        settings=_settings(),
        client_factory=_factory(rec),
    )
    assert isinstance(result, TryAgain)
    assert rec.paths == []


def test_default_client_factory_is_constructible() -> None:
    # The real factory builds without contacting anything; a smoke check that it wires the
    # base URL and token from settings without rendering the secret.
    factory = default_client_factory(
        _settings(hexstrike_token="tok", hexstrike_base_url="http://x")
    )
    assert callable(factory)
