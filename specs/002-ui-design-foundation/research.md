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

## R3 — Appearance preference: storage and first paint

**Decision**: Three states — `light`, `dark`, `system` (default). Persisted in `localStorage` under
one key. Applied by a tiny inline script in `index.html` that runs **before** first paint.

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

## R5 — Handoff medium

**Decision**: A runnable HTML/CSS prototype under `specs/002-ui-design-foundation/design/`, one
file per screen, each rendering both appearances, all importing the same `tokens.css`. An
`index.html` contact sheet links them.

**Rationale**: The spec asks for "high-fidelity desktop and mobile designs". Static images cannot
be produced here and would not be checkable if they were; prose cannot be looked at. A browser page
can be opened at any width, toggled between appearances, keyboard-traversed, and read by a screen
reader — so acceptance scenarios about focus order and non-colour cues are demonstrable rather than
asserted.

It also removes the usual handoff failure mode. Because `tokens.css` is the *same file* the app
imports, "the design says one thing and the app does another" is a condition a test can detect.

**Drift control**: `frontend/src/styles/tokens.css` is a verbatim copy, with a test asserting byte
equality against the spec copy. Copy-with-a-test rather than a symlink or a build step: symlinks
are unreliable across Windows checkouts (this repo is developed on Windows and CI'd on Linux), and
a build step would make the static prototype require a bundler, defeating the point.

---

## R6 — Typography

**Decision**: A system font stack for UI text and a monospace stack for technical values (domains,
IP ranges, hashes, timestamps). No web font.

**Rationale**: A downloaded font is an external request on first paint, a licensing question, and a
supply-chain surface — for a product whose own constitution requires TLS everywhere and pins
dependencies by lockfile. System stacks render immediately with no layout shift and look native on
each platform.

Monospace for technical values is a legibility decision, not decoration: `rn` vs `m` and `0` vs `O`
matter when the string is a domain a user must verify, and FR-010 puts source and asset identity at
the top of the evidence hierarchy.

**Rejected**: Inter or similar self-hosted (adds ~100 KB and a build asset for a difference most
users cannot name); Google Fonts CDN (external request, blocked by the CSP posture a security
product should adopt).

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

## Resolved unknowns

Every `NEEDS CLARIFICATION` from the Technical Context is closed above:

| Unknown | Resolved by |
|---|---|
| Styling technology | R1 — plain CSS + custom properties + CSS Modules, zero dependencies |
| Token format | R2 — semantic custom properties, role-named |
| Light/dark mechanism | R2, R3 — media query default, attribute override, pre-paint script |
| Where appearance is stored | R3 — `localStorage`, not the profile; unaudited by design |
| How contrast gets verified | R4 — computed WCAG ratios in Vitest |
| Handoff medium | R5 — runnable prototype, shared `tokens.css`, byte-equality test |
| Typeface | R6 — system stacks, no web font |
| Non-colour status cues | R7 — shape + icon + text |
| Breakpoints | R8 — 640 / 1024, tables collapse to cards |
| Keeping 194 tests honest | R9 — green without weakening; test diff reviewed separately |

**Open for product-owner approval** (not blocking Phase A, per handoff item 7): the specific
mineral hues. The spec fixes the *roles* — ink/navy structure, warm clay action, muted teal
verified — but the exact values are a judgement the prototype will make concrete and you can reject
cheaply, since changing them is one file.
