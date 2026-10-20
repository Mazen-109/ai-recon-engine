"""T035 — RFC 9457 problem responses.

FR-034: an error tells the user what to do next and reveals nothing about internals.
Every unhandled exception funnels through here, so a stack trace, SQL fragment, or
dependency hostname cannot reach a response body by accident — the default for an
unhandled error is a generic 500, and the detail goes to the log instead.

FR-012 / research.md R4: ``not_found()`` is used for *both* "no such resource" and
"exists in another organization". A 403 would confirm existence.
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger(__name__)

PROBLEM_CONTENT_TYPE = "application/problem+json"
_PROBLEM_BASE = "https://recon.local/problems"


class AppError(Exception):
    """Base for errors that are safe to describe to the caller."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "bad_request"
    title: str = "Bad Request"

    def __init__(self, detail: str | None = None, **extra: Any) -> None:
        super().__init__(detail or self.title)
        self.detail = detail or self.title
        # `error_code` is a first-class field on the problem response, not an arbitrary
        # extra. Callers legitimately want to narrow it per raise site — `invalid_token`
        # rather than a bare `validation_error` — so consume it here. Left in `extra` it
        # would be passed twice to `problem_response` and raise TypeError *inside the
        # exception handler*, converting every deliberate 400 into an opaque 500.
        override = extra.pop("error_code", None)
        if override is not None:
            self.error_code = str(override)
        self.extra = extra


class ValidationFailedError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "validation_error"
    title = "Validation Error"


class UnauthenticatedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "unauthenticated"
    title = "Not Authenticated"


class ForbiddenError(AppError):
    """Permission failure *within* an organization the actor already belongs to.

    Never use this for a cross-tenant miss — that must be indistinguishable from
    a non-existent resource. Use ``NotFoundError``.
    """

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "forbidden"
    title = "Forbidden"


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "not_found"
    title = "Not Found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "conflict"
    title = "Conflict"


class UnprocessableError(AppError):
    """Spec 004 — a well-formed request the current state of the world refuses.

    `422` rather than `409` because nothing the caller did collided with anything: the
    target is simply not one this organization may scan (`scan_target_ineligible`). The
    contract names it per operation, and the `rule` extra says which refusal it was.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "unprocessable"
    title = "Unprocessable Content"


class PreconditionRequiredError(AppError):
    """T112 — the request must be conditional and was not (FR-034, research R10).

    Distinct from ``ConflictError`` on purpose, and the split is the whole of R10. A stale
    ``If-Match`` is a client that read *a* state and lost the race; the fix is to re-read
    and decide again. An absent one is a client that never read the row at all — it cannot
    have seen what it is about to overwrite, and no version it could have sent would make
    the request safe. One status for both would tell a UI to do one of those when it
    needed the other.
    """

    status_code = status.HTTP_428_PRECONDITION_REQUIRED
    error_code = "precondition_required"
    title = "Precondition Required"


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "rate_limited"
    title = "Too Many Requests"

    def __init__(self, detail: str | None = None, *, retry_after: int = 60) -> None:
        super().__init__(detail)
        self.retry_after = retry_after


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "service_unavailable"
    title = "Service Unavailable"


def problem_response(
    *,
    status_code: int,
    error_code: str,
    title: str,
    detail: str,
    request: Request | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"{_PROBLEM_BASE}/{error_code}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "error_code": error_code,
    }
    if request is not None:
        body["instance"] = request.url.path
        correlation_id = getattr(request.state, "correlation_id", None)
        if correlation_id:
            body["request_id"] = correlation_id
    body.update({k: v for k, v in extra.items() if v is not None})

    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type=PROBLEM_CONTENT_TYPE,
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        headers: dict[str, str] = {}
        if isinstance(exc, RateLimitedError):
            headers["Retry-After"] = str(exc.retry_after)
        return problem_response(
            status_code=exc.status_code,
            error_code=exc.error_code,
            title=exc.title,
            detail=exc.detail,
            request=request,
            headers=headers or None,
            **exc.extra,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(p) for p in err.get("loc", ()) if p != "body"),
                "code": err.get("type", "invalid"),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return problem_response(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="validation_error",
            title="Validation Error",
            detail="One or more fields are invalid.",
            request=request,
            errors=errors,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return problem_response(
            status_code=exc.status_code,
            error_code=_CODE_BY_STATUS.get(exc.status_code, "error"),
            title=_TITLE_BY_STATUS.get(exc.status_code, "Error"),
            detail=str(exc.detail) if exc.detail else "Request could not be completed.",
            request=request,
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # The detail goes to the log, never to the caller. This is the handler that
        # keeps stack traces and driver errors out of response bodies (FR-034).
        log.exception("unhandled_exception", error_type=type(exc).__name__, path=request.url.path)
        return problem_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="internal_error",
            title="Internal Server Error",
            detail="Something went wrong on our side. Please try again.",
            request=request,
        )


_CODE_BY_STATUS: dict[int, str] = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "request_too_large",
    422: "validation_error",
    428: "precondition_required",
    429: "rate_limited",
    503: "service_unavailable",
}

_TITLE_BY_STATUS: dict[int, str] = {
    400: "Bad Request",
    401: "Not Authenticated",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    413: "Request Too Large",
    422: "Validation Error",
    428: "Precondition Required",
    429: "Too Many Requests",
    503: "Service Unavailable",
}
