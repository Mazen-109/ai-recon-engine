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
#: twenty-three operations under the same `/api/v1`, and with only Spec 001 read here the
#: first target route to ship would have been reported as an undocumented surface — a
#: true statement about the wrong document, and the kind of failure that gets silenced by
#: adding an exception rather than by fixing the question.
CONTRACT_PATHS: tuple[Path, ...] = (
    _SPECS / "001-project-foundation" / "contracts" / "openapi.yaml",
    _SPECS / "003-target-management" / "contracts" / "openapi.yaml",
    # Spec 004, added with its first two operations (T039) rather than at T090: the
    # alternative was serving two routes this test would report as undocumented.
    _SPECS / "004-scan-engine" / "contracts" / "openapi.yaml",
    # Spec 005 (T030), added with its first five operations for the same reason.
    _SPECS / "005-mfa" / "contracts" / "openapi.yaml",
    # Spec 006 (T018): the observations read surface, and the `profile` additions to scan
    # creation and the `Scan` body (documented here, not by editing Spec 004 — additive).
    _SPECS / "006-hexstrike-integration" / "contracts" / "openapi.yaml",
    # Spec 007 (US2): the MCP access-token web API (issue/list/revoke). The MCP tool surface
    # itself is not an /api/v1 operation and is documented in that spec's mcp-tools.md.
    _SPECS / "007-local-mcp-gateway" / "contracts" / "openapi.yaml",
)

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})

#: Documented but not yet implemented. Every entry is a later Spec 003 phase, and the list
#: must be empty before Spec 003 is complete (T130/T140 there, as it was for Spec 001).
#:
#: Written out by hand rather than derived, because deriving it from "whatever is missing"
#: is the same as deleting the test. `test_no_stale_exemptions` is what keeps it honest in
#: the other direction: an operation that ships and is not removed from this list fails.
#:
#: **Empty as of T112**, which is what the list was counting down to: the four target
#: mutations were its last four entries and Phase 8 shipped them. Kept rather than deleted
#: because `test_documented_operations_are_implemented` reads it and an empty frozenset is
#: the strongest form of that assertion — every documented operation is served.
#:
#: **Refilled by Spec 004**, whose MVP shipped two of its six operations, and **empty
#: again at T076**, when US5's two history lists — the last two — landed.
#:
#: **Refilled by Spec 005**, whose MVP (Phases 1-3) ships five of its twelve operations:
#: the authenticator's. The seven below are email and SMS codes (Phase 4), recovery
#: (Phase 5) and removal (Phase 6), and the list must be empty again before Spec 005 is
#: complete (T063).
#: Empty since Spec 005 Phase 6 served the last of its operations (T063).
NOT_YET_IMPLEMENTED: frozenset[str] = frozenset()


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
