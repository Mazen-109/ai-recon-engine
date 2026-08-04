# Feature Specification: UI Design Foundation

**Feature Branch**: `002-ui-design-foundation`
**Created**: 2026-07-31
**Status**: Draft — design handoff ready
**Input**: User description: "Create a distinct, calm, SaaS-ready interface design before target management. Support light and dark modes, avoid AI visual clichés, and provide a clear brief Claude can use to design the product."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Recognize a trustworthy security workspace (Priority: P1)

As a security practitioner, I can recognise a calm, professional workspace for authorised attack-surface work rather than an AI chatbot, neon hacking tool, or generic consumer dashboard.

**Why this priority**: The visual language establishes trust before the first target, scan, or finding exists.

**Independent Test**: Present signed-out and signed-in designs to five intended users; at least four identify a professional security/SaaS workspace and none describe an AI assistant, chatbot, or terminal-themed tool.

**Acceptance Scenarios**:

1. **Given** a visitor reaches sign-in or registration, **When** they view the design, **Then** the primary action, recovery route, and form state are clear without AI, robot, sparkle, or terminal imagery.
2. **Given** a signed-in user enters the workspace, **When** they view navigation and project context, **Then** they can distinguish product areas, current project, and account controls at a glance.

---

### User Story 2 - Work comfortably in either appearance (Priority: P1)

As a user who works for long periods with operational data, I can choose light or dark appearance without losing hierarchy, readability, status meaning, or product identity.

**Why this priority**: Both appearances are a core SaaS expectation and must be designed as peers, not automatic inversions.

**Independent Test**: Compare the same core screen in both appearances at desktop and mobile widths; actions, text hierarchy, status labels, and navigation remain legible and recognisably part of one product.

**Acceptance Scenarios**:

1. **Given** a user changes appearance, **When** the same screen is shown in light and dark mode, **Then** both retain the same semantic meaning for actions, verified states, warnings, and destructive actions.
2. **Given** a user relies on keyboard focus or assistive technology, **When** they move through controls in either appearance, **Then** focus and state changes remain perceptible without colour alone.

---

### User Story 3 - Extend the interface without visual drift (Priority: P2)

As the product grows from projects into targets, scans, findings, reports, and teams, designers and engineers can create new screens from one documented visual system rather than redesigning each phase independently.

**Why this priority**: The product will become data-dense. Consistency must exist before target-management screens multiply the surface area.

**Independent Test**: Use documented component and layout rules to design a future data screen and a future detail screen without inventing new colours, spacing rules, or interaction patterns.

**Acceptance Scenarios**:

1. **Given** a designer receives the handoff, **When** they design target, scan, and finding experiences, **Then** they can reuse navigation, project context, tables, empty states, filters, status, forms, confirmations, and feedback patterns.
2. **Given** a screen has no data or a capability has not launched, **When** it is designed, **Then** it states that condition honestly and does not imply a scan ran or zero risks were found.

### Edge Cases

- Narrow mobile layouts with long domains, IP ranges, project names, timestamps, and status labels.
- Loading, failed, empty, unavailable, disabled, destructive-confirmation, and permission-restricted states.
- Severity and scan status understood by people who cannot distinguish colour.
- Future localisation with labels longer than English equivalents.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Define one product identity: calm, precise, evidence-led, and suitable for a professional security SaaS product.
- **FR-002**: Avoid AI-assistant, chatbot, generative-art, neon-hacker, terminal-emulator, and cryptocurrency-dashboard motifs.
- **FR-003**: Support equivalent light and dark appearances with intentionally selected surfaces, text hierarchy, borders, actions, and status treatments.
- **FR-004**: Use the **specimen** visual world, recorded in full with its derivation in `design/design-brief.md`: a near-black ground leading with near-white paper as its designed peer; a single saturated accent reserved for the primary action and the active state and used for nothing else; flat panels butted edge to edge and divided by hairlines. No corner rounding, shadow, gradient, or glass anywhere. Hierarchy is carried by type scale, weight, and tracking rather than by containers and colour. Bright neon and rainbow status systems are excluded.
- **FR-005**: Use colour only as supporting context; text, icons, labels, shape, or placement must also communicate security, scan, warning, and destructive states.
- **FR-006**: Define reusable rules for navigation, project context, headings, forms, actions, tables, filters, tabs, status indicators, notices, empty states, destructive confirmations, loading states, and error states.
- **FR-007**: Make the active workspace, current project, appearance control, account access, and global navigation discoverable without visual clutter.
- **FR-008**: Cover current foundation screens: registration, confirmation, sign-in, password reset, dashboard, projects, settings, active sessions, and security activity.
- **FR-009**: Include design-only blueprints for targets, scan history/detail, findings, and reports so later phases inherit the system without implementing those capabilities now.
- **FR-010**: On data-heavy screens, prioritise source, asset/target, status, time, and next action; decorative charts or metric cards must not displace evidence.
- **FR-011**: Make empty and unavailable states visually distinct. An unavailable capability must not present a zero count or language that suggests the system checked and found nothing.
- **FR-012**: Define desktop, tablet, and mobile layouts for each core pattern; no primary flow may require horizontal page scrolling at common mobile widths.
- **FR-013**: Document type hierarchy, spacing, elevation, icon use, and visual-density rules sufficient for another designer or engineer to reproduce screens consistently.
- **FR-014**: Include default, hover, keyboard-focus, pressed, selected, disabled, loading, success, warning, and error states where applicable.
- **FR-015**: Include a concise rationale linking major visual decisions to user trust, readability, evidence-first security work, or long-session comfort.

### Constitution-Mandated Requirements *(state explicitly; mark N/A only with a reason)*

- **CR-Tenancy**: N/A because this design phase creates no product data. It must reserve a consistent place to show the current organization and project.
- **CR-Authorization**: N/A because this phase defines no roles or permissions. Restricted controls and unavailable capabilities need a documented visual pattern.
- **CR-Scanning**: N/A because this phase dispatches no scans or traffic. Future target and scan mockups must visibly support authorization and ownership-verification steps.
- **CR-Audit**: N/A because this phase emits no events. Security-activity designs must distinguish user-visible activity from internal forensic detail.
- **CR-AI**: N/A because this phase does not use or represent an AI assistant. The visual system deliberately avoids AI branding.

### Key Entities *(include if feature involves data)*

- **Visual language**: Rules for palette, typography, spacing, hierarchy, icons, surfaces, and data density that make every screen recognisably part of one product.
- **Appearance mode**: A light or dark presentation of the same visual language that preserves semantic meaning and interaction hierarchy.
- **Component pattern**: A repeatable interaction and visual structure, such as a target table, empty state, confirmation step, or status indicator.
- **Screen blueprint**: A high-fidelity representation of a current or future workflow that specifies layout, content priority, and states without implementing new behaviour.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: At least 80% of five intended users identify the interface as a professional security/SaaS workspace on first view, and no participant identifies it as an AI assistant or chatbot.
- **SC-002**: A reviewer can locate current project, primary action, navigation, appearance control, and account control on each signed-in core screen within 10 seconds.
- **SC-003**: All core screens and reusable patterns have approved light and dark states plus desktop and mobile layouts before target-management implementation begins.
- **SC-004**: Every documented semantic colour state has a non-colour cue and passes the agreed contrast review in both appearances.
- **SC-005**: A second designer can create a target or finding screen using the handoff with no unresolved questions about palette, typography, spacing, navigation, component state, or responsive behaviour.
- **SC-006**: Existing account, project, and settings flows can be restyled without changing their behaviour, validation rules, authorization boundaries, or honest-empty-state meaning.

## Assumptions

- Spec 001 remains the source of truth for existing functional behaviour; this phase changes presentation and interaction clarity, not product rules.
- The product will evolve into a multi-tenant SaaS service, so visual decisions favour long-session comfort, accessible density, and scalable data views over a marketing-site style.
- English is the initial product language, while layouts should allow future localization and longer labels.
- The identity is **operator tooling** rather than futuristic, mineral, or cartographic: the density of the consoles this audience already trusts, built to the finish of a made product. The subject it is organised around is **technical values** — domains, addresses, CIDR ranges, hashes — so those are set in mono and given the grid, while the product's own voice is sans. Structure is carried first by surface value and then by rule, with depth reserved for what genuinely floats. *(Amended 2026-08-04. This assumption previously named a **type specimen** and made monospace the display face; that direction shipped through Phase 4 and was rejected by the product owner on the built article. `design/design-brief.md` §3 carries the full reasoning and §7 decision 5 records the reversal.)*
- Claude is the design executor. Its deliverable is a documented, reviewable design handoff; implementation remains a later plan and task phase.

## Design Handoff Required

Claude MUST deliver:

1. A one-page visual-language summary with product personality, explicit anti-patterns, and light/dark palette roles.
2. A component inventory covering FR-006, with interaction states and accessibility notes.
3. Every current foundation screen in FR-008 implemented in the application, in both appearances at desktop and mobile widths. **The running application is the reviewable artifact** — see the 2026-08-03 amendment.
4. Representative desktop and mobile blueprints for future screens in FR-009, clearly labelled design-only, carried on the single styleguide page.
5. A responsive-layout, typography, spacing, iconography, empty-state, and status-semantics reference that another designer can follow without inventing visual rules.
6. A concise accessibility review covering contrast, visible focus, keyboard reachability, readable data density, and non-colour status cues in both appearances.
7. A handoff note identifying what is ready for implementation, what remains a future capability, and decisions requiring product-owner approval.

## Out of Scope

- Creating targets, scans, workers, findings, reports, or AI analysis.
- Inventing metrics, scan results, vulnerability counts, or sample claims that could be mistaken for real security evidence.
- Rebranding the product name, purchasing a logo, or producing marketing-site collateral.
- Changing functional behaviour: validation rules, authorization boundaries, request/response
  contracts, routing behaviour, or the meaning of any empty state. Restyling is presentation only.

  "Routing behaviour" means the paths themselves, the authenticated-route guard, and the
  redirects — none of which may change. It does **not** forbid composing the existing protected
  routes inside a layout element: FR-007 requires discoverable global navigation, the application
  has none today, and chrome that renders *around* an unchanged route is presentation. A change
  that alters which path renders which page, or who is allowed to reach it, is out of scope.

### Amended 2026-08-01 — implementation is in scope

This specification originally excluded *"implementing styles, changing application code"*, making
its whole deliverable a set of documents. The plan gate rejected that: Principle I requires each
specification to produce a working increment a user can exercise end to end, and a handoff nobody
can open in a browser is not one.

Two further facts settled it. The application currently has **no CSS at all** — no stylesheets, no
styling dependencies, no `className` usage — so every screen renders in the browser's default
user-agent styles. And Spec 003 adds target-management screens; a design that is documented but
unapplied would have those built unstyled too, then restyled later in bulk, which is precisely the
per-phase redesign FR-003 and SC-005 exist to prevent.

So the deliverable is the handoff **and** its application to the FR-008 screens. SC-006 already
described this outcome — *"existing account, project, and settings flows can be restyled without
changing their behaviour"* — it simply had no phase that produced it.

**FR-016**: The visual system MUST be applied to the FR-008 screens, changing presentation only.
The existing backend and frontend suites MUST remain green with no assertion weakened to
accommodate markup changes.

**FR-017**: Users MUST be able to choose light, dark, or system appearance, and the choice MUST
persist across reloads. It exists because FR-007 requires a discoverable appearance control, which
implies something to control. (This requirement originally described itself as "the one new
behaviour this specification adds"; the 2026-08-03 amendment adds a second, FR-018.)

### Amended 2026-08-03 — the visual direction is replaced, and the handoff is app-first

The first execution of this specification was abandoned at its foundational phase. The reason is
recorded here because it is the kind of failure that repeats if it is not named: the visual
direction was **derived from documents rather than chosen**. FR-004 named a palette, the token
layer implemented that palette faithfully, and the result was correct against every requirement
and still read as an unstyled application wearing a coat of paint. No requirement was violated;
there was simply never a design decision, only a set of constraints satisfied.

The replacement direction was produced through a structured derivation — seven visual worlds drawn
from the audience's own world, ordered by resonance, with the choice made against dealt
alternatives rather than by ranking. The outcome is the **specimen** world, recorded with its full
reasoning, its guardrails, and its resolved decisions in
[`design/design-brief.md`](./design/design-brief.md). FR-004 and the identity assumption above are
rewritten accordingly. Everything else this specification requires is unchanged: the requirements
were never the problem.

Two consequential changes follow.

**The deliverable is app-first.** The original handoff called for nine high-fidelity static screens
under `design/` *and* the same nine screens implemented in the application — every screen built
twice, with drift between them prevented only by discipline. The static copies are dropped. The
running application is the reviewable artifact, and the design handoff is carried by **one** static
styleguide page holding the token layer, the component inventory with every state, and the four
FR-009 design-only blueprints. This removes duplicated work and the drift risk with it; it removes
no requirement, since every FR-008 screen is still delivered in both appearances at both widths.

**FR-018**: Users MUST be able to choose the interface density, and the choice MUST persist across
reloads. It is the second new behaviour this specification adds. It exists because the confirmed
primary users work long sessions on small laptop screens against collections that run to hundreds
of rows, and because it is the product expression of the chosen direction's defining interaction —
one axis control recomposing the whole field live. Like FR-017 it is a client-only display
preference: never sent to the server, never audited.

Both preferences share one persistence mechanism and one application mechanism; neither may be
implemented by re-rendering React components in response to a stored value.

