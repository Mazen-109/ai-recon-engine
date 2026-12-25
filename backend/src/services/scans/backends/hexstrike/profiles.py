"""Spec 006 — scan profiles: which HexStrike named tools a scan runs.

A **profile** is the bounded, auditable answer to "what will this scan run?". Each profile
names a fixed list of HexStrike *named-tool* routes — routes that take a resolvable target
the dispatch gate has already cleared. The free-form arbitrary-command endpoint
(`/api/command`) appears in **no** profile and has no route constant here, because a
free-form command carries no target the denylist can be enforced against (constitution
Principle II). The intelligence layer may *choose among* a profile's tools; it can never
introduce a route the profile does not list, and never the command path.

The exact HexStrike route strings are pinned against the deployed backend version at
implementation time; what this module fixes is that profiles are explicit, target-bound,
and command-path-free. `ToolRoute.path` is always under `/api/` and never equals or starts
with the forbidden command path (asserted in tests).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any

#: The single HexStrike capability the platform refuses to reach. Defined here (and in the
#: client) so a test can assert no profile route and no client method can construct it.
FORBIDDEN_COMMAND_PATH = "/api/command"


class ScanProfile(enum.StrEnum):
    """The profile chosen at scan creation; stored on `scans.profile`."""

    RECON = "recon"
    WEB = "web"
    EXPLOIT = "exploit"


@dataclass(frozen=True, slots=True)
class ToolRoute:
    """One named HexStrike tool the platform may dispatch.

    `tool` is the stable name recorded on observations/attempts; `path` is the backend
    route. `target_param` names the request field the gated target value is placed in, so
    the worker never forwards a free-form string.
    """

    tool: str
    path: str
    target_param: str = "target"
    #: Whether this tool honours an upstream proxy (used by the Burp bridge, US3).
    proxy_aware: bool = False
    #: A per-tool request timeout (seconds) overriding the client's default, for tools whose
    #: first run is slow (e.g. nuclei installs its template set before scanning). None uses
    #: the client's configured `tool_timeout`.
    timeout_seconds: float | None = None
    #: Extra fixed request fields the HexStrike handler expects for this tool — chiefly the
    #: JSON-output flag (and, for traffic tools, the rate-limit/tag caps) in `additional_args`,
    #: so the tool emits machine-parseable JSONL on stdout rather than human text. Fixed per
    #: route (never target-derived or client-supplied), so the dispatched command stays bounded.
    #: Excluded from equality/hash so the route stays hashable (a mapping is not) — a route is
    #: still identified by its tool and path.
    extra_args: dict[str, Any] | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if not self.path.startswith("/api/"):
            raise ValueError(f"tool route must be under /api/: {self.path!r}")
        if self.path == FORBIDDEN_COMMAND_PATH or self.path.startswith(FORBIDDEN_COMMAND_PATH):
            # Defence in depth: a profile can never name the free-form command path.
            raise ValueError(f"forbidden command path is not a tool route: {self.path!r}")


# Reconnaissance: passive/active discovery of subdomains, live hosts, and DNS. Each tool's
# target field is the one its HexStrike handler expects — subfinder takes a `domain`, not a
# generic `target`, so sending `target` is a 400 (and, pre-fix, a silent failed run).
_RECON_TOOLS: tuple[ToolRoute, ...] = (
    ToolRoute("subfinder", "/api/tools/subfinder", target_param="domain"),
    ToolRoute("dnsx", "/api/tools/dnsx"),
    ToolRoute("httpx", "/api/tools/httpx", proxy_aware=True),
    ToolRoute("naabu", "/api/tools/naabu"),
)

# Web assessment: the recon set plus crawling and templated web scanning. The intelligence
# layer selects among these; selection is recorded and intersected with this list. nuclei is
# given a longer timeout — its first run installs the template set before scanning, which the
# client's default tool timeout does not allow for.
# The `additional_args` below are the flags verified against a real HexStrike run to produce
# parseable JSONL on stdout:
#   katana  — `-or -ob` (omit raw/body) alongside a bounded crawl depth; the handler emits JSONL.
#   nuclei  — `-jsonl` JSONL output; `-ni` disables the public Interactsh (oast.site) OOB server,
#             a deliberate no-third-party choice; `-omit-raw` trims the record; `-rl 30 -c 5`
#             rate-limits so the target survives (a broad run OOM-killed a test target); `-tags`
#             scopes templates to a fast, high-signal set.
_WEB_TOOLS: tuple[ToolRoute, ...] = (
    *_RECON_TOOLS,
    ToolRoute(
        "katana",
        "/api/tools/katana",
        target_param="url",
        proxy_aware=True,
        extra_args={"depth": 2, "additional_args": "-or -ob"},
    ),
    ToolRoute(
        "nuclei",
        "/api/tools/nuclei",
        proxy_aware=True,
        timeout_seconds=300.0,
        extra_args={
            "additional_args": (
                "-jsonl -ni -omit-raw -rl 30 -c 5 "
                "-tags tech,swagger,prometheus,headers,security-txt"
            )
        },
    ),
)

# Exploit: web set plus the heavier offensive/binary tooling. Still gated per dispatch and
# still command-path-free; enabled per mazen's full-catalog decision (2026-12-01).
_EXPLOIT_TOOLS: tuple[ToolRoute, ...] = (
    *_WEB_TOOLS,
    ToolRoute("metasploit", "/api/tools/metasploit"),
    ToolRoute("pwntools", "/api/tools/pwntools"),
    ToolRoute("angr", "/api/tools/angr"),
)

_PROFILE_TOOLS: dict[ScanProfile, tuple[ToolRoute, ...]] = {
    ScanProfile.RECON: _RECON_TOOLS,
    ScanProfile.WEB: _WEB_TOOLS,
    ScanProfile.EXPLOIT: _EXPLOIT_TOOLS,
}


#: Profiles whose tool set is chosen per target by the intelligence layer (US2), rather than
#: run whole. Selection only ever *narrows* the profile's fixed list — a name the layer
#: returns that the profile does not list (the free-form command path included) is dropped,
#: never dispatched — so the denylist/gate guarantee is unchanged by it (Principle II).
_SELECTING_PROFILES: frozenset[ScanProfile] = frozenset({ScanProfile.WEB, ScanProfile.EXPLOIT})


def uses_selection(profile: ScanProfile) -> bool:
    """Whether this profile asks the intelligence layer which of its tools to run."""
    return profile in _SELECTING_PROFILES


def tools_for(profile: ScanProfile) -> tuple[ToolRoute, ...]:
    """The fixed, ordered tool list a profile may dispatch."""
    return _PROFILE_TOOLS[profile]


def route_for(profile: ScanProfile, tool: str) -> ToolRoute | None:
    """The route for `tool` within `profile`, or None if the tool is not in the profile.

    Used to intersect the intelligence layer's selection with the profile: a name the
    profile does not list resolves to None and is skipped, never dispatched.
    """
    for route in _PROFILE_TOOLS[profile]:
        if route.tool == tool:
            return route
    return None
