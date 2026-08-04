---
target: Spec 002 UI design foundation (token layer + 19 stylesheets)
total_score: 28
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 3
timestamp: 2026-08-04T12-26-14Z
slug: frontend-src-styles-tokens-css
---
⚠️ DEGRADED: single-context (session policy gates sub-agent spawning on an explicit user request; the user invoked the skill, not agents)

Additional degradation: **no browser inspection.** The Claude Chrome extension is not connected, so every visual finding below is computed from the token layer and the 19 stylesheets rather than observed on screen. Composition-level problems that only appear in the rendered page are out of reach of this run.

Mode: **Operate** (workspace UI, nine screens, long sessions against operational data).

## Design Health Score

| # | Heuristic | Score | Key Issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 3 | Skeletons reserve final dimensions, buttons carry loading, throttling states the wait. No global progress for multi-step flows. |
| 2 | Match System / Real World | 3 | Domain vocabulary is correct and errors are plain. Some security phrasing assumes practitioner context. |
| 3 | User Control and Freedom | 3 | Typed-name delete gate, archive as the reversible peer of delete. No undo after a destructive confirm. |
| 4 | Consistency and Standards | 4 | One token layer, mechanically enforced by `check-direction`. Genuinely excellent — a literal colour cannot ship. |
| 5 | Error Prevention | 4 | Disabled-until-valid, live password rules, draft preservation, typed-name gating. |
| 6 | Recognition Rather Than Recall | 3 | The Readout strip solves the hardest recall problem (which client am I in). Weak hierarchy undercuts it. |
| 7 | Flexibility and Efficiency | 2 | Density toggle is a real accelerator. No keyboard shortcuts, no bulk actions, no command palette. |
| 8 | Aesthetic and Minimalist Design | 2 | Genuinely uncluttered — no stat cards, no charts. But nothing dominates: the noise floor problem below. |
| 9 | Error Recovery | 3 | Icon + text errors, `role="alert"`, work preserved. Recovery guidance is thin in places. |
| 10 | Help and Documentation | 1 | No help surface, no contextual hints beyond the Readout's hover/focus title. |
| **Total** | | **28/40** | **Good — solid foundation, weak areas are visual hierarchy and the help layer** |

## Design Specificity Verdict

**LLM assessment: this is authored, not category-interchangeable.** The Readout tenancy strip, the empty-vs-unavailable distinction as two visually different conditions, the refusal to render a zero for an unbuilt capability, status that survives greyscale, and the outright absence of a `.card` rule in `workspace.module.css` are decisions no generic dashboard template makes. Specificity is not the problem.

The problem is that the execution **flattened**. The direction removed elevation and corner radius on purpose, which leaves exactly two structural instruments — surface value and rule weight. One of those two was then set to nearly zero, so the whole structural load fell on the other.

**Deterministic scan**: `detect.mjs --json frontend/src` returned `[]`, exit 0. Clean. No detector findings to reconcile, which is consistent with the problem being in the values rather than in the markup.

**Visual overlays**: not available. Browser automation is not connected; no overlay was injected and none should be claimed.

## Overall Impression

The engineering discipline here is better than the design. The token contract, the computed contrast gate, and the mechanical direction checks are stronger than most production design systems ever get. What's missing is *contrast of emphasis*: the palette spends its entire range on text legibility and almost none of it on structure. Every surface sits at the same value, every rule is loud, and one saturated colour appears thirteen times in the whole application.

**The single biggest opportunity: invert the current relationship between grounds and lines.** Widen the surface ladder so grouping is carried by value, and quiet the hairlines so they stop competing. That one change addresses all three of your symptoms at once.

## What's Working

1. **The token contract is real, not aspirational.** `check-direction` fails the build on a hex outside `tokens.css`, and `contrast.test.ts` parses the actual file rather than a TypeScript copy of it. Restyling is therefore cheap and safe — which is why everything below is refinement, not reconstruction.
2. **Honest absence is designed, not defaulted.** Empty, unavailable, restricted and failed are four conditions with four treatments, and an unbuilt capability never renders a zero. This is a genuinely hard thing most products get wrong.
3. **Status survives greyscale.** Glyph plus text label, colour as reinforcement only. Evidence leaves this product as screenshots pasted into client reports, and that requirement is honored in the primitive rather than in a guideline.

## Priority Issues

### [P1] Surfaces are flat, so all structure is carried by lines

Measured against the shipped tokens:

| Pair | Light | Dark |
|---|---|---|
| `raised` vs `base` | 1.10:1 | 1.07:1 |
| `base` vs `sunken` | 1.10:1 | 1.03:1 |
| `border-subtle` vs `raised` | 4.07:1 | 3.48:1 |
| `border-strong` vs `raised` | 12.46:1 | 8.35:1 |

Surface steps of 1.03–1.10:1 are below reliable perception, especially on a laptop panel at an angle at night — the stated operating context. Meanwhile `--border-subtle` sits at 4.07:1, which is *text* contrast, and it is the most-used token in the system (24 declarations). Usage across the stylesheets is 50 border declarations against 21 surface declarations.

**Why it matters**: with no perceptible ground difference between a panel and the page behind it, nothing groups. The user reads a field of similarly-weighted lines and has to construct the grouping mentally on every screen. This is the direct cause of "weak hierarchy," and most of "spacing feels off" — spacing only reads as rhythm when there are grouped units to space *apart*.

**Fix**: widen the surface ladder to roughly 1.3–1.5:1 per step in both appearances, and drop `--border-subtle` to ~1.8–2.2:1 so hairlines whisper. Keep `--border-strong` where it is for genuine dividers. This is a values-only change inside `tokens.css`; `contrast.test.ts` will re-verify every text pair automatically.

**Suggested command**: `/impeccable colorize`

### [P1] The accent nearly disappears in the leading appearance

`--action-primary` measures **8.71:1** against `raised` in light and **3.43:1** in dark. Dark is documented as the leading appearance. The primary action is therefore more than twice as prominent in the appearance the product treats as secondary, and the "light and dark are peers, not inversions" claim does not survive contact with this token.

It is also the only saturated colour in the entire palette, appearing 13 times across 19 stylesheets — buttons and focus rings, essentially nowhere else.

**Why it matters**: a night-working practitioner cannot find the primary action as fast as a daytime one. And with one accent used thirteen times, the product reads as monochrome — which is what "colour feels wrong" usually means when the palette isn't actually ugly.

**Fix**: lift the dark accent to ~5–6:1 against `--surface-raised`, then give the accent a second and third job beyond buttons — the active navigation rule, and the current-project marker in the Readout. Tenancy is the product's stated hardest problem; the one colour that carries emphasis should be pointing at it.

**Suggested command**: `/impeccable colorize`

### [P1] The spacing scale is linear, so the middle is interchangeable

Twelve steps at a flat 4px increment. Actual usage:

```
27 × space-2 (8px)    17 × space-6 (24px)   17 × space-4 (16px)
17 × space-3 (12px)   14 × space-1 (4px)    12 × space-5 (20px)
 6 × space-7 (28px)    5 × space-8 (32px)    2 × space-12 (48px)
```

Five heavily-used steps span 8–24px, and 12/16/20 are perceptually adjacent. Steps 9, 10 and 11 are dead; the top of the scale is unused. A designer choosing between `--space-4` and `--space-5` has no principle to choose by, so across 19 stylesheets written over several days the choice drifts — and drift at that granularity is exactly the thing that reads as "off" without being locatable.

**Why it matters**: rhythm requires perceptible jumps. A scale whose neighbouring steps are indistinguishable produces inconsistency that no reviewer can point at and no test can catch.

**Fix**: collapse to a modular scale — 4, 8, 12, 16, 24, 32, 48, 64 — retiring 20, 28, 36, 40, 44. Keep the retired names resolving to their nearest surviving neighbour for one release, since `contracts/design-tokens.md` makes removal a breaking change.

**Suggested command**: `/impeccable layout`

### [P2] Weight runs inverse to size, so nothing dominates

`--weight-display: 300` at 56–72px; `--weight-label: 650` at 10–11px. The smallest type in the system is the heaviest and the largest is the lightest. No element is ever simultaneously large *and* heavy, so no single thing on a screen wins.

This is a coherent editorial choice — it is what makes the type-specimen direction feel like a specimen. But Operate mode asks "what matters here" to be answerable in under a second, and this trades that away.

**Fix**: raise `--weight-display` to 400 and let the *page* h1 stay light while section anchors gain weight — or keep the display face light and give the primary action a heavier label. One of the two, not both.

**Suggested command**: `/impeccable typeset`

### [P2] Mono as the default UI face taxes reading and localization

`--font-display: var(--font-mono)`, with mono promoted from label face to product default. Monospace at body size costs measurable reading speed and widens every string — which collides with the stated commitment to allow labels ~40% longer than English.

This one is brief-level, not token-level: it is close to the heart of the direction. Raised because it is a cost worth having chosen deliberately rather than inherited.

**Suggested command**: `/impeccable typeset`

## Persona Red Flags

**Alex (Impatient Power User)** — the bug bounty hunter working many targets in one sitting:
- No keyboard shortcuts anywhere. No command palette. Switching project requires navigating rather than typing.
- No bulk actions on any collection — projects are archived and deleted one at a time.
- The density toggle is the one real accelerator, and it is excellent. It is also the only one.

**Sam (Accessibility-Dependent)**:
- Focus is genuinely well handled — every `:focus-visible` ring is now asserted to use `--border-focus`, and nothing suppresses an outline without a replacement. Better than most shipped products.
- But `--border-subtle` at 3.48:1 in dark is the boundary of several disabled controls; at 200% zoom with a low-vision reader the flat surface ladder gives no secondary cue, since the grouping the sighted user infers from lines has no value difference behind it.

**The Consultant (project-specific, from PRODUCT.md)** — switching client organizations constantly:
- The Readout strip is the right answer and it is in the right place.
- But it is styled in the same muted register as everything else. The one thing that must never be ambiguous is drawn with the same weight as the page it sits above. This is the single highest-value place to spend the accent.

## Minor Observations

- `--space-9`, `--space-10`, `--space-11` have zero uses; `--space-12` has two. The top of the scale is decoration.
- `--surface-overlay` is used once. Either it earns a role or it is a token maintained for nothing.
- `--status-unavailable` as a blue-grey distinct from every severity hue is a good, quiet decision worth keeping through any retune.
- 50 border declarations to 21 surface declarations is the ratio that summarizes this critique.

## Questions to Consider

- If elevation and radius are both gone by choice, what is *left* to say "this is a group"? Right now the answer is "a line", and one instrument cannot carry hierarchy alone.
- What would this look like if the accent pointed at the current client instead of at the Save button?
- The scale has twelve spacing steps and seven type sizes. Which of those numbers is doing real work?
- Dark is the leading appearance. Is it the one that was designed first, or the one that was checked second?
