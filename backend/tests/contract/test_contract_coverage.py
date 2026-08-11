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
