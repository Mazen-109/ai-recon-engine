"""T167 — a declared metric that nothing emits is not a metric.

Phase 2 shipped `metrics.py` with nine named constants. Four of them —
`AUTH_LOGIN_ATTEMPTS`, `AUTH_THROTTLE_TRIPS`, `SESSION_REUSE_DETECTED` and
`AUDIT_WRITE_DURATION` — had **zero call sites** anywhere in `src`, so `/metrics`
could never report a throttle trip or a detected refresh-token reuse. Those are the
two signals an operator reaches for *during* a credential-stuffing attack, and both
read zero forever.

Neither `mypy` nor `ruff` objects to a module-level string constant nobody reads,
and this is the second time the shape has shipped here: Phase 3R found
`check_fixed_window` with no callers. So this test asserts the **category** rather
than the four instances — declaring a constant in `metrics.py` and never emitting it
fails the build.

Deliberately a source scan rather than a runtime assertion. A runtime check would
only catch metrics on paths the suite happens to exercise, which makes the guard as
incomplete as the coverage that let this through in the first place.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
METRICS_MODULE = SRC / "core" / "metrics.py"


def _declared_metric_constants() -> dict[str, str]:
    """Module-level `UPPER_CASE: str = "..."` assignments in metrics.py."""
    tree = ast.parse(METRICS_MODULE.read_text(encoding="utf-8"))
    declared: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        value = node.value
        if (
            isinstance(target, ast.Name)
            and target.id.isupper()
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            declared[target.id] = value.value
    return declared


def _emission_sites(constant: str) -> list[str]:
    """Files under src/ that reference `metrics.<constant>`, excluding its own module."""
    pattern = re.compile(rf"\bmetrics\.{constant}\b")
    return [
        str(path.relative_to(SRC)).replace("\\", "/")
        for path in sorted(SRC.rglob("*.py"))
        if path != METRICS_MODULE and pattern.search(path.read_text(encoding="utf-8"))
    ]


DECLARED = _declared_metric_constants()


def test_metrics_module_declares_constants() -> None:
    """Guard the guard: if the parse silently returns nothing, every case below
    would vacuously pass and this file would assert precisely zero."""
    assert len(DECLARED) >= 9, f"expected the nine Phase 2 metric names, parsed {DECLARED}"


@pytest.mark.parametrize("constant", sorted(DECLARED))
def test_every_declared_metric_has_an_emission_site(constant: str) -> None:
    sites = _emission_sites(constant)
    assert sites, (
        f'metrics.{constant} ("{DECLARED[constant]}") is declared but never emitted. '
        f"Either record it at the point the event happens, or delete the constant — "
        f"a name with no call site reports zero forever and reads as 'never happened'."
    )


def test_metric_names_are_unique() -> None:
    """Two constants sharing a series name silently merge in `snapshot()`."""
    by_series: dict[str, list[str]] = {}
    for name, series in DECLARED.items():
        by_series.setdefault(series, []).append(name)
    collisions = {s: n for s, n in by_series.items() if len(n) > 1}
    assert not collisions, f"metric series declared under more than one constant: {collisions}"
