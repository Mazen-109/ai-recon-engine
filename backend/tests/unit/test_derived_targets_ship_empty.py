"""T124 — `derived_targets` ships empty: nothing in production writes to it (plan Gate I).

The table exists so that Spec 005's discovery has a resolver that already answers for hosts
nobody entered (`repositories/target.py`, FR-011). Its producer is Spec 005. A write path
arriving earlier would mean a host becomes scan-eligible by inheritance through a mechanism
this spec never specified, reviewed or audited — which is a Principle II question, not a
tidiness one.

Test fixtures *do* insert rows (T073a, T108): that is the only way to exercise a rule whose
producer does not exist yet. So the assertion is scoped to `src/` and to the migrations'
SQL, and says nothing about `tests/`.

A source scan rather than a runtime check, for the reason `test_metrics_emission.py` gives:
a runtime assertion only sees the paths the suite happens to run.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
SRC = BACKEND / "src"
MIGRATIONS = BACKEND / "migrations" / "versions"

_MODEL = "DerivedTarget"
_TABLE = "derived_targets"
_WRITE_SQL = re.compile(
    rf"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|COPY|MERGE\s+INTO)\s+{_TABLE}\b", re.IGNORECASE
)
_WRITE_BUILDERS = frozenset({"insert", "update", "delete", "pg_insert"})


def _callee_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _names_the_table(node: ast.expr) -> bool:
    if isinstance(node, ast.Name) and node.id == _MODEL:
        return True
    if isinstance(node, ast.Attribute) and node.attr == "__table__":
        return _names_the_table(node.value)
    return isinstance(node, ast.Constant) and node.value == _TABLE


def _write_sites(path: Path, root: Path = BACKEND) -> list[str]:
    source = path.read_text(encoding="utf-8")
    where = str(path.relative_to(root)).replace("\\", "/")
    sites: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            callee = _callee_name(node)
            if callee == _MODEL:
                sites.append(f"{where}:{node.lineno} constructs {_MODEL}")
            elif callee in _WRITE_BUILDERS and node.args and _names_the_table(node.args[0]):
                sites.append(f"{where}:{node.lineno} {callee}({_MODEL})")
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and _WRITE_SQL.search(node.value)
        ):
            sites.append(f"{where}:{node.lineno} writes {_TABLE} in SQL")
    return sites


def _production_files() -> list[Path]:
    return sorted(SRC.rglob("*.py")) + sorted(MIGRATIONS.glob("*.py"))


def test_the_scan_reaches_the_model_and_its_reader() -> None:
    """Guard the guard: a scan that finds no files, or a model that was renamed, would
    make the assertion below pass by looking at nothing."""
    readers = [
        p for p in SRC.rglob("*.py") if re.search(rf"\b{_MODEL}\b", p.read_text(encoding="utf-8"))
    ]
    assert (SRC / "models" / "derived_target.py") in readers
    assert (SRC / "repositories" / "target.py") in readers


def test_no_production_code_writes_to_derived_targets() -> None:
    sites = [site for path in _production_files() for site in _write_sites(path)]
    assert not sites, (
        "derived_targets must ship empty in Spec 003 — its producer is Spec 005 discovery. "
        f"Found write paths: {sites}"
    )


def test_the_detector_recognises_each_write_shape(tmp_path: Path) -> None:
    """The scan would pass vacuously if it recognised nothing, so each shape it claims
    to catch is shown caught once."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "session.add(DerivedTarget(parent_target_id=p))\n"
        "stmt = insert(DerivedTarget).values()\n"
        "stmt = sa.update(DerivedTarget.__table__)\n"
        "await conn.execute(text('INSERT INTO derived_targets VALUES (1)'))\n",
        encoding="utf-8",
    )
    assert len(_write_sites(sample, root=tmp_path)) == 4
