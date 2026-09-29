# Design Brief — Spec 002, UI Design Foundation (redo)

**Status**: confirmed, **§3 and §4 amended 2026-08-04** · **Written**: 2026-08-03 · **Mode**: Operate

> **Read §3 as amended.** The visual direction this brief was written to commit to — *Specimen* —
> shipped through Phase 4 and was then rejected by the product owner on two named grounds:
> monospace as the product's voice, and a flatness that read as unfinished rather than as severe.
> §3 below is rewritten to the direction that replaced it and §4's anti-goals follow. Everything
> outside those two sections — the job, the audience, the scene, the outcomes, the states and
> ranges, the topology, the constraints — is unchanged, because none of it was what was wrong.
> The replaced text is not reproduced here; `git show 41fdc0a` has it, and the reasoning for the
> reversal is in `PROJECT-LOG.md`.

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

## 3. Selected direction — **Operator tooling** *(amended 2026-08-04)*

### Thesis

**The density of an operator's console at the craft level of a made product.** The reference points
are the tools this audience already trusts to hold a lot of true things at once — Censys, Shodan, a
good terminal multiplexer — built to a standard of finish those tools never reach for.

The product's subject is **technical values**: domains, IP addresses, CIDR ranges, hashes,
timestamps. That observation survives from the replaced direction and it is still the reason this
interface looks like itself. What changed is the conclusion drawn from it. Setting the *whole
product* in monospace to honour those values was the error: it taxed every sentence that was not a
value, widened every label against the ~40%-longer localization commitment in §5, and made the
interface read as a log rather than as an instrument.

So: **mono is the register for values, not the voice of the product.** Sans leads — the same
Recursive file, its `MONO` axis at 0, so this costs nothing to download. Mono is reserved for
strings with no word boundaries, where character-by-character comparison is the actual task and
where a fixed advance width is what makes a column scannable.

**What it refuses** — unchanged, and still the load-bearing refusal: the arrangement this category
always ships. No row of stat cards, no dashboard-of-widgets, no chart that summarises what a reader
should be reading directly, no invented counts.

### Visual world

- **Ground and ink.** Near-black ground leads; near-white paper is its designed peer, not an
  inversion. Both ship at the same craft level, and both are held to the same contrast floor.
- **Structure is carried by ground, then by line.** Surfaces sit on a ladder wide enough to group
  by value alone — measured in **perceptual lightness**, because contrast *ratio* compresses hard
  near black and scores 1.07:1 for a pair anyone can plainly tell apart. Ratio governs legibility,
  which is what ratio is for. A hairline is for the case where nothing else marks the edge; the
  replaced direction drew 50 borders against 21 surfaces and that ratio is what made every screen
  read as a field of boxes.
- **Depth exists, from a scale.** Rounding at 3/5/8px and three shadow steps, both restored on
  2026-08-04 and both **only ever referenced through their tokens** — `check-direction.mjs` fails a
  literal. Shadow is declared per palette because paper needs a cast shadow and a near-black ground
  needs a lifted surface over a darker well. Elevation marks what genuinely floats — the signed-out
  frame rests, the sticky masthead floats over moving content, the delete dialog is modal, and
  nothing else is elevated at all. A static panel earns its separation from the surface ladder,
  not from a shadow.
- **One accent.** A single saturated colour — **blue**, superseding the deep indigo of 2026-08-03;
  see §7 decision 3 — carries the primary intentional action, the active navigation state, and the
  current-tenant marker, and nothing else. It is deliberately far from red so a destructive action
  is never mistaken for the primary one.
- **Type carries hierarchy, and the anchor is allowed to be heavy.** 11px tracked uppercase labels
  through a 40px page anchor, with hierarchy from **scale, weight, and tracking** rather than from
  colour or boxes. The replaced direction set its largest type at its lightest weight, so nothing on
  a screen was ever both big and heavy and nothing dominated; an Operate surface has to answer "what
  matters here" in under a second.
- **Two registers, always both.** An **anchor** (the one subject of the screen) against a **dense
  field** (the inventory, set tight). A screen that is all anchor is an art piece; a screen that is
  all dense is the template. Every screen has one of each, and the dense register is where the work
  happens.
- **Spacing is modular, not linear.** Every step is a perceptible jump from its neighbour, because
  rhythm requires jumps a reader can feel. A twelve-step scale at a flat 4px increment gave three
  perceptually adjacent values in its most-used middle and no principle for choosing between them,
  and nineteen stylesheets drifted accordingly.
- **Icons** are thin-line geometric marks drawn in the same grammar. No filled icon sets, no
  rounded friendly glyphs, no emoji.

### Signature interaction — the density axis

*Survives the amendment intact — it was never a property of the replaced direction's surface.* Its
provenance is a variable-type specimen, where the defining interaction is dragging an axis and
watching the whole page respond live. In this product it is a **density control**: one range input
drives CSS custom properties, and the whole field — row height, label size, disclosed columns —
recomposes live, with no per-row JavaScript.

This is not a novelty. It is the direct answer to the scene in §1: the consultant on a 14-inch
laptop sets it dense, the same person on a desk monitor sets it comfortable, and the preference
persists. It also gives the appearance control a natural home — the two live together as the
workspace's instrument panel.

### How the form answers the requirements that usually get fudged

Every row below survived the amendment. They are the reason the reversal was a retune rather than a
restart: what was wrong was the surface, not the way this form meets its requirements.

| Requirement | The form's own answer |
|---|---|
| FR-005 — colour never carries meaning alone | Status is carried by glyph + label + type treatment, with hue as reinforcement on a hairline rule, never a filled pill. An operator reads evidence in screenshots pasted into client tickets, so the requirement is native to the audience rather than a compliance chore. |
| FR-011 — empty ≠ unavailable | The styleguide ships a **legend**: every state shown side by side at the same size so they can be compared. Empty is a ruled field with no entries and an explicit count of zero *results*. Unavailable is a field **not instrumented at all** — hatched, uncounted, explicitly labelled as a future capability. Never a zero. |
| FR-003 — light and dark as peers | Both appearances are presented side by side on the same styleguide page, and neither is computed from the other. |
| FR-010 — evidence outranks decoration | There is no chart in this direction and no metric card. The value *is* the display element. |
| FR-012 — mobile without horizontal scroll | The **value card** — the subject value, tracked metadata rows beneath, one action — is the native small-screen unit and the table's collapse target. It is designed, not derived. |

### Guardrails against the one real risk

Technical values on a near-black ground sit close to a motif `PRODUCT.md` binds us against — less
closely since mono stopped being the product's voice, but the ground is unchanged and so is the
risk. The distinction is enforceable, so it is written down: a terminal is a scrolling log with a
prompt character, a blinking block cursor, phosphor green or amber on black, and ASCII rules. This
is a **laboratory instrument panel** — a blue accent, proportional ruled layout in a sans voice,
many type sizes, tabular alignment. Therefore, banned in implementation: prompt characters
(`$`, `>`, `~`) as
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

**Anti-goals:** no charts, no stat-card row, no sidebar-plus-breadcrumb default, no gradients, no
glassmorphism, no illustration, no mascot, no AI/sparkle imagery, no invented findings, severities,
CVEs, counts, or customers.

*Amended 2026-08-04*: "no rounded cards, no drop shadows" is struck. Rounding and elevation are
back, on a scale, enforced through their tokens by `check-direction.mjs` — a literal radius or a
hand-written shadow still fails the build. What that pair of anti-goals was actually protecting
against was the **rounded shadowed panel as the unit of layout**, and that is still refused: a
static panel groups by surface value, and shadow marks only what genuinely floats above the page.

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
3. **The accent hue — ~~deep indigo~~ SUPERSEDED 2026-08-04: blue.**

   *The original decision, kept because the method was right:* the hue was deferred on purpose.
   Violet-indigo shipped as the working direction, and before it could be committed the styleguide
   rendered four candidates against the *real* dark and light grounds, at the real component scales,
   with computed contrast beside each. The product owner chose **deep indigo** there, from what was
   on screen rather than from a hex value in a document. Values and evidence: research.md R11.

   *What replaced it:* indigo was the **least legible token in the leading appearance**. It measured
   3.43:1 against `--surface-raised` in dark against 8.71:1 in light — so the primary action was
   more than twice as prominent in the appearance the product treats as secondary, and §3's claim
   that light and dark are peers did not survive contact with it. The retune moved the accent to
   blue: **5.91:1 dark, 5.82:1 light** — balanced, which is the property that actually matters at
   23:00 on a laptop.

   This crosses a line §3 originally drew — "deliberately not the enterprise blue" — and the product
   owner confirmed the crossing on 2026-08-04 rather than it being inherited by accident. The
   distinctiveness that sentence was protecting does not live in the hue. It lives in what the
   accent is *spent on*: the primary action, the active navigation rule, and the current-tenant
   marker, and nothing else. A category-default blue used on three deliberate things reads as
   deliberate; a distinctive indigo sprayed across a template does not.

   The accent's **third job — the tenant marker — was built at T051** on 2026-08-04: a heavy
   leading rule on the Readout strip's tenant item, flagged explicitly rather than by position.

   One obligation remains: the hue was chosen from computed ratios rather than from the screen,
   which is not how decision 3 was originally made. It should be confirmed at the T049 walkthrough,
   in both appearances, the way indigo was.

   *What the reversal is now defended by, rather than remembered as*: `contrast.test.ts` asserts
   the accent **as a mark** against three surfaces — a pair it never measured, because the accent
   had only ever been a fill — and separately asserts that its prominence in light and dark stays
   within 2×. That second assertion is the one that expresses what actually went wrong: indigo
   cleared every floor in both appearances and was still 2.5× louder in the secondary one. A floor
   cannot say that; only a comparison between the palettes can.
4. **`spec.md` FR-004** currently pins the mineral palette (ink/navy, warm clay, muted teal). It is
   superseded by §3 and is rewritten as part of the spec amendment.

5. **The direction itself — REVERSED 2026-08-04, after Phase 4 shipped.** *Specimen* was built
   through forty tasks and rejected on the built article: monospace as the product's voice, and a
   flatness that read as unfinished. §3 is amended accordingly and this brief's §1, §2, §5 and §6
   are untouched.

   The reversal cost **one file plus nine stylesheets of font-axis changes**, and no test was
   weakened to absorb it. That is not luck — it is the token contract working exactly as decision 4
   of the original set intended: every token name published to Specs 003–013 still resolves, and
   only values moved. A direction change at this scale is normally a migration; here it was a diff.

   **The lesson worth keeping** is about the review gate, not the palette. Phase C's checkpoint put
   a human in front of `/_styleguide` to choose an accent — and the accent was chosen correctly
   while the direction underneath it went unquestioned, because the gate asked a narrow question.
   The failure of the *first* execution of this spec was the same shape: every acceptance criterion
   satisfiable by construction, so satisfied by construction, and the phase closed green on an
   interface the product owner called unfinished. A gate that asks "which of these four?" cannot
   return "none, and the reason is the ground they are standing on."

**Deferred by design**: `DESIGN.md` is written at the end, from the built system, rather than now —
a rulebook written before the build gets defended against reality instead of describing it.
