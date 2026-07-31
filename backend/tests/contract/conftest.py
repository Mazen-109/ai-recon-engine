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

CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "specs"
    / "001-project-foundation"
    / "contracts"
    / "openapi.yaml"
)

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})

#: Documented but not yet implemented. Every entry is a Phase 3+ task, and the list
#: must be empty before Spec 001 is complete (T130/T140).
NOT_YET_IMPLEMENTED: frozenset[str] = frozenset()


@pytest.fixture(scope="session")
def contract() -> dict[str, Any]:
    if not CONTRACT_PATH.exists():  # pragma: no cover
        pytest.fail(f"contract not found at {CONTRACT_PATH}")
    with CONTRACT_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)  # type: ignore[no-any-return]


@pytest.fixture(scope="session")
def contract_operations(contract: dict[str, Any]) -> list[str]:
    """Every documented operation as ``"METHOD /path"``."""
    operations: list[str] = []
    for path, methods in contract.get("paths", {}).items():
        for method in methods:
            if method.lower() in HTTP_METHODS:
                operations.append(f"{method.upper()} {path}")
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
