# Phase 1 Data Model — UI Design Foundation

**This phase persists nothing.** No table, no column, no migration, no API field. The entities
below are design artifacts — the things the handoff is made of and the rules that govern them.
They are modelled here because they have fields, relationships, and validation rules exactly as
database entities do, and because leaving them informal is how visual systems decay.

The one piece of state this phase introduces lives in the browser and is described in
[Appearance preference](#5-appearance-preference-the-only-persisted-state).

---

## 1. Design token

The atomic unit. A named value with one meaning, resolved differently per appearance.

| Field | Rule |
|---|---|
| `name` | `--<category>-<role>[-<variant>]`, kebab-case. Names a **role**, never a colour or a number. `--surface-raised` is valid; `--grey-100` and `--blue` are not. |
| `category` | One of: `surface`, `text`, `border`, `action`, `status`, `space`, `size`, `radius`, `shadow`, `font`, `weight`, `leading` |
| `light` | Value in light appearance |
| `dark` | Value in dark appearance |
| `contrast_role` | `foreground`, `background`, `boundary`, or `none` — drives which pairs the contrast test checks |

**Validation rules**

- Every colour token defines **both** `light` and `dark`. A token with one appearance is a bug: it
  means a component silently inherits the wrong value in the other.
- No component stylesheet may contain a literal colour. Colours enter only through tokens.
- A token named for appearance (`--white`, `--dark-bg`) is rejected — it becomes false the moment
  the other appearance uses it.
- Space and size tokens come from a 4px base scale. Arbitrary values are rejected; if the scale
  lacks a step, the scale is amended deliberately rather than bypassed locally.

**Relationships**: tokens are referenced by component patterns; never by screen blueprints
directly. A screen composes patterns, and a pattern consumes tokens — that layering is what keeps
one screen from quietly inventing a variant.

---

## 2. Appearance

A complete value set for every colour token, forming one coherent presentation.

| Field | Rule |
|---|---|
| `id` | `light` \| `dark` |
| `selector` | `:root` + `@media (prefers-color-scheme)` for defaults; `[data-appearance="…"]` for explicit choice |
| `semantic_parity` | Every token defined in one appearance is defined in the other |

**Validation rules**

- **Peers, not inversions.** Dark is not light with luminance flipped; each value is chosen. FR-003
  requires this and it is checkable: a mechanical inversion produces identical contrast ratios in
  both appearances, which the contrast report will show.
- Semantic meaning is preserved across appearances: whatever means *destructive* in light means
  destructive in dark. A user who switches must not have to relearn the interface.
- Both appearances satisfy the same contrast thresholds. Dark mode failing AA "because it looks
  fine" is the most common way this requirement is lost.

---

## 3. Component pattern

A repeatable interaction and visual structure — the vocabulary every screen is written in.

| Field | Rule |
|---|---|
| `name` | Names the role in the interface (`StatusPill`, `EmptyState`), not its appearance (`GreyBox`) |
| `states` | The applicable subset of: default, hover, focus-visible, pressed, selected, disabled, loading, success, warning, error |
| `tokens_used` | Which tokens it consumes |
| `responsive_behaviour` | What it does at each of the three breakpoints |
| `a11y_notes` | Role/label requirements, keyboard reachability, non-colour cues |

**The inventory** (FR-006): navigation shell · project context · page heading · form field ·
button (primary/secondary/destructive) · table · filter · tab · status pill · notice · empty state ·
unavailable panel · destructive confirmation · loading state · error state.

**Validation rules**

- Every interactive pattern defines **focus-visible** explicitly. Inheriting the browser default is
  a decision by omission, and it is usually invisible against a styled background.
- Any pattern conveying status defines a non-colour cue (R7). A pattern whose only difference
  across states is colour fails review.
- `disabled` states still meet the 3:1 boundary threshold. "Disabled so it can be illegible" is how
  users lose track of what exists.
- **`EmptyState` and `UnavailablePanel` are separate patterns and must look different.** This is
  FR-011 and it is a product-integrity rule, not a styling preference: "no findings yet" and "this
  capability does not exist" mean opposite things, and rendering them alike tells a security user
  the system checked and found nothing when it never ran.

---

## 4. Screen blueprint

A full-page composition of patterns.

| Field | Rule |
|---|---|
| `id` | `01`–`09` current (FR-008), `20`–`23` future (FR-009) |
| `status` | `current` (implemented in the app, Phase E) \| `design-only` (a labelled section on the styleguide route; Spec 003+ inherits it) |
| `appearances` | Both, rendered |
| `densities` | Both, rendered |
| `viewports` | Desktop and mobile, rendered |

**Where each kind lives** (revised 2026-08-03, per R5): a `current` blueprint is not a separate
artifact at all — it is the running screen. A `design-only` blueprint is a section on the dev-only
styleguide route, **assembled from the same components the current screens use**. That constraint
is the point rather than a convenience: FR-009 claims later phases can inherit this system, and a
blueprint built from the real component library either demonstrates that claim or fails visibly.

**Current screens (FR-008)**: sign-in · register · confirm-email · reset-password · dashboard ·
projects · settings · active sessions · security activity.

**Future blueprints (FR-009)**: targets · scan history/detail · findings · reports.

**Validation rules**

- Every `design-only` blueprint is labelled as such **in the rendered page**, not only in a file
  name. A stakeholder shown a screenshot must not believe the capability exists — the same honesty
  requirement the dashboard's unavailable panels already enforce in code.
- Blueprints invent no data that could read as real security evidence: no vulnerability counts, no
  severity totals, no CVE identifiers, no scan results (Out of Scope, explicitly).
- Per CR-Scanning, the targets blueprint shows **where** the authorization attestation and
  ownership-verification steps live, so Spec 003 inherits a location rather than inventing one.
- Per CR-Tenancy, every signed-in blueprint shows the organization and current project in the same
  fixed position.

---

## 5. Persisted preferences — the only persisted state

Two preferences, one mechanism (R3, R10). Both are per-device display settings.

| Field | Appearance | Density |
|---|---|---|
| Key | `recon.appearance` | `recon.density` |
| Values | `light` \| `dark` \| `system` | `comfortable` \| `compact` |
| Default | `system` | `comfortable` |
| Root attribute | `data-appearance` | `data-density` |
| Store | `localStorage` (per-device, client-only) | same |
| Tenant data | None. Not tenant-scoped, not audited, never sent to the server. | same |

**Validation rules**

- An unrecognised or corrupt stored value falls back to that preference's default rather than
  throwing. This is a trust boundary — `localStorage` is user-writable — so each value is validated
  on read against its known states, not trusted because the app wrote it.
- Both are applied before first paint (R3), so neither a dark-preferring nor a compact-preferring
  user sees the wrong rendering first.
- A corrupt value in one preference must not prevent the other from being applied. They are read
  and validated independently; one bad key does not blank the interface.
- `system` tracks OS appearance changes live; `light`/`dark` do not. That difference is the entire
  reason `system` is a stored state rather than the absence of one.
- Density has **no** `system` state, deliberately — there is no OS signal to follow, and deriving
  one from viewport width would silently override an explicit choice (R10).
- Neither preference is ever read by a React render path. Both resolve in CSS through the cascade;
  a component that branches on density in JavaScript is a defect, not an implementation detail.

---

## What this model deliberately excludes

- **No theme entity beyond light/dark.** No user-defined themes, no per-tenant branding, no accent
  picker. Nothing asks for it and each would multiply the contrast matrix by the number of themes.
- **No server-side preference.** See R3 — a per-device display setting on the server buys a column,
  a migration, an endpoint, an authorization check, and a tenancy question, and gets a worse
  behaviour in exchange.
- **No icon library dependency.** Icons are inline SVG in the patterns that need them; a set of
  perhaps fifteen glyphs does not justify a package (and the constitution's dependency posture
  argues against one).
