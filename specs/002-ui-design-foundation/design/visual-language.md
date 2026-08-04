# Visual Language — Spec 002, UI Design Foundation

**Status**: written against the working tree — every mechanism cited below exists at the path
linked · **Written**: 2026-08-03 · **Amended 2026-08-04** for the direction reversal (design-brief.md
§7 decision 5): the sections on the product's voice, on depth, and on the accent hue were false
after the retune and are rewritten; §5 names the two things this document describes that the
interface does not yet do · **Mode**: Operate

This document states what the interface looks like and *why*. Its audience is the designer or
engineer joining Specs 003–013 who must extend the product without inventing new visual rules. It
records decisions already made; it opens no new ones, and it restates no values —
[`tokens.css`](../../../frontend/src/styles/tokens.css) is the single home for values,
[`contracts/design-tokens.md`](../contracts/design-tokens.md) the published contract for names and
roles, and [`design-brief.md`](./design-brief.md) the direction in full, with its derivation. Where
a section below cites a mechanism, the mechanism exists in the tree today; where part of the design
is still landing, the text says so (see §5).

---

## 1. Product personality

FR-001 fixes the identity in three words: **calm, precise, evidence-led**. What they mean
concretely here:

**The product is operator tooling.** The density of the consoles this audience already trusts to
hold a lot of true things at once, built to a standard of finish those tools never reach for. What
the interface is organised around is **technical values** — domains, IP addresses, CIDR ranges,
hashes, timestamps — because that is what an attack-surface inventory is made of: here is every
asset in your scope, rendered so you can judge it (design-brief.md §3).

> *Amended 2026-08-04.* This section described a **type specimen**, and drew from it the conclusion
> that monospace should be the product's display face. The observation about technical values
> survived the reversal; that conclusion did not. See §5 and design-brief.md §7 decision 5.

**Two registers, always both.** Every screen pairs an **anchor** — the one subject of the screen,
set at `--size-display` or `--size-display-lg` — against a **dense field**, the inventory set tight,
which is where the work happens. A screen that is all anchor is an art
piece; a screen that is all dense is the category template this direction exists to refuse. The
anchor is one per screen, not one per section; the token is named `--size-display` rather than
`--size-4xl` precisely so a fifth and sixth step are never invited.

**Type is the entire hierarchy system.** One family — **Recursive Variable**, self-hosted as a
single subsetted `woff2`, confirmed at design-brief.md §7 decision 1 — runs from 11px
tracked-uppercase labels to the display sizes. Hierarchy comes from **scale, weight, and
tracking**, carried by tokens (`--weight-label`, `--weight-display`, `--tracking-label`,
`--tracking-display`), never from colour and never from boxes. **Sans is the document default; mono
is the exception**, reached through one `[data-register='mono']` hook in
[`global.css`](../../../frontend/src/styles/global.css) and reserved for strings with no word
boundaries, where comparing character against character is the actual task. That polarity inverted
on 2026-08-04 — `[data-register='sans']` survives as a no-op alias so callers written against the
old name still resolve. Icons are thin-line geometric
marks drawn in the same grammar — no filled sets, no rounded friendly glyphs, no emoji — and they
ship in one module ([`icons.tsx`](../../../frontend/src/components/icons.tsx)) so that shapes which
must stay distinguishable from each other are checkable by looking.

**Ground first, then line, then depth.** Grouping is carried by the **surface ladder** — surfaces
are spaced far enough apart in perceptual lightness to group by value alone, which is what lets a
hairline be reserved for the case where nothing else marks an edge. Rule weight
(`--rule-hairline`, `--rule-medium`, `--rule-heavy`) is the second instrument, not the first.

**Depth exists, and comes from the scale.** `--radius-sm/-md/-lg` are 3/5/8px and the three shadow
steps are real, **restored 2026-08-04** after resolving to `0` and `none` under the previous
direction. Both are referenced only through their tokens: `check-direction.mjs` fails a literal
`border-radius` or `box-shadow`, and `text-shadow` stays banned outright as CRT glow. Shadow is
declared *per palette*, because a cast shadow that reads on paper is invisible on a near-black
ground. **Elevation marks what floats; the surface ladder marks what groups.**

The three shadow steps are a ladder of *why*, not merely of size, fixed at T052 by looking at them
in dark:

| Step | Means | Where |
|---|---|---|
| `--shadow-sm` | rests on the page | the signed-out frame |
| `--shadow-md` | floats over moving content | the sticky masthead |
| `--shadow-lg` | is modal; the page behind is inert | the delete dialog |

`--shadow-sm` is a 1px offset at 40% black, which over a near-black ground is invisible — so a
sticky bar takes `-md` even though it is not "more elevated" in any literal sense. A static panel
takes none of the three: it earns separation from the surface ladder.

The scene that forces all of this is design-brief.md §1's: **23:00, a 14-inch laptop, three
engagements open, a report due tomorrow.** Long session, low ambient light, limited vertical space,
values that are long and unfriendly. *Calm* is what remains when nothing on the screen asks for
attention it has not earned. *Precise* is what a monospace at tabular alignment gives a reader
verifying one character against another — which is why mono stayed exactly there and left the rest
of the interface. *Evidence-led* is what an interface is when the value itself is the display
element and there is no chart and no metric card.

## 2. The anti-patterns (FR-002)

FR-002 bans six motif families: **AI-assistant, chatbot, generative-art, neon-hacker,
terminal-emulator, and cryptocurrency-dashboard**. [`PRODUCT.md`](../../../PRODUCT.md) makes this a
durable brand commitment rather than a style preference: the product contains AI and must not
*look* like an AI product, because the user's clients must read this interface as professional
security tooling.

Each ban below carries a checkable rule rather than an adjective, and this project's history is
why. The first execution of this specification violated no requirement and still shipped the wrong
interface, because "calm and precise" is unfalsifiable and nothing in force could fail
([research.md](../research.md) R12). The enforceable form of each rule follows, and the table at
the end states precisely which are mechanical and which rest on review.

**AI-assistant and chatbot.** No sparkle, robot, or mascot artwork anywhere; no chat-bubble
composition; no conversational chrome. The product mark is type (the Wordmark primitive), not a
generated glyph. Rule: any image asset beyond the drawn icon set is a review finding.

**Generative art.** No illustration, no texture, no gradient washes. The gradient part is
mechanical — a `gradient(` in any stylesheet fails the direction check.

**Neon-hacker.** Exactly one accent exists, and since 2026-08-04 it is blue; phosphor green or
amber as an accent is banned outright. Since every colour lives in `tokens.css` and nowhere else —
mechanically enforced — a neon accent cannot slip in through a component; it would have to be
chosen, in that one file, in a diff everyone reads. Scanlines and CRT glow are banned; CRT glow is a
`text-shadow`, which `elevation-from-the-scale` still fails outright even though `box-shadow` is
now permitted through its tokens.

**Terminal-emulator.** The important one, because technical values on a near-black ground sit close
to the motif — less closely since mono stopped being the product's voice, but the ground is
unchanged and so is the risk. The distinction is enforceable, so it is written down
(design-brief.md §3). A terminal is **a scrolling log with a prompt character, a blinking block
cursor, phosphor green or amber on black, and ASCII rules**. This is **a laboratory instrument
panel**: one saturated accent (blue, §7 decision 3 as superseded), proportional ruled layout in a
sans voice, many type sizes, tabular
alignment. Banned in implementation, specifically: prompt characters (`$`, `>`, `~`) as decoration;
blinking cursors; typewriter or `steps()` reveals; phosphor green or amber as an accent; ASCII box
drawing; scanlines; CRT glow.

**Cryptocurrency-dashboard.** No charts, no stat-card row, no dashboard-of-widgets, no sparklines.
FR-010 sets the evidence hierarchy — source, asset, status, time, next action — and decoration may
not displace it. A chart library would be a new dependency, which the binding zero-dependency
constraint (design-brief.md §7) forbids; a hand-rolled chart is a review finding.

### What enforces what

Mechanical enforcement lives in two places:
[`frontend/scripts/check-direction.mjs`](../../../frontend/scripts/check-direction.mjs), wired into
`npm run lint` so it runs in CI, and
[`frontend/tests/contrast.test.ts`](../../../frontend/tests/contrast.test.ts), which parses the
shipped `tokens.css` and computes WCAG 2.1 ratios from the declarations it finds.

| Rule | Mechanical | Rests on review |
|---|---|---|
| Rounding from the scale | `radius-from-the-scale` — a `border-radius` that is not `var(--radius-sm\|-md\|-lg\|-full)` fails | Whether a given surface *should* be rounded at all |
| Elevation from the scale, no CRT glow | `elevation-from-the-scale` — a `box-shadow` that is not `var(--shadow-sm\|-md\|-lg)` fails, and `text-shadow` fails outright | Whether a surface genuinely floats, or is reaching for a shadow to do a surface step's job |
| No gradient, no glass | `no-gradient`, `no-glass` (`backdrop-filter`, `filter: blur`) | A scanline or texture shipped as an *image asset* |
| Colour only in the token layer | `no-literal-colour` — hex and functional colour notations fail in every stylesheet but `tokens.css` | Which values get chosen *inside* `tokens.css` (e.g. a phosphor accent) — a human decision at the one file, taken at the styleguide gate |
| No blinking cursor, no typewriter reveal | `no-terminal-motif` — `blink`, `steps(` | — |
| No prompt glyphs, no ASCII box drawing | `no-terminal-glyph` — but **only** inside a stylesheet's `content:` string | A `$`, `>`, or box-drawing character typed into **markup or JSX** — the check reads stylesheets only |
| Both appearances defined; declared pairs meet 4.5:1 / 3:1 | `contrast.test.ts` — fails naming any one-sided token, any failing pair, or a dark block that disagrees with its twin | — |
| No AI imagery, mascot, illustration, charts, stat-card rows | Nothing mechanical | Review against FR-002, FR-010, and the brief's anti-goals |

Two honest limits. First, the check script's own header states what a green run does not mean: it
prevents one observed regression — the direction reverting to the category default — and certifies
nothing about quality, which belongs to the styleguide review gate and the SC-001 five-user review.
Second, the one-sidedness in the table is real: a prompt character rendered by a component would
pass every gate, and must be caught by a reader. That boundary is stated here rather than left to
be discovered later.

## 3. Palette roles, light and dark

No values appear in this section, on purpose. `tokens.css` is the single home for values, and a
second copy in a document is a drift source — this project already deleted one such copy and the
test that guarded it (research.md R5). What follows is what each role is *for*.

**Surface** — five steps. `--surface-base` is the page; `--surface-raised` sits one step above it
(panels, table headers); `--surface-sunken` is the well (inset regions); `--surface-overlay` is
modals and the destructive-confirmation dialog; `--surface-scrim` is the dimming layer behind an
overlay. In a direction with no elevation, these value steps are how near and far are expressed.

**Text** — `--text-primary` for body and headings; `--text-secondary` for supporting text,
timestamps, metadata; `--text-muted` for placeholders and disabled labels; `--text-inverse` for
text on a filled action; `--text-technical` for the values this product is made of. Every one is
held to the 4.5:1 floor on any surface it is used on — **muted is not exempt**. Muted is where
contrast requirements are usually abandoned quietly, and it is disproportionately the text carrying
the timestamps and identifiers a security user needs to read (contracts/design-tokens.md).

**Border** — `--border-subtle` for dividers between rows and sections, `--border-default` for
input and panel outlines, `--border-strong` for the emphasised or selected boundary, each at 3:1
where it is the only boundary; `--border-focus`, the focus ring, held at 3:1 against **both**
adjacent surfaces.

**Action** — `--action-primary`, with its hover and active partners, is the one intentional action
per view; `--action-secondary` carries supporting actions; `--action-destructive` carries delete,
revoke, and sign-out-everywhere; `--action-disabled` is the unavailable fill.

**Status** — six tones: `--status-verified`, `--status-pending`, `--status-warning`,
`--status-danger`, `--status-neutral`, and `--status-unavailable`. Every status token has a
required non-colour partner — a glyph plus a text label — and the colour is reinforcement on top of
those, never the message (§4). Status colour is only ever text on a surface; it is never a fill.
That rule is what keeps the accent and `--status-pending` from ever appearing as the same kind of
mark — the one risk checked at the accent gate and not found (research.md R11).
`--status-unavailable` is not a severity: it means *the capability does not exist yet*, and it is
drawn with a dashed boundary and a hatched mark rather than a severity shape.

**Density** — five properties re-pointed by one root attribute: `--density-row-height`,
`--density-pad-y`, `--density-pad-x`, `--density-label-size`, `--density-gap`. Two steps,
`comfortable` (the default) and `compact`. Components reference the properties; none branches on
density in JavaScript (research.md R10). Density deliberately has no `system` state: there is no OS
signal to follow, and deriving one from viewport width would silently override a choice the user
made.

**The appearance model.** Dark leads — the 23:00 scene decides that — and light is its **designed
peer, not an inversion**. Neither palette is computed from the other; both were chosen against the
same contrast floors, and both are asserted by `contrast.test.ts`. The mechanism is the four-block
structure in `tokens.css`: light in `:root`, dark under `prefers-color-scheme`, and explicit
`[data-appearance]` blocks in both directions, so a user who chose light on a dark-mode machine
gets light — getting only one direction right is the common bug. `system` is a real third state,
not the absence of a choice. The dark values are written twice because vanilla CSS cannot share one
declaration list between a media query and an attribute selector, and the test asserts the two
blocks agree.

**The single accent.** One saturated colour carries the primary intentional action, the active
navigation state, focus, and — by decision of 2026-08-04, **not yet built** — the current-tenant
marker. Nothing else. Links are underlined and deliberately not accent-coloured; an accent link
would spend the accent on navigation generally rather than on the one active destination.

The hue is **blue since 2026-08-04**, superseding the deep indigo chosen at the Phase C gate. The
gate's method was right and its result was not: indigo was picked from four candidates rendered as
real components on the real grounds (research.md R11), and it still measured **3.43:1 against
`--surface-raised` in dark against 8.71:1 in light** — so the primary action was more than twice as
prominent in the appearance the product treats as secondary. The current values are balanced:

| Accent as a rule or a mark | `--surface-base` | `--surface-raised` | `--surface-overlay` |
|---|---|---|---|
| Dark | 6.64:1 | 5.91:1 | 5.08:1 |
| Light | 5.28:1 | 5.82:1 | — |

Those are cited rather than restated from the palette because `contrast.test.ts` does not measure
them — the test sees the accent as a *fill* carrying `--text-inverse`, which clears 7.11:1 in dark.
They are the numbers a reviewer wants when the accent is used as a hairline or a marker.

The accent remains deliberately far from red, so a destructive action is never mistaken for the
primary one. It is no longer deliberately far from the category's default blue; §7 decision 3
records why that trade was accepted and what now carries the distinction instead.
`--border-focus` moves with the accent — focus belongs to it, and leaving the ring on the old hue
would have shipped two accents under a rule that says one. The dark ring is a lighter tint (8.05:1
on `--surface-raised`), because a ring must clear 3:1 against *both* adjacent surfaces.

**Status is reinforcement only.** The StatusPill primitive takes a required `label` prop — there
is no colour-only form of the component — and draws one glyph per tone, each a distinct silhouette:
tick, clock, triangle, octagon, dot, dashed hatch. Every glyph is `aria-hidden`, because the label
beside it is the message. A status survives being screenshotted into a client ticket, printed,
greyscaled, and read by the roughly one man in twelve with a colour-vision deficiency
(research.md R7).

## 4. Rationale (FR-015)

Each major visual decision, linked to at least one of: **user trust**, **readability**,
**evidence-first security work**, **long-session comfort**.

**Mono for values, sans for the product's voice — readability and evidence-first.** Technical
values fail in specific ways: `rn` against `m`, `0` against `O`, a hyphen missed inside a
253-character FQDN. A monospace at tabular alignment is built for exactly that verification, so
every domain, address, hash and CIDR range is set in it (research.md R6). Trust follows: an
interface that sets its evidence in a face designed for character-level reading is an interface
that expects to be checked. Because the face is one self-hosted variable file rather than a system
stack, those values render identically on every operating system — a system monospace renders
differently per machine, which is not neutrality but the absence of an identity. If the file fails
to load, metric-matched fallback faces hold the layout: the interface loses character, not
structure (design-brief.md §7, `global.css`).

> *Amended 2026-08-04.* This paragraph previously argued the opposite conclusion from the same
> premise — that the mono should therefore be the *display* face, since the technical value is the
> most important thing on the screen. The premise holds; the conclusion did not survive contact
> with the built article. Mono at body size costs measurable reading speed and widens every string,
> which collides with §5's commitment to tolerate labels ~40% longer than English, and it made the
> product read as a log rather than as an instrument. The rule now: **mono where character-level
> comparison is the task, sans everywhere the reader is reading words.**

**Depth from a scale — trust.** The category template uses rounding and shadow to make a screen
feel finished, and the 2026-08-03 direction removed both outright to refuse that. Removing them
also removed the ability to say *this floats above that*, and the result read as unfinished rather
than as severe — which is the ground the product owner rejected it on. Both are back, but only
through their tokens, which keeps the property that was actually load-bearing: nothing is chosen
per component, so nothing drifts. **Elevation says what floats; the surface ladder says what
groups.** The incumbent arrangement this still refuses is not the rounded corner, it is the rounded
shadowed panel as the unit of layout — a stat-card row above a table in a floating box. That
refusal is unchanged and is what `check-direction.mjs` and review are for, respectively.

**One accent, spent on three things — trust.** Restraint reads as confidence. When exactly one
colour means *the one intentional action, where you are, and whose data this is*, the eye learns
the rule once and is never re-taught; a second accent would spend the lesson. The hue sits far from
red so a destructive action is never mistaken for the primary one — a misreading this product
cannot afford on a screen that carries *delete* and *revoke*. The process is part of the argument:
the original hue was chosen from rendered candidates with measured contrast, the rejected
candidates remain on the styleguide page, and the evidence is recorded (research.md R11) — a
decision with its alternatives deleted is indistinguishable from a default nobody examined. The
2026-08-04 supersession was made from computed ratios instead, which is the weaker method, and it
is flagged for on-screen confirmation at T049 for exactly that reason.

**Dark as the leading appearance — long-session comfort.** The confirmed users work long sessions
in low ambient light, and dark is what that scene asks for. Light is held to the same floors and
the same craft level because the work product leaves the dark room: a screenshot pasted into a
client ticket at 09:00 must read as the same instrument. FR-003's *peers, not inversions* is the
comfort requirement in both directions — neither appearance may be the one that strains.

**The density axis is a real feature — long-session comfort, with readability enforced.** The scene
is a 14-inch laptop and collections that run to hundreds of rows: the consultant sets compact, the
same person at a desk monitor sets comfortable, and the preference is specified to persist
(FR-018). What makes it a feature rather than a novelty is that it is held to the same standard as
everything else. Compact drops the label register below large-text size, so every pair it backs is
held to the stricter 4.5:1 floor rather than the 3:1 large-text allowance — density is not an
exemption from readability (research.md R10). The mechanism is one root attribute re-pointing five
custom properties, so a table of two thousand rows recomposes in a single style recalculation with
no re-render; the naive implementation — a density prop threaded through rows — is the one the
token contract exists to forbid. Both preferences are client-only: never sent to the server, never
audited (research.md R3). The token layer and the components ship today; the labelled control and
the persistence service are specified and land with the appearance-and-density story (tasks
T036–T039),
and under reduced motion the axis snaps between its named steps rather than interpolating.

**Colour never carries meaning alone — evidence-first.** FR-005, with the mechanism in research.md
R7: shape, icon, and text label carry the state; colour reinforces. Beyond accessibility this is an
evidence-integrity property — a status that is only a coloured dot cannot be read in a screenshot
pasted into a ticket, printed, or greyscale-rendered, and a screenshot in a client ticket is one of
this product's real destinations (design-brief.md §2). The audience makes the requirement native
rather than a compliance chore: an operator's evidence has to survive being pasted somewhere else,
so it is distinguished by glyph, label and type treatment, with hue as reinforcement.

**Empty is not unavailable, and zero is banned — trust.** FR-011. An empty state says *the
capability exists; you have not used it*, and gets a call to action. An unavailable panel says
*this cannot be measured yet*, and gets no action, no numeral, and no placeholder shaped like a
number. A "Findings 0" does not read as "not built yet" — it reads as *we looked and found
nothing*, which on an attack-surface product is a false safety claim this product has not earned:
it has run zero scans (`PRODUCT.md`, Evidence on Hand). The rule is enforced in code, not in copy:
the backend's `UnavailablePanel` schema has no count field and forbids extras, the frontend
[`UnavailableCapability`](../../../frontend/src/components/EmptyState.tsx) accepts no count prop,
and the dashboard suite fails on any digit inside an unavailable panel. Neither layer can express
the number even by mistake.

**Visible focus, defined once, in the accent — readability and trust.** `:focus-visible` is one
rule in `global.css`: the medium rule weight in `--border-focus`, offset so the ring sits against a
measured surface on both sides. It is never inherited from the user agent, whose default ring
routinely vanishes against a styled background, and `outline: none` appears in no declaration in
this codebase — the states contract prohibits it without a replacement in the same rule. Focus
belongs to the accent because the accent is the product's one colour of intent; a keyboard user
should have to learn exactly one colour. Today the no-removal prohibition rests on review and on
the contract rather than on a mechanical check; the assertion that every focusable pattern shows a
`--border-focus` ring in both appearances is specified as task T040.

**Long technical values truncate visibly, never silently — evidence-first.** Two mechanisms, both
shipped. In the Readout strip, an over-long organization or project name is clipped hard at the
character boundary — `text-overflow: clip`, restated deliberately, because an ellipsis in the
middle of a 60-character name hides *which* characters were removed, and two clients whose names
differ in the middle is not a hypothetical on a multi-client product. The full value expands on
hover **and** on focus, because hover alone would leave the affordance unreachable by keyboard. In
tables, technical cells wrap on the character rather than truncate — a domain missing its middle is
a different domain. The common rule: the interface may compress a value, but it must never lie
about what it removed.

## 5. What this document does not decide

- **Per-pattern states, breakpoint behaviour, and the reproduction rules** belong to the component
  inventory ([`tasks.md`](../tasks.md) T045, FR-013): every FR-006 pattern at all three breakpoints
  and both densities, with tokens consumed and accessibility notes.
- **The values** live in [`tokens.css`](../../../frontend/src/styles/tokens.css); **the names,
  roles, and rules** are the published contract in
  [`contracts/design-tokens.md`](../contracts/design-tokens.md), where adding a token is compatible
  and renaming or removing one is breaking.
- **The final rulebook** is `DESIGN.md` at the repository root (T050), written at the end from the
  built system — a rulebook written before the build gets defended against reality instead of
  describing it (design-brief.md §7).
- **The four design-only blueprints** — targets, scan history, findings, reports (FR-009) — are not
  built. Nothing in this document implies a scan has run, a count exists, or a finding was
  produced. The product has run zero scans, and the interface must never suggest otherwise.

Where the build stands, so none of the above is mistaken for shipped product: the token layer, the
global styles, the direction check, the contrast gate, the primitives, the workspace shell, the
signed-out frame, the instrument panel, preference persistence with pre-paint application, the nine
page restyles, and the dev-only styleguide route all exist today (tasks T001–T040), and they are
what this document cites. The four design-only blueprints and the component inventory land in
T041–T046.

*Closed by T051 on 2026-08-04*: the accent's third job is built. The Readout strip's tenant item
carries a `--rule-heavy` leading edge in `--action-primary`, set by an explicit `tenant` flag on
`ReadoutItem` rather than by position, and its value takes `--text-primary` at medium weight. The
mark survives greyscale — checked with a filter over the rendered strip, not asserted — because it
is the only heavy edge among hairline dividers.

*Closed by T052 on 2026-08-04*: the surface-over-line pass ran against the rendered app. Collections
band by ground instead of a rule per row, the masthead and the signed-out frame carry elevation
rather than an outline, and the notices, the counts readout, the first-run empty state and the
skeleton bars dropped boxes that a ground step was already drawing. §1's "ground first, then line"
now describes screens, not intent. What it does **not** yet describe is every screen: the signed-in
pages were verified from the token math and the styleguide rather than on screen, because the
walkthrough needs a signed-in session — T049 is where they get looked at.
