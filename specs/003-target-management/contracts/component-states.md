# Contract: Two Component Patterns Spec 002 Deferred

**Extends** `specs/002-ui-design-foundation/contracts/component-states.md`. That contract's state
matrix stays authoritative for everything it already covers; this file adds the two patterns it
recorded as missing.

Spec 002's handoff (`design/handoff-note.md`, rows 2 and 3) deferred both with the note that a
target list would need them. **This is that list.** The plan settles them here, and Phase F reviews
them on `/_styleguide` **before** any screen consumes them — because the third deferral in that
table, the checkbox/radio primitive, was left long enough to be hand-rolled three times, and
`Choice` had to be extracted afterwards to end the drift.

---

## Pattern 1 — Sortable column (`Table`)

**Needed by**: FR-016 (sort by value and creation time).

### Structure

The sort control is a **`<button>` inside the `<th>`**, not a click handler on the `<th>`. A cell is
not focusable, gets no keyboard activation, and announces nothing; a button gets all three for free.

`aria-sort` goes on the `<th>` — it is the only element the attribute is valid on. This project has
already shipped one invalid ARIA attribute (`aria-selected` on an `<article>` in `ValueCard`) copied
from a context where it was legal, so validity here is asserted by the axe sweep over
`/_styleguide`, not by inspection.

### States

| State | `aria-sort` | Indicator | Notes |
|---|---|---|---|
| Not sorted | `none` (or absent) | Indicator present but muted | **Present, not hidden** — a control that appears on hover is undiscoverable by keyboard and touch |
| Sorted ascending | `ascending` | Ascending mark, full contrast | |
| Sorted descending | `descending` | Descending mark, full contrast | |
| Not sortable | — | No button, no indicator | An unsortable column renders plain text |

Plus the states every interactive element in the Spec 002 contract already owes: default, hover,
keyboard-focus, pressed, disabled.

### Behaviour

- Cycle is **ascending → descending → ascending**. Sort is never removed by cycling; "no sort" is
  reachable only as the initial state. A three-way cycle that returns to unsorted makes the user
  pass through a state they did not ask for to get back to the one they wanted.
- **One sorted column at a time.** Sorting a second column clears the first.
- Order is **stable for equal values** (FR-016), broken by `id`. Without a tiebreak, equal values
  reorder between pages and the pagination guarantee in FR-017 is silently lost.
- The change is announced. The indicator alone is a visual-only cue, which the Spec 002 contract
  forbids for state.

### Non-colour cue

The direction is carried by the **indicator's shape and its position**, never by colour alone —
Spec 002 FR-005. Contrast for both the muted and full-contrast indicator is measured by the existing
`contrast.test.ts` gate in both appearances.

The unsorted mark is **not a faded arrow**. A faded up-arrow says "sorted ascending, quietly"; two
opposed chevrons with no stem say "this sorts, and it is not sorting now", which is the only
sentence that state has to speak.

Muted versus full contrast is drawn from the `<th>`'s `aria-sort` in the stylesheet, not from a
second class. The state assistive technology reads and the state the eye reads are then one
attribute and cannot disagree.

### Narrow breakpoint — added at T046

Below 640px `Table` hides its header band from sight and keeps it for assistive technology, because
each card restates its own column labels beside every value. That is correct for labels and wrong
the moment the band holds the only control that reorders the collection: the buttons stay focusable
inside a clipped 1px box, so a keyboard user tabs into something nobody can see and a touch user —
at the width FR-012 says the list must stay usable at — cannot reach it at all.

So **a header band containing sort controls un-hides and becomes a sort bar** above the stack of
cards. Only the sortable columns appear in it; the rest are already spelled beside their value by
the card, and the same word twice is how a 375px screen runs out of room. A table with no sortable
column keeps the hidden band exactly as before.

Measured at 375px: the bar is the full container width, its controls are 78×33 and 112×33, and the
cards below still fill the container — the 2026-08-05 collapse regression stays fixed.

---

## Pattern 2 — Large collection (`Pager`)

**Needed by**: FR-017 (collections larger than one screen, no repeats, no skips).

### The constraint that decides the shape

The backend paginates by **opaque cursor** (`backend/src/api/pagination.py`), which encodes the last
row's sort key. `Page` exposes `next_cursor` and nothing else — **there is no offset and no total
page count**, and that is deliberate: the module's own header explains that offset pagination lets a
concurrently created row shift every later row so an item is seen twice or missed.

Numbered pages are therefore **not implementable** on this API, and asking for them would mean
giving up the guarantee FR-017 exists to make. This is a case where the component follows the
contract rather than the contract bending to a familiar component.

### Structure

- A **"Load more"** control that appends the next page, plus a live count of what is currently
  shown.
- **No page numbers. No total count** unless the endpoint returns one — `Page.total_count` is
  optional and an unpopulated total must render as absent, not as `0`. A zero that means "unknown"
  is the honest-empty-state mistake the Spec 002 contract already rules on.
- The control is a `<button>`, disabled while loading, and **removed** — not disabled — when
  `next_cursor` is null. A permanently disabled control is a dead affordance the user keeps
  returning to.

### States

| State | Rendering |
|---|---|
| More available | Button enabled, count shows "N shown" |
| Loading next page | Button disabled + busy; existing rows stay, no skeleton over loaded content |
| Exhausted | Button removed; count shows the final total |
| Error loading next | Inline `Notice`, existing rows retained, retry offered |

The error state keeps what was already loaded. Replacing a loaded list with an error is how a
transient failure costs a user their scroll position and their place in a 500-row list.

### Announcement

Newly appended rows are announced with a polite live region — appending silently means a
screen-reader user presses a button and is told nothing happened. Focus stays on the button.

The count **is** that region: it is `role="status"` and explicitly `aria-atomic`, because the
sentence is assembled from separate elements and a non-atomic region announces only the fragment
that changed — the user would hear "40", the number with the fact removed.

### Where focus goes on the last press — added at T048

The two rules above collide once: the control is *removed* when the collection is exhausted, and
focus stays on the button. On the final press the focused element is unmounted, and a browser does
not move focus when that happens — it drops to `<body>`, so the next Tab restarts from the top of
the document, hundreds of rows above where the user was.

**Focus moves to the count**, which is the sentence explaining where the button went. It moves only
if the press came from this control and nothing else has claimed focus since (`document.activeElement`
is still `<body>`); a user who pressed Load more and went to type elsewhere has made the newer claim.

The first implementation tracked that claim with the button's `blur` event and **passed every test
while being dead in a browser** — a browser fires `blur` when a focused element is removed and jsdom
does not, so the claim was released microseconds before it was used. It was caught by driving the
real page. Any future change here is verified the same way; the suite alone cannot see this one.

### Narrow breakpoint

At the narrow breakpoint the collection is a stack of `ValueCard`s (FR-020, Spec 002's designed
small-screen unit) and the pager sits below the stack, full width, meeting the target-size floor
that the 2026-08-06 review found eight controls below.

---

## What both patterns owe the existing gates

Both are added to `/_styleguide` in every state above, which puts them inside the axe sweep that
covers it as the tenth surface. Both are measured by `contrast.test.ts` in both appearances and both
densities, and both meet the target-size floor.

**Neither pattern is "done" because it renders.** Spec 002's handoff recorded that a component with
no production caller is unexercised; these two get callers in Phase F, and the a11y matrix is
extended to the target screens at the same time.
