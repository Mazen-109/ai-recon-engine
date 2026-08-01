# Contract — Design Tokens

The interface this phase exposes to every later specification. Spec 003's target screens, Spec 004's
scan views, and Spec 006's findings tables are all written against these names. Adding a token is a
compatible change; **renaming or removing one is breaking** and follows the same deprecation
discipline the constitution requires of a published API contract.

Values are set in Phase A. This document fixes the **names, roles, and rules** — the part later
specs depend on and the part that must not drift.

---

## Naming

```
--<category>-<role>[-<variant>]
```

Role-named, never appearance-named or value-named. `--surface-raised` and `--status-verified` are
valid. `--grey-100`, `--blue-500`, and `--dark-bg` are not: each becomes false in one of the two
appearances, and a token that lies in its own name is worse than a literal.

---

## Surfaces

| Token | Role |
|---|---|
| `--surface-base` | Page background |
| `--surface-raised` | Cards, panels, table headers — one step above the page |
| `--surface-sunken` | Wells, code blocks, inset regions |
| `--surface-overlay` | Modals, popovers, the destructive-confirmation dialog |
| `--surface-scrim` | The dimming layer behind an overlay |

## Text

| Token | Role | Contrast floor |
|---|---|---|
| `--text-primary` | Body and headings | 4.5:1 on any surface it is used on |
| `--text-secondary` | Supporting text, timestamps, metadata | 4.5:1 |
| `--text-muted` | Placeholders, disabled labels | 4.5:1 — **not exempt**; muted means quieter, not unreadable |
| `--text-inverse` | Text on a filled action | 4.5:1 against that action's fill |
| `--text-technical` | Domains, IPs, hashes — monospace | 4.5:1 |

`--text-muted` holding the same floor as body text is deliberate. Muted text is where contrast
requirements are usually quietly abandoned, and it is disproportionately the text carrying
timestamps and identifiers a security user needs to read.

## Borders

| Token | Role | Contrast floor |
|---|---|---|
| `--border-subtle` | Dividers between rows, sections | 3:1 where it is the only boundary |
| `--border-default` | Input and card outlines | 3:1 |
| `--border-strong` | Emphasised or selected boundary | 3:1 |
| `--border-focus` | The focus-visible ring | **3:1 against both adjacent surfaces** |

## Actions

| Token | Role |
|---|---|
| `--action-primary` / `-hover` / `-active` | The one intentional action per view — warm clay |
| `--action-secondary` / `-hover` / `-active` | Supporting actions |
| `--action-destructive` / `-hover` / `-active` | Delete, revoke, sign out everywhere |
| `--action-disabled` | Unavailable action fill |

## Status

Every status token has a **required non-colour partner** — colour never carries the meaning alone
(FR-005, SC-004).

| Token | Meaning | Non-colour cue |
|---|---|---|
| `--status-verified` | Confirmed, healthy, ownership proven — muted teal | Check glyph + label |
| `--status-pending` | In progress, awaiting verification | Clock/spinner glyph + label |
| `--status-warning` | Needs attention, not failed | Triangle glyph + label |
| `--status-danger` | Failed, expired, revoked, critical | Octagon glyph + label |
| `--status-neutral` | Informational, archived, inactive | Dot glyph + label |
| `--status-unavailable` | **Capability does not exist yet** | Distinct treatment + explicit text |

`--status-unavailable` is not a severity. It exists because an unbuilt capability must never render
like an empty result — the dashboard already enforces this in code by refusing to send a zero, and
the visual layer must not undo it.

## Space, size, radius

Space and size derive from a **4px base**: `--space-1` (4px) through `--space-12` (48px). Arbitrary
spacing is rejected in review; a missing step means amending the scale, not bypassing it.

`--radius-sm` · `--radius-md` · `--radius-lg` · `--radius-full` (pills, avatars).

## Typography

`--font-ui` (system stack) · `--font-mono` (technical values) · `--size-xs` … `--size-3xl` ·
`--weight-regular` / `-medium` / `-semibold` · `--leading-tight` / `-normal` / `-relaxed`.

## Elevation

`--shadow-sm` · `--shadow-md` · `--shadow-lg`. In dark appearance, elevation is carried primarily by
**surface value**, not shadow — shadows are near-invisible on dark backgrounds, and using them alone
is how dark themes end up flat.

---

## Appearance contract

```css
:root                                  { /* light values */ }
@media (prefers-color-scheme: dark)    { :root:not([data-appearance="light"]) { /* dark */ } }
:root[data-appearance="dark"]          { /* dark values */ }
:root[data-appearance="light"]         { /* light values */ }
```

The explicit attribute wins over the system preference in **both** directions — a user choosing
light on a dark-mode machine must get light. Getting only one direction right is the common bug.

---

## Enforcement

These rules are testable, and the tests are part of Phase B rather than a review convention:

| Rule | Enforced by |
|---|---|
| Every colour token defines both appearances | `contrast.test.ts` — fails naming any one-sided token |
| Declared pairs meet 4.5:1 / 3:1 | `contrast.test.ts` — computed WCAG 2.1 ratios |
| Prototype and app tokens are identical | Byte-equality assertion between `design/tokens.css` and `frontend/src/styles/tokens.css` |
| No literal colours in component styles | Lint/grep over `*.module.css` for hex, `rgb(`, `hsl(` |

## Compatibility

Later specs consume this contract. **Adding** a token is compatible. **Renaming or removing** one
breaks every screen referencing it and requires the same deprecation window the constitution
mandates for a published API contract — the fact that this contract is CSS rather than JSON does
not lower the bar.
