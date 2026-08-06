# Handoff Note — Spec 002, UI Design Foundation

**Started 2026-08-03 (T003/T004). Completed 2026-08-05 at T046.** This file is written
incrementally: the baseline and asset provenance are recorded at the start of implementation because
they are facts about the starting state that cannot be reconstructed later; the closing sections are
written at the end because they describe what was actually built.

**Four Phase 6 tasks remain open** — T047 (budgets), T048 (the green-without-weakening gate), T049
(the quickstart walkthrough) and T050 (`DESIGN.md`). Nothing below claims their verdicts.

---

## The measured baseline

Recorded 2026-08-03, at the tree restored by T001 — i.e. after the previous execution's frontend
footprint was reverted to `258a6a1`, and **before** any new styling work.

| Suite | Result | Coverage |
|---|---|---|
| Frontend (`npm run test:coverage`) | **194 passed**, 15 files | 94.47% statements on `src/` |
| Backend (`pytest --cov=src --cov-fail-under=80`) | **603 passed** | 94.39% |

**This is the number the T048 gate is measured against**, per research.md's note on R9's baseline.

A useful consistency signal: 194 and 603 are exactly the counts recorded before the first
execution began. The revert restored the original baseline precisely — no test was orphaned, and
nothing from Spec 001's remediation (which predates `258a6a1`) was disturbed.

---

## The font asset

**Decision and rationale**: research.md R6, reversed 2026-08-03. Confirmed by the product owner.

| Field | Value |
|---|---|
| Family | Recursive |
| File | `frontend/public/fonts/recursive-mono-sans.woff2` |
| Size | **82,932 bytes (81 KB)** — inside the ≤100 KB budget in plan.md |
| Upstream | [github.com/arrowtype/recursive](https://github.com/arrowtype/recursive), served via Google Fonts **v44** |
| Licence | SIL Open Font License 1.1 — `frontend/public/fonts/OFL.txt`, committed beside the font |
| Glyphs | 354 (Latin subset: U+0000–00FF, U+0131, U+0152–0153, punctuation, currency, arrows) |

### Axes retained, and why

Recursive ships five axes. Three are pinned out to bring the file from 305 KB to 81 KB.

| Axis | Kept? | Value / range | Reason |
|---|---|---|---|
| `MONO` | **kept** | 0.0 – 1.0 | 0 = sans, 1 = monospace. **This is why one file serves both registers** — the whole basis of choosing Recursive over two families. |
| `wght` | **kept** | 300 – 1000 | Weight is a primary hierarchy carrier in this direction (FR-005 — meaning must not rest on colour), and it is what the density axis interpolates. |
| `CASL` | pinned 0 | linear | Casual forms read friendly. This product is not friendly; it is precise. |
| `CRSV` | pinned 0 | non-cursive | Forces double-storey `a` and `g`. A domain a user must verify is the wrong place for an ambiguous letterform. |
| `slnt` | pinned 0 | upright | Nothing in the direction uses slant; emphasis comes from weight and tracking. |

Verified present after instancing, since these are the characters that decide whether a technical
value can be read correctly: `0 O o l 1 I m n . - _ : / A g a` — none missing.

### How it was produced

Downloaded from the Google Fonts v44 Latin subset, then instanced with `fontTools.varLib.instancer`
and re-encoded to woff2. `fontTools` was run through `uv run --with` in a throwaway environment; it
is **not** a project dependency and appears in no lockfile. Reproducing this is a one-command job,
recorded here rather than scripted because it runs once.

### The obligations this asset carries

Both are binding (design-brief.md §7, research.md R6):

1. Loaded with `font-display: swap` and metric-matched fallbacks.
2. **The design must degrade to the system monospace stack without collapsing.** If the file fails
   to load, layout must not shift and no state, status, or hierarchy level may become
   indistinguishable from another. Quickstart scenario 9 tests exactly this by blocking `/fonts/*`.

#### Metrics, measured at T006

Read from the shipped file with `fontTools`, so the fallback overrides in
`frontend/src/styles/global.css` are derived rather than guessed:

| Metric | Value |
|---|---|
| `unitsPerEm` | 1000 |
| hhea ascent · descent · lineGap | 950 · −250 · 0 |
| xHeight · capHeight | 526 · 700 |
| advance of `0` | 600 (0.6em) |
| Axes surviving the T004 instancing | `MONO` 0–1, `wght` 300–1000 |

Two `@font-face` fallback faces restate those metrics in the fallback's own units. `size-adjust`
matches the **advance width**, not the x-height, which is a deliberate trade: this product's columns
are domains, hashes and addresses, so keeping tabular alignment is worth a fallback that renders
very slightly large.

| Fallback | Advance | `size-adjust` | `ascent-override` · `descent-override` |
|---|---|---|---|
| Menlo · DejaVu Sans Mono · Liberation Mono · Courier New | 1233/2048 = 0.60205em | 99.66% | 95.32% · 25.09% |
| Consolas (the Windows default, nine percent narrow) | 1126/2048 = 0.5498em | 109.13% | 87.05% · 22.91% |

Declaration order is load-bearing: where two faces of one family match equally the last wins, and
the UA falls back to an earlier one when a `local()` source is absent — so the Consolas face, which
needs the largest correction, is declared last.

---

## Decisions taken, and by whom

| Decision | Outcome | Where the reasoning lives |
|---|---|---|
| Visual direction | ~~Specimen~~ → **Operator tooling** — Specimen was chosen by the product owner over the roll's assignment, shipped through Phase 4, and reversed 2026-08-04 on the built article | `design/design-brief.md` §3 and §7 decision 5; reasoning in PROJECT-LOG.md |
| Product voice (face) | **Sans leads; mono is the register for values with no word boundaries.** Reversed 2026-08-04 — mono had been the display face | `design-brief.md` §3; `contracts/design-tokens.md` |
| Depth | **Rounding and elevation restored 2026-08-04**, referenced only through `--radius-*` / `--shadow-*`; a literal fails `check-direction.mjs` | `contracts/design-tokens.md` § Elevation |
| Palette (FR-004) | Mineral palette **replaced**; opened for replacement by the product owner | spec.md, amended 2026-08-03 |
| Typeface | Recursive Variable, self-hosted | research.md R6 (reversed) |
| Density (FR-018) | Added as a second persisted preference | spec.md, amended 2026-08-03 |
| Handoff medium | App-first; no static prototype | research.md R5 (reversed) |
| Accent hue | ~~Deep indigo~~ → **blue**, superseded 2026-08-04. Indigo was chosen by the product owner from rendered candidates, then measured 3.43:1 in dark against 8.71:1 in light; blue balances it at 5.91 / 5.82 | research.md R11 (original); `design-brief.md` §7 decision 3 (superseding) |

---

## Still open at the time of writing

- ~~**The accent hue.**~~ **Closed 2026-08-03, reopened 2026-08-04.** It was decided at the Phase C
  gate on `/_styleguide`, from rendered candidates with computed contrast — **deep indigo**, over
  the working violet-indigo. `--border-focus` moved with it, because the brief gives focus to the
  accent and leaving the ring behind would have shipped two. Values and measurements: research.md
  R11. The 2026-08-04 retune then **superseded indigo with blue** on contrast grounds (3.43:1 in the
  leading appearance), and that choice was made from computed ratios rather than from the screen.
  It needs the same on-screen confirmation indigo got, at T049, in both appearances.
- ~~**The accent's third job.**~~ **Closed 2026-08-04 (T051).** The Readout strip's tenant item
  carries a `--rule-heavy` leading edge in the accent, and its value takes `--text-primary` at
  medium weight. Marked by an explicit `tenant` flag on `ReadoutItem` rather than by position — a
  stylesheet that means "the first one is the client" is a decision invisible at the call site.
  Greyscale-survivable: it is the only heavy edge among hairline dividers, checked with a filter
  over the rendered strip rather than asserted.
- ~~**SC-001, the five-user review.**~~ **Closed 2026-08-06** by the product owner, who confirms the
  review was carried out on their side. It was the one criterion that could not be self-certified —
  the one that would have caught the first execution's failure — and it is the last thing Spec 002
  was waiting on.

---

## What is implemented and ready

Real components on real routes, consumed by the shipped screens. A later spec imports these; it does
not re-implement them.

| Layer | What shipped |
|---|---|
| Token layer | `frontend/src/styles/tokens.css` — every contracted name, light and dark as peers, five density properties |
| Base layer | `frontend/src/styles/global.css` — reset, `@font-face` + two metric-matched fallbacks, universal `:focus-visible`, `prefers-reduced-motion` |
| Primitives (11) | Button · Field · Table · StatusPill · Notice · Tabs · Filter · Skeleton · Readout · Wordmark · icons |
| Composites (4) | WorkspaceShell · InstrumentPanel · EmptyState (both forms) · ConfirmDelete |
| Preferences | `services/preferences.ts` + the pre-paint script in `index.html` — appearance and density, client-only, never sent to the server |
| Enforcement | `scripts/check-direction.mjs` wired into `npm run lint`; `tests/contrast.test.ts` |
| Screens restyled (9) | SignIn · Register · ConfirmEmail · ResetPassword · Dashboard · Projects · Settings · Sessions · the styleguide |
| Dev route | `/_styleguide`, `import.meta.env.DEV` only — every pattern, every state, both appearances × both densities, plus the accent candidates |

**Documentation**: `design/visual-language.md` (why), `contracts/design-tokens.md` (the names),
`design/component-inventory.md` (how to build a screen), this file (what happened).

**Measured 2026-08-05**: 476 frontend tests passing across 20 files; `npm run lint` clean;
`check-direction` reports 19 stylesheets clean against 7 rules. The T003 baseline was 194 tests
across 15 files. **The coverage-enforced measurement and the no-assertion-weakened review are T048's
to make, not this file's** — the numbers here are a plain run, not the gate.

---

## What remains design-only

Four blueprints live in the styleguide, assembled from the real primitives and labelled DESIGN-ONLY
in the rendered page rather than only in a heading. They are **screens that do not exist**:

| Blueprint | Shows | Owning spec |
|---|---|---|
| Targets | Where the authorization attestation and ownership-verification steps will live (CR-Scanning) | Spec 003 |
| Scan history / detail | Empty and unavailable states as visibly distinct | Spec 004 |
| Findings | Severity as glyph + text, colour reinforcing only | later |
| Reports | Evidence-first content priority (FR-010) | later |

None carries a vulnerability count, CVE identifier, severity total, or scan result. Scope is
recognisably placeholder — `example.com`, RFC 5737 addresses. Every one shows organization and
project in the same fixed position, rendered by `BlueprintScreen` rather than by each blueprint, so
the CR-Tenancy position is inherited rather than re-chosen four times.

**The severity scale itself is deliberately not chosen here.** Which levels exist and what they are
called belongs to the spec that ships findings. The blueprint shows the *marks* a scale will map
onto, and the rule that every mark must still read in greyscale.

---

## The resolved decisions

| Decision | Resolution |
|---|---|
| **Typeface** | Recursive Variable, self-hosted, 82,932 bytes, `MONO` and `wght` axes retained. **Sans leads**; mono is the register for values with no word boundaries. One file, both registers |
| **Density** | Two states, `comfortable` (default) and `compact`. Five custom properties off one root attribute. **No `system` state** — no OS signal exists and deriving one from viewport width would override a user's choice. No component branches on it in JavaScript |
| **Appearance** | `light` / `dark` / `system` (default). Dark is the leading appearance and was designed first. An explicit choice wins over the OS preference **in both directions** — the dark palette is written twice for that reason, and `contrast.test.ts` asserts the two copies agree |
| **Accent** | **Blue** — `#1f5fd0` light, `#6099ff` dark, measuring 5.91:1 and 5.82:1. It supersedes the product owner's deep indigo, which measured 3.43:1 in the leading appearance. Spent on exactly three things: the primary action, the active navigation state, and the tenant marker on the Readout strip |

⚠️ **The accent resolution is the weakest of the four.** It overrode a human choice made from
rendered candidates using a decision made from computed ratios. That is a weaker method than the one
it replaced, and T049 is where it gets the on-screen confirmation indigo received.

---

## What the scenario 12 walkthrough could not answer

Quickstart scenario 12 asks whether a second designer can sketch a target-list screen and a
finding-detail screen from `contracts/design-tokens.md`, `contracts/component-states.md`,
`design/component-inventory.md` and the styleguide alone. **Run 2026-08-05, on paper, against those
four sources.** Everything about palette, typography, spacing, rule weight, iconography, appearance,
density, empty-vs-unavailable and responsive collapse was answerable.

Six questions were not. Scenario 12 says a question those sources cannot answer **is a defect in the
handoff and must be recorded before Spec 003 begins** — so they are recorded here rather than
resolved, because most of them are genuinely the consuming spec's to decide.

| # | The question | Status |
|---|---|---|
| **1** | **`Checkbox / radio` has a full required-state row in `component-states.md` and no primitive shipped.** Radios are hand-rolled in three places — `InstrumentPanel.tsx`, `Projects.tsx`, `Styleguide.tsx`. A target list with bulk actions needs one immediately | **A real defect, not a deferral.** The contract promises a pattern the component set does not contain, and three independent implementations is precisely the drift Spec 002 exists to prevent. Should be built before Spec 003 consumes it a fourth time |
| **2** | **Table has no sort affordance** and no state for a sorted column — not in the contract's state matrix, not in `Table.tsx` | A target list is sortable by definition. Needs a contracted state before someone invents one |
| **3** | **No pattern for a collection larger than one screen** — no pagination, no load-more, no row cap | The shipped collections are small enough not to have raised it. A target list is not |
| **4** | **The value card is contracted as "the standalone unit for a single asset" but exists only inside `Table.module.css`'s ≤639.98px media query.** There is no standalone card component | Half-built against its own contract. A finding-detail screen wants the standalone half |
| **5** | **No detail-page layout and no return path.** Navigation is three flat destinations (Dashboard, Projects, Account); nothing covers list → detail, a breadcrumb, or a back affordance | Genuinely Spec 003's to decide, but it will have to invent it with no rule to follow |
| **6** | **Six `--status-*` tones against a conventional five-level severity scale** (critical / high / medium / low / info). The mapping is unstated | The scale's deferral is deliberate and correct; the *mapping* still needs deciding when it lands |

**The honest reading**: items 1 and 4 are defects in this spec's own delivery — the contract names
them and the code does not contain them. Items 2, 3, 5 and 6 are legitimate deferrals, but they are
deferrals a second designer meets on their first screen, so they should be answered early in Spec
003 rather than discovered in it.

---

## Budgets, verified at T047 (2026-08-05)

`plan.md` §68–69 sets four; a fifth is the zero-dependency constraint. All five are measured below,
against a real build of `258a6a1` — the pre-spec tree — rather than against a remembered number.
The lockfile is byte-identical between the two trees, so the baseline build shared `node_modules`
and the comparison is like-for-like.

### 1. Token layer < 10 KB uncompressed — **passes, and the task asked for a ruling**

| Measure | Bytes |
|---|---|
| `tokens.css` as authored | **16,858** (16.5 KB) — over |
| Comment-free | 6,130 (6.0 KB) — under |
| **In the built stylesheet** | **5,430** — under |

**Ruling: the budget is on the shipped payload, which is 5,430 bytes.** It sits under *Performance
Goals*, beside "no measurable regression in bundle size" and "font ≤ 100 KB subsetted" — every
neighbouring number counts bytes a browser downloads. Read against the source it would be a
documentation budget wearing a performance budget's clothes, and it would penalise precisely the
commenting this project treats as load-bearing.

⚠️ **T047's own task text is stale.** It records `tokens.css` as "11,560 bytes as authored and 5,605
comment-free" and asks this task to rule on those two facts. Both have moved — the 2026-08-04
direction rewrite added the reasoning for the L\* ladder, the border argument and the twice-written
dark palette. The ruling above is on the current file. The verdict is unchanged either way; the
authored size was already over 10 KB when the task was written.

### 2. Font ≤ 100 KB subsetted — **passes**

82,932 bytes. Unchanged since T004.

### 3. No regression in build time or bundle size beyond the stylesheet and the font — **passes, with the wording corrected**

| Artifact | `258a6a1` | Now | Δ |
|---|---|---|---|
| Build time | 2.81 s | 3.05 s | +0.24 s |
| Modules transformed | 113 | 146 | +33 |
| `index.html` | 0.64 kB | 3.00 kB | +2.36 kB |
| CSS bundle | *none* | 34.26 kB · gzip 6.03 | new |
| `index.js` | 30.03 kB · gzip 8.66 | 48.26 kB · gzip 14.46 | +18.23 kB · gzip +5.80 |
| `query.js` | 32.56 kB | 32.56 kB | **0** |
| `forms.js` | 53.04 kB | 53.04 kB | **0** |
| `react.js` | 173.19 kB | 173.20 kB | +0.01 kB |

**The vendor chunks are byte-identical**, which is the check that matters: no dependency crept in
under cover of a design change. `index.html` grew by the T038 pre-paint script, which is the one
piece of this work that must not wait for React.

But `index.js` grew **18.23 kB raw / 5.80 kB gzipped**, and that is not "the stylesheet and the
font". It is fifteen new React components — the deliverable itself. **The budget's wording is too
narrow rather than breached**: it was written assuming a design foundation ships as CSS, and this
one ships as CSS *and* a component library, which is what FR-006 asked for. Recorded as a wording
defect rather than smoothed over, because the next spec will add components too and should know
which number it is being measured against.

### 4. No runtime style computation — **passes**

`InstrumentPanel.tsx` is the **only** runtime reader of either preference, and it reads them to
decide which radio is checked, which is what a control for a setting does. There is no appearance or
density context — the sole `createContext` in the codebase is `AuthContext`, unrelated. No component
branches on density; the five custom properties do every layout decision off one root attribute.

Switching either preference therefore re-renders exactly one component — the panel itself, updating
its own checked radio and caption — and no other node in the tree. Because nothing unmounts, the
radio the user just operated keeps focus, which is the separate obligation
`contracts/component-states.md` places on this pattern.

### 5. Zero new dependencies — **the constraint holds; the word "unchanged" does not**

`dependencies` and `devDependencies` are byte-identical to `258a6a1`, and `package-lock.json` is
identical in full. The `scripts` block gained two entries when T010 wired the direction check into
lint:

```diff
-    "lint": "eslint .",
+    "lint": "eslint . && node scripts/check-direction.mjs",
+    "check:direction": "node scripts/check-direction.mjs",
```

That is the enforcement the spec required, added to the file the spec described as unchanged. **The
zero-dependency constraint is satisfied; the task's "`package.json` unchanged" phrasing was never
achievable alongside T010** and should be read as the dependency constraint it meant.

---

## The green-without-weakening gate, run at T048 (2026-08-05)

### The suites

| Suite | T003 baseline | Now | Floor |
|---|---|---|---|
| Frontend `test:coverage` | 194 passed · 15 files · 94.47% | **476 passed · 20 files · 95.53%** | ≥80% on `src/` — holds |
| Backend `pytest --cov=src` | 603 passed · 94.39% | **603 passed · 61 files · 94.39%** | ≥80% — holds |
| `check-direction` | *did not exist* | **19 stylesheets clean against 7 rules** | non-zero exit on any hit |

The backend is untouched to the test, which is the expected result for a frontend design spec and a
useful negative control: a styling change that moved a backend number would mean something else had
happened.

### The R9 review — the test diff, read separately from the styling diff

Sixteen test files existed at `258a6a1`. **Eleven are untouched** — the intended outcome for a page
whose queries still match. Five were modified, five are new (`contrast`, `preferences`, `primitives`,
`frames`, `styleguide`). Across the five modified files the diff deletes **34 lines**, and a
weakening could only hide in those:

| File | Deletions | Verdict |
|---|---|---|
| `settings.test.tsx` | `entry.closest('li')` → `closest('tr')` | **Justified.** T034 moved the security-activity collection from a `<ul>` to the `Table` primitive. The element genuinely moved; the assertion checks the same property at the same strength — the failure word must sit inside the same row as its event |
| `projects.test.tsx` | three boundary-length cases switch `user.type` → `user.click` + `user.paste` | **Stronger, not weaker.** Per-keystroke typing of a 64- or 65-character name blew vitest's 5 s budget under v8 instrumentation — green under bare `vitest run`, red under the gate CI actually runs. Each case *gained* an `expect(field).toHaveValue(...)`, which closes the hole the swap would otherwise open: two of the three assert a **disabled** button, and an empty field satisfies that too. The one behaviour that genuinely depends on typing — the live `4 / 64` counter — keeps its `user.type` |
| `a11y.test.tsx` | the `unnamedControls` extraction, and T009's narrowing | **Both justified.** The accessible-names check was extracted to a helper so it could run across the **appearance × density matrix** as well as per surface — more coverage, same assertion. T009's narrowing dropped the half of `contrastRuleIsUnmeasurable` that asserted *no authored stylesheet exists*, which became obsolete the moment `tokens.css` shipped — **exactly the trigger the original comment predicted and demanded be re-examined rather than inherited.** The environment half survives, and colour measurement moved to `contrast.test.ts`, where it is computed rather than claimed |
| `dashboard-route.test.tsx`, `shell.test.tsx` | none — additions only | — |

**No test was deleted, none skipped, no matcher loosened.** The two assertions the task names
specifically are intact and still asserted at full strength: the destructive button staying out of
the tab order until the typed name matches (`a11y.test.tsx:530`) and errors announced through
`role="alert"` (`:578`).

---

## T049 — the quickstart walkthrough, partial (2026-08-05)

**Run against the live app**: docker compose (postgres, redis, mailpit), backend on :8000, frontend
on :5173, Chrome at 1536 CSS px. A real account was registered, confirmed through Mailpit, and
signed in through the UI — so **the signed-in screens have now been seen since the 2026-08-04
retune**, which was the open risk carried in PROJECT-LOG since that entry.

### Confirmed on screen

| Scenario | Result |
|---|---|
| 1 — Identity present, not the category default | ✅ Typographic wordmark, no shield, no robot glyph |
| 2 — It is not a terminal | ✅ Sans leads, no prompt glyphs, no phosphor accent |
| 3 — Both appearances are peers | ✅ Signed-in dashboard verified in **both**, not only signed-out |
| 4 — Both densities are real | ✅ Comfortable → compact recomposes the whole document; **focus did not move** |
| 5 — Status survives the screenshot | ✅ `SUCCEEDED` pill carries check glyph **and** text |
| 6 — Empty is not unavailable | ✅ **The consequential one.** "No projects yet" is a solid raised panel with a primary action; SCANS and FINDINGS are dashed, sunken, `--status-unavailable`, and carry **no count**. Plainly different objects at a glance |

**Signed-in specifics** — all first-time confirmations since the retune:

- The masthead carries wordmark, three nav destinations, the instrument panel and sign-out, all
  reachable from every signed-in screen (FR-007).
- The **Readout strip renders in its fixed position** with the organization carrying the accent
  tenant rule (T051) and the project beside it. CR-Tenancy holds on a real screen, not just in the
  styleguide.
- The masthead reads as a fixed plane with content scrolling under it, in both appearances.

### Mobile, verified at a real 390px viewport

The Chrome window would not leave its maximized state — `resize_window` reported success while
`innerWidth` stayed 1536 — so the check ran inside a **390px iframe**. An iframe has its own layout
viewport, so `matchMedia('(max-width: 639.98px)')` genuinely matched and overflow was genuinely
measured; this is a real narrow viewport, not a simulation.

| Check | Result |
|---|---|
| FR-012 — no horizontal page scroll | ✅ `scrollWidth === clientWidth`, **zero** elements extending past the viewport |
| Table → value card | ✅ Collapses, headers stay with values via `data-header`, reading order is column order (FR-010) |
| Readout strip | ✅ Compresses, does not disappear — CR-Tenancy holds at mobile |
| Masthead reflow | ✅ Three lines; navigation stays visible rather than hiding behind a disclosure |

**This is where the one shipped layout bug was found** — see below.

### All nine screens seen

Signed-out: SignIn, Register, ConfirmEmail, ResetPassword. Signed-in: Dashboard, Projects,
Settings, Sessions, plus the styleguide. Settings' warning notice carries glyph + text; Sessions'
two collections band by ground and carry their status pills; the Projects table renders its datum
rule, monumental subject column and row actions.

### Still outstanding

| Gap | Why |
|---|---|
| ~~**SC-001, the five-user review**~~ | **Closed 2026-08-06** by the product owner, who confirms it was carried out on their side. Not self-certified — which was always the point of it |
| Scenarios 7–11 as written | Covered incidentally by the above rather than walked line by line |

### The decisions that were still open, and how they closed

All five were put to the product owner on 2026-08-06 with the interactive review
(`DESIGN-REVIEW.md`) and answered the same day.

| Decision | Resolution |
|---|---|
| **The accent** | **Blue is final.** The R11 question is closed — it had been reopened on the grounds that blue superseded an on-screen choice by computation alone, and the product owner has now made the on-screen call. The styleguide's candidate section becomes a record rather than a live choice |
| **`DELETE` as the loudest element on Projects** | **No change.** The current hierarchy is approved as it stands |
| **The confirmation dialog's modality** | **Make it a true modal**, rather than dropping the `aria-modal` claim. Built 2026-08-06: scrim, focus trap, initial focus, focus restore, Escape, scroll lock |
| **The mobile masthead at 21% of the viewport** | **No change** |
| **The two stale labels** — the styleguide's "Specimen" heading, and Account landing on a page titled "Settings" | **Still open.** Not addressed in the 2026-08-06 ruling; both are one-word changes whose wording is the product owner's |

### Found by running it — the shipped layout bug

**The mobile value card was discarding 39% of the screen.** Cards measured **208px inside a 343px
container** at 390px wide.

CSS table layout is established by the whole ancestor chain, not by one element. The reset set
`display: block` on the table, `thead`, `tr`, `td` and `th` and left **`tbody` at
`table-row-group`** — which keeps a table formatting context alive, and inside one a block-level
row is still sized by the anonymous table box, so it shrinks to fit its content. Confirmed by
setting `tbody` to `block` in the live page and watching the row jump to 343.2px.

**483 passing tests had nothing to say about it**, and could not have: vitest runs under jsdom,
which implements no layout engine. This is the same blind spot that keeps axe's colour-contrast
rule disabled and keeps `primitives.test.tsx` off class names — and it is the argument for T049
existing at all. A visual gate is not a formality when the automated suite is structurally unable
to see the category of defect.

The guard added is therefore a **stylesheet** test, not a rendering test:
`tests/table-collapse.test.ts` asserts every element in the table's box chain appears in the reset
**and** that the component puts that class on that element — a rule that resets a class nothing
carries is a rule that applies to nothing. Verified by removing `.body` and watching it fail.

### Found by running it — three defects in the Phase C gate itself

See the git history for 2026-08-05:

1. The accent section **did not render the accent that ships**. It marked deep indigo chosen and
   omitted blue entirely, while `tokens.css` has shipped blue since the retune.
2. The row labelled *"higher is further from red"* computed a **luminance ratio**, which measures
   lightness and not hue. Against these candidates it inverted the answer — blue is 136° from the
   destructive red and scored lowest; violet-indigo is 105° away and scored highest. Replaced with
   real hue distance.
3. Two of four candidate notes **quoted ratios from the specimen palette** the retune replaced.
   Violet-indigo's cited 3.38:1; it now measures 2.83 against a 3.0 floor.

The pattern in all three: the gate drifted when the palette changed underneath it, and nothing
failed. There is now a test asserting the chosen candidate matches `--action-primary` as parsed
from `tokens.css`.

### The accent, confirmed

Rendered as real components on the real grounds in both appearances. **Blue holds**, and the
evidence is stronger than what had been written down:

| Dark appearance | Blue | Deep indigo | Violet-indigo | Floor |
|---|---|---|---|---|
| Inverse text on the fill | **7.11** | 3.68 ✗ | 3.40 ✗ | 4.5 |
| Rule on a raised surface | **5.91** | 3.06 | 2.83 ✗ | 3.0 |
| Hue distance from destructive | **136°** | 113° | 105° | higher is better |

Indigo is genuinely better in light (8.71 vs 5.82). It fails in dark, which is the appearance the
product is designed for first — and its fill cannot carry the near-black `--text-inverse` at all.
Making indigo work means reverting `--text-inverse` to white in both appearances, which is exactly
the bug that token was inverted to fix.

### Open questions the walkthrough raised, not yet acted on

These are judgement calls against the direction's own rules rather than outright bugs, so they are
recorded rather than changed. All three are visible on the Projects screen.

**1 — The action hierarchy inverts on Projects.** `visual-language.md` gives the accent three jobs,
the first being *the primary action*. Settings obeys it: `SAVE PROFILE` is a filled accent button.
Projects does not — `CREATE PROJECT` is the quiet secondary variant on the screen where creating is
the entire point, while each row's `DELETE` is a filled saturated red. **The loudest thing on the
screen is the destructive action and the primary action is the quietest.** Either Projects' create
button should take the accent, or Settings' should not, but they cannot both be right.

**2 — Filled destructive, once per row.** At forty projects that is forty saturated red fills in a
dense register. The contract requires destructive to carry `--action-destructive` *and* a word
naming the consequence; it does not require a fill. A destructive **secondary** would still satisfy
the contract and would stop the register reading as an alarm.

**3 — The same empty state gets two treatments.** The Dashboard renders `FirstRunEmptyState` for
"no projects" — a raised panel, an explanation and a primary action. Projects renders the same
condition as a bare sentence: *"No projects yet. Create one above to get started."* FR-011 governs
empty-versus-unavailable and does not forbid this, but two treatments of one state on two screens is
the drift `component-inventory.md` exists to prevent.

**4 — Cosmetic.** The styleguide's own monumental heading still reads **SPECIMEN**, the name of the
direction reversed on 2026-08-04. It is the first word on the page that reviews the direction which
replaced it.

### Dev-only observation, not a product defect

Confirming an email in the dev server shows **"That link did not work"** even when it worked.
React StrictMode double-invokes the effect, the first call consumes the one-time token and the
second correctly reports it used. Production builds do not double-invoke. Worth knowing before
someone debugs a token bug that is not there.

---

## For whoever picks this up

Three things worth knowing that are not written anywhere else:

1. **Renaming a token is a breaking change.** The names are a published contract consumed by Specs
   003–013. Adding is compatible; renaming or removing carries the same deprecation obligation as a
   published API. The 2026-08-04 rewrite changed **values only**, which is why a whole-product
   direction reversal cost one file rather than a migration. Keep that property.

2. **`check-direction.mjs` can only see syntax.** It catches a literal colour, an untokenized radius
   and a banned motif. It cannot see that a surface deserved elevation, that a hairline was drawn
   where a surface step belonged, or that a state is carried by colour alone. Those are on review.

3. **The styleguide is the instrument, not a showcase.** It exists so a change can be seen in both
   appearances × both densities at once, which is the matrix where one-sided regressions hide. When
   you add a pattern, add it there in every state, or the next person cannot check yours.
