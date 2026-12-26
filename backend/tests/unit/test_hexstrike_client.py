"""Spec 006 T005 — the HexStrike client, with the NON-NEGOTIABLE guard: no method of this
client ever constructs the free-form `/api/command` path. The seam is the transport, so the
guard cannot be faked along with the socket.

No test here touches a live host (Principle IV).
"""

from __future__ import annotations

import httpx
import pytest

from src.services.scans.backends.hexstrike import client as client_mod
from src.services.scans.backends.hexstrike.client import (
    HexStrikeClient,
    HexStrikeForbiddenPathError,
    ToolResult,
    failure_reason,
)
from src.services.scans.backends.hexstrike.profiles import (
    FORBIDDEN_COMMAND_PATH,
    ScanProfile,
    ToolRoute,
    tools_for,
)


class _Recorder:
    """An httpx transport double that records every requested path and returns canned JSON."""

    def __init__(self, handler: object = None) -> None:
        self.paths: list[str] = []
        self._handler = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if callable(self._handler):
            return self._handler(request)
        return httpx.Response(200, json={"results": []})


def _client(recorder: _Recorder) -> HexStrikeClient:
    http = httpx.AsyncClient(
        base_url="http://hexstrike.internal:8888",
        transport=httpx.MockTransport(recorder),
    )
    return HexStrikeClient(http, tool_timeout=5.0)


async def test_run_tool_posts_to_route_with_target() -> None:
    rec = _Recorder()
    c = _client(rec)
    route = ToolRoute("subfinder", "/api/tools/subfinder")
    result = await c.run_tool(route, "example.com")
    assert result.ok and result.tool == "subfinder"
    assert rec.paths == ["/api/tools/subfinder"]


async def test_proxy_only_passed_to_proxy_aware_tools() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured[request.url.path] = json.loads(request.content)
        return httpx.Response(200, json={"results": []})

    rec = _Recorder(handler)
    c = _client(rec)
    aware = ToolRoute("httpx", "/api/tools/httpx", proxy_aware=True)
    plain = ToolRoute("naabu", "/api/tools/naabu", proxy_aware=False)
    await c.run_tool(aware, "h", proxy="burp:8080")
    await c.run_tool(plain, "h", proxy="burp:8080")
    assert captured["/api/tools/httpx"]["proxy"] == "burp:8080"
    assert "proxy" not in captured["/api/tools/naabu"]


async def test_forbidden_command_path_raises_and_is_never_sent() -> None:
    rec = _Recorder()
    c = _client(rec)
    # Reaching the guard directly (a future caller passing the command path) must raise
    # BEFORE any request is sent.
    with pytest.raises(HexStrikeForbiddenPathError):
        await c._post(FORBIDDEN_COMMAND_PATH, {"cmd": "id"}, timeout=1.0)
    with pytest.raises(HexStrikeForbiddenPathError):
        await c._post(FORBIDDEN_COMMAND_PATH + "/x", {}, timeout=1.0)
    assert rec.paths == []  # nothing left the client


async def test_no_public_method_reaches_the_command_path() -> None:
    """Exercise every public call surface and assert the command path is never requested."""
    rec = _Recorder()
    c = _client(rec)
    await c.health(timeout=1.0)
    await c.select_tools("example.com", candidates=("subfinder", "httpx"))
    for profile in ScanProfile:
        for route in tools_for(profile):
            await c.run_tool(route, "example.com")
    await c.generate_payload({"platform": "linux", "format": "elf"})
    assert all(not p.startswith(FORBIDDEN_COMMAND_PATH) for p in rec.paths)


async def test_server_error_becomes_failed_tool_result_not_exception() -> None:
    rec = _Recorder(lambda request: httpx.Response(502, text="bad gateway"))
    c = _client(rec)
    result = await c.run_tool(ToolRoute("nuclei", "/api/tools/nuclei"), "example.com")
    assert result.ok is False  # mapped to a failed tool, caller decides retry/partial


async def test_a_404_tool_route_is_a_missing_tool_not_a_transient_failure() -> None:
    """A backend without a route for the tool (dnsx/naabu not installed) returns 404. The code
    is carried through so the caller can report `tool_unavailable`, not a retryable failure."""
    rec = _Recorder(lambda request: httpx.Response(404, text="Not Found"))
    c = _client(rec)
    result = await c.run_tool(ToolRoute("dnsx", "/api/tools/dnsx"), "example.com")
    assert result.ok is False
    assert result.status_code == 404
    assert failure_reason(result) == "tool_unavailable"


async def test_a_4xx_is_a_failed_tool_not_a_success() -> None:
    """The silent-false-success at its root: a tool rejecting its parameters with 400 was
    counted as a successful run because only >=500 raised. A 4xx is now a failed tool."""
    rec = _Recorder(lambda request: httpx.Response(400, json={"error": "missing domain"}))
    c = _client(rec)
    result = await c.run_tool(ToolRoute("subfinder", "/api/tools/subfinder"), "example.com")
    assert result.ok is False


@pytest.mark.parametrize(
    "body",
    [
        {"success": False, "return_code": 0, "stdout": ""},
        {"success": True, "return_code": 2, "stdout": "boom"},
        {"success": True, "return_code": 0, "timed_out": True},
    ],
)
async def test_a_200_reporting_tool_failure_is_not_a_run(body: dict[str, object]) -> None:
    """HexStrike returns 200 with the tool's own {success, return_code, timed_out}; a tool
    that reports failure, a non-zero exit, or a timeout is not a usable run."""
    rec = _Recorder(lambda request: httpx.Response(200, json=body))
    c = _client(rec)
    result = await c.run_tool(ToolRoute("nuclei", "/api/tools/nuclei"), "example.com")
    assert result.ok is False
    assert result.payload == body  # the raw body is kept for diagnosis


async def test_a_200_reporting_tool_success_is_a_run() -> None:
    body = {"success": True, "return_code": 0, "stdout": "host.example.com"}
    rec = _Recorder(lambda request: httpx.Response(200, json=body))
    c = _client(rec)
    result = await c.run_tool(ToolRoute("subfinder", "/api/tools/subfinder"), "example.com")
    assert result.ok is True


def test_failure_reason_distinguishes_a_missing_tool_from_a_failed_call() -> None:
    """The call-level failures: a 404 means this backend has no route for the tool (it doesn't
    offer it), distinct from a transient/connection failure the operator can retry."""
    assert failure_reason(ToolResult("nuclei", ok=True, status_code=200, payload={})) is None
    assert failure_reason(ToolResult("dnsx", ok=False, status_code=404, payload={})) == (
        "tool_unavailable"
    )
    # A transport/connection error has no status; any other non-2xx is a failed call.
    assert failure_reason(ToolResult("nuclei", ok=False, status_code=0, payload={})) == (
        "request_failed"
    )
    assert failure_reason(ToolResult("nuclei", ok=False, status_code=502, payload={})) == (
        "request_failed"
    )


def test_failure_reason_carries_exit_code_and_a_trimmed_stderr_line() -> None:
    """When the tool ran (HTTP 200) but failed, the reason carries the exit code and one short,
    trimmed stderr line — enough to tell a usage error from a real failure — never the full
    output. This is the real httpx case: the image's `httpx` is the wrong binary and exits with
    a usage error."""
    httpx_usage = {
        "success": False,
        "return_code": 2,
        "stderr": "Usage: httpx [OPTIONS] URL\nError: No such option: -l",
        "stdout": "",
    }
    assert failure_reason(ToolResult("httpx", ok=False, status_code=200, payload=httpx_usage)) == (
        "exit_code_2: Error: No such option: -l"
    )

    # A timeout is its own category, before any exit code.
    timed_out = {"success": True, "return_code": 0, "timed_out": True, "stdout": "secret host"}
    assert failure_reason(ToolResult("x", ok=False, status_code=200, payload=timed_out)) == (
        "timed_out"
    )

    # success:false with no exit code is a reported failure; the stderr line is appended.
    reported = {"success": False, "stderr": "boom"}
    assert failure_reason(ToolResult("x", ok=False, status_code=200, payload=reported)) == (
        "tool_reported_failure: boom"
    )


def test_failure_reason_stderr_is_one_capped_line_not_the_whole_stream() -> None:
    """The stderr snippet is a single trimmed line, capped — a tool's full output (which can echo
    the target) is never dumped into the stored reason."""
    noisy = {
        "success": False,
        "return_code": 1,
        "stderr": "scanning 203.0.113.9\n" + ("x" * 500),
    }
    reason = failure_reason(ToolResult("x", ok=False, status_code=200, payload=noisy))
    assert reason is not None and reason.startswith("exit_code_1: ")
    assert "\n" not in reason
    snippet = reason.split(": ", 1)[1]
    assert len(snippet) <= 160


def test_recon_and_web_tools_use_their_handler_target_fields() -> None:
    """subfinder expects `domain`, katana expects `url`; sending a generic `target` is a 400
    (the wrong-parameter-name bug)."""
    routes = {route.tool: route for route in tools_for(ScanProfile.WEB)}
    assert routes["subfinder"].target_param == "domain"
    assert routes["katana"].target_param == "url"
    # nuclei is given headroom for its first-run template install, and the JSON-output flag.
    assert routes["nuclei"].timeout_seconds == 300.0
    assert "-jsonl" in routes["nuclei"].extra_args["additional_args"]
    assert "-ni" in routes["nuclei"].extra_args["additional_args"]  # no public OOB server
    assert routes["katana"].extra_args["additional_args"] == "-or -ob"


async def test_run_tool_sends_a_routes_extra_args() -> None:
    """The per-route extra_args (the JSON-output flag) are placed in the request body, so the
    tool emits parseable JSONL rather than human text."""
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"success": True, "return_code": 0, "stdout": ""})

    rec = _Recorder(handler)
    c = _client(rec)
    route = ToolRoute("nuclei", "/api/tools/nuclei", extra_args={"additional_args": "-jsonl -ni"})
    await c.run_tool(route, "http://target")
    assert captured["additional_args"] == "-jsonl -ni"
    assert captured["target"] == "http://target"


async def test_url_target_tool_gets_a_default_http_scheme() -> None:
    """katana takes a `url`; given a bare host/IP it assumed https and crawled nothing. The
    client adds a default http:// scheme when the gated value carries none, and leaves a value
    that already names a scheme untouched. Non-url tools (subfinder's `domain`) are unchanged."""
    captured: dict[str, dict[str, object]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured[request.url.path] = json.loads(request.content)
        return httpx.Response(200, json={"success": True, "return_code": 0, "stdout": ""})

    rec = _Recorder(handler)
    c = _client(rec)
    katana = ToolRoute("katana", "/api/tools/katana", target_param="url")
    await c.run_tool(katana, "31.220.42.163")
    assert captured["/api/tools/katana"]["url"] == "http://31.220.42.163"
    await c.run_tool(katana, "https://already.example.com")
    assert captured["/api/tools/katana"]["url"] == "https://already.example.com"
    # A non-url target field keeps the bare value.
    await c.run_tool(
        ToolRoute("subfinder", "/api/tools/subfinder", target_param="domain"), "ex.com"
    )
    assert captured["/api/tools/subfinder"]["domain"] == "ex.com"


def test_no_profile_route_is_the_command_path() -> None:
    for profile in ScanProfile:
        for route in tools_for(profile):
            assert not route.path.startswith(FORBIDDEN_COMMAND_PATH)


def test_tool_route_rejects_command_path_at_construction() -> None:
    with pytest.raises(ValueError, match="forbidden command path"):
        ToolRoute("evil", FORBIDDEN_COMMAND_PATH)
    with pytest.raises(ValueError, match="under /api/"):
        ToolRoute("evil", "/not-api/x")


def test_module_exposes_no_run_command_helper() -> None:
    # A regression guard: the module must not grow a generic command runner.
    assert not any(
        "command" in name.lower() and name.lower() not in {"forbidden_command_path"}
        for name in dir(client_mod)
        if not name.startswith("_") and name != "HexStrikeForbiddenPathError"
    )
