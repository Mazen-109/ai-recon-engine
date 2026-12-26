"""Spec 007 US1 — the MCP tool surface, as a façade over the already-gated Spec 006 services.

These are plain async functions, deliberately independent of the MCP transport: `server.py`
registers them with the MCP SDK, and the gate tests drive them directly. Each one runs under a
resolved `MCPPrincipal` (the user + organization the presented token authenticated as) and does
**no dispatch logic of its own** — `start_recon_scan` delegates to
`services.scans.dispatch.ScanDispatcher.create_scan`, the same call the web API makes, so the
authorization gate (basis + eligibility, and the worker's denylist + DNS downstream) is the one
and only path. A refusal is returned as a structured result rather than raised, because an MCP
client is a model that should see "refused, because no authorization basis" as data it can act
on, not a transport error.

There is deliberately no tool that constructs HexStrike's free-form `/api/command` path, and no
tool that reaches the backend except through a gated scan — `CATALOGUE` is the whole surface, and
`test_mcp_no_command.py` asserts the absence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.errors import AppError
from src.repositories.artifact import GeneratedArtifactRepository
from src.repositories.base import OrganizationContext
from src.repositories.observation import ObservationRepository
from src.repositories.project import ProjectRepository
from src.repositories.scan import ScanRepository
from src.repositories.target import TargetRepository
from src.services import payloads
from src.services.scans.backends.hexstrike.profiles import ScanProfile
from src.services.scans.bridge import configure_scan_bridge
from src.services.scans.dispatch import ScanDispatcher


@dataclass(frozen=True, slots=True)
class MCPPrincipal:
    """Who an authenticated MCP session acts as. Built from the presented token, never from
    anything the client sends — the token is the identity (Spec 007 FR-004)."""

    organization_id: UUID
    user_id: UUID


def _context(principal: MCPPrincipal) -> OrganizationContext:
    return OrganizationContext(organization_id=principal.organization_id)


def _capped(limit: int, maximum: int) -> int:
    """A client-supplied page size, clamped to 1..maximum — a model may ask for 0 or a huge
    number, and neither should reach the repository."""
    return max(1, min(limit, maximum))


def _refusal(error: AppError) -> dict[str, Any]:
    """A gate refusal, shaped for a model client. The `rule`/`eligibility_reason` the service
    attached ride along in `extra`; nothing secret is placed here."""
    out: dict[str, Any] = {
        "status": "refused",
        "error_code": error.error_code,
        "detail": error.detail,
    }
    out.update({k: v for k, v in error.extra.items() if v is not None})
    return out


async def _start_scan(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    profile: ScanProfile,
    project_id: UUID,
    target_id: UUID,
    idempotency_key: str | None,
) -> dict[str, Any]:
    """The one dispatch path every scan tool shares: delegate to the gated `create_scan`, and
    turn a gate refusal into structured data. Enqueues, never runs inline (constitution V)."""
    try:
        result = await ScanDispatcher(
            session, _context(principal), actor_user_id=principal.user_id
        ).create_scan(
            project_id=project_id,
            target_id=target_id,
            idempotency_key=idempotency_key,
            profile=profile.value,
        )
    except AppError as refusal:
        return _refusal(refusal)

    scan = result.scan
    return {
        "status": "created" if result.created else "existing",
        "scan_id": str(scan.id),
        "state": scan.state,
        "basis": scan.basis,
        "profile": scan.profile,
    }


async def start_recon_scan(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    project_id: UUID,
    target_id: UUID,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Start a reconnaissance scan of a target the caller's organization already owns.

    Does not block on the scan: it enqueues the work through the outbox (constitution V) and
    returns the created scan. A target with no authorization basis, or one no longer eligible,
    comes back as a structured refusal with nothing dispatched and the refusal audited by the
    dispatcher — the gate is reached before any tool.
    """
    return await _start_scan(
        session,
        principal,
        profile=ScanProfile.RECON,
        project_id=project_id,
        target_id=target_id,
        idempotency_key=idempotency_key,
    )


async def start_web_scan(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    project_id: UUID,
    target_id: UUID,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Start a web scan of an owned, eligible target. Same gate and the same enqueue-only
    dispatch as recon — only the profile differs (its proxy-aware steps honour any bridge)."""
    return await _start_scan(
        session,
        principal,
        profile=ScanProfile.WEB,
        project_id=project_id,
        target_id=target_id,
        idempotency_key=idempotency_key,
    )


async def start_exploit_scan(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    project_id: UUID,
    target_id: UUID,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Start an exploit-profile scan of an owned, eligible target. Same authorization gate as
    recon and web; the heavier profile does not loosen the basis requirement."""
    return await _start_scan(
        session,
        principal,
        profile=ScanProfile.EXPLOIT,
        project_id=project_id,
        target_id=target_id,
        idempotency_key=idempotency_key,
    )


def _tool_outcomes(entries: Any) -> list[dict[str, Any]]:
    """The attempt's per-tool run/fail list, defensively shaped (the column is JSON)."""
    if not isinstance(entries, list):
        return []
    return [
        {
            "tool": str(entry["tool"]),
            "ok": bool(entry["ok"]),
            # Why it failed, when the stored entry carries a reason; null for a tool that ran.
            "reason": str(entry["reason"]) if entry.get("reason") else None,
        }
        for entry in entries
        if isinstance(entry, dict) and "tool" in entry and "ok" in entry
    ]


async def list_projects(
    session: AsyncSession, principal: MCPPrincipal, *, limit: int = 100
) -> list[dict[str, Any]]:
    """The caller's active projects, newest first — so a client can find the `project_id` the
    scan tools take without knowing it in advance. Tenant-scoped through the repository (RLS);
    another organization's projects are not returned."""
    rows = await ProjectRepository(session, _context(principal)).list_page(
        status="active", limit=_capped(limit, 200)
    )
    return [{"id": str(row.id), "name": row.name, "status": str(row.status.value)} for row in rows]


async def list_targets(
    session: AsyncSession, principal: MCPPrincipal, *, project_id: UUID, limit: int = 100
) -> list[dict[str, Any]]:
    """The targets in one of the caller's projects, newest first — so a client can find the
    `target_id` a scan tool needs. Tenant- and project-scoped through the repository (RLS); a
    project in another organization yields nothing, never a cross-tenant confirmation."""
    rows = await TargetRepository(session, _context(principal)).list_page(
        project_id=project_id, limit=_capped(limit, 200)
    )
    return [
        {
            "id": str(row.id),
            "value": row.raw_value,
            "kind": str(row.kind.value),
            "status": str(row.status.value),
        }
        for row in rows
    ]


async def list_scans(
    session: AsyncSession, principal: MCPPrincipal, *, target_id: UUID, limit: int = 50
) -> list[dict[str, Any]]:
    """A target's scans, newest first — so a client can find a `scan_id` to pass to `get_scan`
    or `list_observations`. Tenant-scoped through the repository (RLS)."""
    rows = await ScanRepository(session, _context(principal)).list_for_target(
        target_id, limit=_capped(limit, 200)
    )
    return [
        {
            "id": str(row.id),
            "state": row.state,
            "profile": row.profile,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


async def get_scan(
    session: AsyncSession, principal: MCPPrincipal, *, scan_id: UUID
) -> dict[str, Any]:
    """Read one scan the caller's organization owns, with its state transitions and attempts —
    the shape the contract (`mcp-tools.md`) promises a client for progress. A scan in another
    tenant is not found (RLS makes it indistinguishable from a non-existent one)."""
    repo = ScanRepository(session, _context(principal))
    scan = await repo.get(scan_id)
    if scan is None:
        return {"status": "not_found"}
    transitions = await repo.transitions_for(scan_id)
    attempts = await repo.attempts_for(scan_id)
    return {
        "status": "ok",
        "scan_id": str(scan.id),
        "state": scan.state,
        "reason": scan.reason,
        "basis": scan.basis,
        "target_value": scan.target_value,
        "profile": scan.profile,
        "transitions": [
            {
                "from_state": row.from_state,
                "to_state": row.to_state,
                "reason": row.reason,
                "attempt": row.attempt,
                "occurred_at": row.occurred_at.isoformat(),
            }
            for row in transitions
        ],
        "attempts": [
            {
                "number": row.number,
                "outcome": row.outcome,
                "error_code": row.error_code,
                "started_at": row.started_at.isoformat(),
                "ended_at": row.ended_at.isoformat() if row.ended_at is not None else None,
                "resolved_addresses": [str(address) for address in row.resolved_addresses],
                "tool_outcomes": _tool_outcomes(row.tool_outcomes),
            }
            for row in attempts
        ],
    }


async def list_observations(
    session: AsyncSession, principal: MCPPrincipal, *, scan_id: UUID, limit: int = 200
) -> list[dict[str, Any]]:
    """The observations a scan produced, tenant-scoped through the existing repository."""
    rows = await ObservationRepository(session, _context(principal)).list_for_scan(
        scan_id, limit=limit
    )
    return [
        {
            "id": str(row.id),
            "kind": row.kind,
            "tool": row.tool,
            "basis": row.basis,
            "data": row.data,
        }
        for row in rows
    ]


async def generate_payload(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    engagement_target_id: UUID,
    payload: str,
    output_format: str,
    options: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Generate a payload for an engagement target the caller owns, through the same gated
    `services.payloads.generate_payload` the web API uses.

    Synchronous by design (a payload is a single artifact, not a traffic job): the basis is
    enforced before generation, a no-basis engagement comes back a structured refusal with
    nothing retained, and the generated bytes are returned once. The MCP token is never part
    of the request or the result.
    """
    request = payloads.PayloadRequest(
        engagement_target_id=engagement_target_id,
        payload=payload,
        output_format=output_format,
        options=options or {},
    )
    try:
        artifact = await payloads.generate_payload(
            session, _context(principal), actor_user_id=principal.user_id, request=request
        )
    except AppError as refusal:
        return _refusal(refusal)
    return {
        "status": "generated",
        "artifact_id": str(artifact.id),
        "kind": artifact.kind,
        "format": artifact.parameters.get("format"),
        "basis": artifact.basis,
        "byte_size": artifact.byte_size,
        "content": artifact.content,
    }


async def set_scan_bridge(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    scan_id: UUID,
    upstream_endpoint: str,
    kind: str = "burp",
    enabled: bool = True,
) -> dict[str, Any]:
    """Route a scan's proxy-aware traffic through a Burp upstream, via the shared bridge
    service. A scan in another tenant is not found; a malformed endpoint is a structured
    refusal. The upstream endpoint is stored, never audited or logged."""
    try:
        bridge = await configure_scan_bridge(
            session,
            _context(principal),
            actor_user_id=principal.user_id,
            scan_id=scan_id,
            kind=kind,
            upstream_endpoint=upstream_endpoint,
            enabled=enabled,
        )
    except AppError as refusal:
        return _refusal(refusal)
    return {
        "status": "ok",
        "bridge_id": str(bridge.id),
        "scope": bridge.scope,
        "kind": bridge.kind,
        "enabled": bridge.enabled,
    }


async def list_generated_artifacts(
    session: AsyncSession,
    principal: MCPPrincipal,
    *,
    engagement_target_id: UUID,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """The artifacts generated for an engagement target, newest first — metadata only, never
    the bytes (a listing is not a download), tenant-scoped through the repository."""
    rows = await GeneratedArtifactRepository(session, _context(principal)).list_for_engagement(
        engagement_target_id, limit=limit
    )
    return [
        {
            "id": str(row.id),
            "kind": row.kind,
            "format": row.parameters.get("format"),
            "basis": row.basis,
            "byte_size": row.byte_size,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


#: The entire tool surface. `server.py` registers exactly these; the contract test asserts the
#: set, so a new tool cannot be added without the test naming it and no free-form path can hide
#: among them.
CATALOGUE: tuple[Any, ...] = (
    list_projects,
    list_targets,
    list_scans,
    start_recon_scan,
    start_web_scan,
    start_exploit_scan,
    get_scan,
    list_observations,
    generate_payload,
    set_scan_bridge,
    list_generated_artifacts,
)
