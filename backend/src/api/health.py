"""T039 — liveness and readiness (FR-029, FR-030).

The two probes answer different questions and must not be conflated:

* ``/health`` — "is this process alive?" It returns 200 whenever the process can
  serve a request, **regardless of dependency state**. A liveness probe that fails
  during a database outage causes the orchestrator to restart every replica, which
  turns a degradation into an outage. This is the single most common way to make an
  incident worse.
* ``/ready`` — "should traffic be routed here?" This one *does* consider
  dependencies, so a replica that cannot reach PostgreSQL is quietly removed from the
  load balancer while staying alive for inspection.

Both are unauthenticated, and both are deliberately uninformative: no version string,
no hostname, no driver error (US5 scenarios 1-2).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from src.services.readiness import evaluate_readiness

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="Readiness")
async def ready(response: Response) -> dict[str, Any]:
    report = await evaluate_readiness()
    if not report.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report.as_dict()
