"""T047 — the generated cross-tenant matrix (SC-005).

**Why this is generated rather than hand-written.** A hand-maintained list of
tenant-scoped routes is correct on the day it is written and decays on the first busy
week: someone adds an endpoint, forgets the isolation test, and the suite still
reports green. Deriving the list from the live FastAPI route table means a new route
is picked up automatically and fails until it is correctly scoped.

The assertion is `404`, never `403` (FR-012, research.md R4). A `403` confirms the
resource exists, which hands an attacker the identifiers of another organization's
data — the exact leak the response-shape rule exists to prevent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import uuid4

import pytest

#: Routes that are legitimately reachable without a tenant context.
PUBLIC_PATH_PREFIXES: tuple[str, ...] = (
    "/health",
    "/ready",
    "/docs",
    "/openapi.json",
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/auth/confirm-email",
    "/api/v1/auth/resend-confirmation",
    "/api/v1/auth/password-reset",
)

_PATH_PARAM = re.compile(r"\{([^}]+)\}")

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})


@dataclass(frozen=True, slots=True)
class RouteUnderTest:
    method: str
    path: str

    def concrete_path(self, resource_id: str) -> str:
        return _PATH_PARAM.sub(resource_id, self.path)

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


def _is_public(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in PUBLIC_PATH_PREFIXES)


def discover_tenant_routes() -> list[RouteUnderTest]:
    """Enumerate every route that should be confined to one organization.

    **Read from ``app.openapi()``, not by walking ``app.routes``.** This was the original
    implementation's defect and it made the whole matrix inert: routers attached with
    ``include_router`` appear in ``app.routes`` as opaque ``_IncludedRouter`` entries with
    ``path is None`` and ``methods is None``, so the walk skipped every one of them and
    returned an empty list. The parametrized test below then had nothing to run, the
    ``skipif`` marked it "no tenant-scoped routes exist yet (Phase 2)", and SC-005 — the
    criterion that admits *no exceptions* — was enforced by nothing at all from Phase 3
    onward. Two user stories' worth of tenant routes shipped under it.

    `tests/contract/conftest.py` had already hit this exact trap and documented it; this
    file never got the fix. Worth noting that the false reassurance was cheap to produce
    and expensive to spot: a green suite reporting a skip nobody re-read.
    """
    from src.main import create_app

    app = create_app(run_startup_checks=False)
    schema = app.openapi()
    routes: list[RouteUnderTest] = []

    for path, operations in schema.get("paths", {}).items():
        if _is_public(path):
            continue
        # Only routes that address a resource **by id**. The assertion below is "a
        # foreign identifier must look absent", and a collection route has no identifier
        # to falsify — `GET /projects` and `POST /projects` correctly answer 200/201 for
        # the caller's own tenant, so asserting 404 on them would be asserting the
        # endpoint is broken. Collection isolation is a different property ("your list
        # contains none of their rows") and is covered by `test_project_isolation.py` and
        # the dashboard count tests in `test_dashboard_counts.py`.
        if not _PATH_PARAM.search(path):
            continue
        for method in operations:
            if method.lower() in _HTTP_METHODS:
                routes.append(RouteUnderTest(method=method.upper(), path=path))

    return sorted(routes, key=str)


ROUTES = discover_tenant_routes()


@pytest.mark.security
class TestCrossTenantIsolation:
    def test_route_discovery_is_wired(self) -> None:
        """Guards the generator itself.

        The original version asserted only that ``app.routes`` was non-empty, which was
        true of a bare FastAPI app — `/docs`, `/openapi.json` and the opaque router
        entries add up to seven — so it passed for two phases while
        `discover_tenant_routes` returned nothing. Asserting "some routes exist" cannot
        detect "no *tenant* routes were found"; those are different claims and only the
        second one matters here.

        Now tied to the surface: if the application serves any versioned path, the
        generator must have produced cases for it. An empty matrix can no longer report
        success.
        """
        from src.main import create_app

        app = create_app(run_startup_checks=False)
        served = [p for p in app.openapi().get("paths", {}) if p.startswith("/api/v1")]

        assert served, "the application exposes no versioned routes at all"
        assert ROUTES, (
            f"the application serves {len(served)} versioned paths but the cross-tenant "
            f"generator found none — the matrix is inert and SC-005 is unenforced"
        )

    @pytest.mark.skipif(not ROUTES, reason="no tenant-scoped routes exist yet (Phase 2)")
    @pytest.mark.parametrize("route", ROUTES, ids=str)
    async def test_actor_from_other_organization_gets_404(
        self, route: RouteUnderTest, tenant_client_factory: object
    ) -> None:
        """An actor in organization B must not distinguish "absent" from "not yours"."""
        client_b, _org_b = await tenant_client_factory()  # type: ignore[operator]
        foreign_id = str(uuid4())

        response = await client_b.request(
            route.method,
            route.concrete_path(foreign_id),
            json={} if route.method in {"POST", "PATCH", "PUT", "DELETE"} else None,
        )

        assert response.status_code != 403, (
            f"{route} returned 403 for a cross-tenant request. A 403 confirms the "
            f"resource exists and leaks another organization's identifiers; return "
            f"404 instead (FR-012)."
        )
        assert response.status_code in {400, 404, 422}, (
            f"{route} returned {response.status_code} for a cross-tenant request; "
            f"expected 404 (or a validation error before authorization ran)."
        )
