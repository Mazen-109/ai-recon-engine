"""Spec 006 T003 — the HexStrike contract double.

A stand-in for the HexStrike backend that implements **only** the allow-listed endpoints the
client calls (health, intelligence select-tools, named-tool run, payload generate). It is an
`httpx.MockTransport` handler, so it plugs into a real `HexStrikeClient` through the same
transport seam the unit tests use — the client's `/api/command` guard is therefore exercised
for real and cannot be faked along with the socket. **No test using this double contacts a
live offensive host (Principle IV).**

Every request is recorded on `requests` for assertion. The canned behaviour per path is set
by the constructor flags: healthy/unhealthy, which tools succeed, and whether a tool returns
an oversized or malformed body — the failure shapes the normalization and retry paths need.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx

from src.services.scans.backends.hexstrike.client import HexStrikeClient
from src.services.scans.backends.hexstrike.profiles import FORBIDDEN_COMMAND_PATH
from src.services.scans.backends.hexstrike.step import ClientFactory


@dataclass
class HexStrikeDouble:
    """Canned HexStrike backend. Defaults: healthy, every tool returns one finding."""

    healthy: bool = True
    #: Tool names that should return a 502 (a failed tool). Empty means all succeed.
    failing_tools: frozenset[str] = frozenset()
    #: When set, every tool returns this many bytes of junk so the evidence cap trips.
    oversized_bytes: int = 0
    #: When True, tools return a non-list `results`, which normalization must tolerate.
    malformed: bool = False
    #: The intelligence layer's selection (US2). None echoes the candidates back (select all);
    #: a tuple lets a test pick a subset, or name something outside the profile to prove it is
    #: refused rather than run.
    selected_tools: tuple[str, ...] | None = None
    #: When True, `/api/payloads/generate` returns a 502 so the generation path's
    #: backend-unavailable branch (US4) is exercised without a live host.
    payload_fails: bool = False
    requests: list[httpx.Request] = field(default_factory=list)

    # ── The transport handler ─────────────────────────────────────────────────────

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        # The double must never be asked to run a free-form command: if the guard that
        # prevents it ever regressed, this makes the breach loud instead of silent.
        assert not path.startswith(FORBIDDEN_COMMAND_PATH), (
            f"the command path reached the backend double: {path}"
        )
        if path == "/health":
            return httpx.Response(200 if self.healthy else 503)
        if path == "/api/intelligence/select-tools":
            body = json.loads(request.content)
            chosen = (
                list(self.selected_tools)
                if self.selected_tools is not None
                else body.get("candidates", [])
            )
            return httpx.Response(200, json={"selected_tools": chosen})
        if path == "/api/payloads/generate":
            if self.payload_fails:
                return httpx.Response(502, text="generation failed")
            return httpx.Response(200, json={"payload": "DEADBEEF", "format": "elf"})
        return self._tool_response(path)

    def _tool_response(self, path: str) -> httpx.Response:
        tool = path.rsplit("/", 1)[-1]
        if tool in self.failing_tools:
            return httpx.Response(502, text="tool failed")
        if self.malformed:
            return httpx.Response(200, json={"results": "not-a-list"})
        if self.oversized_bytes:
            return httpx.Response(200, json={"results": [{"blob": "x" * self.oversized_bytes}]})
        return httpx.Response(200, json={"results": [{"value": f"{tool}.example.com"}]})

    # ── The client factory the worker consumes ────────────────────────────────────

    def client_factory(self) -> ClientFactory:
        """A `ClientFactory` yielding a real `HexStrikeClient` over this double."""

        @asynccontextmanager
        async def factory() -> AsyncIterator[HexStrikeClient]:
            http = httpx.AsyncClient(
                base_url="http://hexstrike.test:8888",
                transport=httpx.MockTransport(self),
            )
            async with http:
                yield HexStrikeClient(http, tool_timeout=5.0)

        return factory

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]

    def tool_paths(self) -> list[str]:
        return [p for p in self.paths() if p.startswith("/api/tools/")]

    def proxies_seen(self) -> list[str]:
        """The `proxy` value every tool request carried (US3) — absent reads as empty."""
        seen: list[str] = []
        for request in self.requests:
            if not request.url.path.startswith("/api/tools/"):
                continue
            body = json.loads(request.content) if request.content else {}
            if body.get("proxy"):
                seen.append(str(body["proxy"]))
        return seen
