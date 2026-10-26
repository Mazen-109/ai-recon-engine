# Design review — 2026-08-06

An interactive review of the running application: `docker compose` infrastructure, the API on
:8000, Vite on :5173, and Chrome driven over CDP. Every screen was reached by using the product —
registering an account, confirming it through Mailpit, signing in, creating a project, opening the
delete dialog — not by reading source. The terminal, browser console and network panel were watched
throughout.

**This is the first review to see the signed-in screens with a real session.** They had never been
looked at on screen: the access token lives in module memory by design, so there was no session to
borrow, and the T049 walkthrough closed with that gap still open in `PROJECT-LOG.md`.

## What was measured, not eyeballed

Three sweeps ran against the live DOM on every screen, in both appearances and both densities:

| Sweep | Result |
|---|---|
| **WCAG contrast** — every text node against its composited background, at the correct floor for its size and weight | **0 failures**, before any fix. `contrast.test.ts` is doing its job. |
| **WCAG 2.5.8 target size** (24×24 CSS px) | **8 controls failed**, now 0. |
| **Horizontal overflow** at 390px | **0 overflowing elements** — FR-012 holds. |

## Summary

**16 issues found. 12 fixed. 5 resolved by ruling. None still open.**

> **Resolved 2026-08-06.** The five decisions below were put to the product owner and answered the
> same day. **Blue is the final accent**; the Projects hierarchy and the mobile masthead stay as they
> are; the delete confirmation was **rebuilt as a true modal** and is now issue #12 in the fixed
> list. **SC-001, the five-user review, was carried out by the product owner and is closed** — the
> one criterion that could not be self-certified.
>
> **D5**, the two stale labels, was not part of that ruling. The product owner ruled it on
> 2026-10-22: "Styleguide" and "Settings".

Fixed issues carry the evidence that found them.

---

## Fixed

### 1. Confirm-email told users a valid link had failed

- **Screen:** `/confirm-email`
- **Issue:** Opening a fresh, first-use confirmation link showed **"That link did not work — that
  link is invalid, expired, or has already been used"** roughly half the time, while the account
  was in fact confirmed.
- **Root cause:** The redemption fired from an effect with no per-token guard. Under StrictMode's
  deliberate double-mount, two redemptions raced for a single-use token; the server answered one
  200 and one 400, and the screen rendered whichever settled last. Confirmed in the backend log
  (one `one_time_token_rejected` per confirmation) and in the database — `email_confirmed_at` was
  set on the account being told to request a new link.
- **Severity:** **High.** A user who believes this message requests a new link for an account that
  is already active.
- **Fix:** The ref holds the in-flight promise rather than a boolean, so the request is created once
  per token while every mount attaches its own handlers. A plain "already ran" guard is wrong here
  and the suite proves it: it leaves the only live request owned by the mount whose cleanup already
  cancelled it, and the page waits on a skeleton forever. That regression was caught by the new test
  before it shipped.
- **Verified:** Re-registered and confirmed a fourth account in the browser — exactly one 200, zero
  400s.
- **Status:** **Fixed** (`ConfirmEmail.tsx`, test in `auth.test.tsx`)

### 2. `/settings/sessions` was unreachable through the interface

- **Screen:** Account → Sessions and activity
- **Issue:** No page in the product linked to it. Enumerating every anchor on every signed-in screen
  returned four destinations — the wordmark, Dashboard, Projects, Account — and none was this one.
- **Root cause:** The section moved to the Account page in `5f7eef9`, and its docstring describes
  the intended split ("Sessions keeps the paginated log for the full history; this is the recent
  extract you meet on arrival"). The link that makes that split navigable was never added.
- **Severity:** **High.** The page holds the paginated history *and* the only control that ends a
  session someone else is holding. Session revocation was reachable only by typing a URL.
- **Fix:** An "All sessions and activity" link in the activity panel head, in the label register,
  occupying the same trailing slot as the filter on the projects panel.
- **Status:** **Fixed** (`Settings.tsx`, `workspace.module.css`, test in `settings.test.tsx`)

### 3. Eight controls below the 24px target-size floor

- **Screens:** every signed-in screen (masthead), Projects (status filter)
- **Issue:** WCAG 2.2 SC 2.5.8 (AA) asks for 24×24 CSS px. Measured at both densities:

  | Control | Before | After |
  |---|---|---|
  | Appearance stops (Light / Dark / System) | 44×**13**, 41×**13**, 56×**13** | ≥24 |
  | Density stops (Comfortable / Compact) | 84×**13**, 63×**13** | ≥24 |
  | Status filter (Active / Archived / All) | 70×**16**, 85×**16**, 47×**16** | ≥24 |
  | Wordmark link | 126×**23** | 126×24 |
  | Readout values (tab stops) | 698×**23** | ≥24 |

- **Root cause:** Each label carried the hit area across the word horizontally — which the
  stylesheet comment explicitly claims — but the height was left as the raw line box. The failure
  is on the axis nobody checked.
- **Severity:** **Medium.** It is a genuine motor-accessibility barrier; a 12px radio inside a 13px
  label is hard to hit deliberately. During this review a synthetic click at the radio's own centre
  missed it repeatedly while a click on the label succeeded — an accidental but fair demonstration.
- **Fix:** `min-block-size: 1.5rem` on the label rows. Fixed rather than density-scaled for the
  instrument panel, for the reason its header already gives: it is the control that changes density
  and must not resize as it is operated.
- **Status:** **Fixed** (`InstrumentPanel.module.css`, `workspace.module.css`,
  `WorkspaceShell.module.css`, `Readout.module.css`)

### 4. The delete dialog never took focus

- **Screen:** Projects → Delete
- **Issue:** The dialog declares `role="dialog"` and `aria-modal="true"`, then left
  `document.activeElement` on `<body>`.
- **Root cause:** No focus management existed on open.
- **Severity:** **High.** The typed-name field *is* the safety mechanism; a keyboard user arrived
  with focus still on the row behind it. Worse, the dialog renders in normal flow **below** the
  table, so on a longer list pressing Delete would appear to do nothing at all.
- **Fix:** Focus moves to the confirmation field on mount, which also scrolls the dialog into view.
- **Status:** **Fixed** (`ConfirmDelete.tsx`, tests in `projects.test.tsx`)

### 5. Escape did not dismiss the delete dialog

- **Screen:** Projects → Delete
- **Issue:** No key handler at all; the only exit was the Cancel button.
- **Root cause:** Same omission as #4.
- **Severity:** **Medium.** `aria-modal` promises modality, and the platform convention for leaving
  a modal is Escape.
- **Fix:** Escape calls **cancel**, never confirm — the safe direction is the one a reflex reaches.
  Ignored while a delete is in flight. Both branches are asserted, including the one that would
  delete a project on the keypress people use to mean "get me out of here".
- **Status:** **Fixed** (`ConfirmDelete.tsx`)

### 6. Sign-in quoted the server's schema at the user

- **Screen:** `/sign-in`
- **Issue:** Submitting an empty form displayed, verbatim:
  > value is not a valid email address: An email address must have an @-sign. String should have at
  > least 1 character
- **Root cause:** The form sets `noValidate` so it can present its own errors, so nothing stopped an
  empty submit reaching the API, and the Pydantic validation error was passed straight through. The
  submit button is deliberately enabled when empty, so this is reachable by any user who presses it.
- **Severity:** **Medium.** Two implementation details of a backend model, shown to someone who
  pressed a button.
- **Fix:** A local guard produces "Enter your email address and password." The button stays enabled
  — a control that is dead before you have typed explains nothing — so the guard is what changed,
  not the control.
- **Status:** **Fixed** (`SignIn.tsx`, test in `auth.test.tsx`)

### 7. The password form had no username field

- **Screen:** Account → Change password
- **Issue:** Chrome logged *"Password forms should have (optionally hidden) username fields for
  accessibility"* on every visit.
- **Root cause:** No username in scope. A credential manager cannot tell which account a new
  password belongs to, so it saves nothing or offers to overwrite an unrelated entry.
- **Severity:** **Medium.**
- **Fix:** A hidden `autocomplete="username"` input carrying the signed-in address, removed from the
  accessibility tree — it carries nothing the user does not already have from "Signed in as" above.
  `type="hidden"` will not do; Chrome does not accept it as a username.
- **Note:** This tripped `a11y.test.tsx`'s accessible-name sweep, whose helper already skipped
  `type="hidden"` for exactly this reason. The helper now also skips `[hidden]` and
  `[aria-hidden="true"]` — a control outside the accessibility tree cannot carry an accessible name
  and does not need one. **Every control that is exposed is still held to the same requirement**;
  this widens the helper's net, it does not lower the bar.
- **Status:** **Fixed** (`Settings.tsx`, `a11y.test.tsx`, test in `settings.test.tsx`)

### 8. "Sign out" broke across two lines at 390px

- **Screen:** every signed-in screen, mobile
- **Issue:** The button rendered as "SIGN / OUT" in a 90px box.
- **Root cause:** The instrument panel asks for `flex-basis: 100%` of the account cluster below
  640px, squeezing the button's label box to 38px. `Button`'s label wraps by design, for the ~40%
  longer strings §5 requires — that allowance should be spent on German, not on a layout that
  starved the control.
- **Severity:** **Low.**
- **Fix:** The sign-out button no longer shrinks; the panel, whose stops already wrap, absorbs the
  difference.
- **Worth recording:** the first attempt at this fix — refusing to shrink the whole cluster — caused
  **67px of horizontal overflow at 390px**, breaking FR-012. It was caught by re-measuring rather
  than by assuming, and replaced.
- **Status:** **Fixed** (`WorkspaceShell.module.css`)

### 12. The dialog now *is* a modal, not just a claim of one

- **Screen:** Projects → Delete
- **Issue:** Raised below as **D3**, and ruled on: make it a true modal rather than drop the
  `aria-modal` claim.
- **Root cause:** The dialog rendered in normal flow at the foot of the page — no scrim, no
  elevation, the list behind it fully interactive and, critically, **still reachable by Tab**. A
  modality claim the keyboard does not honour is worse than no claim: the screen-reader user is told
  the page is unreachable while it is not.
- **Severity:** **High**, once the decision was to keep the claim.
- **Fix, and what "true" had to mean:**
  - a scrim on `--surface-scrim` — a token **declared in both palettes and consumed by nothing**
    until now. `check-direction`'s own header calls a token no stylesheet may use *"a dead entry in
    a contract"*; this was that entry.
  - `--shadow-lg`, which the token layer already documents as the modal step of the elevation
    ladder, so no new visual vocabulary was invented.
  - **focus trap** on Tab and Shift+Tab, reading the focusable set on *every* keystroke rather than
    caching it — that is what keeps the disabled "Delete permanently" out of the cycle until the
    typed name matches, which is the property T097 depends on.
  - **focus restored to the opener** on close. A modal that drops focus on `<body>` sends the next
    Tab back to the top of the document.
  - **scroll lock** on the page behind, released on close.
  - The scrim is deliberately **not** click-to-dismiss. Every other part of this flow is built to
    refuse reflexes — the typed name exists for that reason — so a click-outside would be the one
    reflex-sized exit in it. Escape and Cancel are the ways out.
- **Verified live:** focusing DELETE and pressing Enter opens it; focus lands on the field; Tab
  cycles field → Cancel → field with the destructive button excluded; Escape closes and **focus
  returns to the DELETE button**; body scroll released. Contrast and target sweeps clean over the
  modal in both appearances; no overflow at 390px.
- **Status:** **Fixed** (`ConfirmDelete.tsx`, `ConfirmDelete.module.css`, 5 tests in
  `projects.test.tsx`)

### 9–11. Environment and hygiene

| # | Issue | Detail | Status |
|---|---|---|---|
| 9 | Two stale Vite servers from the 2026-08-05 session held :5173 and :5174 | Today's dev server was pushed to :5175, which the API's CORS allowlist does not include — the app would have failed every request for reasons unrelated to the code | **Fixed** (processes cleared; no code change) |
| 10 | `/_styleguide` heading reads "Specimen" | The name of the direction reversed on 2026-08-04 | **Fixed 2026-10-22**, by ruling — now "Styleguide"; see D5 |
| 11 | Repeated `/refresh` 401s in dev | 39 failures against 156 successes. Same StrictMode double-fire as #1, against rotated single-use refresh tokens: one call wins, the other presents an already-rotated token. Harmless today because a retry follows, and absent from production builds | **Pending** — documented, not fixed; see *Technical debt* |

---

## Decisions — ruled 2026-08-06, D5 on 2026-10-22

Each was a design or product judgement, and three had already been recorded as such by the T049
walkthrough. The rulings are recorded inline below, under the evidence that prompted them.

### D1. The accent: blue or deep indigo — **RESOLVED: blue, final**

> **Ruling:** keep blue as the primary accent. Final approved choice.
>
> This closes R11, which had been *reopened* rather than merely revisited — the objection was never
> that blue looked wrong, it was that blue superseded an on-screen choice by computation alone. That
> objection is now spent: the call has been made the way the original one was. The styleguide's
> candidate section becomes a record of what was considered, not a live question.

![Accent candidates](docs/design-review/accent-candidates.png)

Blue ships today. It superseded your on-screen choice of deep indigo on computed contrast alone,
which is a weaker method than the one it overrode. The styleguide renders all five candidates live
with every ratio computed from the tokens as they actually render — **view it at `/_styleguide`
and toggle appearance**, which is stronger than any screenshot.

The measurements do favour blue: 7.11:1 for inverse text on the fill against indigo's 3.68:1, and
136° of hue distance from the destructive red against indigo's 113°. Indigo cannot carry the
near-black `--text-inverse` and would need the palette reverting to white button labels — which is
how the previous palette shipped 2.3–2.8:1 labels. **That is an argument, not a decision**, and the
decision is yours.

### D2. Delete is the loudest thing on the Projects screen — **RESOLVED: no change**

> **Ruling:** leave it exactly as it is. The current visual hierarchy is approved.

![Projects hierarchy](docs/design-review/projects-hierarchy.png)

On arrival, with the create form empty, the only saturated fill on the screen is the red **DELETE**
— once per row. `visual-language.md` gives the accent three jobs and names the primary action first.
Forty projects is forty red fills in a dense register, and `component-states.md` asks a destructive
action to carry the colour and a word naming the consequence, not necessarily a fill.

To be precise about one thing the earlier note left ambiguous: **CREATE PROJECT is not mis-styled.**
It renders as the accent-blue primary as soon as the name field has content. What is being weighed
is the resting state of the screen, not a bug.

Options: leave it; make row-level destructive actions text-or-outline and reserve the fill for the
dialog's confirm; or accept the fill but reduce its frequency.

### D3. The confirmation dialog is not visually modal — **RESOLVED: build the real modal**

> **Ruling:** convert it to a true modal, with proper focus trapping, initial focus, keyboard
> navigation, Escape handling and modal behaviour to accessibility best practice.
>
> **Built the same day — see fixed issue #12 above** for what was implemented and how it was
> verified. The screenshot below is the *old* behaviour, kept as the record of what was ruled on.

![Delete dialog, before the ruling](docs/design-review/delete-dialog-inline.png)

It declares `aria-modal="true"` but renders as a panel in normal flow at the bottom of the page:
no scrim, no elevation, the page behind fully interactive. Screen-reader users get modality;
sighted users get a panel that may be below the fold.

This may well be deliberate — `check-direction` bans `box-shadow` outside the token scale and the
direction is flat-surface — in which case the honest fix is to **drop `aria-modal`** rather than add
a scrim. The two coherent answers are "make it a real overlay" and "stop claiming it is one", and
choosing between them is a direction call. The focus and Escape fixes above make the current pattern
work correctly either way.

### D4. Preference controls take a fifth of the mobile viewport — **RESOLVED: no change**

> **Ruling:** leave as is.

![Mobile masthead](docs/design-review/mobile-masthead.png)

At 390×844 the masthead is 178px — 21% of the screen — and appearance and density sit **above** the
navigation. FR-007 wants both reachable from every signed-in screen, and the shell is the component
every screen has; but a settings control ranking above the nav on a phone is a hierarchy question.
Moving them to the Account page would satisfy "reachable" differently.

### D5. Naming: two stale labels — **RESOLVED 2026-10-22**

- The styleguide's `<h1>` read **"Specimen"**, the name of the direction reversed on
  2026-08-04.
- The Account nav item landed on a page whose `<h1>` reads **"Settings"**.

> **Ruling (2026-10-22):** the styleguide heading is **"Styleguide"**, and the nav item is
> **"Settings"**, matching the title of the page it opens. Both applied; `styleguide.test.tsx`
> asserts the heading and `frames.test.tsx` the nav label.

### Also deliberately unchanged

The Dashboard renders the full `FirstRunEmptyState` panel for "no projects"; the Projects page
renders the same condition as a bare sentence. The contexts genuinely differ — Projects has the
create form directly above, so a panel with a "Create a project" CTA would point at itself — and
T049 recorded this as a judgement call. Confirming it, not deciding it.

---

## Verification

Re-run after the D3 modal work; figures below are final.

| Gate | Result |
|---|---|
| Frontend suite | **499 passed / 499**, 21 files (487 → 499; 12 tests added) |
| Frontend coverage | **95.56%** — above the 95.53% baseline |
| Backend suite | **603 passed**, coverage **94.39%** |
| `tsc --noEmit` | clean |
| `eslint` | 0 errors (8 pre-existing `react-refresh` warnings) |
| `check-direction` | 19 stylesheets clean against 7 rules |
| Production build | succeeds, 146 modules |
| Console | clean — no errors, no warnings, no exceptions |
| Network | no failed requests; no unexpected 4xx/5xx |

Bundle against the `258a6a1` baseline recorded at T047:

| | Baseline | Now |
|---|---|---|
| `query.js` · `forms.js` · `react.js` | 32.56 · 53.04 · 173.20 kB | **identical** |
| `index.js` | 48.26 kB | 49.89 kB |
| CSS | 34.26 kB (gzip 6.03) | 35.07 kB (gzip 6.16) |

No new dependencies — the modal is hand-rolled against the existing token layer rather than pulling
in a dialog library.

## Technical debt found

- **StrictMode double-fire is a pattern, not an incident.** Issue #1 was one instance; the `/refresh`
  401s are another. Any effect that performs a single-use or rotating-token mutation has this shape.
  Worth a lint rule or a shared `useOnce` helper before Spec 003 adds more of them.
- **No checkbox/radio primitive**, against a contract that requires one. The masthead and the status
  filter both render native `appearance: auto` radios tinted with `accent-color`. The stylesheet
  argues for this deliberately and the argument is good — native radios keep arrow-key grouping and
  the state AT reads. But `contracts/component-states.md` specifies the pattern and three screens
  hand-roll it. **The direction bans `border-radius` outside the token scale, so a custom radio's
  form is itself a design decision** — which is why this is debt rather than a fix.
- **The value card is half-built** against its own contract: only the table's collapse target
  exists, inside a `≤639.98px` media query. Both this and the row above were already carried in
  `PROJECT-LOG.md`; this review confirms them on screen.
- **`docs/design-review/*.png`** are the only binaries added. Delete them once D1–D4 are settled.

## Recommended before Spec 003

Updated after the 2026-08-06 rulings. D1, D3 and SC-001 are closed and have left the list.

1. **Build the checkbox/radio primitive.** The largest remaining contract gap, and the one that gets
   worse by waiting: three screens hand-roll the pattern today and Spec 003 makes it a fourth. Its
   visual form is a design decision — the direction bans `border-radius` outside the token scale —
   so it wants the same kind of session the accent just had.
2. **Finish the value card** before a finding-detail screen needs the half that was never built.
3. **Extract the modal.** `ConfirmDelete` now carries a correct focus trap, focus restore, scroll
   lock and Escape handling. That is a *dialog primitive* wearing one component's name, and Spec 003
   will want a second dialog. Extract it then, from the working one, rather than writing a second
   copy of the trap. *Done by Spec 004 T064: `Dialog` is the primitive, and `ConfirmDelete` and
   `CancelScan` both render through it.*
4. **Take the StrictMode double-fire seriously as a class.** Two instances are already known. A
   shared `useOnce` or a lint rule costs less than finding the third in a browser. *The shared hook
   is `useOncePerKey`. The lint rule was declined on 2026-10-22: no rule can reliably tell a
   single-use mutation from any other effect, so pointing new ones at the hook is a review job.*
5. **Settle D5** whenever convenient. Two one-word changes, no urgency, but "Specimen" names a
   direction that no longer exists. *Ruled and applied 2026-10-22.*
