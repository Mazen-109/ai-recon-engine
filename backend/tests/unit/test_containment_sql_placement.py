"""D7's first rule: containment SQL is written in `repositories/resolution.py` or nowhere.

`PROJECT-LOG.md` carried this as prose: a containment query written directly against
`targets` is "silently the scanning version again" — `inet_ops` is not leakproof, so under
the application role PostgreSQL applies the RLS qual first and the GiST index is never
used (see `test_targets_indexes.py`). The resolver functions exist to route around that,
and `ResolutionRepository` is their only caller. Nothing enforced it; this does.

**It reads code, not comments.** The operators are named in docstrings across the services
— correctly, to explain why they are not written there — so a text search would fail on
the explanations. This walks each module's syntax tree and checks string literals only,
skipping docstrings, which is where SQL (and a SQLAlchemy `.op(">>=")`) would have to be.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
HOME = SRC / "repositories" / "resolution.py"

#: The inet containment and overlap operators, and the four boundary functions.
FORBIDDEN = (
    ">>=",
    "<<=",
    "&&",
    "resolve_target_matches",
    "resolve_grant_scope_matches",
    "resolve_exclusion_matches",
    "resolve_labelled_target_ids",
)


def _docstring_nodes(tree: ast.Module) -> set[int]:
    owners = [
        tree,
        *(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        ),
    ]
    found: set[int] = set()
    for owner in owners:
        body = owner.body
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            found.add(id(body[0].value))
    return found


def _code_strings(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = _docstring_nodes(tree)
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


MODULES = sorted(p for p in SRC.rglob("*.py") if p != HOME)


def test_the_scan_sees_the_code_it_guards() -> None:
    """Both halves of the rule have to be observable, or the test below proves nothing.

    The home module must itself contain the calls the others are forbidden — if a refactor
    moved them and this still passed, the scan would be reading nothing — and the operators
    must be *visible* to it as docstrings elsewhere and correctly ignored there.
    """
    home = " ".join(value for _, value in _code_strings(HOME))
    assert "resolve_target_matches" in home
    assert len(MODULES) > 50
    assert ">>=" in (SRC / "services" / "targets" / "eligibility.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("module", MODULES, ids=lambda p: str(p.relative_to(SRC)))
def test_no_containment_sql_outside_the_resolution_repository(module: Path) -> None:
    hits = [
        f"line {line}: {token!r}"
        for line, value in _code_strings(module)
        for token in FORBIDDEN
        if token in value
    ]
    assert not hits, (
        f"{module.relative_to(SRC)} writes containment SQL or calls a resolver function "
        f"directly ({'; '.join(hits)}). It belongs in repositories/resolution.py — see D7."
    )
