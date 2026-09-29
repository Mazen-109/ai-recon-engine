# Tasks: UI Design Foundation

> **✅ Spec 002 is complete — 52 / 52 tasks, closed 2026-08-06.**
>
> The last task (T049) closed with the interactive review in `DESIGN-REVIEW.md`, which put eyes on
> the signed-in screens against a real session for the first time and found 16 issues; 11 were
> fixed. **SC-001, the five-user review, was carried out by the product owner** — the one criterion
> that could not be self-certified. All five open design decisions were ruled on the same day: the
> blue accent is final, the Projects hierarchy and mobile masthead stay as they are, and the delete
> confirmation was rebuilt as a true modal.
>
> One item is carried forward deliberately: the two stale labels (the styleguide's "Specimen"
> heading and the Account nav landing on a page titled "Settings") were not part of that ruling and
> remain the product owner's wording call.

**Input**: Design documents from `/specs/002-ui-design-foundation/`

**Prerequisites**: plan.md (re-planned 2026-08-03), spec.md (amended 2026-08-03), research.md,
data-model.md, contracts/, quickstart.md, and **design/design-brief.md — the confirmed direction,
which is binding**

**Regenerated 2026-08-03.** This replaces the 51-task breakdown of the first execution. That
execution reached its foundational phase and was abandoned; `spec.md`'s 2026-08-03 amendment records
why. Phase 1 below removes its output before anything new is built.

**Tests**: Risk-tiered per Constitution Principle IV.

- **Test-first (NON-NEGOTIABLE)**: authentication, authorization, tenant scoping, attestation —
  **N/A**. This phase adds no auth, authz, tenancy, or scan code.
- **Test-first because the logic is non-trivial (Principle IV)**: `frontend/src/services/preferences.ts`
  is the only new logic in the feature. T036 writes its tests and must fail before T037.
- **Explicitly called for by plan.md**: a computed-contrast check over the token pairs, and the
  mechanical direction checks from research.md R12.
- **Existing suites**: frontend + backend must stay green with **no assertion weakened**. The
  frontend reference count is **re-measured in T003**, not inherited from the previous execution.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to

## Path Conventions

- Web app: `frontend/src/`, `frontend/tests/` (no backend path is touched)
- Handoff prose: `specs/002-ui-design-foundation/design/`
- **There is no static prototype.** The app is the artifact; `/_styleguide` is the system view (R5)

---

## Phase 1: Setup — clear the ground (plan Phase A)

**Purpose**: Remove the abandoned execution, re-measure the baseline the final gate is judged
against, and install the one new asset.

**⚠️ Why this phase exists**: starting the new direction on top of the old one's stylesheets is how
the old direction survives in fragments. The first execution's token layer is not a starting point
to edit — its values encode a palette the product owner has replaced.

- [x] T001 Revert the previous execution's frontend footprint to its `258a6a1` state. **Delete** the 11 files it added: `frontend/src/components/Button.tsx`, `Button.module.css`, `Field.tsx`, `Field.module.css`, `Wordmark.tsx`, `Wordmark.module.css`, `frontend/src/pages/auth/AuthScreen.tsx`, `frontend/src/pages/auth/auth.module.css`, `frontend/src/styles/tokens.css`, `frontend/src/styles/global.css`, `frontend/tests/contrast.test.ts`. **Restore** the 7 it modified: `git checkout 258a6a1 -- frontend/src/main.tsx frontend/src/pages/auth/ConfirmEmail.tsx frontend/src/pages/auth/Register.tsx frontend/src/pages/auth/ResetPassword.tsx frontend/src/pages/auth/SignIn.tsx frontend/tests/a11y.test.tsx frontend/tsconfig.json`. Touch nothing else — Spec 001's remediation is older than `258a6a1` and must survive intact
- [x] T002 [P] Delete `specs/002-ui-design-foundation/design/tokens.css` and `specs/002-ui-design-foundation/design/prototype.css` — the prototype copies R5 removed. `design/design-brief.md` stays; it is the direction
- [x] T003 Re-measure and record the green baseline at the restored tree: run `npm run test:coverage` in `frontend/` and `.venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80` in `backend/`. Write both counts and the date into `specs/002-ui-design-foundation/design/handoff-note.md` (NEW) as the reference the T048 gate is measured against. **This number, not 194, is the baseline**
- [x] T004 [P] Add the Recursive variable font to `frontend/public/fonts/`: subset to the Latin range, target ≤100 KB, `woff2` only. Commit the SIL OFL licence file beside it and record the upstream source and version in `specs/002-ui-design-foundation/design/handoff-note.md`

**Checkpoint**: `git status` shows the frontend at its pre-Spec-002 state plus one font directory; both suites green at the recorded baseline

---

## Phase 2: Foundational (plan Phases B + C) — BLOCKING

**Purpose**: The token layer, its gates, every reusable pattern, and the styleguide route. Every
user story is written in this vocabulary.

**⚠️ CRITICAL**: No user story work begins until this phase completes.

**Direction discipline** (research.md R12, contracts/component-states.md): no `border-radius` beyond
the pill token, no `box-shadow`, no gradient, no glass, no literal colours outside `tokens.css`, and
none of the banned terminal motifs — in any task below.

### Token layer and its gates

- [x] T005 Author `frontend/src/styles/tokens.css` (NEW) per `contracts/design-tokens.md`: every existing token name with **new values** for the specimen world (surfaces, text, borders, actions, status), plus the added families — `--font-display`, `--size-display`/`-lg`, `--tracking-label`/`-display`, `--weight-label`/`-display`, the `--rule-*` widths, and the `--density-*` properties. Light and dark chosen as peers, never computed by inversion. `--shadow-*` resolve to `none`. Appearance re-points values under `@media (prefers-color-scheme: dark) { :root:not([data-appearance='light']) }`, `:root[data-appearance='dark']`, and `:root[data-appearance='light']` so an explicit choice wins **both** directions; density re-points the `--density-*` set under `:root[data-density='compact']`. Accent ships as the working violet-indigo pending the T021 gate (R11)
- [x] T006 [P] Create `frontend/src/styles/global.css` (NEW): minimal reset, the `@font-face` declarations for the T004 file with `font-display: swap` and metric-matched fallbacks, base element styles referencing tokens only, the universal `:focus-visible` ring using `--border-focus` (never `outline: none` without a replacement in the same rule), a style for the existing `app-loading` class in `frontend/src/App.tsx`, and the `prefers-reduced-motion` block
- [x] T007 Import `frontend/src/styles/tokens.css` then `frontend/src/styles/global.css`, in that order, in `frontend/src/main.tsx`. If CSS-module typing needs a `frontend/tsconfig.json` change, re-apply it here deliberately rather than inheriting T001's reverted version
- [x] T008 Create `frontend/tests/contrast.test.ts` (NEW): parse `frontend/src/styles/tokens.css`, compute WCAG 2.1 ratios for every declared foreground/background pair in **both** appearances, applying the stricter floor wherever either density renders that pair below large-text size (R10); fail **by name** on any one-sided token. **No byte-equality assertion** — R5 deleted the file it compared against. Against unfinished values this test must FAIL; it is the gate on T005
- [x] T009 [P] Narrow the existing `contrastRuleIsUnmeasurable` test in `frontend/tests/a11y.test.tsx`: keep the assertion that axe's colour-contrast rule stays deliberately disabled under jsdom with its documented reason, and point it at `frontend/tests/contrast.test.ts`. Do not delete it; do not touch any other assertion in the file
- [x] T010 [P] Add the R12 mechanical direction checks as `frontend/scripts/check-direction.mjs` (NEW) plus an npm script: grep `src/**/*.module.css` for `border-radius` (allowing only the pill token), `box-shadow`, `backdrop-filter`, `linear-gradient`, literal colours (`#`, `rgb(`, `hsl(`, `oklch(`), and the banned terminal motifs (`blink`, `steps(`, decorative prompt glyphs). Non-zero exit on any hit. Wire it into the existing lint task

### Primitives — every FR-006 pattern, every state in `contracts/component-states.md`

- [x] T011 [P] Create the Button primitive in `frontend/src/components/Button.tsx` + `Button.module.css` (NEW): renders a real `<button>` so existing `getByRole('button')` queries keep matching; primary, secondary, destructive; default, hover, focus-visible, pressed, disabled, loading. Tokens only
- [x] T012 [P] Create the Field primitive in `frontend/src/components/Field.tsx` + `Field.module.css` (NEW): real `<label for>` + `<input>` (never a placeholder standing in for a label) so `getByLabelText` keeps matching; hint and error slots with `aria-describedby` and `role="alert"`; error carries icon + text, never a border colour alone; disabled keeps a 3:1 boundary
- [x] T013 [P] Create the Table primitive in `frontend/src/components/Table.tsx` + `Table.module.css` (NEW): the dense hairline-ruled register at desktop, collapsing below 640px to the **specimen card** per `contracts/component-states.md`; headers stay associated with values in card form; FR-010 field priority (source, asset/target, status, time, next action) survives the collapse; row states default/hover/focus-visible/selected/loading; long values wrap or truncate **visibly**, on the character, never with a middle ellipsis
- [x] T014 [P] Create the StatusPill primitive in `frontend/src/components/StatusPill.tsx` + `StatusPill.module.css` (NEW): glyph **and** text label always, colour as reinforcement only (R7, FR-005); verified, pending, warning, danger, neutral, and the distinct `unavailable` treatment which must not read as a severity; readable in greyscale
- [x] T015 [P] Create the Notice primitive in `frontend/src/components/Notice.tsx` + `Notice.module.css` (NEW): info, success, warning, error; icon + text, never colour alone
- [x] T016 [P] Create the Tabs primitive in `frontend/src/components/Tabs.tsx` + `Tabs.module.css` (NEW): default, hover, focus-visible, selected, disabled; the active tab marked by the accent rule and by weight, not by colour alone; correct roving-tabindex keyboard behaviour
- [x] T017 [P] Create the Filter primitive in `frontend/src/components/Filter.tsx` + `Filter.module.css` (NEW): the specimen's inline search-with-result-count pattern; default, hover, focus-visible, selected, disabled
- [x] T018 [P] Create the Skeleton primitive in `frontend/src/components/Skeleton.tsx` + `Skeleton.module.css` (NEW): occupies the final dimensions so content never shoves the page; honours `prefers-reduced-motion`
- [x] T019 [P] Create the Readout strip in `frontend/src/components/Readout.tsx` + `Readout.module.css` (NEW): the persistent label/value band that is this direction's form for the CR-Tenancy obligation — organization and current project in a fixed position, compressing but never disappearing; overflow truncates visibly with the full value on hover **and** focus; its loading state reserves full height
- [x] T020 [P] Recreate the Wordmark in `frontend/src/components/Wordmark.tsx` + `Wordmark.module.css` (NEW) in the specimen world: typographic, set in the product's own display face. No shield, no purchased logo, no sparkle or robot glyph (FR-002, and spec.md rules out buying a mark)
- [x] T021 Create the dev-only styleguide route at `frontend/src/pages/styleguide/Styleguide.tsx` (NEW), mounted from `frontend/src/routes.tsx` **only** under `import.meta.env.DEV`, at `/_styleguide`: renders every pattern above in every required state, in both appearances × both densities, with the token layer listed; plus an **accent candidates** section rendering each candidate against the real grounds at real component scales with its computed contrast printed beside it. Changes no existing path, guard, or redirect

**Checkpoint** — plan Phase C gate: contrast test passes in both appearances and fails on a broken token; `check-direction` passes; existing suites still green; **and you review `/_styleguide` and choose the accent hue (R11)**. Nothing below is blocked by that choice — the working value ships until it is made

---

## Phase 3: User Story 1 — Recognize a trustworthy security workspace (P1) 🎯 MVP

**Goal**: Establish the product's visual identity and apply it to all nine existing screens, so
signed-out and signed-in pages are recognisably one professional security workspace with
navigation, project context, and account controls distinguishable at a glance (FR-001, FR-002,
FR-007, FR-008, FR-016).

**Independent Test**: quickstart scenarios 1, 2, 6 and 8 pass; a reviewer locates current project,
primary action, navigation, and account control on each signed-in screen within 10 seconds
(SC-002). The SC-001 five-user review is scheduled separately and cannot be self-certified.

### Tests for User Story 1

> No new test is called for. The work is presentation over markup the existing suite already
> queries. T035 is the controlled adaptation task, bounded by the no-weakening rule.

### Implementation for User Story 1

- [x] T022 [P] [US1] Write `specs/002-ui-design-foundation/design/visual-language.md` (NEW): product personality, the explicit anti-patterns (FR-002) with the enforceable terminal distinction from `design-brief.md` §3, light/dark palette roles, and the rationale linking each major visual decision to user trust, readability, evidence-first work, or long-session comfort (FR-001, FR-015)
- [x] T023 [US1] Create the signed-in workspace shell in `frontend/src/components/WorkspaceShell.tsx` + `WorkspaceShell.module.css` (NEW): global navigation, the Readout strip (T019) populated only from data pages already fetch — `currentUserSchema` in `frontend/src/lib/schemas.ts` carries `organization`, and no new endpoint is added — and account access built on Button (T011). Wrap the existing protected routes in `frontend/src/routes.tsx` **without changing any path, guard, or redirect**
- [x] T024 [P] [US1] Create the signed-out frame in `frontend/src/pages/auth/AuthScreen.tsx` + `auth.module.css` (NEW): the narrower shell — mark, one monumental heading, the form, the recovery route — recognisably the same product as the signed-in workspace
- [x] T025 [P] [US1] Restyle `frontend/src/components/EmptyState.tsx` with a NEW `EmptyState.module.css`: `FirstRunEmptyState` and `UnavailableCapability` **visually distinct** (FR-011) — preserve `data-testid`, `aria-labelledby`, the no-count rule, and all rendered copy exactly
- [x] T026 [P] [US1] Restyle `frontend/src/components/ConfirmDelete.tsx` with a NEW `ConfirmDelete.module.css`: the typed-name control adopts Field (T012), the actions adopt Button (T011, destructive); preserve the typed-name gating, the confirm button's disabled-until-match tab-order behaviour, and `role="alert"` exactly — `frontend/tests/a11y.test.tsx` asserts all three
- [x] T027 [P] [US1] Restyle `frontend/src/pages/auth/SignIn.tsx` on AuthScreen (T024), Field and Button — no logic change; existing `getByRole`/`getByLabelText` queries must keep matching
- [x] T028 [P] [US1] Restyle `frontend/src/pages/auth/Register.tsx`; the password-rules list keeps its `data-met` hooks and `aria-live` behaviour — presentation only
- [x] T029 [P] [US1] Restyle `frontend/src/pages/auth/ConfirmEmail.tsx`; the resend form adopts Field and Button — presentation only
- [x] T030 [P] [US1] Restyle `frontend/src/pages/auth/ResetPassword.tsx`; the reset-rules list keeps its `data-met` hooks and `aria-live` behaviour — presentation only
- [x] T031 [P] [US1] Restyle `frontend/src/pages/Dashboard.tsx`: shell composition; empty and unavailable panels use the restyled EmptyState (T025); the recent-activity collection adopts Table (T013) and StatusPill (T014). Preserve the no-zero rule `frontend/tests/dashboard.test.tsx` asserts. No stat-card row, no chart (FR-010)
- [x] T032 [P] [US1] Restyle `frontend/src/pages/projects/Projects.tsx`: create/rename forms adopt Field and Button; the collection adopts Table keeping its `data-status` hooks; project status adopts StatusPill; archive/delete use Button with the restyled ConfirmDelete (T026) — presentation only
- [x] T033 [P] [US1] Restyle `frontend/src/pages/settings/Settings.tsx`: profile and password forms adopt Field and Button, including the draft-preservation notice and the sessions-warning copy — presentation only
- [x] T034 [P] [US1] Restyle `frontend/src/pages/settings/Sessions.tsx` — both the active-sessions and security-activity sections (FR-008's eighth and ninth screens): collections adopt Table keeping their `data-current`/`data-outcome` hooks, revoke uses Button (destructive), outcomes adopt StatusPill — presentation only
- [x] T035 [US1] Adapt existing tests in `frontend/tests/` **only** where a selector genuinely moved during T027–T034. Each edit keeps asserting the same behaviour at the same strength — no weakened assertion, no skipped test, no loosened matcher (R9). A page whose queries still match gets zero edits; that is the expected outcome for most pages

**Checkpoint**: all nine FR-008 screens styled; quickstart scenarios 1, 2, 6, 8 pass; US1 is independently demonstrable

---

## Phase 4: User Story 2 — Work comfortably in either appearance (P1)

**Goal**: The user can choose light, dark, or system appearance **and** comfortable or compact
density; both persist across reloads, apply before first paint, and both appearances preserve
hierarchy, status meaning, action prominence, and visible focus (FR-003, FR-005, FR-017, FR-018).

**Independent Test**: quickstart scenarios 3 and 4 in full.

### Tests for User Story 2

> T036 covers the only new logic in the feature. Write it FIRST and watch it fail before T037.

- [x] T036 [US2] Write failing unit tests in `frontend/tests/preferences.test.ts` (NEW): appearance `light`/`dark`/`system` and density `comfortable`/`compact` round-trip through `localStorage` keys `recon.appearance` and `recon.density`; defaults are `system` and `comfortable`; an unrecognised or corrupt value falls back to that preference's default **without throwing**; a corrupt value in one key does not prevent the other applying; an explicit appearance wins over `prefers-color-scheme` in **both** directions; `system` subscribes to OS change events while `light`/`dark` do not; density has no `system` state (data-model.md §5, R3, R10)
- [x] T037 [US2] Implement `frontend/src/services/preferences.ts` (NEW) to make T036 pass: validated reads, `data-appearance` and `data-density` applied to the root element, live `prefers-color-scheme` subscription active only in appearance `system` mode. Client-only — never sent to the server, never audited (R3)
- [x] T038 [US2] Add the pre-paint inline script to `frontend/index.html`: reads and validates both keys and sets both root attributes **before** first paint, so neither a dark-preferring nor a compact-preferring user sees the wrong rendering first. This is the one part of the flow that must not wait for React
- [x] T039 [US2] Create the instrument panel in `frontend/src/components/InstrumentPanel.tsx` + `InstrumentPanel.module.css` (NEW) and mount it in the shell (T023), reachable from every signed-in screen (FR-007): appearance control and the density axis as a labelled `<input type="range">` or radio group — never an unlabelled drag target — each reporting its state to assistive technology. **Changing either must not move focus.** The axis drives custom properties only; no component may branch on density in JavaScript (R10)
- [x] T040 [US2] Extend `frontend/tests/a11y.test.tsx`: re-run the axe pass, keyboard traversal, and accessible-name assertions with `data-appearance` set to `light` and `dark` **and** `data-density` set to `comfortable` and `compact` on each screen; assert every focusable pattern has a `focus-visible` style via `--border-focus` in both appearances. All pre-existing assertions — including the delete-dialog tab order and `role="alert"` announcements — stay intact

**Checkpoint**: both preferences persist and apply pre-paint; the extended a11y suite and the contrast gate pass; US1 and US2 both work independently

---

## Phase 5: User Story 3 — Extend the interface without visual drift (P2)

**Goal**: A second designer or engineer can create future screens from one documented system —
reusing navigation, project context, tables, empty states, filters, status, forms, confirmations,
and feedback patterns — without inventing new colours, spacing rules, or interaction patterns
(FR-009, FR-011, FR-013; SC-005).

**Independent Test**: quickstart scenarios 12 and 13.

### Tests for User Story 3

> None. Verification is the quickstart design review plus the Foundational contrast and direction
> gates.

- [x] T041 [P] [US3] Add the targets blueprint as a labelled design-only section of `frontend/src/pages/styleguide/Styleguide.tsx`, **assembled from the real primitives**: shows where the authorization attestation and ownership-verification steps will live (CR-Scanning). Labelled DESIGN-ONLY in the rendered page. No vulnerability counts, CVE identifiers, severity totals, or scan results anywhere
- [x] T042 [P] [US3] Add the scan history/detail blueprint as a labelled design-only section: empty and unavailable states visibly distinct (FR-011); no invented scan results
- [x] T043 [P] [US3] Add the findings blueprint as a labelled design-only section: severity as glyph + text label with colour as reinforcement only (R7); no invented severities or identifiers
- [x] T044 [P] [US3] Add the reports blueprint as a labelled design-only section: evidence-first content priority per FR-010
- [x] T045 [US3] Write `specs/002-ui-design-foundation/design/component-inventory.md` (NEW): every FR-006 pattern with its states, tokens consumed, accessibility notes, and behaviour at all three breakpoints **and both densities**; plus type hierarchy, spacing scale, rule weights, iconography, visual-density, and the empty-vs-unavailable rules another designer needs to reproduce screens without inventing visual rules (FR-013), including allowance for labels ~40% longer than English
- [x] T046 [US3] Complete `specs/002-ui-design-foundation/design/handoff-note.md` (started in T003): what is implemented and ready, what remains design-only, the resolved decisions (typeface, density, accent), and anything the quickstart scenario 12 walkthrough could not answer from the contracts alone

**Checkpoint**: a future screen can be designed from the contracts, the inventory, and the styleguide alone; all three stories independently functional

---

## Phase 5R: Finishing the 2026-08-04 retune

*Added 2026-08-04. The retune moved the token layer and reconciled the artifacts to it; these two
tasks are the parts that show on screen and did not land with it. Both are **decisions already
taken** — recorded in `design-brief.md` §3 and §7 decision 3 — not new proposals, and a decision
carried as a note is the failure mode this project has already learned twice.*

- [x] T051 [US1] Give the accent its third job: the **current-tenant marker** on the Readout strip
      (`frontend/src/components/Readout.module.css`). Tenancy is the audience's hardest recall
      problem and the strip that answers it is currently drawn in the same muted register as the
      page around it. Hold `--action-primary` to 3:1 against `--surface-base` and `--surface-raised`
      where it is used as a rule or a mark; the accent must not become a *second* status colour, so
      no filled pill and no tone that reads as danger. Extend `contrast.test.ts` to assert the pair,
      which it does not measure today — the test only sees the accent as a fill carrying
      `--text-inverse`
- [x] T052 Run the **surface-over-line pass** across the 19 stylesheets: where a hairline is drawn
      only to separate two areas, delete it and let the widened surface ladder carry the grouping;
      keep `--border-subtle` for the case the contract names — where nothing else marks the edge.
      The working tree declares roughly two borders for every background, and that ratio is what
      makes screens read as a field of boxes. Do not add shadow to do this job: elevation marks what
      floats. **This is a design pass, not a mechanical one** — run it against the rendered app with
      the browser connected, not from the stylesheets alone, since the critique that identified it
      was explicitly degraded by having no browser inspection

---

## Phase 6: Polish & Cross-Cutting Concerns

- [x] T047 [P] Verify the plan's budgets: `frontend/src/styles/tokens.css` under 10 KB uncompressed; the font file at or under 100 KB; build time and bundle size show no regression beyond the stylesheet and font; **no runtime style computation** — confirm switching appearance or density triggers no React re-render; `frontend/package.json` unchanged (zero new dependencies). **Two facts recorded at T005/T010 that this task has to rule on rather than discover:** (a) `tokens.css` is **11,560 bytes as authored and 5,605 comment-free** — the shipped payload is well inside 10 KB and the source is not, so decide which the budget meant and say so; (b) `package.json`'s `scripts` block changed (T010 wired `check-direction` into `lint`) while `dependencies` and `devDependencies` did not — the zero-dependency constraint holds, the "unchanged" wording does not
- [x] T048 [P] Run the green-without-weakening gate: `npm run test:coverage` in `frontend/` at or above the **T003 re-measured baseline** with ≥80% coverage on `src/` holding, and `.venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80` in `backend/`; then review `git diff -- frontend/tests/` **separately** from the styling diff — every test change justified by an element genuinely moving, none weakened (R9, SC-006). Run `check-direction` (T010) and confirm it is clean
- [x] T049 Run `specs/002-ui-design-foundation/quickstart.md` end to end (scenarios 1–13, at desktop and mobile widths, in both appearances and both densities) and record results against its Definition of Done; schedule the SC-001 five-user review, which cannot be self-certified — **complete**. The walkthrough was extended 2026-08-06 into a full interactive review of the signed-in screens against a real session (`DESIGN-REVIEW.md`): 16 issues found, 11 fixed. **SC-001 was carried out by the product owner and is closed**; all five open design decisions were ruled on the same day, one of which (the confirmation dialog becoming a true modal) was built in response
- [x] T050 Write `DESIGN.md` at the repository root **from the built system**, not from intention: the tokens, patterns, and rules as they actually shipped. Per the impeccable new-work flow this is written at finish precisely so it describes reality rather than being defended against it

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies. T001 blocks everything — building on the reverted tree is the point
- **Foundational (Phase 2)**: depends on Phase 1. **BLOCKS all user stories.** T005 is the critical path: T006, T008, and every primitive need its names and values. T007 needs T005+T006. T008 gates T005. T021 needs all primitives
- **User Stories (Phase 3+)**: all depend on Foundational
  - US1 and US2 are both P1; US3 is P2
  - Two integration points only: T039 mounts the instrument panel in the shell T023 creates; T041–T044 add sections to the styleguide route T021 creates
- **Polish (Phase 6)**: depends on all desired stories

### Within Each User Story

- T036 (preferences tests) MUST fail before T037 implements
- Primitives (T011–T020) before the styleguide (T021) and before every screen that consumes them
- Shell and shared components (T023–T026) before the page restyles (T027–T034)
- Test adaptation (T035) only after the page restyles settle, so moved selectors are final

### Parallel Opportunities

- T002 and T004 alongside T001's completion
- T006, T009, T010 once T005 lands
- **All ten primitives T011–T020 in parallel** — ten different file pairs
- All eight page restyles T027–T034 in parallel
- All four blueprints T041–T044 in parallel
- T047 and T048 in parallel

---

## Implementation Strategy

### MVP First

1. Phase 1: clear the ground and re-measure
2. Phase 2: Foundational — **the contrast gate must fail before it passes**, and the accent gate is yours
3. Phase 3: US1 — the identity exists and all nine screens carry it
4. **STOP and VALIDATE**: quickstart 1, 2, 6, 8, 10; confirm the test diff shows no weakened assertion
5. Demo the running app — this is the identity review gate

### Incremental Delivery

1. Setup + Foundational → token layer verified, patterns exist, styleguide reviewable
2. + US1 → identity applied → **Demo (MVP)**
3. + US2 → both preferences persist, both appearances and densities verified → Demo
4. + US3 → blueprints and inventory hand Spec 003 a complete system → Demo

---

## Notes

- [P] = different files, no dependencies
- Verify T036 fails before implementing T037
- Commit after each task or logical group
- **Presentation-only discipline**: no task changes validation rules, authorization, routing paths, guards, redirects, request/response contracts, or empty-state meaning. Any test edit must be justified by an element genuinely moving — never by relaxing what is asserted
- **Direction discipline**: `design/design-brief.md` is binding. The first execution satisfied every requirement and still produced the wrong result; T010's checks exist so that specific failure is detectable rather than arguable
- **The brief's §3 was amended 2026-08-04** and T010's rules moved with it. Tasks T005–T040 were executed against the *specimen* direction and their descriptions still describe it — that text is the record of what was built at the time and is deliberately not rewritten. Where a completed task's description and the current brief disagree, **the brief wins**; `PROJECT-LOG.md` explains the reversal
