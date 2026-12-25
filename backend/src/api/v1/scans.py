"""T039 — the scan operations (Spec 004 `contracts/openapi.yaml`).

Mounted at `/api/v1` with full paths, like the target routes: creation is addressed under
the target it scans, and everything after that by the scan's own id, which belongs to no
project by URL.

Tenant scoping is `TenantSession` binding `app.current_org_id` for the transaction. A scan
of another organization is **not found**, never forbidden (FR-012), and so is a target of
another organization named under one's own project — `ScanDispatcher` resolves the pair
together, so a foreign target id cannot be smuggled in beside a valid project id.

**`202` means committed and queued, not done** (FR-005). The `COMMIT` runs before the
response is sent (`TenantSession` is function-scoped), so a client that reads the scan
straight after the `202` finds it.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response, status

from src.api.dependencies import CurrentPrincipal, TenantSession
from src.api.errors import NotFoundError, UnprocessableError
from src.api.pagination import Cursor, Page, normalize_limit
from src.models.audit_entry import AuditAction
from src.models.bridge_config import BridgeConfig, BridgeScope
from src.models.observation import Observation
from src.models.scan import Scan, ScanAttempt, ScanState, ScanTransition
from src.repositories.artifact import BridgeConfigRepository
from src.repositories.base import OrganizationContext
from src.repositories.observation import ObservationRepository
from src.repositories.scan import ScanRepository
from src.schemas.bridge import (
    BridgeConfigRequest,
    BridgeConfigResponse,
    normalized_proxy_endpoint,
)
from src.schemas.observation import ObservationResponse
from src.schemas.scan import (
    ScanAttemptResponse,
    ScanCreateRequest,
    ScanDetailResponse,
    ScanResponse,
    ScanStateLiteral,
    ScanTransitionResponse,
    ToolOutcomeResponse,
)
from src.services.audit import AuditService
from src.services.scans.dispatch import ScanDispatcher
from src.services.scans.history import ScanHistory
from src.services.scans.views import render_scan, render_scans, user_refs

router = APIRouter(tags=["scans"])

_NO_SCAN = "That scan does not exist."


def _context(principal: CurrentPrincipal) -> OrganizationContext:
    return OrganizationContext(organization_id=principal.organization_id)


def _render_transition(row: ScanTransition) -> ScanTransitionResponse:
    return ScanTransitionResponse(
        from_state=row.from_state,
        to_state=row.to_state,
        reason=row.reason,
        attempt=row.attempt,
        occurred_at=row.occurred_at,
    )


def _render_observation(row: Observation) -> ObservationResponse:
    return ObservationResponse(
        id=row.id,
        scan_id=row.scan_id,
        target_id=row.target_id,
        kind=row.kind,  # CHECK-constrained to the literal set
        tool=row.tool,
        basis=row.basis,
        basis_grant_id=row.basis_grant_id,
        evidence_blob_id=row.evidence_blob_id,
        data=row.data,
        created_at=row.created_at,
    )


def _render_attempt(row: ScanAttempt) -> ScanAttemptResponse:
    return ScanAttemptResponse(
        number=row.number,
        started_at=row.started_at,
        ended_at=row.ended_at,
        outcome=row.outcome,
        error_code=row.error_code,
        resolved_addresses=[str(address) for address in row.resolved_addresses],
        tool_outcomes=[
            ToolOutcomeResponse(tool=str(entry["tool"]), ok=bool(entry["ok"]))
            for entry in row.tool_outcomes
            if isinstance(entry, dict) and "tool" in entry and "ok" in entry
        ],
    )


@router.post(
    "/projects/{project_id}/targets/{target_id}/scans",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ScanResponse,
    summary="Start a scan of a target",
    responses={200: {"model": ScanResponse, "description": "Idempotency-Key matched"}},
)
async def create_scan(
    project_id: UUID,
    target_id: UUID,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    body: ScanCreateRequest | None = None,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> ScanResponse:
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).create_scan(
        project_id=project_id,
        target_id=target_id,
        idempotency_key=idempotency_key,
        profile=body.profile if body is not None else None,
    )
    scan = result.scan
    if not result.created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/api/v1/scans/{scan.id}"
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)


@router.get(
    "/scans/{scan_id}",
    response_model=ScanDetailResponse,
    summary="View a scan, its transitions and its attempts",
)
async def get_scan(
    scan_id: UUID, session: TenantSession, principal: CurrentPrincipal
) -> ScanDetailResponse:
    context = _context(principal)
    scans = ScanRepository(session, context)
    scan = await scans.get(scan_id)
    if scan is None:
        raise NotFoundError(_NO_SCAN)
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return ScanDetailResponse(
        **render_scan(scan, users).model_dump(),
        retried_by_scan_id=await scans.retried_by(scan.id),
        transitions=[_render_transition(row) for row in await scans.transitions_for(scan.id)],
        attempts=[_render_attempt(row) for row in await scans.attempts_for(scan.id)],
    )


@router.get(
    "/scans/{scan_id}/observations",
    response_model=list[ObservationResponse],
    summary="List the observations a recon scan stored",
)
async def list_scan_observations(
    scan_id: UUID, session: TenantSession, principal: CurrentPrincipal
) -> list[ObservationResponse]:
    """A scan's normalized findings, oldest first, each carrying its basis (Spec 006).

    A scan of another organization is **not found**, never forbidden (FR-012): the scan is
    resolved under the tenant first, so a foreign scan id cannot read its observations. A
    scan that ran no profile, or stored nothing, is an empty list, not a 404.
    """
    context = _context(principal)
    scan = await ScanRepository(session, context).get(scan_id)
    if scan is None:
        raise NotFoundError(_NO_SCAN)
    rows = await ObservationRepository(session, context).list_for_scan(scan_id)
    return [_render_observation(row) for row in rows]


def _valid_endpoint(raw: str) -> str:
    """The normalized proxy endpoint, or a `422` domain refusal naming the rule.

    The malformed-endpoint case the contract documents as `422` — not the request-shape
    `400` a Pydantic validator would raise (see `normalized_proxy_endpoint`).
    """
    endpoint = normalized_proxy_endpoint(raw)
    if endpoint is None:
        raise UnprocessableError(
            "upstream_endpoint must be an http(s) proxy URL with a host.",
            error_code="bridge_endpoint_invalid",
            rule="bridge_endpoint_invalid",
        )
    return endpoint


def _render_bridge(row: BridgeConfig) -> BridgeConfigResponse:
    return BridgeConfigResponse(
        id=row.id,
        scope=row.scope,  # CHECK-constrained to the literal set
        scan_id=row.scan_id,
        kind=row.kind,
        upstream_endpoint=row.upstream_endpoint,
        enabled=row.enabled,
        created_at=row.created_at,
    )


async def _audit_bridge(
    session: TenantSession,
    context: OrganizationContext,
    actor_user_id: UUID,
    bridge: BridgeConfig,
) -> None:
    """Record `bridge.configured` in the request's transaction (US3).

    The upstream endpoint is never in the metadata — the record says a bridge was set, its
    scope and whether it is on, not where it points (that lives on `bridge_configs`).
    """
    await AuditService(session).record(
        action=AuditAction.BRIDGE_CONFIGURED,
        organization_id=context.organization_id,
        actor_user_id=actor_user_id,
        resource_type="scan" if bridge.scan_id is not None else "organization",
        resource_id=bridge.scan_id,
        metadata={
            "scope": bridge.scope,
            "scan_id": str(bridge.scan_id) if bridge.scan_id is not None else None,
            "kind": bridge.kind,
            "enabled": bridge.enabled,
        },
    )


@router.put(
    "/scans/{scan_id}/bridge",
    response_model=BridgeConfigResponse,
    summary="Set the proxy bridge for a single scan",
)
async def set_scan_bridge(
    scan_id: UUID,
    body: BridgeConfigRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
) -> BridgeConfigResponse:
    """Route this scan's proxy-aware traffic through a Burp upstream (US3).

    A scan-scoped bridge overrides the tenant default — an explicit `enabled=false` here is
    an off for this scan, not a fall-through to the default. The scan must exist in this
    organization; a foreign scan is `404`, never `403` (FR-012).
    """
    context = _context(principal)
    endpoint = _valid_endpoint(body.upstream_endpoint)
    scan = await ScanRepository(session, context).get(scan_id)
    if scan is None:
        raise NotFoundError(_NO_SCAN)
    bridges = BridgeConfigRepository(session, context)
    bridge = await bridges.for_scan(scan_id, body.kind)
    if bridge is None:
        bridge = bridges.add_bridge(
            BridgeConfig(
                scope=BridgeScope.SCAN.value,
                scan_id=scan_id,
                kind=body.kind,
                upstream_endpoint=endpoint,
                enabled=body.enabled,
            )
        )
    else:
        bridge.upstream_endpoint = endpoint
        bridge.enabled = body.enabled
    await session.flush()
    await _audit_bridge(session, context, principal.user_id, bridge)
    return _render_bridge(bridge)


@router.put(
    "/bridge-default",
    response_model=BridgeConfigResponse,
    summary="Set the organization's default proxy bridge",
)
async def set_tenant_bridge(
    body: BridgeConfigRequest,
    session: TenantSession,
    principal: CurrentPrincipal,
) -> BridgeConfigResponse:
    """The bridge every scan inherits unless it names its own (US3)."""
    context = _context(principal)
    endpoint = _valid_endpoint(body.upstream_endpoint)
    bridges = BridgeConfigRepository(session, context)
    bridge = await bridges.tenant_default(body.kind)
    if bridge is None:
        bridge = bridges.add_bridge(
            BridgeConfig(
                scope=BridgeScope.TENANT_DEFAULT.value,
                scan_id=None,
                kind=body.kind,
                upstream_endpoint=endpoint,
                enabled=body.enabled,
            )
        )
    else:
        bridge.upstream_endpoint = endpoint
        bridge.enabled = body.enabled
    await session.flush()
    await _audit_bridge(session, context, principal.user_id, bridge)
    return _render_bridge(bridge)


@router.post(
    "/scans/{scan_id}/cancellation",
    response_model=ScanResponse,
    summary="Cancel a scan",
    responses={202: {"model": ScanResponse, "description": "Cancelling"}},
)
async def cancel_scan(
    scan_id: UUID, response: Response, session: TenantSession, principal: CurrentPrincipal
) -> ScanResponse:
    """`200` Cancelled at once (it was Queued); `202` Cancelling, a worker will stop it."""
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).cancel_scan(
        scan_id
    )
    if not result.finished:
        response.status_code = status.HTTP_202_ACCEPTED
    scan = result.scan
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)


@router.post(
    "/scans/{scan_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ScanResponse,
    summary="Retry a Failed or Blocked scan as a new linked scan",
)
async def retry_scan(
    scan_id: UUID,
    response: Response,
    session: TenantSession,
    principal: CurrentPrincipal,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ] = None,
) -> ScanResponse:
    context = _context(principal)
    result = await ScanDispatcher(session, context, actor_user_id=principal.user_id).retry_scan(
        scan_id, idempotency_key=idempotency_key
    )
    scan = result.scan
    response.headers["Location"] = f"/api/v1/scans/{scan.id}"
    users = await user_refs(session, context, [scan.created_by_user_id, scan.cancelled_by_user_id])
    return render_scan(scan, users)


# ── History (T076, FR-029) ──────────────────────────────────────────────────────────

StateFilter = Annotated[list[ScanStateLiteral] | None, Query(alias="state")]


async def _page(
    session: TenantSession,
    context: OrganizationContext,
    rows: list[Scan],
    page_size: int,
) -> Page[ScanResponse]:
    """One row past the page was read, which is what says whether another page exists.

    `total_count` stays null for the reason the target list gives: a count from a second
    query describes a different instant from the page beside it.
    """
    visible = rows[:page_size]
    next_cursor = (
        Cursor(occurred_at=visible[-1].created_at, row_id=visible[-1].id).encode()
        if len(rows) > page_size
        else None
    )
    return Page(items=await render_scans(session, context, visible), next_cursor=next_cursor)


def _states(state: list[ScanStateLiteral] | None) -> list[ScanState] | None:
    """Repeatable, and the union of what is named. Absent means every state."""
    return [ScanState(value) for value in dict.fromkeys(state)] if state else None


@router.get(
    "/projects/{project_id}/targets/{target_id}/scans",
    response_model=Page[ScanResponse],
    summary="List a target's scans",
)
async def list_target_scans(
    project_id: UUID,
    target_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    state: StateFilter = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> Page[ScanResponse]:
    """Newest first. Scans created while paging are neither repeated nor skipped."""
    context = _context(principal)
    page_size = normalize_limit(limit)
    position = Cursor.decode(cursor) if cursor else None
    rows = await ScanHistory(session, context).for_target(
        project_id,
        target_id,
        states=_states(state),
        limit=page_size + 1,
        cursor_created_at=position.occurred_at if position else None,
        cursor_id=position.row_id if position else None,
    )
    return await _page(session, context, rows, page_size)


@router.get(
    "/projects/{project_id}/scans",
    response_model=Page[ScanResponse],
    summary="List a project's scans across all of its targets",
)
async def list_project_scans(
    project_id: UUID,
    session: TenantSession,
    principal: CurrentPrincipal,
    state: StateFilter = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query()] = None,
) -> Page[ScanResponse]:
    """Newest first, including scans of targets since retired (US5 AS2)."""
    context = _context(principal)
    page_size = normalize_limit(limit)
    position = Cursor.decode(cursor) if cursor else None
    rows = await ScanHistory(session, context).for_project(
        project_id,
        states=_states(state),
        limit=page_size + 1,
        cursor_created_at=position.occurred_at if position else None,
        cursor_id=position.row_id if position else None,
    )
    return await _page(session, context, rows, page_size)
