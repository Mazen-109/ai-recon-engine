"""0006 — let the application role read `alembic_version` (FR-030, FR-033).

**This migration fixes a defect that made `/ready` return 503 in every environment,
always.** Found by US5's verification, which was the first thing to assert the *positive*
case — that a healthy, fully-migrated environment reports ready.

`check_schema_version()` compares the migration head the code was built against to the
revision recorded in the database, and reads the latter over the ordinary application
connection. `recon_app` was never granted `SELECT` on `alembic_version`: `0001` creates
the roles and grants nothing on Alembic's own bookkeeping table, and no later migration
adds it. Every call therefore raised `InsufficientPrivilegeError`, was swallowed by the
`except` in `check_schema_version`, and returned `FAILING`.

The consequences were larger than a wrong field. Readiness is the conjunction of its
dependencies, so `/ready` answered `503 not_ready` on a perfectly healthy service — and
an orchestrator honouring the readiness probe would never route traffic to it at all. The
deployment gate in the constitution ("migrations run before application rollout") would
have been satisfied and the rollout would still have failed.

It went unnoticed because the failure looked exactly like the expected state. Phase 2 was
built before Docker was available, `/ready` was only ever asserted for its *shape*, and
`readiness_schema_unreadable` was logged at WARNING on every probe — visible, and never
read.

**Why a grant and not a different reader.** The alternative is to check the revision over
the migration/owner connection, which would mean the running service holds owner
credentials to answer a health probe — a much larger privilege for a smaller problem.
`alembic_version` holds one column and one row containing a revision string. It carries no
tenant data, so `SELECT` on it discloses nothing across the isolation boundary, and the
role still cannot write it.
"""

from __future__ import annotations

from alembic import op

revision: str = "0006_alembic_version_grant"
down_revision: str | None = "0005_projects"
branch_labels: str | None = None
depends_on: str | None = None

APP_ROLE = "recon_app"


def upgrade() -> None:
    # Read-only, and deliberately not INSERT/UPDATE/DELETE: the application must never
    # be able to claim the schema is a version it is not.
    op.execute(f"GRANT SELECT ON alembic_version TO {APP_ROLE}")


def downgrade() -> None:
    op.execute(f"REVOKE SELECT ON alembic_version FROM {APP_ROLE}")
