# Implementation Plan: HexStrike Execution Backend

**Branch**: `006-hexstrike-integration` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/006-hexstrike-integration/spec.md`

## Summary

Replace the planned six-adapter recon pipeline with **HexStrike AI** deployed whole as an
isolated execution backend. The existing scan engine (Spec 004) keeps the job lifecycle; a new
**execution step** in the worker calls HexStrike's REST API to run tools, and normalizes the
output into an org-scoped observation/evidence store. Every call is gated by the Spec 003
authorization basis + denylist + rate limits that already guard the current preflight step — the
HexStrike call simply becomes the step that runs *after* preflight clears. The one HexStrike
capability never exposed is the free-form `/api/command` endpoint, because a free-form command has
no structured target the denylist can be enforced against (constitution Principle II).

## Technical Context

**Language/Version**: Python 3.12+ (backend/worker), TypeScript strict (frontend) — per constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, Celery, httpx (worker→HexStrike client), React — per constitution. HexStrike itself (Flask + its tool stack) runs as a separate service, not imported into our processes.

**Storage**: PostgreSQL 16 (RLS on new tenant-owned tables), Redis (queue/cache) — per constitution. Raw tool evidence stored as bounded blobs referenced from the DB (object store or DB large-object, decided in research R5).

**Testing**: pytest + pytest-asyncio, httpx test client, testcontainers; the HexStrike backend is faked by a contract double in tests (never a live offensive host in CI).

**Target Platform**: Linux containers. HexStrike runs as its own container on a dedicated internal Docker network with **no ingress** and egress only to scan targets.

**Project Type**: Multi-tenant SaaS web service + async worker fleet + React dashboard.

**Performance Goals**: Dispatch overhead (gate + enqueue) p95 < 200 ms; tool runtime is bounded by per-tool timeouts, not by API latency. One worker processes one scan step at a time (existing lease model).

**Constraints**: Per-tenant concurrent-scan cap (existing FR-019) plus a per-target intensity cap enforced at the worker; HexStrike backend reachable only from workers; `/api/command` never called; no secret (backend URL/token) logged.

**Scale/Scope**: Reuses existing tenant/target/scan scale. New: one observation/evidence store, one typed HexStrike client, one bridge-config surface, one payload-artifact store.

**Deviations from the mandated stack**: None. HexStrike is an external service the worker calls over HTTP; it does not change our process stack.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Single, independently deliverable increment | PASS — one "execution backend" increment; P1 (recon) is a standalone MVP, P2–P4 layer on it. No work belongs to a later spec except the results *workspace* (Spec 007) and AI analysis (Spec 008), which this feature does not build. |
| II | **(NON-NEGOTIABLE)** Authorization basis + denylist + rate limits on every dispatch | PASS — the HexStrike call is placed *after* the existing `guard` + `preflight` (eligibility basis, denylist, DNS) and inherits them; HexStrike is unreachable except through this step; the ungateable `/api/command` path is never called; the basis travels onto every observation and audit entry. |
| III | New tenant tables carry non-null `organization_id` + RLS; endpoints authorize on (actor, org, resource) | PASS — new `observations`, `evidence_blobs`, `generated_artifacts`, `bridge_configs` tables are org-scoped with RLS; new endpoints authorize like existing scan endpoints. |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first for auth/authz/tenant scoping | PASS — contract + integration tests for the gate (ineligible target ⇒ no backend call), tenant isolation of observations, and `/api/command` non-exposure are written before the implementation tasks. |
| V | No scan tooling in the API process; jobs idempotent; workers sandboxed; output parsed into validated models | PASS — tools run inside the **separate HexStrike container** (the sandbox boundary), never in our API or worker process; the worker only makes HTTP calls; the step is idempotent under the existing lease/attempt model; every HexStrike response is parsed into Pydantic models before storage. HexStrike host hardening (non-root, resource caps, no ingress) is a plan deliverable. |
| VI | Structured logs with IDs; no secrets; correlation propagates; audit; metrics | PASS — correlation_id already flows through the scan; new audit events (dispatch-with-basis, gate refusal, bridge enable, payload request, expiry-stop) are specified; backend URL/token never logged; per-tool duration/outcome metrics ship with the feature. |
| VII | AI output cites evidence; AI never solely decides severity/status; budgets bounded; refusal handled | N/A — this feature calls no Claude API. HexStrike's "intelligence" tool-selection is its own heuristic and never sets severity/status; results are stored as neutral observations. AI analysis is Spec 008. |

**Design notes for failed or N/A gates**: Gate VII is N/A (no model calls). Gate V is satisfied by
treating the HexStrike container as the tool sandbox; the plan must pin its hardening so the
boundary is real.

## Project Structure

### Documentation (this feature)

```text
specs/006-hexstrike-integration/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   ├── hexstrike-backend.md   # the subset of HexStrike's REST API we depend on
│   └── platform-api.md        # new/changed platform endpoints
└── tasks.md             # Phase 2 output (/speckit-tasks — NOT created here)
```

### Source Code (repository root)

```text
backend/
├── src/
│   ├── models/
│   │   ├── observation.py          # NEW — normalized result row (org-scoped, RLS)
│   │   ├── evidence_blob.py        # NEW — bounded raw-evidence reference
│   │   ├── generated_artifact.py   # NEW — MSFVenom payload artifact
│   │   └── bridge_config.py        # NEW — per-scan/tenant Burp proxy settings
│   ├── services/
│   │   └── scans/
│   │       ├── backends/
│   │       │   └── hexstrike/
│   │       │       ├── client.py        # NEW — typed httpx client (named tools only)
│   │       │       ├── profiles.py      # NEW — scan profile → HexStrike workflow/tools
│   │       │       └── normalize.py     # NEW — HexStrike response → observations/evidence
│   │       └── execution.py             # CHANGED — run the HexStrike step after preflight
│   ├── repositories/                    # NEW repos for the new models
│   ├── schemas/                         # NEW response/request schemas
│   └── api/v1/
│       ├── scans.py                     # CHANGED — scan profile input; read observations
│       └── payloads.py                  # NEW — request/list MSFVenom artifacts
└── tests/
    ├── contract/                        # gate, HexStrike client, platform API
    ├── integration/                     # end-to-end scan via faked backend
    └── unit/                            # normalization, profile mapping, rate limit

deploy/
└── hexstrike/                           # NEW — compose/service def: isolated network, hardening
```

**Structure Decision**: Web application (existing `backend/` + `frontend/`). This feature is
backend/worker-heavy; the frontend change is limited to surfacing stored observations and a bridge
toggle, and can follow once the Spec 007 workspace lands. The HexStrike deployment lives under
`deploy/hexstrike/` as infrastructure, kept out of the application image.

## Complexity Tracking

> No constitution violations require justification. The feature is large but stays within the
> mandated stack; its size is managed by the P1–P4 story priorities, where P1 (recon through the
> gated backend) is a shippable MVP on its own.
