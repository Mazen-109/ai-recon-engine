# Contract — Component States

The required states per pattern (FR-014) and the accessibility obligations each carries. A pattern
shipped without its required states is incomplete, not merely unpolished — the missing state is the
one a user meets on a bad day.

Legend: **R** required · **–** not applicable

| Pattern | default | hover | focus-visible | pressed | selected | disabled | loading | error |
|---|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| Button (primary/secondary) | R | R | R | R | – | R | R | – |
| Button (destructive) | R | R | R | R | – | R | R | – |
| Form field | R | – | R | – | – | R | – | R |
| Checkbox / radio | R | R | R | – | R | R | – | R |
| Nav item | R | R | R | – | R | – | – | – |
| Tab | R | R | R | – | R | R | – | – |
| Table row | R | R | R | – | R | – | R | – |
| Filter control | R | R | R | – | R | R | – | – |
| Status pill | R | – | – | – | – | – | – | – |
| Notice | R | – | – | – | – | – | – | – |
| Empty state | R | – | – | – | – | – | – | – |
| Unavailable panel | R | – | – | – | – | – | – | – |
| Destructive confirmation | R | R | R | R | – | R | R | R |
| Page / section loading | R | – | – | – | – | – | – | – |
| Readout strip *(new)* | R | – | – | – | – | – | R | – |
| Instrument panel *(new)* | R | R | R | R | R | – | – | – |
| Value card *(new)* | R | R | R | – | R | – | R | – |

---

## Obligations that hold for every pattern

**focus-visible is never inherited.** Every focusable element defines its own ring using
`--border-focus`, meeting 3:1 against both the element and what sits behind it. Browser defaults
routinely vanish against a styled background — accepting them is a decision made by omission.

**Focus is never removed.** `outline: none` without a replacement is prohibited. Acceptance scenario
2 of User Story 2 requires focus to remain perceptible in both appearances.

**Hover is never the sole signal.** Touch and keyboard users never trigger it. Anything hover
communicates must also be reachable via focus or be non-essential.

**Disabled still meets 3:1** on its boundary and remains discoverable. A user must be able to tell
that a control exists and is unavailable — invisible-when-disabled loses the affordance entirely.

**Loading states preserve layout.** Skeletons occupy the final dimensions. Content that appears and
shoves the page is how a user clicks the wrong row.

---

## Pattern-specific requirements

### Form field

Label is a real `<label for>` — never a placeholder standing in for one, which disappears on input
and is invisible to some assistive technology. Errors are associated via `aria-describedby` and
announced through `role="alert"` (the existing suite asserts this; restyling must not break it).
Error state carries an icon and text, never a red border alone.

### Status pill

Glyph **and** text label, always. Colour is reinforcement. A pill must survive being screenshotted
into a ticket, printed, or read in greyscale — a red dot does not.

### Empty state vs unavailable panel

**These must be visually distinct**, and it is the single most consequential rule in this contract.

| | Empty state | Unavailable panel |
|---|---|---|
| Means | We looked, there is nothing | This capability does not exist yet |
| Shows a count | `0` is honest | **Never** — no zero, no count |
| Language | "No projects yet" | "Scans arrive in Spec 004" |
| Action | Offers the creating action | Names when it arrives |

Rendering them alike tells a security practitioner the system checked and found nothing clean when
in fact it never ran. The dashboard already refuses to send a zero for unbuilt panels; the visual
layer must not reintroduce the implication that the API was careful to avoid.

### Destructive confirmation

The existing project-delete flow requires typing the project name, and the confirm button stays
unreachable in the tab order until the typed name matches — asserted by
`frontend/tests/a11y.test.tsx`. The restyle preserves both behaviours exactly. Destructive actions
use `--action-destructive` **and** a word that names the consequence; colour alone is not a warning.

### Table

Below the tablet breakpoint (R8), rows become stacked cards — no horizontal page scroll at mobile
widths (FR-012). Field priority survives the collapse: source, asset/target, status, time, next
action (FR-010). Headers stay associated with values in the card form so the reading order remains
comprehensible.

### Navigation shell

Reserves one fixed position for organization and current project (CR-Tenancy), present on every
signed-in screen so later specs inherit a location rather than choosing one. Appearance control and
account access are reachable from every signed-in screen (FR-007), and a reviewer must find current
project, primary action, navigation, appearance, and account within 10 seconds (SC-002).

---

---

## Obligations added by the 2026-08-03 direction

The three new patterns, and the rules the specimen direction imposes on all of them.

### Readout strip

The persistent horizontal band of label/value pairs carrying organization, current project, and
workspace state. It is this direction's form for the CR-Tenancy obligation: a **fixed** position for
tenant context on every signed-in screen.

- Present on every signed-in screen, in the same place, at every breakpoint. It may compress; it may
  not disappear, and it may not scroll away.
- Values that overflow truncate **visibly** with the full value available on hover *and* focus —
  hover alone is never the sole affordance.
- Its loading state reserves the strip's full height. A readout that appears late and pushes the
  page down is how a user clicks the wrong thing.

### Instrument panel

The grouped appearance and density controls (FR-007, FR-017, FR-018).

- Reachable from every signed-in screen, and operable by keyboard alone.
- Each control reports its current state to assistive technology, not only visually — the density
  axis is a labelled `<input type="range">` or a radio group, never an unlabelled drag target.
- Changing either preference **must not move focus**. A user adjusting density with the keyboard
  keeps their place in the document.

### Value card *(named "specimen card" before 2026-08-04)*

The table's collapse target below 640px, and the standalone unit for a single asset.

- Carries the same fields as its table row, in the FR-010 priority order: source, asset/target,
  status, time, next action. Headers stay associated with values.
- The subject value truncates on the **character**, never with an ellipsis that hides which
  characters were removed — a domain missing its middle is a different domain.

### Rules that hold across every pattern in this direction

- **Rounding and elevation come from the scale; gradient and glass are banned.** *(Amended
  2026-08-04 — this rule banned rounding and shadow outright.)* Grouping comes from surface value
  first and rule weight second; a shadow marks a surface that genuinely floats, which today is only
  the delete dialog. Enforced mechanically (R12) as far as a check can go: the check can see that a
  radius came from a token, not that the surface deserved one.
- **Colour is never the only difference between two states**, and in this direction it is rarely the
  primary one: weight, width, tracking, and glyph carry state first. This is the form agreeing with
  FR-005 rather than being constrained by it.
- **Every pattern renders correctly in both densities.** A pattern that only works comfortable is
  incomplete in the same way a pattern missing its focus state is.
- **No terminal motifs**: no prompt characters as decoration, no blinking cursor, no typewriter
  reveal, no phosphor green or amber accent, no ASCII rules, no scanlines. `PRODUCT.md` makes this a
  binding brand commitment; R12 makes it a check.
- **Type must not be the sole carrier of an axis the fallback font lacks.** If the web font fails to
  load, every state above must still be distinguishable.

---

## Verification

| Obligation | How it is checked |
|---|---|
| Focus visible on every interactive element | `a11y.test.tsx`, extended per pattern |
| Contrast in every state, both appearances | `contrast.test.ts` — computed ratios |
| Both densities render every pattern | Styleguide route renders the full matrix; `a11y.test.tsx` runs each screen at both |
| Non-colour cue on every status | Design review against this table + axe |
| Keyboard reachability and tab order | `a11y.test.tsx` — existing tests already cover sign-in and the delete dialog |
| Empty ≠ unavailable | `dashboard.test.tsx` asserts no zero for unavailable panels — must stay green |
| Direction not silently reverted | The R12 grep checks |
| Behaviour unchanged | Frontend + backend suites green, **no assertion weakened**. The frontend reference count is re-measured in Phase A at the restored tree — see research.md's note on R9's baseline |
