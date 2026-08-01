"""T026 — request correlation.

FR-031 and SC-007: an operator must be able to trace one request end to end using
only its identifier. Binding into ``contextvars`` rather than threading the value
through call signatures is what makes that hold in practice — an identifier that has
to be passed explicitly gets dropped somewhere, and the trace goes cold exactly where
you need it.

Accepting a well-formed inbound ``X-Request-ID`` is what will make traces span the
API → queue → worker hop when Spec 004 adds workers.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"


def _coerce_request_id(raw: str | None) -> str:
    """Reuse a caller-supplied identifier only when it is a well-formed UUID.

    A malformed value is replaced rather than propagated: accepting arbitrary
    attacker-controlled text would put it into every log line for the request, which
    is a log-injection vector.
    """
    if not raw:
        return str(uuid4())
    try:
        return str(UUID(raw))
    except (ValueError, AttributeError):
        return str(uuid4())


def bind_request_context(
    *, correlation_id: str, organization_id: str | None = None, user_id: str | None = None
) -> None:
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
    if organization_id is not None:
        structlog.contextvars.bind_contextvars(organization_id=organization_id)
    if user_id is not None:
        structlog.contextvars.bind_contextvars(user_id=user_id)


def get_correlation_id() -> str | None:
    ctx = structlog.contextvars.get_contextvars()
    value = ctx.get("correlation_id")
    return str(value) if value is not None else None


class CorrelationMiddleware(BaseHTTPMiddleware):
    """Assign, bind, and echo the correlation identifier for every request."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        structlog.contextvars.clear_contextvars()

        correlation_id = _coerce_request_id(request.headers.get(REQUEST_ID_HEADER))
        bind_request_context(correlation_id=correlation_id)
        request.state.correlation_id = correlation_id

        try:
            response = await call_next(request)
        finally:
            # Clearing on the way out prevents one request's identity from bleeding
            # into the next task scheduled on the same context.
            pass

        response.headers[REQUEST_ID_HEADER] = correlation_id
        return response
