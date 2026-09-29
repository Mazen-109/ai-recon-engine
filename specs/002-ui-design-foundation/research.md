# Phase 0 Research — UI Design Foundation

Decisions taken before design begins, each with the alternative that was rejected and why. The
recurring theme: this product has no CSS at all, so every choice here is unconstrained by legacy
and binding on every later phase.

---

## R1 — Styling technology

**Decision**: Plain CSS with custom properties for the token layer, plus CSS Modules for component
scoping. No styling dependency added.

**Rationale**: Vite compiles `*.module.css` natively — the capability is already installed and
already used by the build this repo ships. The token layer must be readable by both the review
prototype (static HTML, no bundler) and the React app; CSS custom properties are the only format
both consume without a build step, which is what lets one file be the shared source of truth.

The constitution pins React and TypeScript strict and is silent on styling, so nothing is
mandated. Adding a framework would be a permanent maintenance and supply-chain surface — and the
project's own CI gate already treats dependency advisories as merge blockers, with one accepted
exception being carried. Buying utility classes at that price is not warranted.

**Alternatives considered**:

- *Tailwind* — the strongest candidate, and rejected on a specific mechanism rather than taste. It
  would split the handoff from the implementation: the prototype would carry semantic HTML while
  the app carried utility strings, so the two could not share a stylesheet and the design would
  drift the first time someone edited one. It also inverts this phase's premise — the spec asks
  for *documented rules another designer can follow*, and a utility class list is a rendering of
  those rules, not a statement of them.
- *CSS-in-JS (styled-components, emotion)* — runtime cost, a React-only token layer the static
  prototype cannot read, and a dependency for something the platform does natively.
- *One global stylesheet, no modules* — no scoping, so component styles collide by class name as
  the surface grows. The product is heading for data-dense screens; that is exactly when a flat
  namespace fails.

---

## R2 — Token format and light/dark mechanism

**Decision**: Semantic custom properties in `:root`, with dark values supplied by both
`@media (prefers-color-scheme: dark)` and a `[data-appearance="dark"]` attribute on the root
element. Components reference only semantic names, never raw colour values.

```css
:root {
  --surface-base: …;  --surface-raised: …;  --text-primary: …;
  --action-primary: …;  --status-verified: …;  --status-danger: …;
}
```

**Rationale**: Two value sets behind one set of names is what makes light and dark *peers* rather
than one being an inversion of the other, which FR-003 requires explicitly. A component written
against `--surface-raised` is correct in both appearances by construction, and neither can be
changed without someone choosing the new value deliberately.

The media query supplies the system default; the attribute lets an explicit user choice win. Both
are needed: media query alone cannot express "I want dark on a light-mode machine", and attribute
alone ignores the system preference on first visit.

**Rejected**: raw hex values in component styles (a palette change becomes a repo-wide
find-and-replace, and light/dark divergence becomes undetectable); a JS theme object (invisible to
the static prototype, and re-renders on switch instead of recalculating style).

**Naming rule**: tokens are named for **role**, not appearance — `--surface-raised`, not
`--grey-100`. A token called `--grey-100` that resolves to a near-black in dark mode is a lie in
its own name, and that is how palettes rot.

---

## R3 — Preferences: storage and first paint

*Extended 2026-08-03 to cover density (FR-018) alongside appearance (FR-017).*

**Decision**: Two independent preferences, one mechanism. Appearance has three states — `light`,
`dark`, `system` (default). Density has two — `comfortable` (default) and `compact`. Each is
persisted in `localStorage` under its own key and applied as its own root attribute
(`data-appearance`, `data-density`) by a tiny inline script in `index.html` that runs **before**
first paint.

Density is deliberately **not** given a `system` state. There is no OS-level density signal to
follow, and inventing one from viewport width would silently override a choice the user made — the
exact failure mode `system` exists to prevent for appearance.

**Rationale**: If the attribute is set by React after hydration, a user who chose dark sees a white
flash on every load. The inline-script-before-paint pattern exists specifically to avoid that, and
it is the only part of this that must not be a React component.

`system` is a real third state, not the absence of a choice: a user who has never chosen and a user
who explicitly wants to follow their OS are indistinguishable if you only store `light`/`dark`, and
they behave differently when the OS setting changes.

**Storage siting**: `localStorage`, not the user profile. It is a per-device display preference
carrying no tenant data, so putting it on the server would mean a new column, a migration, an
endpoint, an authorization check, and a tenancy question — for a setting that should differ between
someone's laptop and their phone anyway. Explicitly *not* audited (Principle VI): a display toggle
is not a security-relevant event, and adding noise to an append-only trail devalues everything
already in it.

---

## R4 — Contrast verification

**Decision**: Compute WCAG 2.1 contrast ratios directly from the token pairs in a Vitest test.
Every foreground/background pair the design declares as legitimate is asserted at **≥4.5:1** for
body text and **≥3:1** for large text and UI boundaries, in both appearances.

**Rationale**: This closes a real hole. `frontend/tests/a11y.test.tsx` is titled "axe-core — WCAG
2.1 AA" but contains a test asserting that the contrast rule is *unmeasurable*, because axe cannot
resolve colours without layout and jsdom provides none. The reasoning there is honest, but the
result is that the most commonly failed AA criterion is the one criterion the suite does not check.

Contrast does not actually need a browser. It needs two colours and the WCAG relative-luminance
formula. Reading the token pairs and computing the ratio tests the design where the design is
decided — at the palette — rather than at the pixel, and it runs in milliseconds with no new
dependency.

**Rejected**: Playwright or a real browser (a heavyweight dependency and a second CI job for a
number derivable arithmetically); trusting a contrast checker at design time (unversioned, unenforced,
and silently stale the moment a token changes).

**Consequence**: the existing "unmeasurable" test should be narrowed to what it actually protects —
that axe's colour rule stays disabled deliberately — with a pointer to the contrast test that
replaces it. It should not simply be deleted; its docstring records why jsdom cannot do this.

---

## R5 — Handoff medium — **REVERSED 2026-08-03**

**Previous decision**: a runnable static HTML/CSS prototype under `design/`, one file per screen,
with `tokens.css` copied verbatim into the app and a byte-equality test guarding the copy.

**New decision**: no static prototype. The **running application** is the handoff, and one
**dev-only styleguide route** (`/_styleguide`, mounted only under `import.meta.env.DEV`) carries
the token layer, every FR-006 pattern in every state from `contracts/component-states.md`, both
appearances, both densities, and the four FR-009 design-only blueprints.

**Why the reversal.** The original reasoning was sound about the *medium* — a browser page beats
images and prose, and it was right for exactly the reasons it gave. It was wrong about the
*source*. Building the same nine screens twice meant every subsequent change had two homes, and the
byte-equality test guarded only the token file: nothing prevented `prototype.css` and the app's
component styles from drifting, which is where a design actually lives. The previous execution
proved the cost before it proved the benefit — the prototype's component layer was written and then
never reconciled with the components that shipped.

A dev-only route removes the second home entirely. The styleguide renders the *real* components
through the *real* token layer, so a pattern that looks right on it is right, by construction and
not by discipline. Nothing can drift from itself.

**What the reversal gives up, and why that is acceptable**: the handoff no longer opens as a static
file with no server. A reviewer runs `npm run dev`. That is a real cost, and it is smaller than the
cost it replaces — this repository's reviewers already run the dev server, and the alternative was
maintaining a parallel implementation of the entire component library.

**Consequences**: `design/tokens.css` and `design/prototype.css` are deleted. The byte-equality
assertion in `contrast.test.ts` is deleted with them — it guarded a copy that no longer exists, and
keeping it would be a test asserting the presence of the problem this decision removed.

---

## R6 — Typography — **REVERSED 2026-08-03**

**Previous decision**: system font stacks only, no web font. Its stated rejection of a self-hosted
face was that it "adds ~100 KB and a build asset for a difference most users cannot name".

**New decision**: **Recursive Variable**, self-hosted as one subsetted `woff2` under
`frontend/public/fonts/`, serving both the monospace register (technical values, and the display
register) and the sans register (long-form UI text). The system monospace and sans stacks remain,
as the fallback.

**Why the reversal.** The old rejection was a correct answer to the question it asked. That
question no longer applies, for two reasons.

The first is that the difference is now nameable: it is the visual identity. Under the confirmed
direction the monospace is not a detail applied to technical values, it is the **display face** —
the thing set at 56–72px that makes a screen recognisable at a glance. A system monospace stack
renders as SF Mono, Consolas, or DejaVu Sans Mono depending on the reader's machine, which means
the product's most prominent typographic element would be *different on every operating system*.
That is not a difference users cannot name; it is the absence of an identity.

> **Amended 2026-08-04 — the conclusion changed and the decision did not.** Mono is no longer the
> display face (`design-brief.md` §7 decision 5); sans leads and mono is reserved for values with
> no word boundaries. The self-hosted variable file survives the reversal *unchanged and for a
> stronger reason than this paragraph gave*: one file now serves **both** registers through
> Recursive's `MONO` axis, so the sans the product speaks in and the mono its evidence is set in
> are the same download and the same metrics. The per-machine-rendering argument still applies to
> every technical value on every screen — which is most of what a reader here is checking.

The second is that the direction's signature interaction needs a real variable axis. The density
control interpolates weight and optical treatment across the field as it recomposes; a static
fallback face can step between two named instances, but the interpolation is the thing being built.

**Why Recursive specifically**: one file yields both registers (mono and sans), which halves the
payload versus two families; its variable axes are the face's entire premise rather than a bolt-on,
so the axis control has something real to drive; and it is open-licensed (SIL OFL), which closes
the licensing question the previous decision raised.

**The original objections, addressed rather than dismissed:**

- *External request on first paint* — does not apply. The file is same-origin under `public/`.
  There is no CDN, no third-party DNS lookup, and nothing for a CSP to have to allow. The previous
  entry's rejection of the Google Fonts CDN stands and is untouched.
- *Supply-chain surface* — a font file committed to the repository is reviewed once and pinned by
  the commit that adds it. It enters no lockfile and no CI vulnerability scan because it is not a
  package.
- *Layout shift* — bounded by `font-display: swap`, matched fallback metrics, and the requirement
  in `design-brief.md` §7 that hierarchy must not depend on an axis value the fallback lacks. If the
  file fails to load, the interface degrades to system stacks and stays usable and correctly laid
  out. It loses character; it does not lose structure.
- *Payload* — ≤ 100 KB subsetted to Latin, and it is a named line item in the plan's performance
  budget rather than an unmeasured cost.

Monospace for technical values remains a legibility decision, not decoration: `rn` versus `m` and
`0` versus `O` matter when the string is a domain a user must verify, and FR-010 puts source and
asset identity at the top of the evidence hierarchy. The direction extends that logic rather than
overriding it — if the technical value is the most important thing on the screen, it should also be
the largest.

**Rejected**: Google Fonts or any CDN (external request, and a security product should not need one
to render its own name); two separate families for mono and sans (double the payload for a
coherence the single family gives for free); a static non-variable face (no axis for the density
interaction to drive).

---

## R7 — Non-colour status encoding

**Decision**: Every status is a **shape + icon + text label**, with colour as reinforcement only.
Status pills carry a glyph and a word; severity is never encoded by colour alone.

**Rationale**: FR-005 and SC-004 require it, and roughly 1 in 12 men has a colour-vision deficiency
— a meaningful fraction of a security-practitioner audience. Beyond accessibility, this is an
evidence-integrity property: a finding whose severity is only a red dot cannot be read in a
screenshot pasted into a ticket, printed, or greyscale-rendered.

The mineral palette makes this harder in a useful way. With no neon and no rainbow, colours are
close in luminance by design, so colour *cannot* carry the whole signal — the constraint forces the
correct pattern rather than merely permitting it.

---

## R8 — Responsive strategy

**Decision**: Three breakpoints — mobile `<640px`, tablet `640–1023px`, desktop `≥1024px` —
mobile-first, with data tables collapsing to stacked cards below the tablet breakpoint.

**Rationale**: FR-012 forbids horizontal page scrolling at common mobile widths, and a table of
domains, timestamps, and statuses cannot honour that by shrinking; it has to change shape. Stacked
cards keep every field readable and preserve the source/asset/status/time/next-action priority
FR-010 sets.

Three breakpoints because each names a real layout change (single column, sidebar collapse, full
shell). More would be unverifiable — the spec requires every core pattern documented at every
breakpoint, and that cost is linear.

---

## R9 — Restyling without behaviour change

**Decision**: Restyle by adding class names to existing markup. Where a test queries by
`getByRole`, `getByLabelText`, or visible text, the markup must keep satisfying that query. A test
may only be edited when an element genuinely moved, and never to weaken an assertion.

**Rationale**: 194 frontend tests query this DOM, and the risk in a restyle is not that it breaks
them loudly — it is that someone relaxes an assertion to make one pass and removes real coverage in
the process. This is the failure mode `test-guard` exists to catch, and the acceptance condition is
therefore stated as *green without weakening*, not merely *green*.

The existing markup is well-suited to this: it is semantic HTML with real `<label for>` pairings
and no presentational wrappers, so most styling needs a class, not a restructure.

**Verification**: `git diff` on `frontend/tests/` is reviewed separately from the styling diff at
Phase C. A test change in a presentation-only phase is a claim requiring justification.

---

## R10 — Density as a CSS-only axis

*Added 2026-08-03 for FR-018.*

**Decision**: Density is one root attribute (`data-density`) that re-points a small set of custom
properties — row height, vertical padding, label size, the gap scale. Components reference those
properties and never branch on density in JavaScript. Nothing subscribes, nothing re-renders, and
no component receives a density prop.

**Rationale**: The naive implementation is a React context whose value every table row consumes;
that makes a display preference into a re-render of the largest collection on the screen, which is
precisely the wrong direction on the screens this matters for. Custom properties inherit through
the cascade for free, so changing one attribute on `<html>` recomposes the entire document in one
style recalculation. This is also what makes the plan's "no runtime style computation" budget
achievable rather than aspirational.

**Consequence for the contrast gate**: density changes size, not colour — but it changes which
text qualifies as "large text" under WCAG, and the 3:1 large-text allowance does not apply to a
label that compact mode drops below the threshold. The contrast test therefore evaluates the token
pairs against the **stricter** floor whenever any density renders that pair below large-text size,
rather than testing two independent matrices.

**Rejected**: a viewport-width heuristic (silently overrides an explicit choice — the failure mode
`system` exists to prevent for appearance); three or more density steps (each one multiplies the
review surface and none of the confirmed users asked for a middle setting).

---

## R11 — The accent decision, deferred to evidence — **RESOLVED 2026-08-03**

*Added 2026-08-03. Closed the same day, at the Phase C gate.*

**Decision**: The direction fixes the accent **strategy** — exactly one saturated colour, carrying
the primary action and the active state and nothing else, far enough from red that a destructive
action is never mistaken for the primary one. The specific hue was **not** fixed in this document.
It was chosen at the Phase C gate, on the styleguide route, where the candidates rendered against
the real grounds at the real component scales with computed contrast printed beside each.

**Rationale**: Choosing a hex value in a document and then discovering it fails at 11px on the dark
ground, or that it collides with the danger channel once both are on screen together, is how the
previous execution's palette was arrived at. The token layer makes the deferral free: the accent
lives in one file, so shipping the working violet-indigo blocked nothing and swapping it was a value
change, not a refactor.

### The outcome — **deep indigo**, chosen by the product owner

Four candidates were rendered as real primary and destructive buttons on the real grounds. The
product owner selected **deep indigo** over the working violet-indigo.

| | Light | Dark |
|---|---|---|
| `--action-primary` | `#3730c7` | `#5b57e0` |
| `--action-primary-hover` | `#2f29ab` | `#6864e2` |
| `--action-primary-active` | `#26228b` | `#4c49bc` |
| `--border-focus` | `#3730c7` | `#9d9aec` |

`--border-focus` moved with it. The brief gives focus to *the accent*, so leaving the ring violet
while the actions went indigo would have shipped two accents under one rule. The light ring is the
accent value itself, as it was before; the dark ring is a lighter tint of the same hue, because the
accent at full strength does not clear 3:1 against `--surface-overlay`.

**What the evidence said.** The measurement that decided nothing on its own but was the one worth
watching is the accent used as a **rule** on the dark grounds — the active tab's marker and the
selected row's leading edge. That pair is not in `contrast.test.ts`, which measures the accent as a
*fill* carrying `--text-inverse`, so it is only ever seen at this gate:

| | Violet-indigo (was) | Deep indigo (is) |
|---|---|---|
| On `--surface-base`, dark | 3.38:1 | **3.66:1** |
| On `--surface-raised`, dark | 3.16:1 | **3.43:1** |

Deep indigo clears the 3:1 non-text floor with more room in the appearance that leads. In light it is
stronger still (7.93:1 and 8.71:1), and every measured pair in `contrast.test.ts` passes unchanged —
139 assertions, green on the first run after the swap.

**The risk that was checked and not found.** Deep indigo sits nearer the enterprise blue the brief
steers away from, and nearer `--status-pending`. It is not a collision in practice: the accent is
only ever a fill or a rule, `--status-pending` is only ever text on a surface, and the two never
carry the same kind of mark. Worth writing down because it is the thing to look at again if a later
spec ever puts a status colour on a filled element — which this direction's contract already forbids.

### Superseded 2026-08-04 — the accent is now blue

**Everything above is the record of the Phase C gate and stands as history. It is no longer the
shipped accent.** Read the values from `tokens.css`; `design-brief.md` §7 decision 3 carries the
superseding decision and `PROJECT-LOG.md` the reasoning.

What this record got wrong is visible in its own evidence table above: the two numbers it printed
were **3.66:1 and 3.43:1**, and it read them as "clears the 3:1 non-text floor with more room in
the appearance that leads." They *do* clear the floor. But the same table's light-appearance
counterparts were 7.93:1 and 8.71:1 — so the accent was more than twice as prominent in the
appearance the product treats as secondary, and nobody at the gate asked whether the leading
appearance should be the one scraping the floor. The gate measured against a threshold when the
property that mattered was **balance between the two appearances**. A pass mark is not the same as
a good value, and only one of those two things was on screen.

The 2026-08-04 accent is balanced: 6.64:1 and 5.91:1 in dark, 5.28:1 and 5.82:1 in light. The
"risk that was checked and not found" above also resolved the other way — the accent *is* now near
the category's enterprise blue, accepted deliberately, with §7 decision 3 recording what carries
the distinction instead. The `--status-pending` note survives unchanged and is still the thing to
look at if a later spec puts a status colour on a filled element.

**Method regression to fix, not to repeat.** Indigo was chosen from rendered candidates on the real
grounds. Blue was chosen from computed ratios. That is the weaker of the two methods and it is
flagged for on-screen confirmation at T049.

---

## R12 — Keeping the direction from reverting to the default

*Added 2026-08-03. This entry exists because the first execution failed in exactly this way.*

**Decision**: The direction's non-negotiable rules are expressed as **mechanical checks**, not as
review conventions.

| Rule | Enforced by |
|---|---|
| ~~No corner rounding or shadow~~ → **rounding and elevation come from the scale** *(amended 2026-08-04)* | `check-direction.mjs` fails any `border-radius` that is not `var(--radius-sm\|-md\|-lg\|-full)` and any `box-shadow` that is not `var(--shadow-sm\|-md\|-lg)`. `text-shadow` still fails outright — CRT glow |
| No gradient or glass | grep over `frontend/src/**/*.css` for `linear-gradient`, `filter: blur`, `backdrop-filter` |
| No literal colours outside the token layer | grep for hex, `rgb(`, `hsl(`, `oklch(` in `*.module.css` |
| No terminal motifs | grep for `blink`, `steps(`, and the prompt glyphs used as decoration; plus the visual review item in the quickstart |
| Every colour token defines both appearances | `contrast.test.ts` — fails naming any one-sided token |
| Declared pairs meet 4.5:1 / 3:1 | `contrast.test.ts` — computed WCAG 2.1 ratios |

**Rationale**: The first execution violated no requirement and still produced the wrong result,
because "calm and precise" is unfalsifiable and "no rounded cards" is not. Every rule above is one
someone could otherwise satisfy in prose while doing the opposite in CSS. The grep rules are cheap,
they run in CI beside the existing lint, and a deliberate exception is a visible edit to the check
rather than a quiet edit to a stylesheet.

**Explicitly not enforced mechanically**: whether the result is *good*. That is what the Phase C
review gate and the SC-001 five-user review are for. These checks prevent a specific, observed
regression; they do not certify quality, and treating a green check as approval would repeat the
original mistake in a new form.

**Tested on 2026-08-04, and the second half of that paragraph is the half that came true.** The
checks did their job — no literal colour, no gradient, no terminal motif ever shipped, and the
direction never reverted to the category default. The Phase C review gate did not: it put a human
in front of `/_styleguide` and asked *which of these four accents*, and got a correct answer to a
question whose premise — the direction underneath the candidates — was what the product owner would
later reject. Phase 4 then closed green on it.

Two lessons, both narrower than "review more":

1. **A gate that offers four options cannot return "none of them, and here's why."** The Phase C
   checkpoint should have asked what the reviewer thought of the *screen*, with the accent choice as
   one question inside that, not as the whole of it.
2. **When the direction changed, two of these mechanical rules became wrong** — they forbade the
   restored radius and shadow tokens, making them unreachable, which is a dead entry in a published
   contract. A check derived from a direction has to be revisited when the direction moves, or it
   quietly enforces the previous one. That is the failure mode of a mechanical rule and it is the
   price of having them; it is still a price worth paying.

---

## Resolved unknowns

Every `NEEDS CLARIFICATION` from the Technical Context is closed above:

| Unknown | Resolved by |
|---|---|
| Styling technology | R1 — plain CSS + custom properties + CSS Modules, zero dependencies |
| Token format | R2 — semantic custom properties, role-named |
| Light/dark mechanism | R2, R3 — media query default, attribute override, pre-paint script |
| Where preferences are stored | R3 — `localStorage`, not the profile; unaudited by design |
| How contrast gets verified | R4 — computed WCAG ratios in Vitest |
| Handoff medium | R5 — **reversed**: no static prototype; a dev-only styleguide route |
| Typeface | R6 — **reversed**: self-hosted Recursive Variable, system stacks as fallback |
| Non-colour status cues | R7 — shape + icon + text |
| Breakpoints | R8 — 640 / 1024, tables collapse to cards |
| Keeping the suite honest | R9 — green without weakening; test diff reviewed separately |
| How density is applied | R10 — one root attribute, custom properties, zero re-renders |
| The accent hue | R11 — deferred to the Phase C gate, decided from rendered evidence |
| How the direction survives implementation | R12 — mechanical checks, not review conventions |

**Open, and deliberately so**: the accent hue (R11), decided at the Phase C gate. It blocks
nothing — the working value ships until then.

**Note on R9's baseline**: R9 was written against a count of 194 frontend tests. Phase A reverts
the previous execution's frontend footprint and **re-measures** the baseline at the restored tree;
that re-measured number, not 194, is what the Phase F gate is checked against. The rule is
unchanged — green without weakening — only the reference point moves.
