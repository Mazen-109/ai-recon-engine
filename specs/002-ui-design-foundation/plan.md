# Implementation Plan: UI Design Foundation

**Branch**: `002-ui-design-foundation` | **Date**: 2026-08-03 (re-planned) | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-ui-design-foundation/spec.md`, as amended
2026-08-03, and the confirmed design direction in [design/design-brief.md](./design/design-brief.md)

## Summary

Give the product a visual language and apply it to the nine screens that exist today.

This is the **second** plan for this specification. The first was executed as far as its
foundational phase and abandoned; `spec.md`'s 2026-08-03 amendment records why in full, and the
one-line version is that the visual direction was derived from a requirements document rather than
chosen, so the result satisfied every requirement and still looked unstyled. The requirements were
never the problem, so they are almost entirely unchanged. What changed is that there is now a
**committed direction** — the specimen world, derived through the impeccable new-work flow and
selected by the product owner against dealt alternatives — and it is written down precisely enough
that an implementer cannot quietly revert to the category default.

> **The direction was reversed 2026-08-04**, after Phase 4 shipped: *specimen* became *operator
> tooling* (`design/design-brief.md` §3, §7 decision 5). This plan's phases, gates and sequencing
> are unaffected and are left as written — what changed is the visual direction they were executing,
> not the shape of the execution. The reversal cost one token file and nine stylesheets, which is
> the token contract in §"Compatibility" doing exactly what it was designed to do.

Two structural changes follow from that amendment.

**The deliverable is app-first.** The previous plan built nine static HTML screens under `design/`
*and* the same nine screens in React. The static copies are gone. The running application is the
reviewable artifact, and the handoff is carried by a single **dev-only styleguide route** built
from the real components — which cannot drift from the product, because it *is* the product's
component library rendering itself. The four FR-009 design-only blueprints live as clearly labelled
sections on that same route, which also makes them a live proof of FR-009's actual claim: that a
future screen can be assembled from this system without inventing anything.

**Two client-only preferences instead of one.** FR-017 (appearance) is joined by FR-018 (density),
the product expression of the chosen direction's defining interaction. Both are one persistence
mechanism, one root attribute each, and zero React re-renders — they resolve entirely in CSS.

The approach remains token-first, and one thing about it is now load-bearing rather than tidy: the
token layer is the only place a colour exists, so the accent hue — the single decision the product
owner deferred — is a value change in one file at any point up to the Phase C gate.

## Technical Context

**Language/Version**: TypeScript strict (frontend) — per constitution. No backend change.

**Primary Dependencies**: React 18.3.1, React Router 7.18.2, Vite 6.4.3 — all existing. **No new
runtime or build dependency is added.** CSS Modules and CSS custom properties are native to Vite.

**New asset (not a dependency)**: `Recursive` variable font, self-hosted as one subsetted `woff2`
under `frontend/public/fonts/`. This is a repository asset, not an npm package: it adds nothing to
`package.json`, nothing to the lockfile, and nothing to the CI vulnerability scan's input. The
constitution's mandated-stack table is silent on typography, so this is not a stack deviation and
needs no Complexity Tracking entry. It does add a payload and a failure mode, both budgeted below.

**Storage**: Two client-only preferences in `localStorage` — `recon.appearance` and
`recon.density`. Non-tenant, no PII, never sent to the server, never audited. No database change,
no migration, no new table.

**Testing**: Vitest + Testing Library + axe-core (existing); a rebuilt computed-contrast check over
the token pairs, now covering both appearances **and** both densities where density changes a
foreground/background relationship. Backend suite untouched and must stay green.

**Target Platform**: Evergreen browsers. The styleguide route runs under `npm run dev`.

**Performance Goals**: No measurable regression in build time or bundle size beyond the stylesheet
and the font. Explicit budgets: token layer < 10 KB uncompressed; font file ≤ 100 KB subsetted,
loaded with `font-display: swap`; **no runtime style computation** — appearance and density switch
by root attribute, and the density axis drives CSS custom properties only, never per-row JavaScript.

**Constraints**: Presentation-only. No change to validation, authorization, routing paths, route
guards, redirects, request or response contracts, or empty-state meaning. Existing frontend and
backend suites stay green with **no assertion weakened**; markup changes adapt a test only where a
selector genuinely moved.

**Scale/Scope**: 9 current screens (FR-008), 4 future blueprints (FR-009), ~15 component patterns
(FR-006), 2 appearances × 2 densities, 3 breakpoints.

**Deviations from the mandated stack**: none.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Gate | Status |
|---|------|--------|
| I | Feature is a single, independently deliverable increment; no work belongs to a later spec; no unversioned breaking change | **PASS** |
| II | **(NON-NEGOTIABLE)** Any target/scan path enforces authorization attestation, ownership verification, the reserved-range denylist, and rate limits; every dispatch is attributable | **N/A** |
| III | Every new tenant-owned table has non-nullable `organization_id` + RLS; all access is tenant-scoped; every endpoint authorizes on (actor, org, resource) | **N/A** |
| IV | **(NON-NEGOTIABLE for auth/authz/tenancy)** Test-first tasks precede implementation for auth, authorization, tenant scoping, and attestation; contract/integration/state tests planned; coverage stays ≥80% | **PASS** |
| V | No scan tooling runs in the API process; jobs are idempotent; workers are sandboxed; tool output is parsed into validated models | **N/A** |
| VI | Structured logs carry request/org/user/scan IDs; no secrets logged; correlation ID propagates; security-relevant events hit the append-only audit log; operating metrics ship with the feature | **N/A** |
| VII | AI output cites persisted evidence; AI never solely decides severity/status/existence; token and cost budgets bounded; prompts versioned; `stop_reason` refusal handled as a degraded path | **N/A** |

**Design notes for failed or N/A gates**:

- **I — PASS.** The phase ends with a visibly designed, exercisable application. Nothing waits on
  Spec 003. The token names are a published contract; this plan **replaces their values, not their
  names**, which is the compatible direction of change (`contracts/design-tokens.md`,
  Compatibility). Where the specimen world genuinely needs a name that does not exist — the density
  scale, the rule weights — tokens are **added**, which is also compatible. No token is renamed or
  removed.

- **II, V, VII — N/A.** No scan is dispatched, no worker runs, no model is called. Per CR-Scanning,
  the design-only target and scan blueprints must show where the authorization attestation and
  ownership-verification steps appear, so Spec 003 inherits a designed place for them rather than
  inventing one. That is a layout obligation, not a control.

- **III — N/A with a standing obligation.** No table, no query, no endpoint. Per CR-Tenancy the
  design reserves a consistent, always-present location for the current organization and project.
  The chosen direction has a native form for it — the specimen's live readout strip — which means
  the obligation is met by a designed element rather than by a slot left blank.

- **IV — PASS, not N/A.** No auth, authorization, or tenancy code is touched, so the test-first
  mandate does not bind. The gate still applies in its coverage half, and this plan adds two pieces
  of real logic — the preference service and the pre-paint script — which get tests written first.
  Restyling touches the DOM that the existing suite queries, so "tests still pass without weakening
  an assertion" is an acceptance condition, not an aspiration.

- **VI — N/A.** No events, no logs, no metrics. Appearance and density are display settings;
  auditing them would dilute a trail whose entire value is that everything in it matters.

**Post-Phase-1 re-check**: see [Constitution Re-Check](#constitution-re-check-post-design).

## Project Structure

### Documentation (this feature)

```text
specs/002-ui-design-foundation/
├── plan.md                  # This file (re-planned 2026-08-03)
├── spec.md                  # Amended 2026-08-01 (FR-016/017), 2026-08-03 (FR-004, FR-018)
├── research.md              # Phase 0 output — rewritten for this direction
├── data-model.md            # Phase 1 output — design entities, not database entities
├── quickstart.md            # Phase 1 output — how to review and validate
├── contracts/
│   ├── design-tokens.md     #   token names and roles — extended, none renamed
│   └── component-states.md  #   required states per pattern — extended
├── design/
│   ├── design-brief.md      #   THE DIRECTION. Confirmed 2026-08-03. Binding.
│   ├── visual-language.md   #   one-page identity summary + anti-patterns
│   ├── component-inventory.md   # reproduction reference for a second designer
│   └── handoff-note.md      #   ready / design-only / decisions taken
└── checklists/
    └── requirements.md
```

**Deleted from the previous execution**: `design/tokens.css` and `design/prototype.css` (the
prototype copy of the app's stylesheets — the drift risk this plan removes), and the nine
`design/NN-*.html` screens the previous plan called for and which are no longer built.

### Source Code (repository root)

```text
frontend/
├── public/fonts/               # NEW — the subsetted Recursive woff2
├── index.html                  #   + pre-paint preference script (FR-017/018)
├── src/
│   ├── styles/                 # NEW
│   │   ├── tokens.css          #   the only place a colour or a scale value exists
│   │   └── global.css          #   reset, base elements, focus ring, font-face
│   ├── components/             # primitives, each with a colocated *.module.css
│   │   ├── Button · Field · Table · StatusPill · Notice · Tabs · Filter
│   │   ├── Skeleton · Readout · WorkspaceShell · InstrumentPanel · Wordmark
│   │   ├── EmptyState.tsx      #   existing, restyled — empty vs unavailable stay distinct
│   │   └── ConfirmDelete.tsx   #   existing, restyled — typed-name gate preserved exactly
│   ├── pages/
│   │   ├── (the 9 existing screens, restyled — no logic change)
│   │   └── styleguide/         # NEW — dev-only route, see below
│   ├── services/
│   │   └── preferences.ts      #   NEW — appearance + density, one mechanism
│   └── main.tsx                #   imports the token layer once
└── tests/
    ├── a11y.test.tsx           # existing, extended to both appearances × both densities
    ├── contrast.test.ts        # rebuilt — computed WCAG ratios over token pairs
    └── preferences.test.ts     # NEW — written first
```

**Structure Decision — the styleguide is a dev-only route, not a static file.** The previous plan's
static HTML duplicated the app and could drift from it; the fix is not a better copy but no copy.
`/_styleguide` mounts only under `import.meta.env.DEV`, renders every FR-006 pattern in every state
from `contracts/component-states.md`, in both appearances and both densities, and carries the four
FR-009 blueprints as labelled design-only sections. It ships in no production bundle, changes no
existing path, guard, or redirect, and is assembled from the same components the product uses — so
a pattern that looks right there is right, and one that is missing a state is visibly missing it.

## Phase Breakdown

Sequenced so each phase is reviewable before the next depends on it. **The gate is what makes the
phase real** — a phase whose gate has not been met does not unblock the next one.

| Phase | Output | Gate to proceed |
|---|---|---|
| **A — Clear the ground** | The previous execution's 18-file frontend footprint reverted to `258a6a1`; a re-measured green baseline; the font asset installed and subsetted | Existing suites green at the restored tree; the recorded test count is the number the Phase F gate is measured against |
| **B — Token layer** | `tokens.css`, `global.css`, rebuilt `contrast.test.ts` | Contrast test passes in both appearances × both densities, and **fails** against any one-sided or unmeasured token |
| **C — Primitives + styleguide** | Every FR-006 pattern with every required state; `/_styleguide` rendering them all | **You review `/_styleguide` and choose the accent hue.** ✅ Met 2026-08-03: **deep indigo** chosen over the working violet-indigo, from rendered candidates with computed contrast (research.md R11) |
| **D — Preferences** | `preferences.ts` (test-first), the pre-paint script, the instrument panel | No white flash on a dark-preferring reload; explicit choice beats the system preference in **both** directions; corrupt stored values fall back without throwing |
| **E — The nine screens** | FR-008 screens restyled behind the workspace shell | Frontend and backend suites green with **no assertion weakened**; `git diff` over `tests/` reviewed separately from the styling diff |
| **F — Handoff + verification** | Blueprints, visual-language summary, component inventory, handoff note, `DESIGN.md` | Full quickstart run; budgets verified; `DESIGN.md` written **from the built system**, not from intention |

Phase A produces nothing a user can exercise, which is why it is a phase and not a deliverable. It
exists because starting the new direction on top of the old one's stylesheets is how the old
direction survives in fragments.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

None. The one item that looks like a stack deviation — the self-hosted font — is not one: the
constitution's mandated-stack table binds backend, database, queue, frontend framework, recon
tooling, AI provider, and packaging, and is silent on typography. It adds no package, so the
"dependencies pinned via lockfile" constraint is not engaged either. It is budgeted as a payload
and carries a stated fallback rather than being justified as an exception.

## Constitution Re-Check (post-design)

Re-evaluated after the Phase 1 artifacts were written; see `research.md` for the decisions behind
each.

| # | Gate | Status | Note |
|---|------|--------|------|
| I | Independently deliverable increment | **PASS** | Phase E leaves the product visibly designed and exercisable; token names extended, never renamed |
| III | Tenant isolation | **N/A** | The shell's readout strip is a designed, always-present home for organization and project |
| IV | Test discipline | **PASS** | `preferences.ts` is test-first; contrast is computed rather than asserted; no assertion weakened; coverage cannot fall — the only added `src/` logic is the tested service |
| VI | Observability | **N/A** | Both preferences deliberately unaudited; a display setting is not a security event |

No new deviation from the mandated stack was introduced by the Phase 1 design: still zero added npm
dependencies.
