"""Contract-to-implementation reconciliation.

Runs without a database: it compares two lists of route shapes. That matters, because
it means a mismatch between the contract and the application is caught in the fastest
test in the suite rather than after a container spins up.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.contract.conftest import HTTP_METHODS, NOT_YET_IMPLEMENTED, normalize


@pytest.mark.contract
class TestContractReconciliation:
    def test_contract_parses_and_is_not_empty(self, contract_operations: list[str]) -> None:
        assert contract_operations, "contracts/openapi.yaml documents no operations"

    def test_no_undocumented_routes(
        self, application_operations: list[str], contract_operations: list[str]
    ) -> None:
        """Anything the app serves must appear in the contract.

        An undocumented authenticated endpoint is one nobody reviewed for
        authorization — the cross-tenant generator would still cover it, but the
        contract is where the intended access rules are written down.
        """
        documented = {normalize(op) for op in contract_operations}
        served = {normalize(op) for op in application_operations}
        undocumented = served - documented
        assert not undocumented, (
            f"routes served but absent from contracts/openapi.yaml: {sorted(undocumented)}"
        )

    def test_documented_operations_are_implemented(
        self, application_operations: list[str], contract_operations: list[str]
    ) -> None:
        """The inverse direction — closes as the user stories land.

        Not a skip. An operation that is documented, unbuilt, and *expected* to be unbuilt
        is named in `NOT_YET_IMPLEMENTED`; anything else is a gap. A skip here would report
        the same green as a pass while the list it was hiding grew, which is the failure
        mode this suite has already been bitten by twice.
        """
        documented = {normalize(op) for op in contract_operations}
        served = {normalize(op) for op in application_operations}
        missing = documented - served - NOT_YET_IMPLEMENTED

        assert not missing, (
            f"{len(missing)} documented operations are not served and are not listed as "
            f"pending: {sorted(missing)}"
        )

    def test_no_stale_exemptions(
        self, application_operations: list[str], contract_operations: list[str]
    ) -> None:
        """`NOT_YET_IMPLEMENTED` must name only things that are genuinely absent.

        Two ways it rots, both silent without this. An operation that ships and stays on
        the list turns the test above into a permanent exemption for a route nobody
        re-reads. An entry whose path was never in any contract — a typo, or a path that
        was renamed — exempts nothing and reads as though it did.
        """
        documented = {normalize(op) for op in contract_operations}
        served = {normalize(op) for op in application_operations}

        implemented = NOT_YET_IMPLEMENTED & served
        assert not implemented, (
            f"these are implemented and still listed as pending: {sorted(implemented)}"
        )
        unknown = NOT_YET_IMPLEMENTED - documented
        assert not unknown, (
            f"these are listed as pending but appear in no contract: {sorted(unknown)}"
        )


# ── T127 — every refusal rule is asserted by some endpoint's contract test ────────────


def _asserted_rule_literals() -> set[str]:
    """String constants in the contract tests, minus the one table that only *classifies*.

    `UNREACHABLE_FROM_CREATE` in `test_targets_api.py` names rules in order to say another
    file reaches them, so a rule appearing there proves nothing about whether it is ever
    asserted. Every other exact-match constant is a request table row or a
    `["rule"] == "..."` comparison — a docstring mentioning a rule is never *equal* to it.
    """
    import ast
    from pathlib import Path

    literals: set[str] = set()
    for path in sorted(Path(__file__).parent.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skipped: set[int] = set()
        for node in tree.body:
            if isinstance(node, ast.AnnAssign | ast.Assign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(getattr(t, "id", None) == "UNREACHABLE_FROM_CREATE" for t in targets):
                    skipped |= {id(n) for n in ast.walk(node)}
        literals |= {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skipped
        }
    return literals


@pytest.mark.contract
def test_every_validation_rule_is_asserted_by_a_contract_test() -> None:
    """The union across endpoints, which no single file can check (T127).

    `test_targets_api.py` accounts for the enum from `POST /targets`' side and lists what it
    cannot reach. This asks whether anything reaches those: a rule defined in the contract
    and asserted by no endpoint test is an error message no user can ever be shown — or,
    as `no_authorization_basis` turned out to be, one no endpoint returns at all.
    """
    from tests.contract.conftest import CONTRACT_PATHS, _load

    schema = _load(CONTRACT_PATHS[1])["components"]["schemas"]["ValidationProblem"]
    documented = set(schema["allOf"][1]["properties"]["rule"]["enum"])
    unasserted = documented - _asserted_rule_literals()

    assert len(documented) >= 30, "the enum did not parse — the check would be vacuous"
    assert not unasserted, f"documented and asserted by no contract test: {sorted(unasserted)}"


# ── T129 — the response bodies, not only the routes ───────────────────────────────────


def _shape(
    schema: dict[str, Any],
    components: dict[str, Any],
    depth: int = 0,
    base: Path | None = None,
) -> object:
    """A schema reduced to what a client can rely on: field names, nesting, and kinds.

    Formats, descriptions and `required` are left out on purpose — this asks whether a
    client written from the contract would read the body it is sent, and `attested_by.id`
    against a documented string is exactly the kind of answer it exists to give. `null` is
    stripped from unions because both generators spell optionality differently.

    **Enums are compared by their values**, and a `const` is a one-value enum. Pydantic
    writes a single-value `Literal` as `const`, which this used to read as a bare string, so
    `token_type: Bearer` documented and served identically was reported as drift, and two
    enums with different values were reported as equal. (Spec 001 drift fix, 2026-10-20.)

    `base` is the contract file `schema` came from, so a reference into another contract
    (`../../004-scan-engine/contracts/openapi.yaml#/components/schemas/Scan`) resolves there.
    """
    if depth > 40:  # pragma: no cover — only a reference cycle gets this deep
        raise AssertionError("schema nesting too deep to be anything but a cycle")
    if "$ref" in schema:
        location, _, pointer = schema["$ref"].partition("#")
        name = pointer.rsplit("/", 1)[-1]
        if location:
            from tests.contract.conftest import _load

            assert base is not None, f"{schema['$ref']} needs the file it was written in"
            other = (base.parent / location).resolve()
            target = _load(other)["components"]["schemas"]
            return _shape(target[name], target, depth + 1, other)
        return _shape(components[name], components, depth + 1, base)
    if "allOf" in schema:
        merged: dict[str, object] = {}
        for part in schema["allOf"]:
            inner = _shape(part, components, depth + 1, base)
            if isinstance(inner, dict):
                merged.update(inner)
            else:
                return inner
        return merged
    for union in ("anyOf", "oneOf"):
        if union in schema:
            kinds = [
                _shape(s, components, depth + 1, base)
                for s in schema[union]
                if s.get("type") != "null"
            ]
            return kinds[0] if len(kinds) == 1 else repr(kinds)
    if "enum" in schema:
        return ("enum", tuple(sorted(str(v) for v in schema["enum"] if v is not None)))
    if "const" in schema:
        return ("enum", (str(schema["const"]),))
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next(k for k in kind if k != "null")
    if kind == "array":
        return ["array", _shape(schema.get("items", {}), components, depth + 1, base)]
    if kind == "object" or "properties" in schema:
        return {
            name: _shape(prop, components, depth + 1, base)
            for name, prop in schema.get("properties", {}).items()
        }
    return kind


def _differences(contract: object, served: object, at: str = "") -> list[str]:
    if isinstance(contract, dict) and isinstance(served, dict):
        found = [
            f"{at}.{k}: served, not documented" for k in sorted(served.keys() - contract.keys())
        ]
        found += [
            f"{at}.{k}: documented, not served" for k in sorted(contract.keys() - served.keys())
        ]
        for key in sorted(contract.keys() & served.keys()):
            found += _differences(contract[key], served[key], f"{at}.{key}")
        return found
    if isinstance(contract, list) and isinstance(served, list):
        return _differences(contract[1], served[1], f"{at}[]")
    if contract != served:
        return [f"{at or '.'}: documented {contract!r}, served {served!r}"]
    return []


def _success_bodies(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    bodies: dict[str, dict[str, Any]] = {}
    for route, methods in document.get("paths", {}).items():
        for method, operation in methods.items():
            if method.lower() not in HTTP_METHODS:
                continue
            for status, response in operation.get("responses", {}).items():
                body = response.get("content", {}).get("application/json", {}).get("schema")
                if str(status).startswith("2") and body is not None:
                    bodies[normalize(f"{method.upper()} {route}")] = body
    return bodies


def _body_drift(
    contract_path: Path, *, minimum: int, fieldless: frozenset[str] = frozenset()
) -> list[str]:
    """Every documented success body against the one the app declares, as drift lines.

    `fieldless` names operations the app declares only as an open map (`dict[str, str]`),
    which names no field to compare; each caller says where those bodies are asserted.
    """
    from src.main import create_app
    from tests.contract.conftest import _load

    contract = _load(contract_path)
    generated = create_app(run_startup_checks=False).openapi()
    documented = _success_bodies(contract)
    served = _success_bodies(generated)

    assert len(documented) >= minimum, "too few success bodies parsed — the check is vacuous"
    drift: list[str] = []
    for operation, body in sorted(documented.items()):
        if operation in fieldless:
            declared = _shape(served[operation], generated["components"]["schemas"])
            assert declared == {}, f"{operation} now names its fields; drop its exemption"
            continue
        assert operation in served, f"{operation} documents a body the app does not declare"
        drift += [
            f"{operation} {d}"
            for d in _differences(
                _shape(body, contract["components"]["schemas"], base=contract_path),
                _shape(served[operation], generated["components"]["schemas"]),
            )
        ]
    return drift


def _contract_paths_by_spec() -> dict[str, Any]:
    from tests.contract.conftest import CONTRACT_PATHS

    return {path.parts[-3][:3]: path for path in CONTRACT_PATHS}


CONTRACT_PATHS_BY_SPEC = _contract_paths_by_spec()


@pytest.mark.contract
def test_spec_003_success_bodies_have_the_documented_shape() -> None:
    """T127 reconciled the routes and the refusal rules; nobody had compared the bodies.

    Found by hand at T129: the target detail screen rendered "Affirmed by" from
    `attested_by.id`, the API sends `{id}`, and the contract documented a bare UUID string.
    All three were internally consistent and the contract was the odd one out — a client
    generated from it would have read a string and been handed an object.
    """
    drift = _body_drift(CONTRACT_PATHS_BY_SPEC["003"], minimum=15)
    # Spec 004 adds two fields to `Target` and documents them in the footer of its own
    # contract rather than by editing Spec 003's (FR-030: additive, no version bump). They
    # are the only served-but-undocumented drift this gate accepts, and only on a target
    # body; anything else, and anything documented but missing, still fails.
    drift = [line for line in drift if not _is_spec_004_target_addition(line)]
    assert not drift, "contract and served bodies disagree:\n" + "\n".join(drift)


#: `specs/004-scan-engine/contracts/openapi.yaml`, footer: "Target (spec003): +
#: `active_scan` … + `last_scan` …".
SPEC_004_TARGET_ADDITIONS: frozenset[str] = frozenset({"active_scan", "last_scan"})


def _is_spec_004_target_addition(line: str) -> bool:
    operation, _, detail = line.partition(" .")
    field, _, verdict = detail.rpartition(".")[2].partition(": ")
    return (
        "/targets" in operation
        and field in SPEC_004_TARGET_ADDITIONS
        and verdict == "served, not documented"
    )


def _is_spec_006_scan_addition(line: str) -> bool:
    """Spec 006 adds fields to the scan bodies, documented in its own contract's prose.

    Mirrors `_is_spec_004_target_addition`: the served-but-undocumented fields this gate
    accepts are Spec 006's additive scan-body fields, documented in 006's contract (additive,
    no spec004 version bump). Two are accepted: `profile` on any scan body, and
    `tool_outcomes` on an attempt (per-tool HexStrike run/fail, FR: a partial result is
    visible via the API). Anything else — a different field, or one documented-but-not-served
    — still fails.
    """
    operation, _, detail = line.partition(" .")
    field, _, verdict = detail.rpartition(".")[2].partition(": ")
    return (
        "/scans" in operation
        and field in {"profile", "tool_outcomes"}
        and verdict == "served, not documented"
    )


@pytest.mark.contract
def test_spec_004_success_bodies_have_the_documented_shape() -> None:
    """T090 — the same comparison for the scan engine's six operations.

    Spec 004's screens poll these bodies every two seconds, so a field the contract
    promises and the API does not send is a screen that silently renders nothing.
    """
    drift = _body_drift(CONTRACT_PATHS_BY_SPEC["004"], minimum=6)
    # Spec 006 adds `profile` to the scan body and `tool_outcomes` to the attempt, documenting
    # both in its own contract (FR: additive, no spec004 version bump), as Spec 004 did for
    # Target. Those are the only served-but-undocumented drifts this gate accepts.
    drift = [line for line in drift if not _is_spec_006_scan_addition(line)]
    assert not drift, "contract and served bodies disagree:\n" + "\n".join(drift)


@pytest.mark.contract
def test_spec_006_success_bodies_have_the_documented_shape() -> None:
    """T018 — the observations body against the one the app declares.

    The Spec 007 workspace is written from this contract; a field it promises and the API
    does not send is a results view that renders nothing.
    """
    drift = _body_drift(CONTRACT_PATHS_BY_SPEC["006"], minimum=1)
    assert not drift, "contract and served bodies disagree:\n" + "\n".join(drift)


@pytest.mark.contract
def test_every_spec_004_rule_is_asserted_by_a_contract_test() -> None:
    """T090 — T127's question for the scan engine's refusals.

    Spec 004 has no single rule enum: its rules are named in response descriptions and in
    `const`/`enum` fields of two problem schemas. So they are collected from the document's
    text, every `rule: <name>` and every value of a `rule` property, and each must be equal
    to some constant in a contract test.
    """
    import re

    from tests.contract.conftest import _load

    path = CONTRACT_PATHS_BY_SPEC["004"]
    named = set(re.findall(r"rule: (scan_[a-z_]+)", path.read_text(encoding="utf-8")))
    for schema in _load(path)["components"]["schemas"].values():
        for part in schema.get("allOf", []):
            rule = part.get("properties", {}).get("rule", {})
            named |= set(rule.get("enum", [])) | ({rule["const"]} if "const" in rule else set())

    assert len(named) >= 4, f"too few rules found — the check would be vacuous: {named}"
    unasserted = named - _asserted_rule_literals()
    assert not unasserted, f"documented and asserted by no contract test: {sorted(unasserted)}"


#: Not drift, and named so that anything else is. The app declares the two probes only as
#: open maps; their documented bodies are what they send, asserted in `test_health.py`.
#: `auth_factors` is declared `list[str]` but only ever written as `["password"]`
#: (`SessionService.issue`), which is what the contract's `enum: [password]` documents.
SPEC_001_FIELDLESS = frozenset({"GET /health", "GET /ready"})
#: Spec 006 adds `profile` to the scan body (documented in Spec 006's contract, not by
#: editing Spec 001's). The dashboard renders recent scans with the same `ScanResponse`, so
#: the field surfaces here too; accepted on that one nested scan field alone.
SPEC_001_ACCEPTED = frozenset(
    {
        "GET /me/sessions .items[].auth_factors[]: "
        "documented ('enum', ('password',)), served 'string'",
        "GET /dashboard/summary .scans.recent[].profile: served, not documented",
    }
)


@pytest.mark.contract
def test_spec_001_success_bodies_have_the_documented_shape() -> None:
    """The open item T129 left: Spec 001's contract had drifted from the code it describes.

    Measured 2026-10-20 at 24 differences. Most were this comparison misreading `const`. The
    real ones were corrected in the contract, never in the code: three acknowledgements
    documented a `status` they never sent, logout documented `204` and returns `200` with a
    message, and the dashboard's `scans` area was still the Spec 001 placeholder Spec 004
    replaced.
    """
    drift = _body_drift(CONTRACT_PATHS_BY_SPEC["001"], minimum=15, fieldless=SPEC_001_FIELDLESS)
    drift = [line for line in drift if line not in SPEC_001_ACCEPTED]
    assert not drift, "contract and served bodies disagree:\n" + "\n".join(drift)
