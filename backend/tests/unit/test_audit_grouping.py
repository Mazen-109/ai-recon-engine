"""T025 — the action groupings partition the enum, and none of them is a complement.

`PROJECT_ACTIONS` was `frozenset(AuditAction) - IDENTITY_ACTIONS`. That is exactly right
while an enum has two groups and silently wrong the moment it has three: T025's fourteen
target and grant actions would have joined `PROJECT_ACTIONS` by arithmetic, and
`test_audit_projects.py` asserts every member of that set is written by driving the
project endpoints — so nine target actions would have been demanded of a flow that
creates no targets.

That failure would at least have been loud. The one worth guarding against is the other
direction: a group defined by subtraction **adopts** whatever is added elsewhere, so a
future action belonging to none of the four would be quietly claimed by whichever set was
defined by exclusion, and every test would keep passing while the grouping lied.

So every group is written out, and this file asserts the property that makes writing them
out safe — the four cover the enum exactly and do not overlap. A new action now has to be
put somewhere by hand, and fails here if it is not.
"""

from __future__ import annotations

from src.models.audit_entry import (
    ACTION_GROUPS,
    EXECUTION_ACTIONS,
    FACTOR_ACTIONS,
    GRANT_ACTIONS,
    IDENTITY_ACTIONS,
    MCP_ACTIONS,
    PAYLOAD_ACTIONS,
    PROJECT_ACTIONS,
    SCAN_ACTIONS,
    TARGET_ACTIONS,
    AuditAction,
)


class TestTheGroupsPartitionTheEnum:
    def test_every_action_belongs_to_exactly_one_group(self) -> None:
        counts = dict.fromkeys(AuditAction, 0)
        for group in ACTION_GROUPS:
            for action in group:
                counts[action] += 1

        ungrouped = sorted(a.value for a, n in counts.items() if n == 0)
        assert not ungrouped, (
            f"actions in no group: {ungrouped}. Add each to the group it belongs to in "
            "models/audit_entry.py — this used to be done for you by a subtraction, "
            "which is why it was done wrongly."
        )

        overlapping = sorted(a.value for a, n in counts.items() if n > 1)
        assert not overlapping, (
            f"actions in more than one group: {overlapping}. The groups are used as "
            "independent expectations by the audit coverage tests, so an action in two "
            "of them is demanded of two different flows."
        )

    def test_no_group_is_empty(self) -> None:
        """An empty group passes the partition check by contributing nothing."""
        assert all(group for group in ACTION_GROUPS)

    def test_the_groups_are_the_nine_named_ones(self) -> None:
        """`ACTION_GROUPS` is what the partition is checked over, so it has to be
        complete: a group left out of it is a group whose members read as ungrouped."""
        assert (
            frozenset(
                {
                    IDENTITY_ACTIONS,
                    PROJECT_ACTIONS,
                    TARGET_ACTIONS,
                    GRANT_ACTIONS,
                    SCAN_ACTIONS,
                    FACTOR_ACTIONS,
                    EXECUTION_ACTIONS,
                    PAYLOAD_ACTIONS,
                    MCP_ACTIONS,
                }
            )
            == ACTION_GROUPS
        )

    def test_the_sizes_are_the_ones_the_documents_state(self) -> None:
        """11 + 5 from Spec 001's CR-Audit table, 9 + 5 from Spec 003's, 7 from Spec 004's,
        15 from Spec 005's data-model.md, Spec 006's six — 3 execution + 3 payload — and
        Spec 007's three MCP actions.

        Sizes rather than membership, which `test_audit_completeness.py` checks against
        the documents themselves. This catches the narrower mistake of moving an action
        between two groups, which the partition check above cannot see.
        """
        assert len(IDENTITY_ACTIONS) == 11
        assert len(PROJECT_ACTIONS) == 5
        assert len(TARGET_ACTIONS) == 9
        assert len(GRANT_ACTIONS) == 5
        assert len(SCAN_ACTIONS) == 7
        assert len(FACTOR_ACTIONS) == 15
        assert len(EXECUTION_ACTIONS) == 3
        assert len(PAYLOAD_ACTIONS) == 3
        assert len(MCP_ACTIONS) == 3
        assert len(AuditAction) == 61
