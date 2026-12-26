"""Spec 006 — the typed HexStrike client (worker-only).

The worker calls HexStrike's Flask REST API through this client. There is **no** method
that runs a free-form command: the only way to issue a request is a typed method that
targets a fixed, allow-listed path, and every outgoing path is checked against the
`FORBIDDEN_COMMAND_PATH` denylist as defence in depth. The MCP bridge is not used — calls
are deterministic and chosen by the profile, each against a target the dispatch gate has
already cleared (constitution Principle II).

Like `services/targets/checkers.py`, the seam for tests is the **transport**, not the
client: a test injects an `httpx` transport double and asserts both the behaviour and that
`/api/command` is never constructed. No test touches a live offensive host (Principle IV).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from src.services.scans.backends.hexstrike.profiles import (
    FORBIDDEN_COMMAND_PATH,
    ToolRoute,
)

log = structlog.get_logger(__name__)


class HexStrikeError(Exception):
    """A backend call failed in a way the caller maps to an attempt outcome."""


class HexStrikeForbiddenPathError(HexStrikeError):
    """A path matching the free-form command endpoint was constructed. Never expected;
    raised instead of sent, so the guard is observable in tests and logs."""


class HexStrikeStatusError(HexStrikeError):
    """A backend call returned a non-2xx status. Carries the code so the caller can tell a
    missing tool route (404) from any other failed call."""

    def __init__(self, status_code: int, path: str) -> None:
        super().__init__(f"backend {status_code} on {path}")
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class ToolResult:
    """One tool invocation's raw outcome, before normalization."""

    tool: str
    ok: bool
    status_code: int
    payload: dict[str, Any]


def _forbidden(path: str) -> bool:
    return path == FORBIDDEN_COMMAND_PATH or path.startswith(FORBIDDEN_COMMAND_PATH)


def _tool_target(route: ToolRoute, target: str) -> str:
    """The value to send for this route's target field.

    A URL-target tool (katana) needs a scheme: given a bare host or address it otherwise
    assumes `https://` and never tries plain HTTP, so a plain-HTTP target is crawled as
    nothing (the katana "got nothing" bug). The gate has already cleared the host; we only
    add a default `http://` scheme when the value carries none. A value that already names a
    scheme (`http://`/`https://`) is sent unchanged.
    """
    if route.target_param == "url" and "://" not in target:
        return f"http://{target}"
    return target


def _tool_succeeded(payload: dict[str, Any]) -> bool:
    """Whether a tool's HTTP 200 body reports the tool itself actually ran to a usable result.

    HexStrike runs the tool as a subprocess and returns `{stdout, stderr, return_code,
    success, timed_out}`: a 200 means the *API* handled the request, not that the tool
    succeeded. A reported failure, a non-zero exit code, or a timeout is not a usable result,
    so the caller must not count it as a run (that was the silent-false-success bug). A body
    that carries none of these fields (e.g. an endpoint returning structured results) is taken
    as successful.
    """
    if payload.get("success") is False:
        return False
    if payload.get("timed_out") is True:
        return False
    return_code = payload.get("return_code")
    # `bool` is an `int` subclass; a stray boolean here is not an exit code.
    is_exit_code = isinstance(return_code, int) and not isinstance(return_code, bool)
    return not (is_exit_code and return_code != 0)


#: The longest stderr snippet kept on a failure reason — a diagnostic line, never the tool's
#: full output.
_STDERR_SNIPPET_MAX = 160


def _stderr_snippet(payload: dict[str, Any]) -> str | None:
    """One short, trimmed line of the tool's stderr for a diagnostic — the explicit error line
    when there is one, else the last non-empty line — collapsed to a single line and capped.

    Deliberately one short line, not the whole stream: enough to tell a usage error (e.g.
    `No such option: -l` from the wrong `httpx` binary) from a real failure, without dumping the
    tool's output (which can carry target data) into the stored record.
    """
    raw = payload.get("stderr")
    if not isinstance(raw, str):
        return None
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if not lines:
        return None
    chosen = next((line for line in lines if line.lower().startswith("error")), lines[-1])
    snippet = " ".join(chosen.split())[:_STDERR_SNIPPET_MAX]
    return snippet or None


def failure_reason(result: ToolResult) -> str | None:
    """A short label for *why* a tool failed, for the attempt's record — so a client can see a
    partial result's cause, not just that one tool failed.

    Two sources, as the failure dictates: the HTTP status when the call itself failed (a missing
    tool route vs a transient error), and the tool's exit code plus a short, trimmed stderr line
    when the tool ran but failed. Never the tool's full stdout/stderr, which can carry target
    data; the stderr is one capped line. `None` for a tool that succeeded.
    """
    if result.ok:
        return None
    if result.status_code == 404:
        # The backend has no route for this tool — it doesn't offer it (e.g. dnsx/naabu not
        # installed on this image). Distinct from a transient failure the operator can retry.
        return "tool_unavailable"
    if result.status_code == 0:
        # A transport/connection error — no response came back at all.
        return "request_failed"
    if result.status_code >= 400:
        # Any other non-2xx: the backend answered, but not with a usable result.
        return "request_failed"
    # The tool ran (HTTP 200) but did not produce a usable result.
    payload = result.payload
    if payload.get("timed_out") is True:
        return "timed_out"
    return_code = payload.get("return_code")
    has_exit_code = (
        isinstance(return_code, int) and not isinstance(return_code, bool) and return_code != 0
    )
    if has_exit_code:
        base = f"exit_code_{return_code}"
    elif payload.get("success") is False:
        base = "tool_reported_failure"
    else:
        base = "failed"
    snippet = _stderr_snippet(payload)
    return f"{base}: {snippet}" if snippet else base


class HexStrikeClient:
    """A thin, typed wrapper over the allow-listed HexStrike endpoints.

    Construct one per worker step with an `httpx.AsyncClient` bound to the isolated base
    URL. The client never holds tenant data and never logs the token or the base URL.
    """

    def __init__(self, http: httpx.AsyncClient, *, tool_timeout: float) -> None:
        self._http = http
        self._tool_timeout = tool_timeout

    async def _post(self, path: str, body: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        # Defence in depth: nothing in this module constructs the command path, and this
        # guard guarantees it even if a future caller passed one in.
        if _forbidden(path):
            raise HexStrikeForbiddenPathError(path)
        try:
            response = await self._http.post(path, json=body, timeout=timeout)
        except httpx.HTTPError as exc:  # timeout, connect error, etc.
            raise HexStrikeError(f"backend call failed: {type(exc).__name__}") from exc
        # Any non-2xx is a failed call, not a result. A 4xx (e.g. a tool rejecting its
        # parameters with 400) was previously treated as success because only >=500 raised —
        # the silent-false-success at its root (the caller then counted a failed tool as ok).
        if response.status_code >= 400:
            raise HexStrikeStatusError(response.status_code, path)
        try:
            data = response.json()
        except ValueError as exc:
            raise HexStrikeError("backend returned non-JSON") from exc
        if not isinstance(data, dict):
            raise HexStrikeError("backend returned a non-object body")
        return data

    async def health(self, *, timeout: float) -> bool:
        """Readiness probe. False (not an exception) means 'not ready, retry per lifecycle'."""
        try:
            response = await self._http.get("/health", timeout=timeout)
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    async def select_tools(self, target: str, *, candidates: tuple[str, ...]) -> tuple[str, ...]:
        """Ask the intelligence layer which of `candidates` fit `target`.

        The result is always intersected with the profile by the caller, so a name the
        backend invents is dropped. On any backend failure the caller falls back to the
        profile's full list rather than failing the scan.
        """
        data = await self._post(
            "/api/intelligence/select-tools",
            {"target": target, "candidates": list(candidates)},
            timeout=self._tool_timeout,
        )
        selected = data.get("selected_tools", [])
        if not isinstance(selected, list):
            raise HexStrikeError("select-tools returned a malformed selection")
        return tuple(str(t) for t in selected)

    async def run_tool(
        self,
        route: ToolRoute,
        target: str,
        *,
        proxy: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> ToolResult:
        """Run one named tool against an already-gated target.

        `route.path` is a fixed profile route (never the command path). The gated target
        value is placed in `route.target_param`; the worker never forwards a free-form
        target string.
        """
        body: dict[str, Any] = dict(params or {})
        if route.extra_args:
            body.update(route.extra_args)
        body[route.target_param] = _tool_target(route, target)
        if proxy is not None and route.proxy_aware:
            body["proxy"] = proxy
        timeout = route.timeout_seconds or self._tool_timeout
        try:
            payload = await self._post(route.path, body, timeout=timeout)
        except HexStrikeError as exc:
            log.warning("hexstrike.tool_failed", tool=route.tool, error=str(exc))
            # Carry a non-2xx code through (a transport error has none, so stays 0), so the
            # caller can tell a 404 "this backend has no route for the tool" from a connect error.
            status = exc.status_code if isinstance(exc, HexStrikeStatusError) else 0
            return ToolResult(tool=route.tool, ok=False, status_code=status, payload={})
        if not _tool_succeeded(payload):
            # The HTTP call succeeded but the tool reported failure/non-zero exit/timeout.
            log.warning(
                "hexstrike.tool_unsuccessful",
                tool=route.tool,
                success=payload.get("success"),
                return_code=payload.get("return_code"),
                timed_out=payload.get("timed_out"),
            )
            return ToolResult(tool=route.tool, ok=False, status_code=200, payload=payload)
        return ToolResult(tool=route.tool, ok=True, status_code=200, payload=payload)

    async def generate_payload(self, parameters: dict[str, Any]) -> dict[str, Any]:
        """Generate an MSFVenom payload (US4). The caller enforces the authorization basis
        before calling; this method only performs the gated, parameterized generation."""
        return await self._post("/api/payloads/generate", parameters, timeout=self._tool_timeout)
