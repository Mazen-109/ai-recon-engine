# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two confirmed primary users, both offensive-security practitioners working *outward* at
infrastructure they have been authorized to test:

- **The security consultant / penetration tester.** Works across many client organizations at
  once. Switching client context is a constant, high-frequency act, not an occasional one, and
  mixing two clients' data is the failure that ends an engagement. Their output is evidence
  someone else reads — a client report, a ticket, a screenshot pasted into an email thread.
- **The bug bounty hunter.** Solo, high-volume, self-directed. Works many targets in one sitting,
  triages fast, and abandons dead ends quickly. Speed of scanning a list and density of
  information per screen matter more than comfort or ceremony.

Both work long sessions, often at night, often on a laptop rather than a large monitor. Both are
technical enough to read raw values — domains, IP ranges, ports, response codes — and expect the
interface to show them rather than summarize them away.

## Product Purpose

AI Recon Engine is a reconnaissance and attack-surface management platform. A user registers
targets they are authorized to test, dispatches reconnaissance scans against them, and works
through the resulting assets and findings — with AI analysis grounded in evidence the system
actually persisted.

Success is that a practitioner can go from "here is a scope" to "here is defensible, exportable
evidence about that scope" without leaving the product, and without ever being unsure which
client's data they are looking at.

## Positioning

Two claims a neighboring recon tool could not truthfully copy:

- **Authorization is enforced in code, not policy.** Target authorization attestation, ownership
  verification, a reserved-range denylist, and rate limits are constitutional requirements on
  every scan path (Constitution, Principle II — NON-NEGOTIABLE). Scanning something you have not
  attested to is not discouraged; it is unreachable.
- **AI that cites its evidence.** AI output must reference persisted evidence and may never
  solely decide a finding's severity, status, or existence (Principle VII). The AI is an analyst
  over recorded facts, not an oracle producing claims.

## Operating Context

- Long working sessions against operational data, frequently in a dark room.
- Constant switching between client organizations (consultant) or between unrelated targets
  (hunter). The current organization and project must be unambiguous at all times — the
  constitution makes tenant isolation a hard boundary (Principle III), and the interface must not
  be the place that boundary blurs.
- Evidence leaves the product: screenshots into tickets, values copied into reports, tables read
  by a client who has never seen this UI. Anything meaningful must survive greyscale, a paste
  into a document, and a reader with no product context.
- Values are long and unfriendly: fully-qualified domains, IPv6 addresses, CIDR ranges, hashes,
  timestamps. Layouts meet them at mobile widths, not just desktop.

## Capabilities and Constraints

**Exists today (Spec 001):** registration, email confirmation, sign-in, password reset,
dashboard, projects, settings, active sessions, security activity. Organizations are the tenant
boundary. Nine screens total.

**Does not exist yet, and must never be implied to exist:** targets (Spec 003), scan engine
(004), multi-factor authentication (005), recon pipeline (006), results engine (007), AI analysis
(008), reporting (009), continuous monitoring (010), team collaboration (011), integrations (012),
enterprise features (013), plugin marketplace (014).

**Technical constraints:**

- React 18.3.1 + TypeScript strict, React Router 7, Vite 6. FastAPI + PostgreSQL (row-level
  security) + Redis on the backend.
- Zero new runtime or build dependencies in the design phase — CSS custom properties and CSS
  Modules are native to the existing toolchain.
- Presentation work may not change validation rules, authorization boundaries, routing
  behaviour, request/response contracts, or the meaning of any empty state.
- Existing test suites (frontend and backend) must stay green with no assertion weakened.

**Terminology:** organization (the tenant), project (a scope of work inside an organization),
target (a domain / IP / CIDR — future), scan, finding, asset, evidence, attestation.

## Brand Commitments

- Product name: **AI Recon Engine**. No rebrand, no purchased logo, no marketing-site collateral.
- Binding anti-patterns, confirmed by the user across two specifications: no AI-assistant,
  chatbot, generative-art, neon-hacker, terminal-emulator, or cryptocurrency-dashboard motifs.
  The product contains AI; it must not *look* like an AI product. This is a durable commitment,
  not a style preference — it exists because the user's clients must read this interface as
  professional security tooling.
- Colour may never be the sole carrier of meaning for security, scan, warning, or destructive
  state.

## Evidence on Hand

**None.** The product has never run a scan. There are no findings, no vulnerability counts, no
CVE identifiers, no severity totals, no customers, no testimonials, no benchmarks.

Design work must not fabricate any of these. Sample content in prototypes must be recognisable as
placeholder scope (`example.com`, RFC 5737 documentation addresses) and must never render as real
security evidence. An unbuilt capability must never present a zero count, because a zero reads as
"we checked and found nothing".

## Product Principles

1. **Authorization is visible, not assumed.** Wherever a scan can be dispatched, the attestation
   and ownership-verification steps have a designed place in the flow.
2. **Tenant context is never ambiguous.** The current organization and project occupy a fixed,
   always-present location. A consultant must never have to look for which client they are in.
3. **Evidence outranks decoration.** On data screens, source, asset/target, status, time, and
   next action come first. No chart or metric card displaces them.
4. **Honest absence.** Empty, unavailable, restricted, and failed are four different conditions
   and must look like four different conditions. Nothing implies a check that did not happen.
5. **Meaning survives the screenshot.** Every state readable in greyscale, in print, and by
   someone who has never used the product.

## Accessibility & Inclusion

WCAG 2.1 AA is the working standard. Contrast is computed and tested rather than eyeballed; focus
is always visible and never removed without replacement; every colour-coded state carries a glyph
or text label. Both light and dark appearances are held to the same floor — dark is not a relaxed
tier. Layouts allow for localized labels longer than their English equivalents.
