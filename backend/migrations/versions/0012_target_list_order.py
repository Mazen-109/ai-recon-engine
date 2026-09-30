"""An index the target list can read in order, instead of sorting every page.

`0008` introduced `ix_targets_project_status_created` as serving "the list view and its
stable ordering (FR-016)". T052a measured that it cannot: the ordering is `(created_at
DESC, id DESC)` and `id` is not in it, and the default filter is `status <> 'retired'`
(FR-031), an inequality on its middle column. Either one alone stops PostgreSQL reading
it in place of a sort, so every page fetched every matching row and ran a top-N sort.

This index is the list's `ORDER BY` exactly, behind the equality every list query binds,
and partial on the default filter so the predicate matches rather than being re-checked.
A forward scan serves `order=desc` and a backward scan `order=asc`; the keyset cursor's
`(created_at, id) < (…)` becomes an index condition on the same two columns.

`ix_targets_project_status_created` stays. It still reaches the rows a status filter asks
for (`?status=unverified`), which this index does not cover when retired rows are
requested, and dropping an index is a decision about queries this migration does not
measure.

The cost is one more btree entry per non-retired target write. Retiring a target removes
its entry, which is the same direction the partial predicate already takes.

Revision ID: 0012_target_list_order
Revises: 0011_exclusion_overlap
"""

from __future__ import annotations

from alembic import op

revision: str = "0012_target_list_order"
down_revision: str | None = "0011_exclusion_overlap"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE INDEX ix_targets_project_listing
            ON targets (project_id, created_at DESC, id DESC)
         WHERE status <> 'retired'
        """
    )


def downgrade() -> None:
    op.drop_index("ix_targets_project_listing", table_name="targets")
