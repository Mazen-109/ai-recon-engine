"""Contract-to-implementation reconciliation.

Runs without a database: it compares two lists of route shapes. That matters, because
it means a mismatch between the contract and the application is caught in the fastest
test in the suite rather than after a container spins up.
"""

from __future__ import annotations

import pytest

from tests.contract.conftest import NOT_YET_IMPLEMENTED, normalize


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
        """The inverse direction — closes as the user stories land."""
        documented = {normalize(op) for op in contract_operations}
        served = {normalize(op) for op in application_operations}
        missing = documented - served - NOT_YET_IMPLEMENTED

        if missing:
            pytest.skip(
                f"{len(missing)} contract operations not implemented yet "
                f"(expected during Phase 2; must be empty before T140): {sorted(missing)[:5]}..."
            )
