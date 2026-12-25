# Feature Specification: Local AI tool gateway (gated MCP server)

**Feature Branch**: `007-local-mcp-gateway`

**Created**: 2026-12-24

**Status**: Draft

**Input**: User description: "Offer both an API path and an MCP path to the tool catalogue.
The MCP path lets a local AI client (e.g. Claude Desktop) drive the tools itself. It MUST
pass the same platform authorization gate as the API — HexStrike's stock MCP bridge does
not, so we expose our own MCP server in front of the existing gated dispatch, never the
stock bridge."

## Context & intent

Spec 006 integrated HexStrike as the execution backend behind the platform's **web/worker
API**: every tool dispatch resolves an authorization basis and passes the denylist + DNS
gate before any traffic leaves (constitution Principle II), and the free-form `/api/command`
path is permanently excluded.

The owner wants the catalogue reachable **two ways**, kept side by side:

- **API path (Spec 006, already built):** for people who use the hosted platform without
  running HexStrike themselves. Unchanged by this spec.
- **MCP path (this spec):** for people who want a local AI client such as Claude Desktop to
  select and run the tools itself.

The one hard constraint: HexStrike's **stock MCP bridge talks straight to the HexStrike
server and bypasses our authorization gate.** Wiring that bridge to a local AI would place
ungated offensive tooling one model-decision away from any target, which violates Principle
II. So this feature does **not** expose the stock bridge. Instead the platform ships **its
own MCP server** whose every tool, when called, runs through the *same* gated dispatch path
the API already uses. The model chooses *which* tool and *which* target; the platform's gate
remains the sole authority on whether that call is allowed to generate traffic.

"API vs MCP" is **not** "hosted vs local": the backend can run in either place in both
cases. MCP's distinction is that an AI client drives the tools, so the gate must sit between
the model and the backend.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A local AI runs gated recon through our MCP server (Priority: P1)

A practitioner points their local AI client (Claude Desktop, or any MCP client) at the
platform's MCP server, authenticated as themselves. They ask the AI to run reconnaissance
against a target their organization has authorized. The AI calls an MCP tool; the platform
resolves the target's authorization basis, checks the denylist and resolves DNS, dispatches
to the HexStrike backend, stores the observations attributed to the caller and the basis,
and returns them to the AI. Against a target with no valid basis, the call is refused with a
clear, model-readable reason and the refusal is audited — the AI cannot talk itself past the
gate.

**Why this priority**: This is the whole feature — an AI-driven path that is provably as
gated as the API. Without it there is no MCP mode; with it, the MVP is deliverable.

**Independent Test**: Connect an MCP client to the server with a test user's credential, call
the recon tool against (a) an authorized target — observations returned and stored, and (b)
an unauthorized/out-of-scope target — refused with a basis reason and an audit entry, no
traffic dispatched. Both assert against a transport double, never a live offensive host.

**Acceptance Scenarios**:

1. **Given** an MCP client authenticated as a user in org A and a target in org A with a
   valid basis, **When** the client calls the recon tool for that target, **Then** the gate
   passes, the backend is dispatched, observations are stored attributed to the user and the
   basis, and the tool returns them.
2. **Given** the same client and a target with no valid basis (none, expired, or revoked),
   **When** the client calls any traffic-generating tool for it, **Then** the call is refused
   with a basis reason, nothing is dispatched, and a refusal is written to the audit log.
3. **Given** a target on the reserved/critical-infrastructure denylist, **When** any tool is
   called for it with any basis, **Then** the call is refused regardless of basis.

---

### User Story 2 - The MCP session is bound to one user and tenant (Priority: P2)

Every MCP connection authenticates to exactly one user and organization. All tools operate
only within that tenant: a tool call that names a target or reads results belonging to
another organization behaves as if it does not exist (never a cross-tenant disclosure, and
never a `403` that confirms existence). The credential is revocable, and expiry ends the
session's authority the same way a web session's does.

**Why this priority**: The gate in US1 is only sound if the identity behind a call is
trustworthy and tenant-scoped. Without this, a leaked credential or a mis-scoped call is a
cross-tenant hole. It is P2 only because US1's gate logic can be built and tested against a
fixed identity first.

**Independent Test**: With a credential for org A, call a tool naming a target in org B →
not-found behavior, audited; list/read tools return only org-A data. Revoke/expire the
credential → subsequent calls are rejected as unauthenticated.

**Acceptance Scenarios**:

1. **Given** a credential for org A, **When** a tool names a target id that exists only in
   org B, **Then** the result is the same not-found outcome as for a nonexistent target.
2. **Given** a revoked or expired credential, **When** any tool is called, **Then** the call
   is rejected as unauthenticated and nothing is dispatched.

---

### User Story 3 - The MCP catalogue mirrors the API, minus the free-form path (Priority: P3)

The MCP server exposes the same named-tool capabilities the API offers — reconnaissance, the
web workflow with intelligence tool-selection, the Burp proxy bridge, and MSFVenom payload
generation — each as a typed MCP tool. It exposes **no** free-form command tool: there is no
MCP tool that can construct the excluded `/api/command` path, and the stock HexStrike MCP
bridge is not wired in. A model that asks for an arbitrary command is told that capability
does not exist.

**Why this priority**: Parity makes the MCP path genuinely useful, but the gate (US1) and
the tenancy binding (US2) are what make it safe; parity can grow tool by tool afterwards.

**Independent Test**: Enumerate the MCP server's advertised tools → the set equals the API's
gated capabilities, and contains no free-form/command tool. A contract test asserts the
`/api/command` path can never be constructed from any MCP tool, mirroring Spec 006's
`test_hexstrike_client_no_command.py`.

**Acceptance Scenarios**:

1. **Given** the running MCP server, **When** a client lists tools, **Then** every tool maps
   to a profile-allow-listed capability and none is a free-form command.
2. **Given** any MCP tool invocation, **When** the backend path is constructed, **Then** it
   is an allow-listed `/api/...` path and never the forbidden command path.

### Edge Cases

- The backend is unreachable → the tool returns a clear "backend unavailable" error to the
  AI, not a hang; the attempt is audited. (Mirrors the payload path's three-outcome mapping.)
- A basis expires mid-session between two tool calls → the next traffic-generating call is
  refused even though an earlier call in the same session passed.
- The model calls a tool with a malformed or out-of-scope target → a domain refusal
  (structured, model-readable), not a generic crash.
- Rate/intensity limits are hit → the tool is throttled by the platform, independent of any
  flags the model supplies.
- Two MCP clients for the same user run concurrently → each call is gated independently;
  tenant scoping and limits still hold.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The platform MUST provide its own MCP server that an external MCP client can
  connect to, exposing the tool catalogue as typed MCP tools.
- **FR-002**: Every traffic-generating MCP tool call MUST pass the same authorization gate as
  the API path — resolve the target's authorization basis, enforce the denylist regardless of
  basis, resolve DNS, and apply per-tenant/per-target rate and intensity limits — before any
  request reaches the HexStrike backend. The gate, not the model, is authoritative.
- **FR-003**: The platform MUST NOT wire HexStrike's stock MCP bridge, and MUST NOT expose any
  MCP tool that can invoke the free-form `/api/command` path. The exclusion MUST be asserted by
  a build-failing contract test.
- **FR-004**: Each MCP connection MUST authenticate to exactly one user and organization, and
  every tool MUST operate only within that organization; a cross-tenant reference MUST yield a
  not-found outcome, never a cross-tenant disclosure.
- **FR-005**: The MCP credential MUST be revocable and MUST expire; a revoked or expired
  credential MUST reject all tool calls as unauthenticated.
- **FR-006**: Every MCP tool dispatch, refusal, and backend failure MUST be written to the
  append-only audit log, attributable to the user, the tenant, and (on a dispatch) the
  authorization basis — the same attribution the API path records.
- **FR-007**: The MCP tools MUST reuse Spec 006's gated dispatch, eligibility resolution, result
  normalization, and audit code rather than re-implementing them, so the two paths cannot drift
  in what they allow.
- **FR-008**: Results returned to the MCP client MUST be the platform's normalized observations/
  artifacts (bounded, with provenance), not raw backend output.
- **FR-009**: When the backend is unreachable or a tool fails, the MCP tool MUST return a
  structured, model-readable error and audit the attempt, never hang or leak internals.
- **FR-010**: The MCP server MUST NOT log the HexStrike token, credentials, or raw tenant
  identifiers beyond what the existing structured logging allowlist permits.

### Constitution-Mandated Requirements *(state explicitly; mark N/A only with a reason)*

- **CR-Tenancy**: The MCP path creates and reads the same entities as the API — scans,
  observations, generated artifacts, audit entries — all RLS-scoped to the authenticating
  user's organization. No new tenant-scoped store is introduced; the MCP session carries the
  org context into the existing repositories.
- **CR-Authorization**: The MCP credential maps to a user and their role; each tool enforces the
  same role checks as its API twin. A tool call referencing another organization's target or
  results returns the not-found outcome (never `403`), and that attempt is audited. A revoked or
  expired credential is unauthenticated.
- **CR-Scanning**: Yes — the MCP path dispatches traffic to third-party targets. It is gated by
  exactly the same authorization basis (ownership verification or a scoped, evidenced, expiring
  grant — never an attestation alone) as the API, the reserved/critical-infrastructure denylist
  applies regardless of basis, and per-tenant/per-target rate and intensity limits are enforced
  at dispatch. This is the feature's central requirement (FR-002).
- **CR-Audit**: MCP dispatches, refusals, and backend failures emit the same audit actions as
  the API path (`scan.*`, tool outcomes, `payload.*`, refusals), plus an MCP session
  authentication event. Each dispatch is attributable to user, tenant, and basis.
- **CR-AI**: The AI here is the **client** (a local MCP client the user controls), not the
  platform's own Claude API usage, so the model never grounds a platform decision — on the
  contrary, the feature exists to ensure the model cannot authorize its own traffic; the gate
  decides, never the model. The platform makes no Claude API call on the server side for this
  feature. N/A for server-side grounding/severity.

### Key Entities

- **MCP credential**: A revocable, expiring secret bound to one user and organization that an
  MCP client presents to authenticate a session. Attributes: owning user, organization, issued-
  at, expiry, revoked state. Relationship: authenticates as an existing platform user; grants no
  authority the user does not already have.
- **MCP tool invocation**: One call from the client to a typed MCP tool. Not necessarily a new
  persisted entity — it maps onto the existing scan/observation/artifact/audit records — but it
  is the unit the gate evaluates and the audit log attributes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of traffic-generating MCP tool calls pass through the same gate as the API —
  demonstrated by a test matrix where every tool is exercised against a no-basis target and
  refused, with nothing dispatched.
- **SC-002**: There is no MCP tool, and no reachable code path from any MCP tool, that
  constructs the `/api/command` path — asserted by a build-failing contract test.
- **SC-003**: A cross-tenant target reference through MCP never discloses another org's
  existence or data — asserted by a tenancy test returning the not-found outcome.
- **SC-004**: The MCP and API paths share one gated-dispatch implementation — no second copy of
  the eligibility/denylist/dispatch logic exists (verified by the implementation reusing Spec
  006's modules, not duplicating them).
- **SC-005**: No live offensive host is contacted in any test; the MCP tests inject the same
  transport double as Spec 006 (Principle IV).

## Assumptions

- Spec 006 (PR #14) lands first: this feature stacks on its gated dispatch, eligibility,
  normalization, and audit code and does not re-implement them.
- The local AI client is a standard MCP client the user runs and trusts on their own machine;
  securing that machine is the user's responsibility. The platform's responsibility ends at the
  gate — it treats the client as an authenticated-but-untrusted caller.
- The MCP transport (stdio vs streamable-HTTP) and exact credential format are design decisions
  for `/speckit-plan`; this spec fixes only that a credential binds one user+org and that every
  tool is gated.
- The HexStrike backend image (separate work, PR #16) is available to run in either location;
  the catalogue breadth exposed over MCP equals whatever the API's profiles allow-list, so the
  two paths stay in lockstep.
- This feature does not merge or depend on merging PR #14 by itself; sequencing of merges is the
  owner's call.
