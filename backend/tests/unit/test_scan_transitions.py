"""T009 — a state test per scan-lifecycle transition, generated rather than enumerated.

Principle IV requires "a state test per scan-lifecycle transition, including failure and
cancellation paths". These are produced from two sources, and the point is that they
are two:

* **the authority** — FR-010's own sentence in `spec.md`, parsed, so the spec is what
  the tests check and not a copy of it typed into this file;
* **the implementation** — `lifecycle.TRANSITIONS`.

Generating the per-edge tests from the table alone would be circular: deleting an edge
would delete its test, and everything would stay green. So the edge set is asserted equal
to the spec's first, and the per-edge and per-pair tests are parametrized from the
**spec's** list, which the table cannot change. Proven to bite (T009): removing
`(RUNNING, CANCELLING)` from the table fails exactly three tests:
`test_the_table_is_fr_010`, `test_each_fr_010_edge_is_allowed[running->cancelling]`, and
`test_every_state_is_reachable_from_queued`, because that edge is Cancelling's only way in.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest

from src.models.scan import FINAL_REASONS, TERMINAL_STATES, ScanReason, ScanState
from src.services.scans import lifecycle
from src.services.scans.lifecycle import TRANSITIONS, is_allowed, resolve_stop

SPEC = Path(__file__).resolve().parents[3] / "specs" / "004-scan-engine" / "spec.md"

_WORD = {state.name.title(): state for state in ScanState}
_ARROW = re.compile(r"\b(" + "|".join(_WORD) + r") → (" + "|".join(_WORD) + r")\b")


def _fr_010_edges() -> set[tuple[ScanState, ScanState]]:
    text = SPEC.read_text(encoding="utf-8")
    start = text.index("- **FR-010**")
    end = text.index("- **FR-011**", start)
    edges = {(_WORD[a], _WORD[b]) for a, b in _ARROW.findall(text[start:end])}
    # An empty authority would make every assertion below vacuous.
    assert len(edges) >= 10, f"FR-010 parsed to {len(edges)} edges; has its wording moved?"
    return edges


FR_010 = sorted(_fr_010_edges())
ALL_PAIRS = list(itertools.product(ScanState, repeat=2))
NOT_FR_010 = [pair for pair in ALL_PAIRS if pair not in set(FR_010)]
REASONS: list[ScanReason | None] = [None, *ScanReason]


def _id(pair: tuple[ScanState, ScanState]) -> str:
    return f"{pair[0]}->{pair[1]}"


def test_the_table_is_fr_010() -> None:
    assert set(TRANSITIONS) == set(FR_010)


@pytest.mark.parametrize("edge", FR_010, ids=_id)
def test_each_fr_010_edge_is_allowed(edge: tuple[ScanState, ScanState]) -> None:
    reasons = lifecycle.allowed_reasons(*edge)
    assert reasons, f"{_id(edge)} carries no reason at all"
    assert all(is_allowed(*edge, reason) for reason in reasons)


@pytest.mark.parametrize("pair", NOT_FR_010, ids=_id)
def test_every_other_pair_is_refused_with_any_reason(pair: tuple[ScanState, ScanState]) -> None:
    assert not any(is_allowed(*pair, reason) for reason in REASONS)


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES), ids=str)
def test_a_terminal_state_has_no_way_out(state: ScanState) -> None:
    # FR-012. The database trigger (T011) enforces the same rule a layer down.
    assert not [edge for edge in TRANSITIONS if edge[0] is state]


def test_every_state_is_reachable_from_queued() -> None:
    reached = {lifecycle.INITIAL_STATE}
    frontier = [lifecycle.INITIAL_STATE]
    while frontier:
        current = frontier.pop()
        for start, end in TRANSITIONS:
            if start is current and end not in reached:
                reached.add(end)
                frontier.append(end)
    assert reached == set(ScanState)


@pytest.mark.parametrize("edge", [e for e in FR_010 if e[1] in TERMINAL_STATES], ids=_id)
def test_a_terminal_edge_carries_only_that_states_final_reasons(
    edge: tuple[ScanState, ScanState],
) -> None:
    reasons = lifecycle.allowed_reasons(*edge) - {None}
    assert reasons <= FINAL_REASONS.get(edge[1], frozenset())


def test_blocked_and_failed_share_no_reason() -> None:
    # The clarification that split them is only meaningful if no reason can land in both.
    assert not FINAL_REASONS[ScanState.BLOCKED] & FINAL_REASONS[ScanState.FAILED]


def test_retry_and_worker_lost_are_never_final() -> None:
    finals = set().union(*FINAL_REASONS.values())
    assert ScanReason.RETRY_SCHEDULED not in finals
    assert ScanReason.WORKER_LOST not in finals


class TestCancellingOutranksBlocked:
    """T008 — data-model §State machine: a Cancelling scan that would be Blocked ends Cancelled."""

    @pytest.mark.parametrize("cause", [ScanReason.CANCELLED_BY_USER, ScanReason.TARGET_DELETED])
    def test_the_pending_cancel_reason_becomes_final(self, cause: ScanReason) -> None:
        intended = resolve_stop(
            ScanState.CANCELLING,
            ScanState.BLOCKED,
            ScanReason.TARGET_NO_LONGER_ELIGIBLE,
            pending_cancel_reason=cause,
        )
        assert (intended.to_state, intended.reason) == (ScanState.CANCELLED, cause)
        assert is_allowed(ScanState.CANCELLING, intended.to_state, intended.reason)

    def test_a_running_scan_is_still_blocked(self) -> None:
        intended = resolve_stop(
            ScanState.RUNNING,
            ScanState.BLOCKED,
            ScanReason.DENIED_BY_DENYLIST,
            pending_cancel_reason=None,
        )
        assert (intended.to_state, intended.reason) == (
            ScanState.BLOCKED,
            ScanReason.DENIED_BY_DENYLIST,
        )

    def test_cancelling_into_failed_is_untouched(self) -> None:
        intended = resolve_stop(
            ScanState.CANCELLING,
            ScanState.FAILED,
            ScanReason.TIMED_OUT,
            pending_cancel_reason=ScanReason.CANCELLED_BY_USER,
        )
        assert intended.to_state is ScanState.FAILED
