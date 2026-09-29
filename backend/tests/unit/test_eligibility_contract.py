"""T029 — the `Decision` shape, and the contract it is supposed to implement.

Two things are checked here and neither needs a database.

**The reason set is read out of `contracts/eligibility.md`.** That file is what Spec 004's
dispatcher and Spec 005's discovery are written against, and a reason that exists only in
Python is one a caller can receive and nobody can look up. The same argument
`test_audit_completeness.py` makes for the audit actions: the document is a second
authority, not a copy.

**A refusal cannot be constructed carrying a basis.** FR-046 — "an attestation is never a
basis" — is a rule about what may authorize traffic, and the cheapest place to enforce it
is the type: `Decision.deny` has no parameter for one.
"""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import pytest

from src.services.targets.eligibility import ELIGIBLE_REASONS, Basis, Decision, Reason

CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "specs"
    / "003-target-management"
    / "contracts"
    / "eligibility.md"
)

#: `| `reason` | ✅ | meaning |` — the Reasons table and nothing else in the document.
_ROW = re.compile(r"^\|\s*`([a-z_]+)`\s*\|\s*(✅|❌)\s*\|")


def _documented_reasons() -> dict[str, bool]:
    if not CONTRACT_PATH.exists():  # pragma: no cover - the contract is committed
        pytest.fail(f"contract not found at {CONTRACT_PATH}")
    documented: dict[str, bool] = {}
    for line in CONTRACT_PATH.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if match is not None:
            documented[match.group(1)] = match.group(2) == "✅"
    return documented


class TestTheReasonSetMatchesTheContract:
    def test_the_table_was_actually_found(self) -> None:
        # Otherwise every assertion below passes against an empty dict, and a renamed
        # heading would silently turn this file into a test of nothing.
        assert len(_documented_reasons()) >= 13

    def test_every_documented_reason_exists_in_code(self) -> None:
        missing = set(_documented_reasons()) - {reason.value for reason in Reason}
        assert not missing, f"documented in contracts/eligibility.md but not implemented: {missing}"

    def test_every_implemented_reason_is_documented(self) -> None:
        undocumented = {reason.value for reason in Reason} - set(_documented_reasons())
        assert not undocumented, (
            f"returned by the resolver but absent from contracts/eligibility.md: {undocumented}. "
            f"A caller cannot look up a reason that only exists in Python."
        )

    def test_the_eligible_column_agrees_with_the_code(self) -> None:
        # The ✅/❌ column is the part a reader trusts, and it is the part that decides
        # whether traffic is sent.
        documented = _documented_reasons()
        expected = {value for value, eligible in documented.items() if eligible}
        assert {reason.value for reason in ELIGIBLE_REASONS} == expected


class TestADenialCannotCarryABasis:
    def test_deny_produces_no_basis_at_all(self) -> None:
        decision = Decision.deny(Reason.NO_AUTHORIZATION_BASIS)
        assert decision.eligible is False
        assert decision.basis is None
        assert decision.basis_grant_id is None

    def test_deny_may_still_name_the_target_that_decided_it(self) -> None:
        target_id = uuid4()
        assert Decision.deny(Reason.EXCLUDED, matched_target_id=target_id).matched_target_id == (
            target_id
        )

    def test_an_eligible_reason_cannot_be_used_to_refuse(self) -> None:
        with pytest.raises(ValueError, match="authorizes traffic"):
            Decision.deny(Reason.VERIFIED_DOMAIN)

    def test_a_refusal_reason_cannot_be_used_to_authorize(self) -> None:
        # The failure this prevents is a real one: `no_authorization_basis` with
        # `eligible=True` is exactly what FR-046 describes going wrong, and it is one
        # keyword argument away in any hand-built dataclass.
        with pytest.raises(ValueError, match="refusal reason"):
            Decision.allow(
                Reason.NO_AUTHORIZATION_BASIS, matched_target_id=uuid4(), basis=Basis.OWNERSHIP
            )

    def test_a_grant_basis_must_name_its_grant(self) -> None:
        # FR-044 is "which basis authorized this dispatch", and a grant basis with no
        # grant id answers "a grant, somewhere", which is not an answer.
        with pytest.raises(ValueError, match="must name the grant"):
            Decision.allow(Reason.GRANT_AUTHORIZED, matched_target_id=uuid4(), basis=Basis.GRANT)

    def test_an_ownership_basis_needs_no_grant(self) -> None:
        target_id = uuid4()
        decision = Decision.allow(
            Reason.VERIFIED_DOMAIN, matched_target_id=target_id, basis=Basis.OWNERSHIP
        )
        assert decision.eligible is True
        assert decision.matched_target_id == target_id
        assert decision.basis is Basis.OWNERSHIP
        assert decision.basis_grant_id is None
