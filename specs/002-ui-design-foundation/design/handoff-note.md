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
- **SC-001, the five-user review.** Cannot be self-certified. It is the one criterion that would
  have caught the first execution's failure, and it must be scheduled rather than assumed.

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
| **5** | **No detail-page layout and no return path.** Navigation is five flat destinations; nothing covers list → detail, a breadcrumb, or a back affordance | Genuinely Spec 003's to decide, but it will have to invent it with no rule to follow |
| **6** | **Six `--status-*` tones against a conventional five-level severity scale** (critical / high / medium / low / info). The mapping is unstated | The scale's deferral is deliberate and correct; the *mapping* still needs deciding when it lands |

**The honest reading**: items 1 and 4 are defects in this spec's own delivery — the contract names
them and the code does not contain them. Items 2, 3, 5 and 6 are legitimate deferrals, but they are
deferrals a second designer meets on their first screen, so they should be answered early in Spec
003 rather than discovered in it.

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
