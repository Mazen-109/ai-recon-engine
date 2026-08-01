# Tasks: UI Design Foundation

**Input**: Design documents from `/specs/002-ui-design-foundation/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/ (design-tokens.md, component-states.md), quickstart.md

**Tests**: Risk-tiered per Constitution Principle IV. For this feature the tiers resolve as
follows:

- **Test-first (NON-NEGOTIABLE)**: authentication, authorization, tenant scoping, attestation —
  **N/A**. This phase adds no auth, authz, tenancy, or scan code (plan.md Constitution Check,
  gates II–VII). No test-first obligation binds.
- **Explicitly called for by plan.md**: a computed-contrast check over the token pairs
  (`frontend/tests/contrast.test.ts`), including the byte-equality drift guard between the spec
  and app copies of `tokens.css`. Included.
- **Required where logic is non-trivial (Principle IV)**: `frontend/src/services/appearance.ts`
  is the only new logic in the feature (validated read, corrupt-value fallback, live system
  tracking — data-model.md §5). One unit test task is included for it. No other component gets a
  blanket test task — the rest of the work is presentation over markup the existing 194 frontend
  tests already query.
- **Existing suites**: 194 frontend + 603 backend tests must stay green with **no assertion
  weakened** (plan.md Constraints). Where restyling genuinely moves an element, the existing test
  is adapted — never relaxed (research.md R9). The a11y suite is extended per the plan's Phase C
  gate.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- Web app: `frontend/src/`, `frontend/tests/` (no backend path is touched)
- Design handoff (review artifact, not shipped code): `specs/002-ui-design-foundation/design/` —
  all files under it are NEW in this feature
- The app currently has **no CSS**: `frontend/src/styles/` and every `*.module.css` are NEW

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Directory scaffolding and the green-baseline record the "no assertion weakened" gate is measured against

- [x] T001 Create the new directory structure per plan.md: `specs/002-ui-design-foundation/design/` and `frontend/src/styles/`
- [x] T002 [P] Record the pre-change test baseline: run `npm run test:coverage` in `frontend/` (expect 194 passing) and `.venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80` in `backend/` (expect 603 passing); note both counts as the reference for the Phase 6 gate

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The token layer, its verification, and the shared pattern vocabulary — everything every user story is written in

**⚠️ CRITICAL**: No user story work can begin until this phase is complete. Every screen design (US1), the appearance behaviour (US2), and every future blueprint (US3) all consume these tokens and patterns.

- [x] T003 Author the complete design token layer in `specs/002-ui-design-foundation/design/tokens.css` (NEW): every token named in `contracts/design-tokens.md` (surfaces, text, borders, actions, status, space/size/radius, typography, elevation) with deliberately chosen light AND dark values — mineral palette per FR-004 (deep ink/navy structural anchor, warm clay intentional-action accent, muted teal verified state, neutral surfaces), role-named only, spacing from the 4px base scale, dark values supplied per the appearance contract (`:root`, `@media (prefers-color-scheme: dark)` with `:root:not([data-appearance="light"])`, and `:root[data-appearance="dark"|"light"]` so an explicit choice wins in both directions)
- [x] T004 [P] Copy `specs/002-ui-design-foundation/design/tokens.css` verbatim into the app as `frontend/src/styles/tokens.css` (NEW) — byte-identical; the drift test in T007 enforces this (research.md R5)
- [x] T005 [P] Create `frontend/src/styles/global.css` (NEW): minimal reset, base element styles (body, headings, links, form elements) referencing tokens only, the universal `focus-visible` ring using `--border-focus` (never `outline: none` without replacement — `contracts/component-states.md`), and a style for the existing `app-loading` class in `frontend/src/App.tsx`
- [x] T006 Import `frontend/src/styles/tokens.css` and `frontend/src/styles/global.css` once, in that order, in `frontend/src/main.tsx`
- [x] T007 Create `frontend/tests/contrast.test.ts` (NEW): parse `frontend/src/styles/tokens.css`, compute WCAG 2.1 relative-luminance ratios for every declared foreground/background token pair (including the contrast floors tabulated in `contracts/design-tokens.md` — ≥4.5:1 body text, ≥3:1 large text and UI boundaries, `--border-focus` ≥3:1 against both adjacent surfaces) in BOTH appearances; fail by name on any one-sided token (defined in one appearance only); and assert `design/tokens.css` and `frontend/src/styles/tokens.css` are byte-identical (research.md R4, quickstart scenarios 6–7). Against unfinished token values this test must FAIL — it is the gate on T003
- [x] T008 Narrow the existing `contrastRuleIsUnmeasurable` test in `frontend/tests/a11y.test.tsx` per research.md R4: keep the assertion that axe's colour-contrast rule stays deliberately disabled under jsdom (with its documented reason), and point it at `frontend/tests/contrast.test.ts` as the check that now covers contrast. Do not delete the test; do not touch any other assertion in the file
- [x] T009 [P] Create `specs/002-ui-design-foundation/design/prototype.css` (NEW): the component pattern styles for the review prototype, covering the full FR-006 inventory (navigation shell, project context, page heading, form field, buttons primary/secondary/destructive, table, filter, tab, status pill, notice, empty state, unavailable panel, destructive confirmation, loading state, error state) with every required state from `contracts/component-states.md` — explicit `focus-visible` on every interactive pattern, glyph + text label on every status, skeletons that preserve layout, empty state and unavailable panel visibly distinct (FR-011), tables collapsing to stacked cards below the 640px breakpoint (R8). Token references only — no literal colours (the contract's lint/grep rule)

**Checkpoint**: Token layer lands in the app, contrast test passes in both appearances, existing suites still green — user story implementation can now begin

---

## Phase 3: User Story 1 - Recognize a trustworthy security workspace (Priority: P1) 🎯 MVP

**Goal**: Establish the product's visual identity — calm, precise, evidence-led, free of AI/chatbot/neon-hacker/terminal motifs — and apply it to all nine existing screens, so signed-out and signed-in pages are recognisably one professional security SaaS workspace with navigation, project context, and account controls distinguishable at a glance (FR-001, FR-002, FR-007, FR-008, FR-016).

**Independent Test**: Open `specs/002-ui-design-foundation/design/index.html` and the running app; present the sign-in/registration screens and the signed-in workspace to five intended users — at least four identify a professional security/SaaS workspace and none describe an AI assistant, chatbot, or terminal-themed tool (SC-001). Self-checkable proxies: quickstart scenarios 1, 3, 4 and 11 pass; a reviewer locates current project, primary action, navigation, and account control on each signed-in screen within 10 seconds (SC-002).

### Tests for User Story 1

> No new test is called for by spec.md or plan.md for this story — the work is presentation over markup the existing 194 frontend tests already query. T036 is the controlled adaptation task for those existing tests, bounded by the "no assertion weakened" rule.

### Implementation for User Story 1

- [ ] T010 [US1] Write the one-page visual-language summary in `specs/002-ui-design-foundation/design/visual-language.md` (NEW): product personality (calm, precise, evidence-led), the explicit anti-patterns (AI-assistant, chatbot, generative-art, neon-hacker, terminal-emulator, crypto-dashboard motifs — FR-002), light/dark palette roles, and the concise rationale linking each major visual decision to user trust, readability, evidence-first work, or long-session comfort (FR-001, FR-015)
- [ ] T011 [P] [US1] Create `specs/002-ui-design-foundation/design/01-sign-in.html` (NEW): high-fidelity sign-in screen rendering both appearances at desktop and mobile widths — primary action, recovery route, and form states clear; no AI, robot, sparkle, or terminal imagery (US1 scenario 1)
- [ ] T012 [P] [US1] Create `specs/002-ui-design-foundation/design/02-register.html` (NEW): registration screen in both appearances at desktop and mobile, composed from the prototype patterns
- [ ] T013 [P] [US1] Create `specs/002-ui-design-foundation/design/03-confirm-email.html` (NEW): confirmation screen in both appearances at desktop and mobile
- [ ] T014 [P] [US1] Create `specs/002-ui-design-foundation/design/04-reset-password.html` (NEW): password-reset screen in both appearances at desktop and mobile
- [ ] T015 [P] [US1] Create `specs/002-ui-design-foundation/design/05-dashboard.html` (NEW): dashboard in both appearances at desktop and mobile — navigation shell with the fixed organization/project slot (CR-Tenancy), the first-run empty state and the unavailable panels visibly distinct with no zero or count on unavailable (FR-011), and evidence-first content priority per FR-010 (no decorative charts displacing source/asset/status/time/next-action)
- [ ] T016 [P] [US1] Create `specs/002-ui-design-foundation/design/06-projects.html` (NEW): projects list in both appearances at desktop and mobile — table collapsing to stacked cards below 640px with field priority preserved (FR-010, FR-012)
- [ ] T017 [P] [US1] Create `specs/002-ui-design-foundation/design/07-settings.html` (NEW): settings screen in both appearances at desktop and mobile — profile and password forms using the field and button patterns
- [ ] T018 [P] [US1] Create `specs/002-ui-design-foundation/design/08-active-sessions.html` (NEW): active-sessions screen in both appearances at desktop and mobile — session list with revoke as a destructive-pattern action
- [ ] T019 [P] [US1] Create `specs/002-ui-design-foundation/design/09-security-activity.html` (NEW): security-activity screen in both appearances at desktop and mobile — activity list distinguishing user-visible events from internal forensic detail (CR-Audit note in spec.md)
- [ ] T020 [US1] Create the contact sheet `specs/002-ui-design-foundation/design/index.html` (NEW) linking all nine current screens (T011–T019) with an appearance toggle, so the whole handoff is reviewable in a browser with no server (quickstart Phase A)
- [x] T021 [P] [US1] Create the Button primitive in `frontend/src/components/Button.tsx` (NEW) with `frontend/src/components/Button.module.css` (NEW): renders a real `<button>` so existing `getByRole('button')` queries keep matching; primary, secondary, and destructive variants; encapsulates the default, hover, focus-visible, pressed, disabled, and loading states per `contracts/component-states.md`, consuming tokens only
- [x] T022 [P] [US1] Create the Field primitive in `frontend/src/components/Field.tsx` (NEW) with `frontend/src/components/Field.module.css` (NEW): renders a real `<label for>` + `<input>` pairing (never a placeholder standing in for the label) so `getByLabelText` queries keep matching; hint and error slots with `aria-describedby` association and `role="alert"` announcement; error state carries icon + text, never a red border alone; disabled still meets 3:1 on its boundary — per `contracts/component-states.md`
- [ ] T023 [P] [US1] Create the Table primitive in `frontend/src/components/Table.tsx` (NEW) with `frontend/src/components/Table.module.css` (NEW): the data-collection pattern — full table at desktop, stacked cards below the 640px breakpoint with headers still associated to values in card form, no horizontal page scroll (FR-012, R8); row states (default, hover, focus-visible, selected, loading) per `contracts/component-states.md`; long domains/IPs wrap or truncate visibly; field priority (source, asset/target, status, time, next action) survives the collapse (FR-010)
- [ ] T024 [P] [US1] Create the StatusPill primitive in `frontend/src/components/StatusPill.tsx` (NEW) with `frontend/src/components/StatusPill.module.css` (NEW): glyph + text label always, colour as reinforcement only (R7, FR-005) — verified, pending, warning, danger, neutral, and the distinct unavailable treatment; readable in greyscale, print, or a screenshot pasted into a ticket
- [ ] T025 [P] [US1] Create the signed-in workspace shell in `frontend/src/components/WorkspaceShell.tsx` (NEW) with `frontend/src/components/WorkspaceShell.module.css` (NEW): global navigation, the fixed organization/project slot reserved per CR-Tenancy (populated only from data pages already fetch — `currentUserSchema` in `frontend/src/lib/schemas.ts` carries `organization`; no new endpoints), and account access built on the Button primitive (T021), discoverable without clutter (FR-007); wrap the existing protected routes in `frontend/src/routes.tsx` with this shell without changing any path, guard, or redirect
- [ ] T026 [P] [US1] Restyle `frontend/src/components/EmptyState.tsx` with a NEW `frontend/src/components/EmptyState.module.css`: `FirstRunEmptyState` and `UnavailableCapability` must be visually distinct (FR-011) — preserve `data-testid`, `aria-labelledby`, the no-count rule, and all rendered copy exactly
- [ ] T027 [P] [US1] Restyle `frontend/src/components/ConfirmDelete.tsx`: the typed-name control adopts the Field primitive (T022), the cancel/confirm actions adopt the Button primitive (T021, destructive variant), and a NEW `frontend/src/components/ConfirmDelete.module.css` carries the overlay + scrim tokens — preserve the typed-name gating, the confirm button's disabled-until-match tab-order behaviour, and `role="alert"` error exactly (asserted by `frontend/tests/a11y.test.tsx`)
- [x] T028 [P] [US1] Restyle `frontend/src/pages/auth/SignIn.tsx`: the form controls adopt the Field and Button primitives (T022, T021), which render the same `<label>`/`<input>`/`<button>` elements — no logic change; existing `getByRole`/`getByLabelText` queries must keep matching
- [x] T029 [P] [US1] Restyle `frontend/src/pages/auth/Register.tsx`: form controls adopt the Field and Button primitives (T022, T021); the password-rules list keeps its `data-met` hooks and `aria-live` behaviour — presentation only
- [ ] T030 [P] [US1] Restyle `frontend/src/pages/auth/ConfirmEmail.tsx`: the resend form's controls adopt the Field and Button primitives (T022, T021) — presentation only
- [ ] T031 [P] [US1] Restyle `frontend/src/pages/auth/ResetPassword.tsx`: form controls adopt the Field and Button primitives (T022, T021); the reset-rules list keeps its `data-met` hooks and `aria-live` behaviour — presentation only
- [ ] T032 [P] [US1] Restyle `frontend/src/pages/Dashboard.tsx`: shell composition; the empty state and unavailable panels use the restyled `EmptyState` components (T026); the recent-activity collection adopts the Table primitive's row/card pattern (T023) and its outcome indicators adopt the StatusPill primitive (T024) — preserve the no-zero rule `frontend/tests/dashboard.test.tsx` asserts
- [ ] T033 [P] [US1] Restyle `frontend/src/pages/projects/Projects.tsx`: the create/rename forms adopt the Field and Button primitives (T022, T021); the project collection adopts the Table primitive's row/card pattern (T023) keeping its `data-status` hooks; project status adopts the StatusPill primitive (T024); archive/delete actions use the Button primitive with the delete confirmation via the restyled `ConfirmDelete` (T027) — presentation only
- [ ] T034 [P] [US1] Restyle `frontend/src/pages/settings/Settings.tsx`: the profile and password forms adopt the Field and Button primitives (T022, T021), including the draft-preservation notice and the sessions-warning copy — presentation only
- [ ] T035 [P] [US1] Restyle `frontend/src/pages/settings/Sessions.tsx`: both the active-sessions and the security-activity sections (FR-008's eighth and ninth screens) — the session and activity collections adopt the Table primitive's row/card pattern (T023) keeping their `data-current`/`data-outcome` hooks, the revoke action uses the Button primitive (T021, destructive variant), and outcome indicators adopt the StatusPill primitive (T024) — presentation only
- [ ] T036 [US1] Adapt existing frontend tests in `frontend/tests/` ONLY where a selector genuinely moved during T028–T035: each edit must keep asserting the same behaviour at the same strength — no weakened assertion, no skipped test, no loosened expectation (research.md R9). A page whose queries still match gets zero edits; that is the expected outcome for most pages

**Checkpoint**: All nine FR-008 screens are designed in the prototype and styled in the app; quickstart scenarios 1, 3, 4 and 11 pass; User Story 1 is fully functional and testable independently

---

## Phase 4: User Story 2 - Work comfortably in either appearance (Priority: P1)

**Goal**: The user can choose light, dark, or system appearance; the choice persists across reloads, applies before first paint, and both appearances preserve hierarchy, status meaning, action prominence, and visible focus (FR-003, FR-005, FR-017; SC-004).

**Independent Test**: Compare the same core screen in light and dark at desktop and mobile widths — actions, text hierarchy, status labels, and navigation remain legible and recognisably one product (spec independent test). Then quickstart scenario 8: choose dark and reload (persists, no white flash); choose light on a dark-mode OS and reload (explicit choice wins); set system and change the OS appearance (tracks live); corrupt the stored value (falls back to system without throwing).

### Tests for User Story 2

> T037 covers the only new logic in the feature (Principle IV: non-trivial logic gets a unit test). Write it FIRST and watch it fail before T038. T041 extends the existing a11y suite per the plan's Phase C gate.

- [ ] T037 [US2] Write failing unit tests for the appearance service in `frontend/tests/appearance.test.ts` (NEW): `light`/`dark`/`system` round-trip through `localStorage` key `recon.appearance`; default is `system`; an unrecognised or corrupt stored value falls back to `system` without throwing (data-model.md §5); an explicit choice wins over `prefers-color-scheme` in BOTH directions; `system` subscribes to OS change events while `light`/`dark` do not
- [ ] T038 [US2] Implement `frontend/src/services/appearance.ts` (NEW) to make T037 pass: validated read of the stored preference, `data-appearance` attribute applied to the root element, live `prefers-color-scheme` subscription active only in `system` mode. Client-only — never sent to the server, never audited (research.md R3)
- [ ] T039 [US2] Add the pre-paint inline script to `frontend/index.html` (research.md R3): a tiny script in `<head>` that reads and validates `recon.appearance` and sets `data-appearance` on the root element BEFORE first paint, so a dark-preferring user never sees a white flash. This is the one part of the appearance flow that must not wait for React
- [ ] T040 [US2] Add the appearance control (light / dark / system) to the signed-in shell in `frontend/src/components/WorkspaceShell.tsx`, wired to `frontend/src/services/appearance.ts` and reachable from every signed-in screen (FR-007, FR-017). Integration point: the shell is created in T025 — if US2 lands first, mount the control from `frontend/src/App.tsx` instead and move it when the shell arrives
- [ ] T041 [US2] Extend `frontend/tests/a11y.test.tsx`: re-run the axe pass, keyboard-traversal, and accessible-name assertions with `data-appearance` set to `light` and to `dark` on each screen, and assert every focusable pattern has a `focus-visible` style defined via `--border-focus` in both appearances (contracts/component-states.md — focus is never inherited, never removed). All pre-existing assertions — including the delete-dialog tab order and `role="alert"` announcements — stay intact

**Checkpoint**: Appearance choice persists and applies pre-paint; both appearances pass the extended a11y suite and the contrast gate; User Stories 1 AND 2 both work independently

---

## Phase 5: User Story 3 - Extend the interface without visual drift (Priority: P2)

**Goal**: A second designer or engineer can create future screens (targets, scans, findings, reports) from one documented visual system — reusing navigation, project context, tables, empty states, filters, status, forms, confirmations, and feedback patterns — without inventing new colours, spacing rules, or interaction patterns (FR-009, FR-011, FR-013; SC-005).

**Independent Test**: Using only `contracts/design-tokens.md`, `contracts/component-states.md`, and `specs/002-ui-design-foundation/design/component-inventory.md`, sketch a target-list screen and a finding-detail screen with no unresolved question about palette, typography, spacing, navigation, component state, or responsive behaviour (quickstart scenario 12 — any unanswerable question is a defect in the handoff, to be recorded before Spec 003). Separately, scenario 5: each blueprint is labelled design-only in the rendered page and invents no data that reads as real security evidence.

### Tests for User Story 3

> None — spec.md and plan.md call for no test task for this story. Its verification is the quickstart design review (scenarios 5 and 12) plus the Foundational drift and contrast gates.

### Implementation for User Story 3

- [ ] T042 [P] [US3] Create `specs/002-ui-design-foundation/design/20-targets.html` (NEW): design-only blueprint for the targets screen — labelled DESIGN-ONLY in the rendered page itself; shows where the authorization attestation and ownership-verification steps will live (CR-Scanning obligation, plan.md); no vulnerability counts, CVE identifiers, severity totals, or scan results anywhere
- [ ] T043 [P] [US3] Create `specs/002-ui-design-foundation/design/21-scan-history.html` (NEW): design-only blueprint for scan history/detail — labelled in-page; empty and unavailable states visibly distinct (FR-011); no invented scan results
- [ ] T044 [P] [US3] Create `specs/002-ui-design-foundation/design/22-findings.html` (NEW): design-only blueprint for findings — labelled in-page; severity shown as glyph + text label with colour as reinforcement only (R7); no invented severities or identifiers
- [ ] T045 [P] [US3] Create `specs/002-ui-design-foundation/design/23-reports.html` (NEW): design-only blueprint for reports — labelled in-page; evidence-first content priority per FR-010
- [ ] T046 [US3] Add the four blueprint links (T042–T045) to the contact sheet `specs/002-ui-design-foundation/design/index.html`, grouped under a visible "Design-only — future capabilities" heading so no reviewer mistakes them for shipped screens
- [ ] T047 [US3] Write the component inventory and reproduction reference in `specs/002-ui-design-foundation/design/component-inventory.md` (NEW — plan.md's design/ listing is illustrative and names no file for handoff items 2 and 5): every FR-006 pattern with its states, tokens consumed, accessibility notes, and behaviour at all three breakpoints; plus the type hierarchy, spacing scale, elevation, iconography, visual-density, and empty-vs-unavailable rules another designer needs to reproduce screens without inventing visual rules (FR-013), including allowance for labels longer than English (localization edge case)
- [ ] T048 [US3] Write the handoff note in `specs/002-ui-design-foundation/design/handoff-note.md` (NEW — same illustrative-listing gap as T047): what is implemented and ready, what remains design-only (the four blueprints), and decisions requiring product-owner approval — the specific mineral hues (research.md "Open for product-owner approval")

**Checkpoint**: A future screen can be designed from the contracts and inventory alone; all user stories are now independently functional

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Whole-feature verification gates that span all stories

- [ ] T049 [P] Verify the performance and dependency budgets from plan.md: `specs/002-ui-design-foundation/design/tokens.css` under 10 KB uncompressed; frontend build time and bundle size show no regression beyond the stylesheet itself; no runtime style computation (appearance switches by attribute, not re-render); `frontend/package.json` unchanged — zero new runtime or build dependencies
- [ ] T050 [P] Run the full green-without-weakening gate: `npm run test:coverage` in `frontend/` (194 tests plus the new contrast and appearance tests green, ≥80% coverage on `src/` holding) and `.venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80` in `backend/` (603 green); then review `git diff --stat -- frontend/tests/` separately from the styling diff — every test change justified by an element genuinely moving, none weakened (R9, SC-006, quickstart scenario 9)
- [ ] T051 Run the complete `specs/002-ui-design-foundation/quickstart.md` validation end to end (scenarios 1–12, including the live walkthrough at desktop and mobile widths in both appearances) and record results against its Definition of Done; schedule the SC-001 five-user review, which cannot be self-certified

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on T001 (directories) - BLOCKS all user stories. T003 is the critical path: T004, T005, T009 all need its token names and values; T006 needs T004+T005; T007 needs T003+T004; T008 needs T007 to point at
- **User Stories (Phase 3+)**: All depend on Foundational phase completion
  - US1 and US2 are both P1; US3 is P2
  - User stories can then proceed in parallel (if staffed), with the integration points noted below
  - Or sequentially in priority order (US1 → US2 → US3)
- **Polish (Phase 6)**: Depends on all desired user stories being complete

### User Story Dependencies

- **User Story 1 (P1)**: Can start after Foundational (Phase 2) - No dependencies on other stories
- **User Story 2 (P1)**: Can start after Foundational (Phase 2) - Independently testable. ONE integration point: T040 mounts the appearance control in the shell US1 creates (T025); if US2 lands first, T040's fallback mounts it from `App.tsx` until the shell arrives
- **User Story 3 (P2)**: Can start after Foundational (Phase 2) - Independently testable (its test needs only the contracts and T047's inventory). ONE integration point: T046 adds links to the contact sheet US1 creates (T020)

### Within Each User Story

- The one test-first task (T037, appearance service) MUST fail before T038 implements it
- Prototype pages (T011–T019) before the contact sheet (T020)
- Primitive components (T021–T024) before the shell and component restyles that consume them (T025–T027), which precede the page restyles (T028–T035) — every page consumes the primitives rather than re-styling the same controls inline
- Test adaptation (T036) only after the page restyles settle, so moved selectors are final
- Story complete before moving to next priority

### Parallel Opportunities

- T002 runs alongside T001 in Setup
- T004, T005, T009 run in parallel once T003 lands (three different files)
- All nine prototype pages T011–T019 in parallel (different files, need only Foundational)
- Primitive components T021–T024 in parallel; shell + component restyles T025–T027 in parallel
- All eight page restyles T028–T035 in parallel (eight different files, primitives already complete)
- Blueprints T042–T045 in parallel (four different files)
- T049 and T050 run in parallel in Polish
- US1 and US2 (both P1) can proceed in parallel given the single noted integration point; US3 in parallel with both given T020

---

## Parallel Example: User Story 1

```bash
# Launch all nine prototype screen pages together (after Foundational):
Task: "Create specs/002-ui-design-foundation/design/01-sign-in.html"
Task: "Create specs/002-ui-design-foundation/design/02-register.html"
Task: "Create specs/002-ui-design-foundation/design/03-confirm-email.html"
Task: "Create specs/002-ui-design-foundation/design/04-reset-password.html"
Task: "Create specs/002-ui-design-foundation/design/05-dashboard.html"
Task: "Create specs/002-ui-design-foundation/design/06-projects.html"
Task: "Create specs/002-ui-design-foundation/design/07-settings.html"
Task: "Create specs/002-ui-design-foundation/design/08-active-sessions.html"
Task: "Create specs/002-ui-design-foundation/design/09-security-activity.html"

# Launch the four primitive components together (each creates its .tsx and .module.css):
Task: "Create the Button primitive in frontend/src/components/Button.tsx with Button.module.css"
Task: "Create the Field primitive in frontend/src/components/Field.tsx with Field.module.css"
Task: "Create the Table primitive in frontend/src/components/Table.tsx with Table.module.css"
Task: "Create the StatusPill primitive in frontend/src/components/StatusPill.tsx with StatusPill.module.css"

# Launch all eight page restyles together (after T021–T027):
Task: "Restyle frontend/src/pages/auth/SignIn.tsx"
Task: "Restyle frontend/src/pages/auth/Register.tsx"
Task: "Restyle frontend/src/pages/auth/ConfirmEmail.tsx"
Task: "Restyle frontend/src/pages/auth/ResetPassword.tsx"
Task: "Restyle frontend/src/pages/Dashboard.tsx"
Task: "Restyle frontend/src/pages/projects/Projects.tsx"
Task: "Restyle frontend/src/pages/settings/Settings.tsx"
Task: "Restyle frontend/src/pages/settings/Sessions.tsx"
```

## Parallel Example: User Story 2

```bash
# US2 is inherently sequential at its core (test-first: T037 fails → T038 implements →
# T039 pre-paints it), then one parallel pair at the end:
Task: "Add the appearance control to frontend/src/components/WorkspaceShell.tsx"
Task: "Extend frontend/tests/a11y.test.tsx for both appearances"
```

## Parallel Example: User Story 3

```bash
# Launch all four design-only blueprints together:
Task: "Create specs/002-ui-design-foundation/design/20-targets.html"
Task: "Create specs/002-ui-design-foundation/design/21-scan-history.html"
Task: "Create specs/002-ui-design-foundation/design/22-findings.html"
Task: "Create specs/002-ui-design-foundation/design/23-reports.html"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL - blocks all stories; the contrast gate must pass)
3. Complete Phase 3: User Story 1 — the identity exists, the prototype is reviewable in a browser, and all nine screens are styled in the app
4. **STOP and VALIDATE**: run quickstart scenarios 1, 3, 4, 9, 11; confirm the test diff shows no weakened assertion
5. Demo the contact sheet and the restyled app — this is the identity review gate plan.md puts between its Phases A and C

### Incremental Delivery

1. Complete Setup + Foundational → token layer verified, foundation ready
2. Add User Story 1 → identity designed and applied → Demo (MVP!)
3. Add User Story 2 → appearance choice persists, both appearances verified → Demo
4. Add User Story 3 → blueprints + inventory hand Spec 003 a complete system → Demo
5. Each story adds value without breaking previous stories — US2 changes no US1 markup, US3 adds no app code at all

### Parallel Team Strategy

With multiple developers:

1. Team completes Setup + Foundational together (T003 is the single long pole — pair on it)
2. Once Foundational is done:
   - Developer A: User Story 1 (prototype pages, then app restyle)
   - Developer B: User Story 2 (appearance service, pre-paint script, a11y extension)
   - Developer C: User Story 3 (blueprints, inventory, handoff note)
3. Integration points are exactly two: B's control mounts in A's shell (T040), C's links join A's contact sheet (T046)

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Each user story is independently completable and testable
- Verify the appearance-service test (T037) fails before implementing T038
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently
- Presentation-only discipline: no task changes validation rules, authorization, routing behaviour, request/response contracts, or empty-state meaning. Any test edit must be justified by an element genuinely moving — never by relaxing what is asserted
- Avoid: vague tasks, same file conflicts, cross-story dependencies that break independence
