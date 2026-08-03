# Design Brief — Spec 002, UI Design Foundation (redo)

**Status**: awaiting confirmation · **Written**: 2026-08-03 · **Mode**: Operate

This brief replaces the visual direction of the first attempt. It is the input to the spec-kit
cycle (`spec.md` amendment → `plan.md` → `tasks.md` → implement). It contains no code and no token
values; those are decided during implementation, against the rules below.

**Provenance**: derived through the impeccable new-work flow. Seven grounded visual worlds were
derived from the audience's own world; the roll (seed `f4b1f87e`) assigned candidate 7, *Station
Log*. The user selected a dealt challenger instead — **the interactive variable-type specimen**
(`variable-font-specimen`). A user-pinned direction beats the roll, and this brief commits to it
fully rather than splitting the difference.

---

## 1. Job and audience

**Visitor mode: Operate.** Every screen in scope exists so someone can complete a task, not so they
can be persuaded or entertained. Expression may never obscure the task, the state, or a familiar
affordance.

Two confirmed users, per `PRODUCT.md`:

- **The security consultant / penetration tester**, working across many client organizations at
  once. Client context switching is constant and mixing two clients' data ends an engagement.
- **The bug bounty hunter**, solo and high-volume, triaging many targets in one sitting.

The scene that decides the design: **23:00, a 14-inch laptop, three engagements open, a report due
tomorrow.** Long session, low ambient light, limited vertical space, values that are long and
unfriendly. That scene forces the answers to two questions this brief would otherwise have to
guess at — dark is the leading appearance, and density is a feature rather than a risk.

## 2. Outcome and proof

**Primary outcome**: the nine screens that exist today read as one deliberately designed,
instrument-grade workspace — not a template, not a console, not an AI product.

**Success is observable when:**

- A reviewer locates current organization, current project, the primary action, navigation, and
  account control on any signed-in screen within 10 seconds (SC-002).
- A screenshot of any screen pasted into a client ticket is still readable — every status legible
  in greyscale, every technical value complete or visibly truncated, never silently clipped.
- Nothing on any screen implies a scan ran, a count was computed, or a capability exists that does
  not. The product has run zero scans and the interface must never suggest otherwise.

**Product-specific truth the design must carry** (nothing else may be invented):

- Authorization is enforced in code. Where a scan can eventually be dispatched, the attestation and
  ownership-verification steps have a designed place *in the blueprint*, not a note saying they
  will exist.
- Organizations are a hard tenant boundary. The interface is not permitted to be the place that
  boundary becomes ambiguous.

## 3. Selected direction — **Specimen**

### Thesis

A type specimen exists to show every instance of a thing, at every size and in every state, so a
professional can judge it. **That is precisely what an attack-surface inventory is** — here is
every asset in your scope, rendered so you can judge it.

So the form is not borrowed decoration; it is the product's own information structure. The one
translation that makes it work: **this product's specimen subject is not letterforms, it is
technical values** — domains, IP addresses, CIDR ranges, hashes, timestamps. Therefore **the
monospace is promoted from label to display face**, and the specimen's glyph grid becomes the asset
grid.

**What it refuses**: the arrangement this category always ships — left sidebar, breadcrumb, page
title, a row of stat cards, then a table in a rounded shadowed panel. No card grid, no shadow, no
rounded container, no dashboard-of-widgets.

### Visual world

Carried from the chosen world's own system grammar, adapted where product clarity conflicts:

- **Ground and ink.** Near-black ground leads; near-white paper is its designed peer, not an
  inversion. Both ship at the same craft level, and both are held to the same contrast floor.
- **One accent.** A single saturated foundry spot colour — **deep indigo**, resolved at the Phase C
  gate; see §7 decision 3 — carries the primary intentional action and the active state, and nothing
  else. It is deliberately far from red so a destructive action is never mistaken for the primary
  one, and deliberately not the enterprise blue or the terracotta that this kind of interface
  defaults to.
- **Flat, ruled, butted.** Panels meet edge to edge and are divided by hairlines. **Zero corner
  rounding. Zero shadow.** Elevation does not exist in this world; structure is carried by rule
  weight and surface value. This is the single rule that most separates the result from the
  incumbent template, and it is not negotiable during implementation.
- **Type as the entire hierarchy system.** One monospace family from 11px tracked uppercase labels
  to 56–72px display values. Hierarchy comes from **scale, weight, and tracking** — not from colour
  and not from boxes.
- **Two registers, always both.** A **monumental anchor** (the one subject of the screen, set
  enormous) against a **dense hairline field** (the inventory, set tight). A screen that is all
  monumental is an art piece; a screen that is all dense is the template. Every screen has one of
  each, and the dense register is where the work happens.
- **Icons** are thin-line geometric marks drawn in the same grammar. No filled icon sets, no
  rounded friendly glyphs, no emoji.

### Signature interaction — the density axis

The chosen world's defining interaction is dragging an axis and watching the entire specimen
respond live. Fused into this product it becomes a **density control**: one range input drives CSS
custom properties, and the whole field — row height, label size, disclosed columns — recomposes
live, with no per-row JavaScript.

This is not a novelty. It is the direct answer to the scene in §1: the consultant on a 14-inch
laptop sets it dense, the same person on a desk monitor sets it comfortable, and the preference
persists. It also gives the appearance control a natural home — the two live together as the
workspace's instrument panel.

### How the form answers the requirements that usually get fudged

This is why the fusion holds rather than being a skin:

| Requirement | The form's own answer |
|---|---|
| FR-005 — colour never carries meaning alone | A specimen distinguishes by **weight, width, and slant**, not hue. Status is carried by glyph + label + type treatment; hue is reinforcement on a hairline rule, never a filled pill. The form makes the requirement native instead of a compliance chore. |
| FR-011 — empty ≠ unavailable | The specimen ships a **legend**: every state shown side by side at the same size so they can be compared. Empty is a ruled field with no entries and an explicit count of zero *results*. Unavailable is a field **not instrumented at all** — hatched, uncounted, explicitly labelled as a future capability. Never a zero. |
| FR-003 — light and dark as peers | The world natively presents light and dark specimens **side by side on the same sheet**. Neither is the inversion of the other. |
| FR-010 — evidence outranks decoration | There is no chart in this world and no metric card. The value *is* the display element. |
| FR-012 — mobile without horizontal scroll | The specimen card — monumental value, tracked metadata rows beneath, one action — is the form's native small-screen unit and the table's collapse target. It is designed, not derived. |

### Guardrails against the one real risk

Monospace-dominant on near-black sits close to a motif `PRODUCT.md` binds us against. The
distinction is enforceable, so it is written down: a terminal is a scrolling log with a prompt
character, a blinking block cursor, phosphor green or amber on black, and ASCII rules. This is a
**laboratory instrument panel** — a violet accent, proportional ruled layout, many type sizes,
tabular alignment. Therefore, banned in implementation: prompt characters (`$`, `>`, `~`) as
decoration, blinking cursors, typewriter/`steps()` reveals, phosphor green or amber as an accent,
ASCII box drawing, scanlines, and CRT glow.

## 4. Scope and boundaries

**Deliverable shape (confirmed): app-first.** The reviewable artifact is the running application.
The previous plan's nine duplicate static HTML screens are dropped — every screen was built twice
and could drift.

**In scope:**

1. The token layer and global styles, replacing the current ones entirely.
2. Component primitives covering the FR-006 inventory.
3. All nine FR-008 screens restyled in the app.
4. Appearance choice (light / dark / system), persisted, applied before first paint.
5. Density choice, persisted, by the same mechanism.
6. **One** static styleguide page carrying tokens, the component inventory with all states, and the
   four FR-009 design-only blueprints (targets, scan history, findings, reports).
7. The written handoff: visual-language summary, component inventory, handoff note.

**Untouched, without exception:** validation rules, authorization boundaries, routing paths and
guards, request/response contracts, and the meaning of any empty state. Existing frontend and
backend suites stay green **with no assertion weakened** — a test may be adapted only where an
element genuinely moved, never relaxed.

**Anti-goals:** no charts, no stat-card row, no sidebar-plus-breadcrumb default, no rounded cards,
no drop shadows, no gradients, no glassmorphism, no illustration, no mascot, no AI/sparkle imagery,
no invented findings, severities, CVEs, counts, or customers.

## 5. States and ranges

Every pattern is designed against realistic ranges, not one happy row:

- **Projects**: 0 · 1 · 12 · 300. **Sessions**: 1 · 3 · 40. **Activity events**: 0 · 5 · 2,000.
- **Values**: a 253-character FQDN; a full IPv6 address; a `/16` CIDR; a 64-character hash; an
  organization name of 60 characters; a project name of 1 character.
- **Material states**, each visually distinct: default · hover · keyboard focus · pressed ·
  selected · disabled · loading (skeleton preserves layout) · success · warning · error · **empty**
  · **unavailable** · **permission-restricted** · **failed to load**. The last four are four
  different conditions and must look like four different conditions.
- **Appearance × density**: four combinations, all held to the same contrast floor.
- **Localization**: every label region tolerates a string ~40% longer than its English form.

## 6. Interaction and layout

- **Topology.** A persistent workspace frame around every signed-in route: product mark, global
  navigation, a **fixed organization + project readout** derived from the specimen's live-axis
  readout strip, and the instrument panel (appearance, density, account). The frame renders
  *around* unchanged routes — no path, guard, or redirect changes.
- **Signed-out screens** share a narrower frame: the mark, one monumental heading, the form, and
  the recovery route. They must be recognisably the same product as the signed-in workspace.
- **Breakpoints**: desktop · tablet · mobile, with 640px as the table→specimen-card collapse. No
  primary flow scrolls horizontally at any common mobile width. Long values wrap or truncate
  **visibly**, never silently.
- **Focus** is always visible, defined once in the accent, never inherited from the user agent and
  never removed without a replacement in the same rule.
- **Motion** is one orchestrated behaviour, not scattered hover effects: the density axis
  recomposing the field. Everything else is a state change under 200ms. Full
  `prefers-reduced-motion` compliance, with the axis snapping between named steps rather than
  interpolating.
- **Feedback**: errors carry an icon and text, never a coloured border alone; destructive
  confirmation keeps its typed-name gate and its tab order exactly as they are today.

## 7. Constraints and open decisions

**Binding constraints:**

- React 18 + TypeScript strict, Vite 6, CSS Modules and custom properties. **Zero new npm
  dependencies**, runtime or build.
- WCAG 2.1 AA, computed and tested — contrast is measured from the token file, not eyeballed.
- Appearance and density are client-only preferences: never sent to the server, never audited.
- Token names are a published contract consumed by Specs 003–013. Adding a token is compatible;
  renaming or removing one is breaking.

**Decisions resolved 2026-08-03** — a builder must not reopen these:

1. **The typeface — CONFIRMED: Recursive Variable**, self-hosted as one `woff2` under
   `frontend/public/`. One file yields both the mono (technical values, display register) and a
   sans companion (long-form UI text), and its real variable axes make the density interaction
   genuine rather than decorative. This is an *asset*, not an npm dependency, so the
   zero-dependency constraint holds. Two obligations follow and are binding:
   - Subset to the Latin range and load with `font-display: swap`; the payload sits in the
     performance budget as an explicit line item.
   - The design must degrade to the system monospace stack without collapsing if the file fails to
     load. Layout may not shift; hierarchy may not depend on an axis value the fallback lacks.
2. **Density — CONFIRMED as FR-018.** A second persisted client-only preference, sharing the
   appearance service, expressed as one root attribute driving CSS custom properties. Added to
   `spec.md` in the amendment.
3. **The accent hue — RESOLVED 2026-08-03 at the Phase C gate: deep indigo.** It was deferred on
   purpose. Violet-indigo shipped as the working direction carried from the chosen world, and before
   it could be committed the styleguide rendered four candidates against the *real* dark and light
   grounds, at the real component scales, with computed contrast beside each. The product owner chose
   **deep indigo** there, from what was on screen, rather than from a hex value in a document — which
   is exactly how the replaced palette was arrived at. The swap was a value change in one file, as
   designed. Values and evidence: research.md R11.
4. **`spec.md` FR-004** currently pins the mineral palette (ink/navy, warm clay, muted teal). It is
   superseded by §3 and is rewritten as part of the spec amendment.

**Deferred by design**: `DESIGN.md` is written at the end, from the built system, rather than now —
a rulebook written before the build gets defended against reality instead of describing it.
