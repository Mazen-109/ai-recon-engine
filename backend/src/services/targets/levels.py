"""T126 — the two Spec 003 metrics that are levels rather than events.

A counter answers "how often"; these answer "how much, right now", for one organization.
Both are re-read from the database after the change that moved them rather than kept as a
running tally: a tally is one missed call site away from drifting, and a count taken
inside the same transaction as the write is what that write actually produced.

Every status is emitted on every publish, zeros included. A level that is only reported
while it is non-zero never reports going back to zero, so the last record an operator
saw for `retired` would stay `1` after the last retired target was restored.
"""

from __future__ import annotations

from src.core import metrics
from src.core.security import utcnow
from src.models.target import TargetStatus
from src.repositories.grant import GrantRepository
from src.repositories.target import TargetRepository


async def publish_inventory(targets: TargetRepository) -> None:
    counts = await targets.count_by_status()
    for status in TargetStatus:
        metrics.gauge(
            metrics.TARGETS_BY_STATUS, counts.get(status.value, 0), labels={"status": status.value}
        )


async def publish_grant_horizon(grants: GrantRepository) -> None:
    """Seconds until the soonest live grant lapses — or an explicit `none` when no grant
    is live, which is a different fact from one expiring this second and must not be
    reported as the same zero."""
    soonest = await grants.soonest_live_expiry()
    if soonest is None:
        metrics.gauge(metrics.GRANT_EXPIRY_HORIZON, 0, labels={"state": "none_live"})
        return
    seconds = max((soonest - utcnow()).total_seconds(), 0.0)
    metrics.gauge(metrics.GRANT_EXPIRY_HORIZON, round(seconds), labels={"state": "live"})
