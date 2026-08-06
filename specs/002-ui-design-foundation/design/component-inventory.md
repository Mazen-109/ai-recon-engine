# Component Inventory — Spec 002, UI Design Foundation

**T045 · FR-006, FR-013 · written from the built system on 2026-08-05.**

This is the reference another designer or engineer uses to build a screen this product has not
built yet, without inventing a visual rule. Everything below was read out of the shipped source —
`frontend/src/styles/tokens.css`, the nineteen stylesheets under `frontend/src/`, and the component
modules themselves — not out of the direction that preceded them. Where the built thing and an
earlier artifact disagree, the built thing is recorded here and the disagreement is named.

**What lives where.** Three documents, three jobs, no overlap:

| Document | Answers |
|---|---|
| `design/visual-language.md` | *Why* the product looks like this — personality, anti-patterns, palette roles, rationale |
| `contracts/design-tokens.md` | The token **names**, as a published contract for Specs 003–013 |
| **This file** | *How to build a screen* — the patterns, their states, what they consume, and how they behave |

The token **values** are in `tokens.css` and are quoted here only where a number is needed to make
a rule usable. Do not copy values out of this file into a stylesheet; reference the token.

---

## 0. The four rules that govern everything below

Read these before the tables. Every pattern in section 3 is an application of them, and a new
pattern that breaks one of them is wrong regardless of how it looks.

**1 — Tokens only, enforced.** No literal colour appears outside `tokens.css`.
`frontend/scripts/check-direction.mjs` greps every `*.module.css` for `#`, `rgb(`, `hsl(`, `oklch(`,
for `backdrop-filter` and `linear-gradient`, for a `border-radius` that is not a token, and for the
banned terminal motifs. It runs inside `npm run lint` and exits non-zero on any hit. At the time of
writing it reports **19 stylesheets clean against 7 rules**.

**2 — Colour is never the only difference between two states.** Weight, width, tracking, glyph and
surface carry state first; colour reinforces. This is FR-005, and it is also what makes a screenshot
pasted into a ticket still legible.

**3 — Group with surface first, rule second.** The direction this replaced drew 50 borders against
21 surfaces and every screen read as boxes. The shipped balance is **23 surface fills against 48
border declarations**, and the ratio is still moving the right way rather than arrived: reach for
`--surface-raised` or an elevation step before reaching for `--border-subtle`. A hairline is correct
where *nothing else* marks the edge.

**4 — Density is CSS, never JavaScript.** No component takes a density prop, reads
`data-density`, or branches on it in TS. One root attribute re-points five custom properties and the
document recomposes in a single style recalculation. A density prop threaded through a table row is
the implementation this rule exists to forbid.

---

## 1. Type hierarchy

One family, two registers. `Recursive` serves both through its `MONO` variable axis, which is why
the axis settings are tokens as well — **a family token used without its axis token renders the
wrong register.**

```css
font-family: var(--font-ui);
font-variation-settings: var(--font-axis-sans);   /* required, not optional */
```

**Sans is the product default** (`body` in `global.css`). Mono is the exception, applied per pattern
to values with no word boundaries: domains, addresses, hashes, CIDR ranges, and the columns that
carry them. `--text-technical` is the colour that goes with that register.

### The ladder

| Token | Value | Used for |
|---|---|---|
| `--size-display-lg` | 52px | Reserved for a heading larger than the anchor. **Unused** |
| `--size-display` | 40px | The page anchor — **one per screen, not one per section**. The signed-out heading |
| `--size-3xl` | 44px | Reserved. **Unused** |
| `--size-2xl` | 32px | Wordmark at `lg`, auth headings |
| `--size-xl` | 24px | Section headings, the dialog title, a card's monumental value |
| `--size-lg` | 18px | Subheadings, table captions |
| `--size-md` | 15px | **Body.** The default; everything unmarked is this |
| `--size-sm` | 13px | Secondary and supporting text, hints |
| `--size-xs` | 11px | The tracked uppercase label register |
| `--density-label-size` | 11px / 10px | The label register **where density applies** — see below |

There is deliberately no `--size-4xl`. A numbered step invites a fifth and a sixth; the page anchor
is named for its job instead.

The three tokens marked **Unused** are declared, contracted, and rendered in the styleguide's token
listing, but no shipped screen consumes them. They are available to a later spec — reaching for one
is not a violation. Inventing a fourth size outside the ladder is.

**`--size-xs` versus `--density-label-size`.** Both are 11px in comfortable. Use
`--density-label-size` for labels inside a pattern that compresses with the density axis — table
column headers, field labels, pill text, readout labels. Use `--size-xs` for a label that should
hold its size regardless, which today is only the instrument panel's own legends: the control that
sets density must not resize as you drag it.

### Weight and tracking

| Token | Value | Rule |
|---|---|---|
| `--weight-regular` | 400 | Body |
| `--weight-medium` | 500 | Emphasis inside body, a selected row's subject |
| `--weight-semibold` | 600 | Section headings |
| `--weight-label` | 600 | **Always** paired with `--tracking-label` and `text-transform: uppercase` |
| `--weight-display` | 600 | **Always** paired with `--tracking-display` |
| `--tracking-label` | +0.06em | Uppercase needs the extra space; lowercase never takes this |
| `--tracking-display` | −0.02em | Large type needs it tightened; body never takes this |

The two tracking tokens are not interchangeable and neither is optional. Uppercase at default
tracking reads as shouting; 40px type at default tracking reads as loose.

`--leading-tight` (1.15) for headings and single-line labels · `--leading-normal` (1.5) for body ·
`--leading-relaxed` (1.7) for the long explanatory paragraph in an empty state or a dialog.

`font-variant-numeric: tabular-nums` is set globally, so a column of timestamps and counts aligns in
**both** registers and in the fallback face. Do not re-declare it per component.

---

## 2. The scales

### Spacing — modular, not linear

```
--space-1   4px      --space-5  24px      --space-9   56px
--space-2   8px      --space-6  32px      --space-10  64px
--space-3  12px      --space-7  40px      --space-11  80px
--space-4  16px      --space-8  48px      --space-12  96px
```

Every step is a perceptible jump from its neighbour. That is the whole point: the scale this
replaced ran twelve flat 4px steps whose middle — 12, 16, 20 — was perceptually identical, so
choosing between them had no governing principle and nineteen stylesheets drifted.

**Choosing a step.** `1–2` inside a control · `3–4` between related elements · `5–6` between
elements in a group · `7–8` between groups · `9–12` page-level intervals, sparingly. If two
candidate steps look equally right, the scale has already failed and you should take the smaller.

**Padding inside an interactive control is not on this scale** — it is `--density-pad-y` /
`--density-pad-x`, because it compresses. Space *between* things is on this scale, except for the
gap inside dense collections, which is `--density-gap`.

### Rule weights

| Token | Value | Meaning | Shipped uses |
|---|---|---|---|
| `--rule-hairline` | 1px | An edge nothing else marks | 29 |
| `--rule-medium` | 2px | **The focus ring**, and a state that must survive greyscale | 24 |
| `--rule-heavy` | 3px | A datum — the leading edge that says *this is the subject* | 12 |

`--rule-medium` is the focus ring's width everywhere. Do not draw a 2px decorative rule beside a
focusable element; at a glance it reads as focus.

`--rule-heavy` is a semantic width, not merely a thick one. It marks the notice's tone edge, the
table header's datum, the field's error edge, the readout's tenant edge, and the selected tab. If
you find yourself wanting it for emphasis, you want a surface step.

### Radius and elevation

```
--radius-sm    3px     Controls: button, input, skeleton
--radius-md    5px     Panels and dialogs
--radius-lg    8px     Reserved. Unused
--radius-full  9999px  The pill only
```

Elevation is **declared per palette**, because a cast shadow that works on near-white paper is
invisible on a near-black ground. Light casts a shadow; dark lifts the surface and deepens the well
beneath it. Consequence for you: never assume a shadow reads the same in both appearances — check
both, which is what the styleguide's appearance × density matrix is for.

Shipped elevation is deliberately scarce. `--shadow-lg` appears **once**, on the delete dialog,
which is the only surface that genuinely floats. `--shadow-md` marks the masthead as the fixed plane
the content scrolls under. `--shadow-sm` appears on the signed-out card. Everything else groups by
surface value. `check-direction` can see that a radius came from a token; it cannot see that a
surface deserved one, so this rule is on you.

### Surfaces

The ladder is set in **perceptual lightness (L\*)**, not in contrast ratio — ratio compresses hard
near black and scores 1.07:1 for a pair anyone can plainly tell apart, which is how the previous
direction shipped panels that read as one flat sheet.

| | sunken | base | raised | overlay |
|---|---|---|---|---|
| Dark L\* | 2.5 | 5.8 | 11.6 | 17.4 |
| Light L\* | 91.9 | 96.1 | 100.0 | 100.0 |

`base` is the page. `raised` is a panel, a card, a control that accepts input. `sunken` is a well —
a skeleton's track, an unavailable panel's ground. `overlay` is the dialog. In light, `raised` and
`overlay` are both `#ffffff` and separate by shadow instead; that is why the shadow tokens are not
optional in light.

---

## 3. The patterns

The state matrix is `contracts/component-states.md` and is not restated here. This section records
what each pattern **is**, what it consumes, what it obliges you to do, and how it behaves across the
three breakpoints and both densities.

Read the density column as: *what physically changes when the user moves the axis.* A pattern whose
density column says "nothing" is not exempt from rendering correctly in both — it means it
compresses through its children rather than in its own right.

### Button — `Button.tsx` · `Button.module.css`

Renders a real `<button>`, so existing `getByRole('button')` queries keep matching.

- **Variants**: `primary` · `secondary` · `destructive`. **States**: default, hover, focus-visible,
  pressed, disabled, loading.
- **Tokens**: the full `--action-*` family, `--text-inverse`, `--border-default` / `-strong` /
  `-focus`, `--radius-sm`, `--rule-hairline` / `-medium`, `--density-row-height` / `-pad-y` /
  `-label-size`, `--tracking-label`, `--weight-label`, `--motion-fast`.
- **Accessibility**: defines its **own** focus ring rather than inheriting `global.css`'s, at
  `--rule-medium` with an offset — the offset is what guarantees the ring sits against the *surface*
  on both edges, which is the pair `contrast.test.ts` actually measures. Tight against a filled
  button the inner edge would meet the fill instead, which nothing has measured. Loading sets
  `aria-busy` and keeps the label in the DOM; the button does not resize when it starts loading.
- **Breakpoints**: no breakpoint behaviour. It is fluid and its label wraps.
- **Density**: height, vertical padding and label size all track the axis.
- **Obligation**: `.label` sets `overflow-wrap: break-word`. A German or Finnish label is exactly
  where a fixed-height button loses its second line, so the button grows instead of clipping.

### Field — `Field.tsx` · `Field.module.css`

A real `<label for>` + `<input>`. **Never a placeholder standing in for a label** — it disappears on
input and is invisible to some assistive technology. `getByLabelText` must keep matching.

- **States**: default, focus-visible, disabled, error.
- **Tokens**: `--surface-raised`, `--border-default` / `-focus`, `--action-destructive`,
  `--action-disabled`, `--font-mono` + `--font-axis-mono` for technical inputs, `--rule-heavy` on
  the error edge, the four `--density-*` control properties.
- **Accessibility**: hint and error are associated via `aria-describedby`; the error is announced
  through `role="alert"`. The error carries **icon + text**, never a red border alone. Disabled
  keeps a 3:1 boundary — a control you cannot see is worse than one you cannot use.
- **Breakpoints**: fluid, full-width in its container at every width.
- **Density**: control height, both padding axes, and the label size track the axis.
- **Obligation**: the error glyph is `flex: none` with a `0.2em` block-start margin, so it holds the
  first line's baseline as the message wraps to two or three lines — which a ~40% longer localized
  string routinely does.

### Table — `Table.tsx` · `Table.module.css`

The dense hairline-ruled register at desktop; **the value card below 640px**. Generic over its row
type.

- **States**: row default, hover, focus-visible, selected, loading (per-row via `isBusy`).
- **Column flags**: `monumental` marks the subject column; `technical` switches that column to the
  mono register and `--text-technical`.
- **Tokens**: `--surface-raised` / `-sunken`, `--border-subtle` / `-strong` / `-focus`,
  `--rule-hairline` / `-medium` / `-heavy`, `--action-primary` for the selected edge, all five
  `--density-*` properties.
- **Accessibility**: the mobile card sets `display: block` on the table parts, which would silently
  strip the table semantics — **`Table.tsx` carries explicit roles that keep them**. If you build a
  collapsing collection, copy that, do not copy only the CSS. The header band is hidden from sight
  but not from assistive technology below 640px, and each cell grows a visible label from
  `attr(data-header)`.
- **Breakpoints**: `≥1024px` and `640–1023px` render the register (it is fluid between them, not
  re-laid-out); `<640px` collapses to the card. **No horizontal page scroll at mobile widths**
  (FR-012).
- **Density**: row height, both padding axes, the gap between cards, and the column-header label
  size all track the axis. Nothing in `Table.tsx` reads the axis.
- **Obligations**: FR-010 field priority — **source, asset/target, status, time, next action** — is
  the column order, and the column order is the card's reading order, so priority survives the
  collapse by construction. The monumental value is capped at `--size-xl` in card form: a
  253-character FQDN set at 52px on a 360px viewport is not a monument, it is a wall. Long values
  wrap or truncate **on the character** — never a middle ellipsis, because a domain missing its
  middle is a different domain.

### StatusPill — `StatusPill.tsx` · `StatusPill.module.css`

- **Tones**: `verified` · `pending` · `warning` · `danger` · `neutral` · `unavailable`.
- **Tokens**: the `--status-*` family, `--density-label-size`, `--tracking-label`, `--weight-label`,
  `--rule-hairline`.
- **Accessibility**: **glyph and text label, always.** Colour is reinforcement only. The pill must
  survive being screenshotted into a ticket, printed, or read in greyscale — a red dot does not.
- **Breakpoints**: none; it is inline content.
- **Density**: label size tracks the axis. The glyph is sized in `em`, so it tracks with it.
- **Obligations**: `unavailable` is a **distinct treatment, not a severity** — it must not read as
  danger or as warning; it is the visual form of "this capability does not exist yet". The glyph is
  `flex: none` and the label wraps, so a longer localized label takes a second line rather than
  being clipped.

### Notice — `Notice.tsx` · `Notice.module.css`

- **Tones**: `info` · `success` · `warning` · `error`. Icon + text, never colour alone.
- **Tokens**: `--status-*` on a `--rule-heavy` leading edge, `--surface-raised`, `--border-subtle`,
  `--density-gap` / `-pad-x` / `-pad-y` / `-label-size`.
- **Accessibility**: `alert` sets `role="alert"` for something that happened; `status` sets
  `role="status"` for something ongoing. Pick deliberately — `alert` interrupts.
- **Breakpoints**: fluid. **Density**: padding and gap track the axis.

### Tabs — `Tabs.tsx` · `Tabs.module.css`

- **States**: default, hover, focus-visible, selected, disabled.
- **Accessibility**: correct **roving tabindex** — the selected tab is the group's only tab stop, so
  Tab leaves the group rather than walking it. Arrow keys **move and select**, wrapping at both ends;
  Home and End jump to first and last. `TabPanel` is the matching panel component; use it rather
  than hand-rolling the `aria-controls` wiring.
- **Selected is marked by the accent rule *and* by weight**, never by colour alone.
- **Breakpoints**: fluid; the strip wraps. **Density**: padding, gap and label size track the axis.

### Filter — `Filter.tsx` · `Filter.module.css`

The inline search-with-result-count pattern. Takes `resultCount`, `totalCount` and a `noun`, and
renders the count as a sentence rather than as a bare number.

- **States**: default, hover, focus-visible, selected (facets), disabled.
- **Accessibility**: a real labelled input, associated with the count via `aria-describedby`. The
  count carries `aria-live="polite"`, so it is announced after the user stops typing rather than on
  every keystroke — a filter that narrates each character is unusable with a screen reader.
- **Breakpoints**: fluid. **Density**: control height, padding, gap and label size track the axis.

### Skeleton — `Skeleton.tsx` · `Skeleton.module.css`

- **Props**: `lines`, `width`, `height`, `label`.
- **Obligation**: it **occupies the final dimensions**. Content that appears and shoves the page is
  how a user clicks the wrong row — this is the whole reason the component exists, and a skeleton
  sized differently from what replaces it is worse than no skeleton.
- Honours `prefers-reduced-motion`: the shimmer lives inside
  `@media (prefers-reduced-motion: no-preference)`, so reduced-motion users get a static track.
- **Breakpoints**: none. **Density**: none in its own right — it takes the dimensions of what it
  stands in for.

### Readout strip — `Readout.tsx` · `Readout.module.css`

**The CR-Tenancy obligation as a component.** Organizations are a hard tenant boundary, and the
scene this product is designed for — 23:00, three engagements open, a report due tomorrow — is
exactly the one where a consultant acts on the wrong client's asset.

- **Present on every signed-in screen, in the same place, at every breakpoint.** It may compress. It
  **may not disappear and may not scroll away.**
- `tenant: true` on **at most one item** marks the tenant boundary and gives it `--action-primary`
  on a `--rule-heavy` edge. It is a flag rather than "the first item is the tenant" because
  positional meaning in a stylesheet is invisible at the call site.
- Each value is a tab stop with `title`, so the overflow affordance is reachable by **hover *and*
  focus**. The complete string is always in the DOM — a screen reader is never given the clipped
  form.
- `loading` reserves the strip's **full height** via a one-line `Skeleton` at `12ch`.
- Values come from data the page already has — `currentUserSchema` carries `organization`. **This
  component adds no request**, and a later screen must not add one for it either.
- **Density**: padding and label size track the axis. **Breakpoints**: compresses; never hides.

### Wordmark — `Wordmark.tsx` · `Wordmark.module.css`

Typographic, set in the product's own display face at `sm` or `lg`. **No shield, no purchased logo,
no sparkle, no robot glyph** (FR-002). Uses `--font-display` with `--font-axis-mono` — the wordmark
is the one place the mono register is a deliberate voice rather than a data type.

### Instrument panel — `InstrumentPanel.tsx` · `InstrumentPanel.module.css`

Appearance (`light` / `dark` / `system`) and density (`comfortable` / `compact`), mounted in the
shell and therefore reachable from every signed-in screen (FR-007).

- Both are labelled radio groups. **Never an unlabelled drag target**; each control reports its
  state to assistive technology, not only visually.
- **Changing either must not move focus.** A user adjusting density with the keyboard keeps their
  place in the document.
- Uses `--size-xs` rather than `--density-label-size` — see §1. The control that sets density does
  not resize while you are using it.
- **Density has no `system` state**: there is no OS signal to follow, and deriving one from viewport
  width would silently override a choice the user made.
- **Breakpoints**: below 640px it takes the full masthead row rather than competing with navigation
  for the remainder of one.

### Workspace shell — `WorkspaceShell.tsx` · `WorkspaceShell.module.css`

Masthead (wordmark, navigation, instrument panel, account) + the Readout strip + content.

- **Breakpoints**: below 640px the masthead reflows to two lines — navigation takes the full second
  line at `order: 3`, the account cluster moves to `order: 2`. **Navigation is never hidden behind a
  disclosure**: three destinations do not earn a control that costs a tap and hides where you are,
  and a shell that hid its own navigation while pinning the tenant strip would have its priorities
  backwards.
- Carries `--shadow-md` as the fixed plane the content scrolls under.
- SC-002 obliges a reviewer to find current project, primary action, navigation, appearance and
  account within 10 seconds. That is a property of this component's layout; changing it re-opens
  that measurement.

### Empty state vs unavailable panel — `EmptyState.tsx` · `EmptyState.module.css`

**The single most consequential rule in the contract, and the one most likely to be quietly broken
by a later spec.** `FirstRunEmptyState` and `UnavailableCapability` are visually distinct.

| | Empty state | Unavailable panel |
|---|---|---|
| Means | We looked, there is nothing | This capability does not exist yet |
| Shows a count | `0` is honest | **Never** — no zero, no count |
| Language | "No projects yet" | "Scans arrive in Spec 004" |
| Action | Offers the creating action | Names when it arrives |
| Ground | `--surface-raised` | `--surface-sunken` |
| Colour | `--action-primary` on its action | `--status-unavailable` |

Rendering them alike tells a security practitioner the system checked and found nothing when in fact
it never ran. `frontend/tests/dashboard.test.tsx` asserts the API sends no zero for unavailable
panels; **the visual layer must not reintroduce the implication the API was careful to avoid.**

### Destructive confirmation — `ConfirmDelete.tsx` · `ConfirmDelete.module.css`

Typed-name control on `Field`, actions on `Button` (destructive), `--shadow-lg` on
`--surface-overlay` — the one genuinely floating surface in the product — over a fixed
`--surface-scrim` at `z-index: 10`, which clears the sticky masthead at 2.

**It is a real modal, as of 2026-08-06.** It previously declared `aria-modal="true"` while rendering
as a panel in normal flow at the foot of the page, which the interactive design review found: screen
readers were given modality, sighted and keyboard users were not. The product owner ruled to build
the modal rather than drop the claim. What that obliges, all of it asserted in
`frontend/tests/projects.test.tsx`:

| Obligation | Note |
|---|---|
| Focus moves into the dialog on open | To the typed-name field — the thing that must be operated |
| Focus returns to the opener on close | Not to `<body>`; otherwise the next Tab restarts at the top of the document |
| Tab and Shift+Tab cycle within the dialog | The focusable set is read on **every** keystroke, never cached |
| Escape cancels | Never confirms. Ignored while a delete is in flight |
| The page behind does not scroll | Released on close |
| The scrim is **not** click-to-dismiss | This flow refuses reflexes by design; a click-outside would be the one reflex-sized exit in it |

The uncached focusable set is the load-bearing detail: `:not([disabled])` is what keeps the confirm
button out of the cycle until the name matches, so a cached list would reintroduce a hard delete as
a tab stop.

Three further behaviours are asserted by `frontend/tests/a11y.test.tsx` and must survive any
restyle: the typed-name gating, the confirm button staying **out of the tab order** until the typed
name matches, and `role="alert"` on the error. Destructive actions use `--action-destructive` **and a
word that names the consequence** — colour alone is not a warning.

**A second dialog should extract this behaviour from here rather than reimplement it.** It is a
dialog primitive currently wearing one component's name.

**Breakpoints**: below 640px the dialog drops its `max-width` and its actions go full-width and
stack — on a phone, two controls side by side are narrow enough that a mistap lands on the wrong
one, and one of them is unrecoverable.

---

## 4. Iconography

Eight glyphs in `frontend/src/components/icons.tsx`, drawn rather than installed — the direction is
specific enough that no off-the-shelf set matches it, and the zero-new-dependency constraint is
binding.

| Glyph | Meaning |
|---|---|
| `IconCheck` | Verified — confirmed, healthy, ownership proven |
| `IconClock` | Pending — in progress, awaiting verification |
| `IconTriangle` | Warning |
| `IconOctagon` | Danger |
| `IconDot` | Neutral |
| `IconHatch` | Unavailable — deliberately not a severity shape |
| `IconInfo` | Informational notice |
| `IconSearch` | The filter control |

**The drawing rules**, if you add a ninth:

```
viewBox="0 0 16 16"   width="1em"  height="1em"
fill="none"           stroke="currentColor"
strokeWidth="1.25"    strokeLinecap="square"   strokeLinejoin="miter"
aria-hidden="true"    focusable="false"
```

Thin-line geometric marks. **No filled icon set, no rounded friendly glyphs, no emoji.** Square caps
and mitred joins: these marks are drafted, not friendly.

Sized in `em` so a glyph tracks the type beside it — including through the density axis. There is no
icon size prop and nothing to keep in sync. Colour comes from `currentColor`, so a glyph is coloured
by colouring its container.

**Every glyph is `aria-hidden`.** The glyph is reinforcement, never the message; every caller
renders a text label beside it, so announcing the icon too would read the same state twice. A glyph
that carried meaning alone would fail exactly the requirement colour-alone fails.

They live in one module on purpose: three primitives need them, FR-005 requires the *shape* to
distinguish one state from another, and shapes that must stay distinguishable from each other belong
in one file where that is checkable by looking.

---

## 5. Visual density

`FR-018` · `research.md` R10. One root attribute, five properties, no JavaScript.

| Property | comfortable | compact |
|---|---|---|
| `--density-row-height` | 40px | 28px |
| `--density-pad-y` | 10px | 5px |
| `--density-pad-x` | 14px | 9px |
| `--density-label-size` | 11px | **10px** |
| `--density-gap` | 12px | 8px |

**The 10px consequence.** Compact's label size is below WCAG large-text size, so **every foreground
pair those labels back is held to the full 4.5:1 floor**, not the 3:1 large-text allowance.
`frontend/tests/contrast.test.ts` applies the stricter floor wherever *either* density renders the
pair below large-text size, and fails **by name** on any one-sided token. This is why you cannot
pick a label colour by checking comfortable alone.

A pattern that only works in comfortable is incomplete in the same way a pattern missing its focus
state is. The styleguide route renders the full appearance × density matrix; use it.

---

## 6. Labels ~40% longer than English

English is the initial product language, and the layouts allow for future localization (spec.md
§58, §110). This is not aspirational — it is built, in four specific places, and a new pattern is
expected to make the same accommodation:

1. **Button** — `.label` sets `overflow-wrap: break-word`; the button grows a second line rather
   than clipping. A fixed-height button is the failure mode.
2. **StatusPill** — the glyph is `flex: none` and the label wraps; the pill takes a second line
   rather than clipping.
3. **Field error** — the glyph is `flex: none` with a `0.2em` block-start margin, holding the first
   line's baseline while the message wraps to two or three lines.
4. **Sans as the product default** — mono at body size widens every string, which collides directly
   with this commitment. That is one of the two reasons the 2026-08-04 direction change was made.

The rule to carry forward: **no label region may have a fixed height or a fixed width in `ch`**, and
any glyph beside a label is `flex: none` so it does not shrink when the label grows.

---

## 7. What this document does not decide

- **The appearance and density defaults** — `system` and `comfortable` — live in
  `frontend/src/services/preferences.ts` and are asserted by `preferences.test.ts`.
- **Whether a screen should exist.** The four blueprints in the styleguide are labelled DESIGN-ONLY
  and carry no invented data. A later spec decides the screen; this document decides what it is
  built from.
- **Anything about scan results, findings, severities or CVE identifiers.** None of it exists yet
  and none of it is invented here.

---

## Verification

Everything in this document is checked by something, which is the property that keeps it from
drifting into fiction:

| Claim | Checked by |
|---|---|
| No literal colours, no banned motifs, tokenized radius | `npm run lint` → `check-direction.mjs` |
| Contrast in every state, both appearances, both densities | `frontend/tests/contrast.test.ts` |
| Focus visible on every interactive pattern | `frontend/tests/a11y.test.tsx` |
| Both densities render every pattern | `/_styleguide` matrix; `a11y.test.tsx` per screen |
| Blueprints labelled design-only | `frontend/tests/styleguide.test.tsx` |
| Empty ≠ unavailable | `frontend/tests/dashboard.test.tsx` |
| Behaviour unchanged by the restyle | 476 frontend tests green, no assertion weakened (R9) |
