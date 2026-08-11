"""T046 — contract-test harness driven by ``contracts/openapi.yaml``.

The contract is the source of truth for what this service exposes, so the harness
reads it rather than restating it. Two failure directions are both real and both
caught here:

* an operation documented in the contract with no test — coverage rot;
* a route the application serves that the contract never described — an undocumented
  surface, which for an authenticated API is how an endpoint ends up shipping without
  anyone reviewing its authorization.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

_SPECS = Path(__file__).resolve().parents[3] / "specs"

#: **Every** contract this service serves, not just the first one written. Spec 003 adds
#: twenty-two operations under the same `/api/v1`, and with only Spec 001 read here the
#: first target route to ship would have been reported as an undocumented surface — a
#: true statement about the wrong document, and the kind of failure that gets silenced by
#: adding an exception rather than by fixing the question.
CONTRACT_PATHS: tuple[Path, ...] = (
    _SPECS / "001-project-foundation" / "contracts" / "openapi.yaml",
    _SPECS / "003-target-management" / "contracts" / "openapi.yaml",
)

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})

#: Documented but not yet implemented. Every entry is a later Spec 003 phase, and the list
#: must be empty before Spec 003 is complete (T130/T140 there, as it was for Spec 001).
#:
#: Written out by hand rather than derived, because deriving it from "whatever is missing"
#: is the same as deleting the test. `test_no_stale_exemptions` is what keeps it honest in
#: the other direction: an operation that ships and is not removed from this list fails.
NOT_YET_IMPLEMENTED: frozenset[str] = frozenset(
    {
        "GET /projects/{project_id}/targets",
        "GET /projects/{project_id}/targets/{target_id}",
        "PATCH /projects/{project_id}/targets/{target_id}",
        "DELETE /projects/{project_id}/targets/{target_id}",
        "PUT /projects/{project_id}/targets/{target_id}/retirement",
        "DELETE /projects/{project_id}/targets/{target_id}/retirement",
        "GET /projects/{project_id}/targets/{target_id}/exclusions",
        "POST /projects/{project_id}/targets/{target_id}/exclusions",
        "DELETE /projects/{project_id}/targets/{target_id}/exclusions/{exclusion_id}",
        "POST /projects/{project_id}/targets/{target_id}/verification",
        "PUT /projects/{project_id}/targets/{target_id}/verification",
        "PUT /projects/{project_id}/targets/{target_id}/authorization",
        "DELETE /projects/{project_id}/targets/{target_id}/authorization",
        "GET /authorization-grants",
        "POST /authorization-grants",
        "GET /authorization-grants/{grant_id}",
        "PATCH /authorization-grants/{grant_id}",
        "DELETE /authorization-grants/{grant_id}",
        "GET /authorization-grants/{grant_id}/exclusions",
        "POST /authorization-grants/{grant_id}/exclusions",
        "DELETE /authorization-grants/{grant_id}/exclusions/{exclusion_id}",
    }
)


@pytest.fixture(scope="session")
def contract() -> dict[str, Any]:
    """Spec 001's document, for tests that read schemas rather than the route list."""
    return _load(CONTRACT_PATHS[0])


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():  # pragma: no cover
        pytest.fail(f"contract not found at {path}")
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)  # type: ignore[no-any-return]


@pytest.fixture(scope="session")
def contract_operations() -> list[str]:
    """Every documented operation across every contract, as ``"METHOD /path"``."""
    operations: list[str] = []
    for path in CONTRACT_PATHS:
        for route, methods in _load(path).get("paths", {}).items():
            for method in methods:
                if method.lower() in HTTP_METHODS:
                    operations.append(f"{method.upper()} {route}")
    return sorted(operations)


def _application_operations() -> Iterator[str]:
    """Enumerate what the application actually serves, via its OpenAPI schema.

    Read from ``app.openapi()`` rather than by walking ``app.routes``. Routers attached
    with ``include_router`` appear in ``app.routes`` as a single opaque entry with no
    ``path`` attribute, so a naive walk yields *nothing* for every mounted router — the
    reconciliation below would then pass vacuously while the surface it is supposed to
    police went unchecked. The generated schema flattens them correctly and is also
    what clients consume, which makes it the honest source for "what does this service
    expose".
    """
    from src.main import create_app

    app = create_app(run_startup_checks=False)
    schema = app.openapi()
    for path, operations in schema.get("paths", {}).items():
        for method in operations:
            if method.lower() in HTTP_METHODS:
                # The contract documents versioned paths without the server prefix.
                yield f"{method.upper()} {path}"


@pytest.fixture(scope="session")
def application_operations() -> list[str]:
    return sorted(_application_operations())


def normalize(operation: str) -> str:
    """Strip the ``/api/v1`` server prefix so both sides compare on the same shape."""
    method, _, path = operation.partition(" ")
    return f"{method} {path.removeprefix('/api/v1')}"
