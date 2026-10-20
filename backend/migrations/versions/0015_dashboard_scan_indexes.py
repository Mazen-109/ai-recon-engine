"""0015 — the dashboard's scan reads, indexed by tenant.

`DashboardService._scans_panel` reads an organization's five newest scans and its Blocked
and Failed counts over 30 days. No `scans` index led with `organization_id` except the
partial Running one, so measured at 20 tenants of 500 scans, the newest five were a
sequential scan of every tenant's rows plus a sort, and each count a sequential scan.
Row-level security filtered the rest away after they had been read. That cost grows with
the platform, not with the tenant who pays it (open item from Spec 004 T076).

* `ix_scans_org_recent` is the newest-five query's `ORDER BY`, behind the tenant equality,
  so the read stops after five index entries and nothing is sorted.
* `ix_scans_org_state_finished` serves the 30-day counts: tenant and state by equality,
  then `finished_at` as the range.

`tests/integration/test_dashboard_scan_plan.py` asks the planner, as the application role,
and fails on a sort or a sequential scan.

Revision ID: 0015_dashboard_scan_indexes
Revises: 0014_outbound_messages
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_dashboard_scan_indexes"
down_revision: str | None = "0014_outbound_messages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_scans_org_recent",
        "scans",
        ["organization_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_scans_org_state_finished", "scans", ["organization_id", "state", "finished_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_scans_org_state_finished", table_name="scans")
    op.drop_index("ix_scans_org_recent", table_name="scans")
