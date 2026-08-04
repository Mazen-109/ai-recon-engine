# Handoff Note — Spec 002, UI Design Foundation

**Started 2026-08-03 (T003/T004). Completion is T046, which has not run — the sections on what is
implemented, what remains design-only, and the unanswered handoff questions are still pending, as
the footer says.** This file is written incrementally: the
baseline and asset provenance are recorded at the start of implementation because they are facts
about the starting state that cannot be reconstructed later.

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

*Sections on what is implemented, what remains design-only, and unanswered handoff questions are
completed at T046.*
