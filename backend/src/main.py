"""T038 / T020 — application factory, middleware wiring, and startup assertions.

Two startup checks refuse to serve traffic rather than degrade quietly:

* **Row-level security** (T019) — every tenant table must have RLS enabled *and*
  forced. Without this assertion a misconfigured migration would leave the
  cross-tenant test suite passing for the wrong reason.
* **Schema revision** (FR-033, research.md R9) — the database must be at the revision
  this build expects. Migrations run as a separate deployment step and never at boot:
  with several replicas starting at once, auto-migration races against one database.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from src.api import health
from src.api.errors import register_exception_handlers
from src.core import metrics
from src.core.config import get_settings
from src.core.correlation import CorrelationMiddleware
from src.core.db import assert_row_level_security, dispose_engines
from src.core.logging import configure_logging
from src.core.rate_limit import close_redis
from src.services.readiness import DependencyStatus, check_schema_version

log = structlog.get_logger(__name__)


class StartupCheckError(RuntimeError):
    """Raised when the service must not begin serving traffic."""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    if getattr(app.state, "run_startup_checks", True):
        await assert_row_level_security()

        if await check_schema_version() is DependencyStatus.FAILING:
            # Loud failure beats operating on a schema the code does not understand.
            # The detail is in the log; the probe body stays uninformative.
            raise StartupCheckError(
                "Database schema revision does not match this build. "
                "Run `alembic upgrade head` before starting the service."
            )

        log.info("startup_checks_passed", environment=settings.environment)

    # The mounted MCP server (Spec 007) is a Starlette sub-app whose own lifespan runs the
    # StreamableHTTP session manager's task group. A mounted sub-app's lifespan does not fire
    # on its own, so enter it here — without this the mount is served but every `/mcp` request
    # fails because the session manager was never started.
    async with AsyncExitStack() as stack:
        mcp_app = getattr(app.state, "mcp_app", None)
        if mcp_app is not None:
            await stack.enter_async_context(mcp_app.router.lifespan_context(mcp_app))
        try:
            yield
        finally:
            await close_redis()
            await dispose_engines()


def create_app(*, run_startup_checks: bool = True) -> FastAPI:
    configure_logging()
    settings = get_settings()

    app = FastAPI(
        title="AI Recon Engine API",
        version="1.0.0-spec001",
        description="Spec 001 — Project Foundation",
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url=None,
        openapi_url="/openapi.json" if not settings.is_production else None,
    )
    app.state.run_startup_checks = run_startup_checks

    # ── Middleware order ──────────────────────────────────────────────────────
    #
    # `add_middleware` **inserts at position 0**, so the *last* one registered is the
    # *outermost*. Registration below therefore reads inside-out, which is the opposite
    # of how it reads at a glance — and it was wrong until US5.
    #
    # Phase 2 registered correlation first with a comment saying it was outermost. It
    # was innermost: the real order was observability → CORS → correlation, so the
    # per-request log line ran *outside* the middleware that binds `correlation_id` and
    # came out without one. `BaseHTTPMiddleware` runs the downstream app in a child
    # task, and a contextvar bound in the child does not propagate back to the parent,
    # so the outer middleware could never see it.
    #
    # Now: correlation (outermost) → CORS → observability (innermost, sees the bound
    # contextvars). Verified by `test_correlation_propagation.py`, which asserts the
    # request log carries the identifier rather than trusting this comment.

    @app.middleware("http")
    async def _observability(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        response: Response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        labels = {"method": request.method, "path": path, "status": str(response.status_code)}

        metrics.increment(metrics.HTTP_REQUESTS, labels=labels)
        metrics.observe(metrics.HTTP_REQUEST_DURATION, elapsed_ms, labels=labels)
        if response.status_code >= 500:
            metrics.increment(metrics.HTTP_ERRORS, labels=labels)

        # T126 — one structured line per request (FR-031, SC-007).
        #
        # **Added during US5, which is the phase that verifies this surface, because the
        # surface was not there.** Phase 2 shipped the correlation middleware and the
        # metrics registry, but nothing emitted a log record for a completed request: the
        # metric observations log at DEBUG and the level is INFO outside development, so
        # a successful request produced *no output at all*. FR-031 requires a
        # machine-readable log for every request and SC-007 requires an operator to trace
        # one end to end by its identifier — neither is satisfiable with an empty stream.
        #
        # `correlation_id` arrives via `merge_contextvars` — the correlation middleware
        # is outside this one, so its binding is already in this task's context.
        #
        # The **actor** cannot arrive the same way. `current_principal` binds
        # `organization_id` and `user_id` inside the route handler, which
        # `BaseHTTPMiddleware` runs in a *child* task; a contextvar set in a child does
        # not propagate back to its parent, so by the time this line executes those
        # bindings are gone. They are read from `request.state` instead, which is backed
        # by the ASGI `scope` and therefore is shared. Constitution VI asks for both
        # fields on log records where applicable, and "where applicable" is precisely the
        # authenticated requests this recovers.
        principal = getattr(request.state, "principal", None)
        actor = (
            {
                "organization_id": str(principal.organization_id),
                "user_id": str(principal.user_id),
            }
            if principal is not None
            else {}
        )

        # The **matched route template** is logged, never `request.url`. A raw URL carries
        # the query string, and this line is the one thing written for every request
        # including the ones carrying a reset token in a link the user pasted.
        log.info(
            "request_completed",
            method=request.method,
            path=path,
            status=response.status_code,
            duration_ms=round(elapsed_ms, 2),
            **actor,
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,  # the refresh cookie must travel
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    # Registered last, therefore outermost: every downstream log line and error body
    # carries the identifier, including responses produced by the exception handlers.
    app.add_middleware(CorrelationMiddleware)

    register_exception_handlers(app)

    # Unversioned operational surface.
    app.include_router(health.router)

    # Versioned application API. Routers are attached as their user stories land;
    # the contract in contracts/openapi.yaml is the complete intended surface.
    _include_v1_routers(app)

    # The platform's own MCP server (Spec 007), mounted when the module is present. Its
    # session manager is started by the lifespan above.
    _mount_mcp_server(app)

    return app


class _McpTrailingSlashShim:
    """Serve `POST /mcp` directly, with no redirect.

    The MCP server is a sub-app mounted at `/mcp` whose handler sits at the sub-app root, so
    Starlette's mount matching redirects a slash-less `/mcp` to `/mcp/` (a 307 carrying an
    absolute URL built from the request — which, behind a TLS-terminating proxy that does not
    forward the scheme, can even point at `http://`). An MCP client that does not follow a
    redirect on POST would then fail at `/mcp`. This outermost ASGI shim rewrites the exact
    path `/mcp` to `/mcp/` in-process before routing, so the request reaches the handler
    without any HTTP redirect; every other path is untouched.
    """

    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self._app(scope, receive, send)


def _mount_mcp_server(app: FastAPI) -> None:
    """Mount the Spec 007 MCP server at `/mcp`, if the module is present.

    Imported lazily and tolerantly, like the v1 routers, so earlier phases stay runnable
    before Spec 007 lands. The server authenticates every request with its own bearer-token
    verifier (`MCPTokenVerifier`); it reaches the backend only through the gated Spec 006
    services, never HexStrike's stock bridge. `_McpTrailingSlashShim` (added last, so
    outermost) makes `POST /mcp` reach the handler without a redirect.
    """
    from importlib import import_module

    try:
        server_module = import_module("src.services.mcp.server")
    except ModuleNotFoundError:  # pragma: no cover - present once Spec 007 is in the build
        return
    mcp_app = server_module.build_mcp_server().streamable_http_app()
    app.state.mcp_app = mcp_app
    app.mount("/mcp", mcp_app)
    app.add_middleware(_McpTrailingSlashShim)


def _include_v1_routers(app: FastAPI) -> None:
    """Attach `/api/v1` routers that exist in this build.

    Imported lazily and tolerantly so the foundational phase is runnable before the
    user-story routers are written — Phase 2 must be independently verifiable.
    """
    from importlib import import_module

    for module_name, prefix in (
        ("src.api.v1.auth", "/api/v1/auth"),
        ("src.api.v1.account", "/api/v1"),
        ("src.api.v1.projects", "/api/v1/projects"),
        # Mounted at the version root rather than under `/projects`: the module serves
        # `/attestation-statement` as well, which belongs to targets by subject and to no
        # project by URL (Spec 003 T038, T041).
        ("src.api.v1.targets", "/api/v1"),
        # Also at the version root, and for a stronger reason: a grant is
        # organization-scoped, because one program's scope covers targets in several
        # projects (Spec 003 T086).
        ("src.api.v1.grants", "/api/v1"),
        ("src.api.v1.dashboard", "/api/v1/dashboard"),
        # At the version root: creation is addressed under its target, and everything
        # after that by the scan's own id (Spec 004 T039).
        ("src.api.v1.scans", "/api/v1"),
        # At the version root: a generated payload is an organization-scoped artifact of
        # an engagement, addressed by its own id (Spec 006 US4).
        ("src.api.v1.payloads", "/api/v1"),
        # At the version root: an MCP token is an organization-scoped credential addressed
        # by its own id (Spec 007 US2).
        ("src.api.v1.mcp_tokens", "/api/v1"),
    ):
        try:
            module = import_module(module_name)
        except ModuleNotFoundError:
            continue
        app.include_router(module.router, prefix=prefix)


app = create_app()
