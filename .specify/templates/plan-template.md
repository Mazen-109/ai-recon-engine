# Implementation Plan: [FEATURE]

**Branch**: `[###-feature-name]` | **Date**: [DATE] | **Spec**: [link]

**Input**: Feature specification from `/specs/[###-feature-name]/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command. See `.specify/templates/plan-template.md` for the execution workflow.

## Summary

[Extract from feature spec: primary requirement + technical approach from research]

## Technical Context

<!--
  ACTION REQUIRED: Replace the content in this section with the technical details
  for the project. The structure here is presented in advisory capacity to guide
  the iteration process.
-->

**Language/Version**: Python 3.12+ (backend), TypeScript strict (frontend) — per constitution

**Primary Dependencies**: FastAPI, Pydantic v2, SQLAlchemy + Alembic, Celery, React — per constitution

**Storage**: PostgreSQL 16 (RLS enabled on tenant-owned tables), Redis (queue/cache) — per constitution

**Testing**: pytest + pytest-asyncio, httpx test client, testcontainers; Vitest for frontend

**Target Platform**: Linux containers (Docker); identical image across dev, CI, and production

**Project Type**: Multi-tenant SaaS web service + async worker fleet + React dashboard

**Performance Goals**: [domain-specific, e.g., API p95 <200ms, N concurrent scans or NEEDS CLARIFICATION]

**Constraints**: [domain-specific, e.g., per-tenant scan rate cap, AI token budget or NEEDS CLARIFICATION]

**Scale/Scope**: [domain-specific, e.g., N tenants, M targets/tenant, K findings or NEEDS CLARIFICATION]

**Deviations from the mandated stack**: [none | list each with a Complexity Tracking entry below]

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Mark each gate PASS / FAIL / N/A. Any FAIL must be resolved, or — where the principle permits —
justified in Complexity Tracking. Principles marked NON-NEGOTIABLE admit no justification.

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces an authorization **basis** — ownership verification **or** a scoped, evidenced, expiring grant (attestation alone is never one) — plus the reserved-range denylist regardless of basis, and rate limits; every dispatch is attributable to a basis | |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed (non-root, read-only rootfs, timeout, resource caps); tool output is parsed into validated models | |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | |

**Design notes for failed or N/A gates**: [explain]

## Project Structure

### Documentation (this feature)

```text
specs/[###-feature]/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)
<!--
  ACTION REQUIRED: Replace the placeholder tree below with the concrete layout
  for this feature. Delete unused options and expand the chosen structure with
  real paths (e.g., apps/admin, packages/something). The delivered plan must
  not include Option labels.
-->

```text
# [REMOVE IF UNUSED] Option 1: Single project (DEFAULT)
src/
├── models/
├── services/
├── cli/
└── lib/

tests/
├── contract/
├── integration/
└── unit/

# [REMOVE IF UNUSED] Option 2: Web application (when "frontend" + "backend" detected)
backend/
├── src/
│   ├── models/
│   ├── services/
│   └── api/
└── tests/

frontend/
├── src/
│   ├── components/
│   ├── pages/
│   └── services/
└── tests/

# [REMOVE IF UNUSED] Option 3: Mobile + API (when "iOS/Android" detected)
api/
└── [same as backend above]

ios/ or android/
└── [platform-specific structure: feature modules, UI flows, platform tests]
```

**Structure Decision**: [Document the selected structure and reference the real
directories captured above]

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| [e.g., 4th project] | [current need] | [why 3 projects insufficient] |
| [e.g., Repository pattern] | [specific problem] | [why direct DB access insufficient] |
