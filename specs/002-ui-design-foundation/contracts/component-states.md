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

## Verification

| Obligation | How it is checked |
|---|---|
| Focus visible on every interactive element | `a11y.test.tsx`, extended per pattern |
| Contrast in every state, both appearances | `contrast.test.ts` — computed ratios |
| Non-colour cue on every status | Design review against this table + axe |
| Keyboard reachability and tab order | `a11y.test.tsx` — existing tests already cover sign-in and the delete dialog |
| Empty ≠ unavailable | `dashboard.test.tsx` asserts no zero for unavailable panels — must stay green |
| Behaviour unchanged | 194 frontend + 603 backend tests green, **no assertion weakened** |
