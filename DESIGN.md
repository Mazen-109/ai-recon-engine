# Design

The interface design system for AI Recon Engine, as it actually shipped in Spec 002.

**This document describes what is built, not what was intended.** It was written at the end of the
work rather than the start, so where the built system and an earlier plan disagree, what is recorded
here is the built system. Two places where they do disagree are named explicitly in §9.

---

## 1. The direction, in a paragraph

Operator tooling: the information density of Censys or Shodan at the craft level of a modern product
UI. It is a security workspace for a consultant with three engagements open at 23:00 and a report due
tomorrow, and every rule below is downstream of that scene. Evidence leads; decoration does not
displace it. Nothing on screen is a chart where a number would do. It is **not** a terminal — no
prompt glyphs, no blinking cursor, no phosphor green — and that is a brand commitment in
`PRODUCT.md`, not a taste preference.

Dark is the leading appearance and was designed first. Light is its peer, not its inversion.

---

## 2. Using it

```tsx
import { Button } from '@/components/Button';
import { Table } from '@/components/Table';
```

The token layer is imported once, in `frontend/src/main.tsx`, **in this order**:

```ts
import '@/styles/tokens.css';   // values
import '@/styles/global.css';   // reset, @font-face, base elements, focus ring
```

Then write a CSS module that references tokens and never a literal:

```css
.panel {
  background-color: var(--surface-raised);
  padding: var(--density-pad-y) var(--density-pad-x);
  border-radius: var(--radius-md);
}
```

Before committing:

```bash
cd frontend && npm run lint          # eslint + the direction check
cd frontend && npm run test:coverage # 80% floor on src/
```

**See every pattern in every state**: `npm run dev`, then `/_styleguide`. It renders the full
matrix — both appearances × both densities — plus the token layer and the accent candidates. It is
mounted only under `import.meta.env.DEV` and ships in no production bundle.

---

## 3. Tokens

Every value the interface is allowed to use lives in `frontend/src/styles/tokens.css`. The names are
a **published contract** consumed by Specs 003–013: adding one is compatible, **renaming or removing
one is breaking** and carries the same deprecation obligation as a published API.

That contract is why the 2026-08-04 direction reversal — monospace to sans, flat to depth, a
different accent — cost one file rather than a migration. It changed values only. Keep that property.

| Family | Names |
|---|---|
| Surface | `--surface-base` `-raised` `-sunken` `-overlay` `-scrim` |
| Text | `--text-primary` `-secondary` `-muted` `-inverse` `-technical` |
| Border | `--border-subtle` `-default` `-strong` `-focus` |
| Action | `--action-primary` `-secondary` `-destructive` (each ×`-hover`/`-active`), `--action-disabled` |
| Status | `--status-verified` `-pending` `-warning` `-danger` `-neutral` `-unavailable` |
| Space | `--space-1` … `--space-12` |
| Type | `--font-ui` `-mono` `-display`, `--font-axis-sans` `-mono`, `--size-xs` … `-3xl`, `--size-display` `-lg` |
| Weight / tracking / leading | `--weight-*`, `--tracking-label` `-display`, `--leading-tight` `-normal` `-relaxed` |
| Rule / radius / shadow | `--rule-hairline` `-medium` `-heavy`, `--radius-sm` `-md` `-lg` `-full`, `--shadow-sm` `-md` `-lg` |
| Density | `--density-row-height` `-pad-y` `-pad-x` `-label-size` `-gap` |
| Motion | `--motion-fast` `-base` |

Two things about this layer that are easy to get wrong:

**The surface ladder is set in perceptual lightness (L\*), not contrast ratio.** Ratio compresses
hard near black — it scores 1.07:1 for a pair anyone can plainly tell apart — which is how an earlier
palette shipped dark panels that read as one flat sheet. Ratio governs *legibility*, which is what it
is actually for, and `contrast.test.ts` enforces it there.

**The dark palette is written twice**, in a `prefers-color-scheme` block and an attribute block, so
an explicit user choice beats the OS preference in **both** directions. CSS has no way to share one
declaration list between the two. `contrast.test.ts` asserts the copies agree — edit both or neither.

---

## 4. Components

Fifteen modules in `frontend/src/components/`. Import them; do not re-implement them.

| | |
|---|---|
| **Primitives** | `Button` `Field` `Table` `StatusPill` `Notice` `Tabs` `Filter` `Skeleton` `Readout` `Wordmark` `icons` |
| **Composites** | `WorkspaceShell` `InstrumentPanel` `EmptyState` `ConfirmDelete` |

Three carry obligations beyond their appearance:

**`Readout`** is the tenant boundary made visible. Organization and current project occupy a fixed
position on every signed-in screen; the strip may compress but may not disappear and may not scroll
away. `PRODUCT.md` names mixing two clients' data as the failure that ends an engagement — which is
why the accent's scarcest job is marking the tenant, not decorating a Save button. Set `tenant: true`
on at most one item.

**`EmptyState`** ships two visually distinct forms, and keeping them distinct is the most
consequential rule in the system:

| | `FirstRunEmptyState` | `UnavailableCapability` |
|---|---|---|
| Means | We looked, there is nothing | This capability does not exist yet |
| Count | `0` is honest | **Never** — no zero, no count |
| Language | "No projects yet" | "Scans arrive in Spec 004" |

Rendering them alike tells a security practitioner the system checked and found nothing clean when in
fact it never ran. The API already refuses to send a zero for unbuilt panels; the visual layer must
not reintroduce the implication it was careful to avoid.

**`ConfirmDelete`** is the system's only modal, and it is the only place `--surface-scrim`,
`--shadow-lg` and a `z-index` above the masthead are spent. `aria-modal="true"` is a claim about
behaviour, so the component has to make it true: focus moves into the dialog on open and returns to
the opener on close, Tab and Shift+Tab cycle within it, Escape cancels, and the page behind does not
scroll. The trap reads the focusable set on **every** keystroke rather than caching it — that is what
keeps the disabled "Delete permanently" out of the cycle until the typed name matches, and that
unreachability is the safety property, not the styling.

The scrim is deliberately not click-to-dismiss. This flow is built to refuse reflexes; a
click-outside would be the one reflex-sized exit in it.

A second dialog should extract this behaviour from here rather than reimplement it.

Full states, tokens, breakpoints and accessibility notes per component:
**`specs/002-ui-design-foundation/design/component-inventory.md`**.

---

## 5. Appearance and density

Two user preferences, both client-only, both persisted to `localStorage`, **neither sent to the
server nor audited**.

| | Values | Default | Key |
|---|---|---|---|
| Appearance | `light` `dark` `system` | `system` | `recon.appearance` |
| Density | `comfortable` `compact` | `comfortable` | `recon.density` |

Density has no `system` state: no OS signal exists, and deriving one from viewport width would
silently override a choice the user made.

Both are applied as root attributes — `data-appearance`, `data-density` — by an inline script in
`frontend/index.html` that runs **before first paint**, so a dark-preferring or compact-preferring
user never sees the wrong rendering first. This is the one part of the flow that must not wait for
React.

**Density is CSS. It is never JavaScript.** One attribute re-points five custom properties and the
document recomposes in a single style recalculation. `InstrumentPanel` is the only runtime reader of
either preference, and it reads them to decide which radio is checked — which is what a control for a
setting does. Nothing else in the tree re-renders when a preference changes. A density prop threaded
through a table row is the implementation this rule exists to forbid.

---

## 6. Accessibility floors

Not aspirations — every one of these is asserted by a test.

- **Contrast**: WCAG 2.1 AA, computed from the token file itself rather than from a copy in
  TypeScript, in both appearances. Where compact density renders a pair below large-text size — its
  label size is 10px — the **stricter 4.5:1 floor applies to both densities**. `--border-subtle` is
  held to a full 3:1 against every surface with no large-text exemption, because a border is
  sometimes a control's only boundary.
- **Focus is never removed and never inherited.** `outline: none` without a replacement in the same
  rule is prohibited. Every focusable pattern declares its **own** ring using `--border-focus`, so a
  change to a button's fill is made by someone looking at the rule that has to stay 3:1 against it.
- **Colour is never the only difference between two states.** Every status carries a glyph *and* a
  text label. The system must survive being screenshotted into a ticket, printed, or read in
  greyscale.
- **Hover is never the sole signal.** Touch and keyboard users never trigger it. Anything hover
  communicates is also reachable by focus.
- **Disabled still meets 3:1** on its boundary. A control you cannot see is worse than one you
  cannot use.
- **Loading preserves layout.** Skeletons occupy final dimensions. Content that appears and shoves
  the page is how a user clicks the wrong row.
- **Labels may run ~40% longer than English.** No label region has a fixed height, and any glyph
  beside a label is `flex: none` so it does not shrink when the label grows.

---

## 7. What is enforced mechanically

`frontend/scripts/check-direction.mjs`, wired into `npm run lint`, fails the build on:

literal colours (`#`, `rgb(`, `hsl(`, `oklch(`) outside `tokens.css` · `border-radius` that is not a
token · `backdrop-filter` · `linear-gradient` · the banned terminal motifs (`blink`, `steps(`,
decorative prompt glyphs)

It currently reports **19 stylesheets clean against 7 rules**.

**It can only see syntax.** It cannot see that a surface deserved its elevation, that a hairline was
drawn where a surface step belonged, or that a state is carried by colour alone. Those are on review,
and the styleguide's appearance × density matrix is the instrument for catching them.

The rule the check exists to protect: **group with surface first, rule second.** An earlier direction
drew 50 borders against 21 surfaces and every screen read as boxes.

---

## 8. Typography

One family — **Recursive**, self-hosted, 82,932 bytes, SIL OFL 1.1 — serving both registers through
its `MONO` variable axis. Sans and mono cost the same bytes here; it is an axis, not a second
download.

**Sans is the product default.** Mono is the exception, reserved for values with no word
boundaries — domains, addresses, hashes, CIDR ranges — and the columns that carry them. Mono at body
size costs reading speed and widens every string, which collides directly with the 40%-longer-labels
commitment.

A family token used without its axis token renders the wrong register:

```css
font-family: var(--font-ui);
font-variation-settings: var(--font-axis-sans);   /* required */
```

The design must **degrade to the system stack without collapsing**. Two metric-matched fallback faces
are declared in `global.css` with measured `size-adjust` and ascent/descent overrides, so a machine
without the web font lays out on the same line box and no state, status, or hierarchy level becomes
indistinguishable from another.

---

## 9. What is not built

Recorded plainly, because a design system that hides its gaps gets extended by guesswork.

- **No checkbox or radio primitive.** `contracts/component-states.md` carries a full required-state
  row for the pattern, and radios are currently hand-rolled in three places. This is a defect, not a
  deferral — build it before a fourth.
- **The value card exists only as the table's mobile collapse**, inside a media query. It is
  contracted as "the standalone unit for a single asset" and the standalone half was never built.
- **No sort affordance on `Table`**, and no contracted state for a sorted column.
- **No pattern for a collection larger than one screen** — no pagination, no load-more.
- **No detail-page layout and no return path.** Navigation is three flat destinations; nothing covers
  list → detail, a breadcrumb, or a back affordance.
- **No severity scale.** Deliberate — which levels exist and what they are called belongs to the spec
  that ships findings. The styleguide shows the *marks* a scale will map onto, and the rule that
  every one must still read in greyscale. The mapping onto the six `--status-*` tones is unstated.
- **Four screens exist only as blueprints** — targets, scan history, findings, reports. They are
  labelled DESIGN-ONLY in the rendered page, assembled from real primitives, and carry no invented
  scan result, CVE identifier, or severity total.

Also open: **the accent hue has not been confirmed on screen.** Blue supersedes the product owner's
deep indigo on contrast grounds — 5.91:1 / 5.82:1 against indigo's 3.43:1 in the leading appearance —
but that decision was made from computed ratios rather than from the rendered screen, which is a
weaker method than the one it overrode. The styleguide still renders both candidates.

---

## Where to look

| Path | What |
|---|---|
| `frontend/src/styles/tokens.css` | Every value, with the reasoning |
| `frontend/src/components/` | The fifteen modules |
| `/_styleguide` (dev only) | Every pattern, every state, both appearances × both densities |
| `specs/002-ui-design-foundation/design/component-inventory.md` | How to build a screen |
| `specs/002-ui-design-foundation/design/visual-language.md` | Why it looks like this |
| `specs/002-ui-design-foundation/contracts/design-tokens.md` | The token names as a contract |
| `specs/002-ui-design-foundation/design/handoff-note.md` | What happened, and the measured gates |
