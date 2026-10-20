# Contract: Scan Component States

The spec's *Design* assumption says Spec 002's handoff has no pattern for a **live status** or a
**transition timeline**, and that both must be contracted before a screen is built. Spec 003 did
the same for sorting and pagination. Each pattern below is reviewed on `/_styleguide` in every
state before any page consumes it. This is the order Spec 003's Phase F used, and the reason was
`ValueCard`: a primitive with no caller shipped a defect no gate could see.

Everything here uses existing tokens and primitives. No new color, radius, or type style is
introduced. Status is never told by color alone (WCAG 1.4.1): every state carries its word.

---

## 1. `ScanState` — the status label

| State | Word shown | Tone token | Icon | Live? |
|---|---|---|---|---|
| queued | Queued | neutral | clock | yes |
| running | Running | accent | spinner, still under `prefers-reduced-motion` | yes |
| cancelling | Cancelling | neutral | spinner | yes |
| succeeded | Succeeded | success | check | no |
| failed | Failed | danger | cross | no |
| blocked | Blocked | warning | shield | no |
| cancelled | Cancelled | neutral | slash | no |

- **Blocked and Failed must look different**, which is the point of the clarification that
  separated them. Blocked reads as *policy stopped this* (warning tone, shield). Failed reads as
  *it broke* (danger, cross).
- A live state renders inside a polite live region. A change to a terminal state is announced once,
  for example "Scan succeeded", and is not re-announced on each poll.
- With a reason present, the label carries the reason's human sentence beneath it. The sentence
  comes from one mapping per `ScanReason` and per Spec 003 `Reason`. The UI never shows a raw code.

## 2. `ScanTimeline` — the ordered transitions

An ordered list (`<ol>`), oldest first, one item per transition: the state label (pattern 1,
compact), its time in the user's zone, and the reason sentence if there is one. Attempts appear as
a sub-line on the Running item they belong to ("Attempt 2 of 4").

| Condition | Rendering |
|---|---|
| Live scan | The last item is current and marked `aria-current="step"` |
| Terminal scan | The terminal item closes the list; nothing is drawn as pending |
| Retry link | Below the list: "Retried as …" or "Retry of …", linking the other scan |
| 375 px | Times wrap below the state label, never overflowing (the live-DOM sweep's overflow rule applies) |

## 3. The scan action on a target

| Target condition | Control |
|---|---|
| Eligible, no active scan | **Start scan**, primary button |
| Has an active scan (FR-008) | No start button. The active scan's live label is a link to it, with **Cancel** beside it |
| Ineligible | **Start scan** disabled, with the eligibility sentence directly beneath it, associated by `aria-describedby`. The disabled control is not the only explanation |
| Request in flight | Button busy, a second press ignored. The `Idempotency-Key` makes a double submit harmless anyway |
| `409` or `422` from the server | Inline error naming the reason. The page refetches the target, because the condition changed under the user |

**Cancel** asks for confirmation only when the scan is Running. A Queued scan has done nothing yet,
so stopping it is cheap and immediate. The confirmation reuses the dialog `ConfirmDelete` built,
which the project log's open item asks to be extracted *"when the second dialog arrives"*. This is
the second dialog.

## 4. History lists

Target history and project history use the existing `Table`, `ValueCard` below 768 px, and
`Pager` patterns unchanged. Columns: state label, target (project history only), started by,
started at, duration. The state filter is a `ChoiceGroup` reflected in the URL (US5 AS3). A list
containing any live scan polls (research R8). A list containing none does not.

## 5. Dashboard scan panel

This replaces Spec 001's `UnavailablePanel` for scans. It shows the active count, the five most
recent scans as compact rows, and 30-day Blocked and Failed counts shown **separately**. When the
organization has no scans, the empty state says so plainly and links to the projects list. It does
not show a zeroed chart.
