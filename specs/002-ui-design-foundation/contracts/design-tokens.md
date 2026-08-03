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
| `--action-primary` / `-hover` / `-active` | The one intentional action per view, and the active state — nothing else |
| `--action-secondary` / `-hover` / `-active` | Supporting actions |
| `--action-destructive` / `-hover` / `-active` | Delete, revoke, sign out everywhere |
| `--action-disabled` | Unavailable action fill |

**Corrected 2026-08-03.** This row described the accent as *"warm clay"* — a value from the
mineral palette that `design-brief.md` §3 superseded, left standing after the accent resolved to
deep indigo at the Phase C gate. A reader starting Spec 003 would have picked a colour from a
palette that no longer exists, out of the one document later specs are told to depend on.

The fix is not a fresher hue name. **This contract fixes names, roles and rules and holds no
values** — its own header says so — and a hue in the role column is a value wearing a role's
clothes, which is exactly how it drifted. The accent's hue, its two appearance values, and the
evidence it was chosen from live in `research.md` R11; the values live in `tokens.css`. Both
survive a re-tune. A word in this table does not.

`--action-destructive` is deliberately far from `--action-primary` in hue, so a destructive
action is never mistaken for the primary one. That is a **rule**, and it belongs here.

## Status

Every status token has a **required non-colour partner** — colour never carries the meaning alone
(FR-005, SC-004).

| Token | Meaning | Non-colour cue |
|---|---|---|
| `--status-verified` | Confirmed, healthy, ownership proven | Check glyph + label |
| `--status-pending` | In progress, awaiting verification | Clock/spinner glyph + label |
| `--status-warning` | Needs attention, not failed | Triangle glyph + label |
| `--status-danger` | Failed, expired, revoked, critical | Octagon glyph + label |
| `--status-neutral` | Informational, archived, inactive | Dot glyph + label |
| `--status-unavailable` | **Capability does not exist yet** | Distinct treatment + explicit text |

`--status-unavailable` is not a severity. It exists because an unbuilt capability must never render
like an empty result — the dashboard already enforces this in code by refusing to send a zero, and
the visual layer must not undo it.

The hue that was named here for `--status-verified` was removed 2026-08-03 alongside the accent's,
for the same reason rather than because it had drifted: it was still accurate, and it was still a
value in a document that holds none. The rule that matters is in the third column and is binding —
**every status token has a required non-colour partner**, and the tone a spec picks is read from
`tokens.css`.

## Space, size, radius

Space and size derive from a **4px base**: `--space-1` (4px) through `--space-12` (48px). Arbitrary
spacing is rejected in review; a missing step means amending the scale, not bypassing it.

`--radius-sm` · `--radius-md` · `--radius-lg` · `--radius-full` (pills, avatars).

## Typography

`--font-ui` · `--font-mono` · `--size-xs` … `--size-3xl` · `--weight-regular` / `-medium` /
`-semibold` · `--leading-tight` / `-normal` / `-relaxed`.

### Added 2026-08-03 — the display register

The confirmed direction promotes the monospace from label face to **display** face, which needs
names the original scale did not have. These are **additions**; nothing above is renamed.

| Token | Role |
|---|---|
| `--font-display` | The specimen register. Points at the mono family. |
| `--size-display` · `--size-display-lg` | The monumental anchor — one per screen, not one per section |
| `--tracking-label` | Positive tracking for the small uppercase label register |
| `--tracking-display` | Negative tracking at display size, where the mono's default spacing reads loose |
| `--weight-label` · `--weight-display` | Weight is a hierarchy carrier here, not decoration (FR-005) |

`--size-display` is deliberately not `--size-4xl`. A numbered step invites a fifth and a sixth; a
role name says what it is for, and there is exactly one per screen.

### Added during T005/T006 — the variable axis, and motion

Four tokens the earlier revision did not anticipate. Both pairs are **additions**, which this
contract defines as compatible; nothing above is renamed.

| Token | Role |
|---|---|
| `--font-axis-mono` · `--font-axis-sans` | The `font-variation-settings` value that selects the register on Recursive's `MONO` axis |
| `--motion-fast` · `--motion-base` | State-change duration, and the ceiling the direction sets at 200ms |

The axis tokens exist because one variable file serves both registers (see `handoff-note.md`), and
CSS offers no way to pin an axis inside `@font-face`. **A family token used without its axis token
renders the wrong register**, so the two always travel together — `--font-mono` with
`--font-axis-mono`, `--font-ui` with `--font-axis-sans`. `global.css` sets the mono pair on the
document and exposes the sans pair through a single `[data-register='sans']` hook rather than asking
every call site to remember both halves.

Motion is a token rather than a literal for the ordinary reason: `prefers-reduced-motion` and any
later retune need one place to land, not ten component stylesheets.

## Rules

*Added 2026-08-03.* Structure in this direction is carried by rule weight, not by containers, so
rule width is a token rather than a literal.

`--rule-hairline` (dividers, grid cells) · `--rule-medium` (panel edges) · `--rule-heavy` (the one
datum rule that anchors a section).

## Density

*Added 2026-08-03 for FR-018.* These are re-pointed by `data-density` on the root, exactly as
colour tokens are re-pointed by `data-appearance`.

`--density-row-height` · `--density-pad-y` · `--density-pad-x` · `--density-label-size` ·
`--density-gap`.

Components reference these properties. **No component branches on density in JavaScript** — see
R10. A density prop threaded through a table row is the implementation this contract exists to
forbid.

## Elevation

`--shadow-sm` · `--shadow-md` · `--shadow-lg` are **retired to no-ops** by the 2026-08-03 direction,
which has no elevation: panels butt against each other and are separated by rules. The names are
kept rather than removed, because removing a token is the breaking direction of change and a later
spec may reference them; they resolve to `none`. New work must not reach for them, and the
mechanical check in R12 fails a `box-shadow` in any component stylesheet.

In dark appearance, depth — where any is needed — is carried by **surface value**, never by shadow.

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
| Declared pairs meet 4.5:1 / 3:1 | `contrast.test.ts` — computed WCAG 2.1 ratios, at the stricter floor where either density drops the pair below large-text size (R10) |
| No literal colours in component styles | Grep over `*.module.css` for hex, `rgb(`, `hsl(`, `oklch(` |
| No rounding, shadow, gradient, or glass | Grep over `*.module.css` — see R12 |
| No terminal motifs | Grep for `blink`, `steps(`, decorative prompt glyphs — see R12 |

**Removed 2026-08-03**: the byte-equality assertion between `design/tokens.css` and
`frontend/src/styles/tokens.css`. R5 deleted the prototype copy, so the rule now guards nothing —
and a test asserting two files match when only one exists is worse than no test, because it passes.

## Compatibility

Later specs consume this contract. **Adding** a token is compatible. **Renaming or removing** one
breaks every screen referencing it and requires the same deprecation window the constitution
mandates for a published API contract — the fact that this contract is CSS rather than JSON does
not lower the bar.
