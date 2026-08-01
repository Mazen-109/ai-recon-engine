# Implementation Plan: UI Design Foundation

**Branch**: `002-ui-design-foundation` | **Date**: 2026-08-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-ui-design-foundation/spec.md`

## Summary

Give the product a visual language — one identity, light and dark as peers, documented well
enough that Spec 003's target screens inherit it instead of inventing their own — and then apply
it to the nine screens that exist today.

The application currently has **no CSS**: no stylesheets, no styling dependency, no `className`
usage outside a single line in `App.tsx`. Every screen renders in browser default styles. That
makes this phase unusually cheap in one way and unusually consequential in another: there is no
existing visual debt to unwind, and whatever this phase establishes is what every later phase
copies.

The approach is token-first. A single layer of CSS custom properties defines palette, type,
spacing, and elevation; light and dark are two value sets behind the same names, so a component
is written once and both appearances follow. The design is delivered as a runnable HTML/CSS
prototype rather than prose, which makes it reviewable in a browser at real widths and makes
contrast **computable** instead of asserted — closing the gap where the a11y suite is titled
"WCAG 2.1 AA" but cannot measure contrast under jsdom. The same `tokens.css` the prototype uses
is the one the React app imports, so the handoff cannot drift from the implementation.

## Technical Context

**Language/Version**: TypeScript strict (frontend) — per constitution. No backend change.

**Primary Dependencies**: React 18.3.1, React Router 7.18.2, Vite 6.4.3 — all existing. **No new
runtime or build dependency is added.** CSS Modules and CSS custom properties are native to Vite.
(An earlier draft of this line read "React 19"; `frontend/package.json` pins `^18.3.1`, and this
phase adds no dependency, so no upgrade is implied or permitted here.)

**Storage**: Appearance preference in `localStorage` (client-only, non-tenant, no PII). No
database change, no migration, no new table.

**Testing**: Vitest + Testing Library + axe-core (existing); a new computed-contrast check over
the token pairs. Backend suite untouched and must stay green.

**Target Platform**: Evergreen browsers; the prototype opens as static files with no server.

**Project Type**: React dashboard within the existing multi-tenant SaaS web service.

**Performance Goals**: No measurable regression in frontend build time or bundle size beyond the
stylesheet itself; token layer under 10 KB uncompressed. No runtime style computation — appearance
switches by attribute, not by re-render.

**Constraints**: Presentation-only. No change to validation, authorization, routing, request or
response contracts, or empty-state meaning. Existing 194 frontend and 603 backend tests stay green
with no assertion weakened; markup changes must adapt tests only where a selector genuinely moved,
never by relaxing what is asserted.

**Scale/Scope**: 9 current screens (FR-008), 4 future blueprints (FR-009), ~15 component patterns
(FR-006), 2 appearances, 3 breakpoints.

**Deviations from the mandated stack**: none. The constitution pins React + TypeScript strict and
is silent on styling; this plan adds no dependency, so there is nothing to justify.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** (after spec amendment — see below) |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces authorization attestation, ownership verification, the reserved-range denylist, and rate limits; every dispatch is attributable | **N/A** |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **N/A** |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **N/A** |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **N/A** |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | **N/A** |

**Design notes for failed or N/A gates**:

- **I — resolved by amending the spec, not by justifying a violation.** As originally written, this
  specification excluded implementation, so its entire output was documents and no user could
  exercise anything. That is a Gate I failure. Rather than record it in Complexity Tracking, the
  spec was amended (FR-016, FR-017) to include applying the system to the FR-008 screens. The gate
  now passes on its merits. Complexity Tracking is therefore empty, which is the correct outcome:
  the simpler alternative was not rejected, the requirement was met.

- **II, V, VII — N/A.** This phase dispatches no scans, runs no worker, and makes no model call.
  Per CR-Scanning, the *design-only* blueprints for target and scan screens must show where the
  authorization attestation and ownership-verification steps appear, so Spec 003 inherits a place
  to put them rather than inventing one. That is a layout obligation, not a control.

- **III — N/A with a standing obligation.** No table, no query, no endpoint. Per CR-Tenancy the
  design must reserve a consistent, always-present location for the current organization and
  project; the workspace shell defines it once so every later screen inherits it.

- **IV — PASS, not N/A.** No auth, authorization, or tenancy code is touched, so the test-first
  mandate does not bind. But the gate still applies in its coverage half: the frontend suite must
  stay green and coverage must not fall. Restyling touches the DOM that 194 tests query, so this
  plan treats "tests still pass without weakening an assertion" as an acceptance condition, and
  adds contrast tests that the current suite explicitly cannot perform.

- **VI — N/A.** No events, no logs, no metrics. The appearance preference is client-side only and
  is deliberately not audited: it is a display setting, not a security-relevant event, and writing
  it to the append-only log would dilute a trail whose value is that everything in it matters.

**Post-Phase-1 re-check**: see [Constitution Re-Check](#constitution-re-check-post-design) below.

## Project Structure

### Documentation (this feature)

```text
specs/002-ui-design-foundation/
├── plan.md              # This file
├── spec.md              # Amended 2026-08-01 (FR-016, FR-017)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output — design entities, not database entities
├── quickstart.md        # Phase 1 output — how to review and validate the design
├── contracts/
│   ├── design-tokens.md #   the token contract the app and prototype share
│   └── component-states.md  # required states per component pattern
├── design/              # Phase 1 output — the runnable handoff
│   ├── tokens.css       #   single source of truth, copied verbatim into the app
│   ├── prototype.css    #   component styles for the prototype
│   ├── index.html       #   contact sheet linking every screen
│   ├── 01-sign-in.html … 09-security-activity.html      # FR-008, current screens
│   ├── 20-targets.html … 23-reports.html                # FR-009, design-only
│   └── visual-language.md   # one-page identity summary + anti-patterns
├── checklists/
│   └── requirements.md  # existing, 16/16
└── tasks.md             # Phase 2 output (/speckit-tasks — NOT created here)
```

### Source Code (repository root)

```text
frontend/
├── src/
│   ├── styles/                 # NEW — the token layer and global reset
│   │   ├── tokens.css          #   copied from specs/002-*/design/tokens.css
│   │   └── global.css          #   reset, base element styles, focus-visible
│   ├── components/             # existing; primitives added here
│   │   ├── Button.module.css   #   NEW — one .module.css per primitive
│   │   ├── Field.module.css
│   │   ├── Table.module.css
│   │   ├── StatusPill.module.css
│   │   └── EmptyState.tsx      #   existing, restyled
│   ├── pages/                  # existing 9 screens, restyled — no logic change
│   ├── services/
│   │   └── appearance.ts       #   NEW — light/dark/system, persisted (FR-017)
│   └── main.tsx                #   imports the token layer once
└── tests/
    ├── a11y.test.tsx           # existing, extended
    └── contrast.test.ts        # NEW — computed WCAG ratios over token pairs
```

**Structure Decision**: The existing `frontend/` tree is kept as-is; this phase adds one
`src/styles/` directory and colocated `*.module.css` files beside the components they style. No
backend path is touched. `design/` lives under the spec rather than in `frontend/` because it is a
review artifact with a different lifecycle from shipped code — but `tokens.css` is shared by copy
with a test asserting the two stay identical, so the handoff cannot silently drift from what runs.

## Phase Breakdown

Sequenced so each phase is reviewable before the next depends on it.

| Phase | Output | Gate to proceed |
|---|---|---|
| **A — Design handoff** | `design/` prototype, `tokens.css`, visual-language summary, component inventory, 9 current screens + 4 blueprints in both appearances | You review the contact sheet in a browser and approve the identity |
| **B — Token layer + primitives** | `src/styles/`, `appearance.ts`, primitive `*.module.css`, contrast test | Contrast test passes; existing suites green |
| **C — Restyle FR-008 screens** | The 9 screens using the primitives | 194 frontend + 603 backend tests green, no assertion weakened; a11y suite extended and passing |

Phase A produces nothing users can exercise, which is why it is a phase and not the deliverable.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

None. The single gate concern (Principle I) was resolved by amending the specification rather than
justifying an exception, so there is no violation to record.

## Constitution Re-Check (post-design)

Re-evaluated after Phase 1 artifacts were written; see `research.md` for the decisions behind each.

| # | Gate | Status | Note |
|---|------|--------|------|
| I | Independently deliverable increment | **PASS** | Phase C leaves the product visibly styled and exercisable; nothing waits on Spec 003 |
| III | Tenant isolation | **N/A** | Workspace shell reserves a fixed org/project slot (`contracts/component-states.md`) |
| IV | Test discipline | **PASS** | Contrast test added; no assertion weakened; coverage cannot fall since no `src/` logic is added |
| VI | Observability | **N/A** | Appearance preference deliberately unaudited — a display setting is not a security event |

No new deviation from the mandated stack was introduced by the Phase 1 design: still zero added
dependencies.
