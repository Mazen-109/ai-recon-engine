# Quickstart — Validating the UI Design Foundation

How to review the handoff and verify the implementation. Scenarios map to the spec's success
criteria; each states what to run and what counts as a pass.

## Prerequisites

```bash
docker compose up -d
```
```bash
cd backend && .venv/Scripts/python.exe -m alembic upgrade head
```
```bash
cd backend && .venv/Scripts/python.exe -m uvicorn src.main:app --port 8000
```
```bash
cd frontend && npm run dev
```

> `make` is **not** installed on the Windows development machine — the `Makefile` targets will
> fail. Use the commands above. See `PROJECT-LOG.md` for the full verified gate list.

---

## Phase A — reviewing the design (no build required)

The prototype is static files. Open it directly; no server, no bundler.

```bash
start specs/002-ui-design-foundation/design/index.html
```

### Scenario 1 — Identity and anti-patterns (SC-001, FR-001, FR-002)

Open the contact sheet and read `visual-language.md`.

**Pass**: reads as a professional security/SaaS workspace. **No** AI-assistant, chatbot, sparkle,
robot, neon-hacker, terminal, or crypto-dashboard motif appears anywhere.

> SC-001 asks for five intended users, ≥80% identifying a professional security workspace and none
> saying "AI assistant". That is a real user test and cannot be self-certified — this scenario
> confirms the design is *ready to put in front of them*.

### Scenario 2 — Light and dark as peers (SC-003, FR-003)

On any screen, toggle appearance.

**Pass**: hierarchy, status meaning, and action prominence survive the switch. Destructive still
reads destructive; verified still reads verified. Neither appearance looks like an automatic
inversion of the other.

### Scenario 3 — Responsive (FR-012, SC-003)

Narrow the window through 1024px and 640px on the dashboard and projects screens.

**Pass**: no horizontal **page** scrolling at any width ≥320px. Tables become stacked cards below
the tablet breakpoint. Long domains and project names wrap or truncate visibly — never overflow.

> A table scrolling horizontally *inside its own container* is fine. The page must not.

### Scenario 4 — Empty vs unavailable (FR-011)

Compare the dashboard's projects panel (empty) with its scans panel (unavailable).

**Pass**: visibly different treatments. The unavailable panel shows **no zero and no count**, and
says when the capability arrives. Nothing implies a scan ran.

### Scenario 5 — Design-only blueprints are labelled (FR-009)

Open `20-targets.html` through `23-reports.html`.

**Pass**: each is labelled design-only **in the rendered page**, not just the filename. No
vulnerability counts, CVE identifiers, severity totals, or scan results appear anywhere. The
targets blueprint shows where authorization attestation and ownership verification will live.

---

## Phase B — token layer and contrast

```bash
cd frontend && npx vitest run tests/contrast.test.ts
```

### Scenario 6 — Every declared pair meets WCAG AA (SC-004, FR-005)

**Pass**: all pairs ≥4.5:1 for body text, ≥3:1 for large text and boundaries, **in both
appearances**. A one-sided token (defined in light but not dark) fails by name.

### Scenario 7 — The handoff cannot drift

```bash
cd frontend && npx vitest run tests/contrast.test.ts -t "tokens match"
```

**Pass**: `design/tokens.css` and `frontend/src/styles/tokens.css` are byte-identical. Editing
either alone fails — which is the point.

### Scenario 8 — Appearance persists and does not flash (FR-017)

Choose dark, reload. Choose light on a dark-mode OS, reload. Set `system`, then change the OS
appearance.

**Pass**: the choice survives reload with **no white flash** before paint. Explicit light wins over
a dark OS. `system` tracks the OS live; `light`/`dark` do not. A corrupted `localStorage` value
falls back to `system` without throwing.

---

## Phase C — restyle verification

### Scenario 9 — Behaviour is unchanged (SC-006, FR-016)

```bash
cd frontend && npm run test:coverage
```
```bash
cd backend && .venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80
```

**Pass**: 194 frontend and 603 backend tests green.

**And — the condition that actually matters:**

```bash
git diff --stat -- frontend/tests/
```

**Pass**: any test change is justified by an element genuinely moving. **No assertion weakened, no
test skipped, no expectation loosened to accommodate markup.** A presentation-only phase that
edits assertions is not presentation-only. Review this diff separately from the styling diff.

### Scenario 10 — Accessibility (SC-004, FR-014)

```bash
cd frontend && npx vitest run tests/a11y.test.tsx
```

**Pass**: axe reports zero violations on every screen. Focus is visible on every interactive
element in both appearances. Sign-in remains fully keyboard-traversable in visual order. The
delete-confirmation button stays out of the tab order until the typed name matches. Errors remain
announced via `role="alert"`.

### Scenario 11 — Live walkthrough

With both servers running, visit `/sign-in`, `/register`, `/reset-password`, `/`, `/projects`,
`/settings`, `/settings/sessions` — in both appearances, at desktop and mobile widths.

**Pass**: every screen is styled, consistent, and matches its blueprint. No unstyled flash, no
default-browser control. Registration still delivers to Mailpit at http://localhost:8025 — the
restyle changes nothing about the flow.

### Scenario 12 — Extensibility (SC-005)

Using only `contracts/design-tokens.md` and `contracts/component-states.md`, sketch a target-list
screen.

**Pass**: no unresolved question about palette, type, spacing, navigation, component state, or
responsive behaviour. Any question you cannot answer from the contracts is a defect in the handoff,
not in the sketch — record it before Spec 003 starts.

---

## Definition of Done

- [ ] All twelve scenarios pass
- [ ] SC-001 user test run with five intended users; ≥80% identify a professional security/SaaS workspace, none say AI assistant
- [ ] Nine FR-008 screens implemented; four FR-009 blueprints design-only and labelled
- [ ] Contrast test green in both appearances; no one-sided token
- [ ] 194 frontend + 603 backend tests green with **no assertion weakened**
- [ ] `tokens.css` byte-identical between spec and app
- [ ] Zero new runtime or build dependencies
- [ ] Product-owner approval on the mineral hues (handoff item 7)
