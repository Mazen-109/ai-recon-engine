# Quickstart — Reviewing and Validating the UI Design Foundation

**Rewritten 2026-08-03** for the app-first deliverable (research.md R5). **Amended 2026-08-04** for
the direction reversal — the checks in scenarios 1 and 11 were written against the specimen
direction and would have failed the interface for doing the right thing
([design/design-brief.md](./design/design-brief.md) §3, §7 decision 5).

There is no static prototype to open. The running application **is** the design, and the dev-only
styleguide route is where the system is inspected as a system.

## Prerequisites

```bash
cd frontend && npm install     # no new packages — this should be a no-op
```
```bash
cd frontend && npm run dev     # http://localhost:5173
```

The backend is only needed for the signed-in screens:

```bash
docker compose up -d
```
```bash
cd backend && .venv/Scripts/python.exe -m alembic upgrade head
```
```bash
cd backend && .venv/Scripts/python.exe -m uvicorn src.main:app --port 8000
```

## Where things are

| What | Where |
|---|---|
| Every pattern, every state, both appearances, both densities | `http://localhost:5173/_styleguide` |
| The four design-only future blueprints | the same route, under its **Design-only** heading |
| The nine current screens | the application itself |
| The direction they are all judged against | [`design/design-brief.md`](./design/design-brief.md) |

The styleguide route mounts only under `import.meta.env.DEV`. If it 404s in a production build,
that is correct behaviour, not a defect.

---

## Definition of Done

Every scenario below passes, **and** the two gates that cannot be self-certified are scheduled: the
Phase C accent decision (yours) and the SC-001 five-user review.

### 1 — The identity is present, and is not the category default

Open any signed-in screen at desktop width.

- [ ] No gradients, no glass anywhere. Rounding is small and identical wherever it appears; the only
      shadow on screen is the delete dialog's *(amended 2026-08-04 — rounding and elevation are no
      longer banned, they come from the scale; see design-brief.md §7 decision 5)*.
- [ ] Panels group by **surface value first**. Where a hairline is drawn, nothing else was marking
      that edge.
- [ ] Exactly one anchor element per screen. Not one per section.
- [ ] Prose is set in sans; only values with no word boundaries — domains, addresses, hashes, CIDR
      ranges — are mono.
- [ ] The accent appears on the primary action, the active navigation state, and the current-tenant
      marker — **and nowhere else**. The tenant marker is the heavy leading rule on the Readout
      strip's organization item (T051).
- [ ] Greyscale the window and the tenant is still the marked item: the leading rule is the only
      heavy edge in the strip, and the organization value is still the brightest thing in it.
- [ ] With the content covered, the layout is still recognisably this product rather than a generic
      admin console.

### 2 — It is not a terminal

- [ ] No prompt characters (`$`, `>`, `~`) used as decoration.
- [ ] No blinking cursor, no typewriter/`steps()` reveal, no scanlines, no glow.
- [ ] No phosphor green or amber as an accent.
- [ ] A stranger shown a screenshot would say "instrument" or "professional tool" — not "hacker
      console", and not "AI product".

### 3 — Both appearances are peers

- [ ] Compare the same screen in light and dark. Neither is the other with its lightness flipped.
- [ ] Hierarchy, status meaning, action prominence, and focus visibility survive both.
- [ ] Choose dark, reload → it stays dark, **with no white flash**.
- [ ] Choose light on a dark-mode OS, reload → it stays light. *(This is the direction usually
      missed.)*
- [ ] Set `system`, change the OS appearance → it tracks live, without a reload.
- [ ] `localStorage.setItem('recon.appearance', 'banana')`, reload → falls back to `system` and does
      not throw.

### 4 — Both densities are real

- [ ] Toggle density. Row height, padding, and label size all respond; the page does not re-mount.
- [ ] In compact, nothing overlaps, nothing clips, and every focus ring is still fully visible.
- [ ] Choose compact, reload → it persists, applied before first paint.
- [ ] `localStorage.setItem('recon.density', 'banana')`, reload → falls back to `comfortable`.
- [ ] Corrupt **one** key only → the other preference still applies. One bad key never blanks the
      interface.
- [ ] Changing either preference does not move keyboard focus.

### 5 — Status survives the screenshot

On the styleguide's status section:

- [ ] Every status has a glyph **and** a text label. No exceptions.
- [ ] Screenshot it and convert to greyscale — every state is still distinguishable.
- [ ] `--status-unavailable` does not read as a severity. It reads as "not built yet".

### 6 — Empty is not unavailable

The single most consequential rule in `contracts/component-states.md`.

- [ ] On the dashboard, the first-run empty state and an unavailable capability are **visibly
      different treatments**, not the same box with different words.
- [ ] No unavailable panel shows a zero, a count, or any language implying something was checked.
- [ ] `npm test -- dashboard` stays green — it asserts exactly this in code.

### 7 — Contrast is computed, not claimed

```bash
cd frontend && npm test -- contrast
```

- [ ] Passes for every declared pair, in both appearances.
- [ ] Deliberately break one token value → it **fails, naming the token**. A gate that cannot fail
      is not a gate.
- [ ] Deliberately delete one dark value → it fails, naming the one-sided token.

### 8 — Long and hostile values

At 320px, 375px, and 640px width:

- [ ] A 253-character FQDN, a full IPv6 address, a `/16` CIDR, and a 64-character hash each wrap or
      truncate **visibly**. Nothing is silently clipped.
- [ ] No primary flow scrolls horizontally.
- [ ] Tables have become value cards, with headers still associated to values and the FR-010
      field priority intact.
- [ ] A 1-character project name and a 60-character organization name both render without breaking
      the readout strip.

### 9 — The font degrades

- [ ] Block `/fonts/*` in DevTools and reload. The interface stays usable and correctly laid out.
- [ ] No state, status, or hierarchy level becomes indistinguishable from another.
- [ ] Layout shift on a normal load is not perceptible.

### 10 — Nothing was weakened to make it pass

```bash
cd frontend && npm run test:coverage
```
```bash
cd backend && .venv/Scripts/python.exe -m pytest --cov=src --cov-fail-under=80
```

- [ ] Both suites green at or above the Phase A re-measured baseline. Coverage on `src/` holds.
- [ ] Review `git diff -- frontend/tests/` **separately** from the styling diff.
- [ ] Every test change is justified by an element genuinely moving. No skipped test, no loosened
      matcher, no deleted assertion. A page whose queries still match should have zero test edits —
      that is the expected outcome for most pages.

### 11 — The direction survived implementation

```bash
cd frontend && npm run check:direction
```
```bash
cd frontend && grep -rEn "#[0-9a-fA-F]{3,8}|rgb\(|hsl\(|oklch\(" src --include=*.module.css
```

- [ ] The first exits 0 against all seven rules. The second returns nothing.
- [ ] Every `border-radius` and `box-shadow` in `src/` reads a token — the check enforces it, so
      this is a spot-read rather than a search *(amended 2026-08-04: this step used to grep for
      those two properties and expect the pill token alone; both are permitted now, through their
      tokens only)*.
- [ ] `frontend/package.json` is unchanged — zero new dependencies.
- [ ] Token layer under 10 KB uncompressed; font file at or under 100 KB.
- [ ] No runtime style computation: switching appearance or density triggers no React re-render.

### 12 — A second designer can extend it

Using only `contracts/design-tokens.md`, `contracts/component-states.md`,
`design/component-inventory.md`, and the styleguide route, sketch a target-list screen and a
finding-detail screen.

- [ ] No unresolved question about palette, typography, spacing, navigation, component state, or
      responsive behaviour arises.
- [ ] Any question that *cannot* be answered from those four sources is a defect in the handoff, and
      is recorded before Spec 003 begins.

### 13 — The blueprints claim nothing

- [ ] Each of the four is labelled **design-only in the rendered page**, not merely in a heading.
- [ ] No vulnerability counts, CVE identifiers, severity totals, or scan results appear anywhere.
- [ ] Sample scope is recognisably placeholder (`example.com`, RFC 5737 addresses).
- [ ] The targets blueprint shows **where** the authorization attestation and ownership-verification
      steps will live (CR-Scanning).
- [ ] Every signed-in blueprint shows organization and project in the same fixed position
      (CR-Tenancy).

---

## The two gates you cannot self-certify

**The accent decision (Phase C).** ✅ Closed 2026-08-03 — ⚠️ **reopened 2026-08-04.** The styleguide
rendered the candidate accents against the real grounds, at the real component scales, with computed
contrast beside each, and the product owner chose **deep indigo** over the working violet-indigo
(research.md R11). The retune then superseded indigo with **blue**, because indigo measured 3.43:1
in the leading appearance against 8.71:1 in the secondary one — but that choice was made from
computed ratios rather than from the screen. **It needs the on-screen confirmation indigo got, in
both appearances, as part of this walkthrough.** The styleguide still renders the candidates.

**The signed-in screens after T052 (2026-08-04).** The surface-over-line pass was run against the
rendered app, but only against what a signed-out session can reach: the styleguide and the four
signed-out screens. The **masthead** (its rule became `--shadow-md`) and the **counts readout**
(its box became a raised ground) were verified from the token math and a harness, never on the real
pages — the access token lives in module memory by design, so no session can be borrowed from the
console. **Look at both, in both appearances, with a real session**, and specifically at the
masthead with rows scrolling underneath it, which is the case the shadow was chosen for.

**SC-001 — the five-user review.** Present the signed-out and signed-in screens to five intended
users. At least four must identify a professional security/SaaS workspace, and **none** may describe
an AI assistant, chatbot, or terminal-themed tool. This is the one criterion no test in this
repository can stand in for — and it is the criterion the first execution would have failed.
