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
from src.repositories.base import OrganizationContext
from src.repositories.observation import ObservationRepository
from src.repositories.scan import ScanRepository
from src.services.scans.backends.hexstrike.profiles import ScanProfile
from src.services.scans.dispatch import ScanDispatcher


@dataclass(frozen=True, slots=True)
class MCPPrincipal:
    """Who an authenticated MCP session acts as. Built from the presented token, never from
    anything the client sends — the token is the identity (Spec 007 FR-004)."""

    organization_id: UUID
    user_id: UUID


def _context(principal: MCPPrincipal) -> OrganizationContext:
    return OrganizationContext(organization_id=principal.organization_id)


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
    try:
        result = await ScanDispatcher(
            session, _context(principal), actor_user_id=principal.user_id
        ).create_scan(
            project_id=project_id,
            target_id=target_id,
            idempotency_key=idempotency_key,
            profile=ScanProfile.RECON.value,
        )
    except AppError as refusal:
        return _refusal(refusal)

    scan = result.scan
    return {
        "status": "created" if result.created else "existing",
        "scan_id": str(scan.id),
        "state": scan.state,
        "basis": scan.basis,
    }


async def get_scan(
    session: AsyncSession, principal: MCPPrincipal, *, scan_id: UUID
) -> dict[str, Any]:
    """Read one scan the caller's organization owns. A scan in another tenant is not found
    (RLS makes it indistinguishable from a non-existent one)."""
    scan = await ScanRepository(session, _context(principal)).get(scan_id)
    if scan is None:
        return {"status": "not_found"}
    return {
        "status": "ok",
        "scan_id": str(scan.id),
        "state": scan.state,
        "reason": scan.reason,
        "basis": scan.basis,
        "target_value": scan.target_value,
        "profile": scan.profile,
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


#: The entire tool surface. `server.py` registers exactly these; the contract test asserts the
#: set, so a new tool cannot be added without the test naming it and no free-form path can hide
#: among them.
CATALOGUE: tuple[Any, ...] = (start_recon_scan, get_scan, list_observations)
