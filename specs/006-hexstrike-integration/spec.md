# Feature Specification: HexStrike Execution Backend

**Feature Branch**: `006-hexstrike-integration`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Replace the current Spec 006 (recon pipeline built from six isolated scanner adapters) with integration of HexStrike AI as the platform's reconnaissance and offensive-tooling execution backend, behind the Spec 003 authorization layer, network-isolated, with Burp Suite and Metasploit (MSFVenom) bridges. Defer arbitrary-command and autonomous binary-exploitation capabilities to a later, more heavily guarded phase."

## Overview

This specification replaces Phase 6 of the roadmap. The earlier Spec 006 proposed running
reconnaissance through six first-party scanner adapters (subfinder, httpx, dnsx, naabu, katana,
nuclei). This version instead adopts an external, actively maintained offensive-automation
platform — **HexStrike AI** (MIT-licensed) — as the execution backend, so the platform gains a
large catalog of reconnaissance and web-security tools plus intelligent tool selection without
re-implementing each tool adapter.

HexStrike is deployed **whole** as the backend service; the platform makes its **full tool
catalog** available (reconnaissance, web, network, cloud, and binary/exploitation tooling),
rather than a curated subset. The platform's existing scan orchestration (Spec 004) continues to
own the job lifecycle, queueing, retries, and status tracking. What changes is **where the work
runs**: instead of a worker invoking a tool directly, the worker calls the HexStrike execution
service, which runs the underlying tools on an isolated host.

HexStrike performs **no authorization of its own** and exposes an arbitrary-command capability.
Therefore the single most important property of this feature is that **the platform's
authorization layer (Spec 003) is the only gate in front of it**: every tool dispatch — whatever
the tool — passes the authorization basis, denylist, and rate-limit checks first.

There is exactly **one** HexStrike capability the platform does not expose: the free-form
**arbitrary-command** endpoint (and any fully-unattended autonomous mode that runs on top of it).
This is not a product preference — it is forced by the project constitution (Principle II), which
requires the reserved/critical-infrastructure **denylist to be enforced at every dispatch**. A
free-form shell command has no structured target the dispatch layer can denylist-check, so it is
the one path that could bypass the authorization model. Every *named tool* in HexStrike's catalog
takes a target the gate can evaluate and is therefore in scope; only the un-gateable free-form
command path is deferred, to a later phase that adds command inspection/target-extraction.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run reconnaissance on an authorized target through the execution backend (Priority: P1)

A security researcher has an authorized target (a basis recorded and in scope, per Spec 003).
They launch a reconnaissance scan. The platform runs the appropriate reconnaissance tools on the
isolated execution host, normalizes the results, and stores them as evidence and observations the
researcher can see, with the same observable lifecycle (queued → running → completed/failed) that
Spec 004 established.

**Why this priority**: This is the core value and the minimum viable product. Without it the
platform cannot produce reconnaissance data at all. It also exercises the full safety path
(eligibility gate → isolated execution → normalized results), so every later story builds on it.

**Independent Test**: Create an authorized target, launch a reconnaissance scan, and confirm that
observations (e.g. discovered subdomains, live hosts, resolved records) appear attributed to that
scan, and that an unauthorized target is refused before any traffic is dispatched.

**Acceptance Scenarios**:

1. **Given** a target with a valid, in-scope, unexpired authorization basis, **When** the user
   launches a reconnaissance scan, **Then** the scan runs, reconnaissance observations are stored
   and attributed to the scan, and the scan reaches a terminal `completed` state.
2. **Given** a target whose only basis is an attestation (no ownership proof and no grant),
   **When** the user attempts to launch a scan, **Then** the platform refuses it at dispatch and
   no request reaches the execution backend.
3. **Given** a target that falls within the reserved/critical-infrastructure denylist, **When**
   the user attempts to launch a scan, **Then** it is refused regardless of the recorded
   authorization basis.
4. **Given** the execution backend is unreachable, **When** a scan is launched, **Then** the
   scan fails or retries per the Spec 004 lifecycle and surfaces a clear status, without losing
   the job.

---

### User Story 2 - Run a web-vulnerability workflow with intelligent tool selection (Priority: P2)

For an authorized web target, the user launches a web-vulnerability assessment. The platform asks
the execution backend's intelligence layer which tools fit the target, runs that selected set,
and stores findings-grade observations (technologies, exposed endpoints, candidate issues) linked
to the scan.

**Why this priority**: This is the step up from passive reconnaissance to active web assessment
and is the main reason to adopt HexStrike over a fixed six-tool pipeline. It depends on P1's safe
execution path already working.

**Independent Test**: Launch a web-vulnerability workflow on an authorized web target and confirm
that the selected tool set is recorded, the tools run on the isolated host, and web observations
are stored and attributed; confirm that every selected tool passes the authorization gate and the
free-form command path is never used.

**Acceptance Scenarios**:

1. **Given** an authorized web target, **When** the user launches a web-vulnerability workflow,
   **Then** the platform records which tools were selected and runs each one through the gate.
2. **Given** the intelligence layer recommends running a step via the free-form command path,
   **When** the workflow runs, **Then** that step is refused and recorded, not silently executed.

---

### User Story 3 - Route web traffic through a Burp Suite bridge (Priority: P3)

For an authorized web assessment, the user can have the platform direct the execution backend's
web traffic through a Burp Suite proxy, so captured requests/responses are available for the
engagement.

**Why this priority**: It extends the web workflow with a widely used professional tool, but the
platform delivers value without it; it is an enhancement on top of P2.

**Independent Test**: Enable the Burp bridge for an authorized web scan and confirm that the
scan's web traffic is observed by the configured proxy and that disabling the bridge returns to
direct execution.

**Acceptance Scenarios**:

1. **Given** the Burp bridge is configured and enabled for an authorized web scan, **When** the
   scan runs, **Then** its web traffic traverses the configured proxy.
2. **Given** the Burp bridge is unavailable, **When** a scan that requested it runs, **Then** the
   platform surfaces a clear status and does not silently fall back in a way the user cannot see.

---

### User Story 4 - Generate a Metasploit (MSFVenom) payload for an authorized engagement (Priority: P3)

For an authorized engagement, the user requests a payload generated via MSFVenom with chosen
parameters (platform, format, options). The platform generates it on the isolated host and returns
it as a retained artifact of that engagement.

**Why this priority**: It begins the "offensive" half of the platform's ambition, but is a
self-contained generation step, not part of the core recon path, so it is lowest priority in v1.

**Independent Test**: Request a payload with valid parameters for an authorized engagement and
confirm an artifact is produced, retained, and attributed; confirm a request without a valid
engagement basis is refused.

**Acceptance Scenarios**:

1. **Given** an authorized engagement, **When** the user requests a payload with valid
   parameters, **Then** a payload artifact is generated and retained against that engagement.
2. **Given** no valid authorization basis for the engagement, **When** a payload is requested,
   **Then** the request is refused and nothing is generated.

---

### Edge Cases

- **Authorization expires mid-scan**: a basis expires or is revoked while a scan is running — the
  platform MUST stop dispatching further tool work for that target.
- **Denylisted host discovered during recon**: reconnaissance surfaces a new in-scope-looking host
  that falls on the denylist — follow-up work against it MUST be refused.
- **Execution backend partial failure**: one tool in a workflow fails while others succeed — the
  scan MUST record per-tool outcomes and still store the successful observations.
- **Backend returns a huge or malformed result**: results exceeding a size bound or failing
  normalization MUST be rejected or truncated safely, not stored raw and unbounded.
- **Rate limit reached**: per-tenant/per-target intensity caps are hit — the worker MUST throttle
  rather than let tool flags decide intensity.
- **Backend offers the free-form command path** (arbitrary shell): the platform MUST NOT call it,
  even if reachable, because its target cannot be denylist-checked.
- **Concurrent scans share one backend host**: two tenants' scans run on the same execution host —
  one tenant's results MUST NOT leak into the other's records.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The platform MUST execute its security tooling by calling the HexStrike execution
  service (deployed whole, with its full tool catalog available), rather than invoking tools
  directly, while the scan job lifecycle (queue, status, retry, cancel, history) remains owned by
  the existing scan engine (Spec 004).
- **FR-002**: The platform MUST verify, for every target, a valid, in-scope, unexpired
  authorization basis AND denylist clearance **before** any request is sent to the execution
  service. A target that is not scan-eligible MUST NOT produce any outbound request to the
  backend.
- **FR-003**: The execution service MUST be reachable only by the platform, on an isolated network
  path, and MUST NOT be exposed to the public internet.
- **FR-004**: The platform MUST NOT expose or call the execution service's free-form
  arbitrary-command endpoint, nor any fully-unattended autonomous mode built on it, in this phase,
  because a free-form command carries no structured target the dispatch gate can denylist-check.
- **FR-005**: Every HexStrike **named tool** (one that operates on a resolvable target the gate
  can evaluate) MUST be available to the platform. The only backend capability that MUST be
  unreachable is the free-form arbitrary-command path of FR-004. No per-tool allow-list otherwise
  restricts the catalog.
- **FR-006**: The platform MUST support a reconnaissance workflow (subdomain, host liveness, DNS,
  and related passive/active discovery) against an authorized target and store its results as
  observations attributed to the scan.
- **FR-007**: The platform MUST support a web-vulnerability workflow against an authorized web
  target, using the backend's intelligence tool-selection to choose among the catalog's tools, and
  MUST record which tools were selected and which actually ran.
- **FR-008**: The platform MUST normalize backend results into the platform's evidence and
  observation model, bounded in size, with provenance (which tool, which scan) retained.
- **FR-009**: The platform MUST provide a Burp Suite proxy bridge that, when enabled for an
  authorized web scan, routes the backend's web traffic through the configured proxy, and MUST
  surface a clear status when the bridge is requested but unavailable.
- **FR-010**: The platform MUST support generating a Metasploit MSFVenom payload for an authorized
  engagement with user-supplied parameters, retaining the result as an attributed artifact.
- **FR-011**: The platform MUST enforce per-tenant and per-target rate/intensity limits at the
  worker, independent of any tool flags, when driving the backend.
- **FR-012**: The platform MUST record per-tool outcomes within a workflow so that a partial
  failure stores successful observations and reports the failed tools, consistent with the
  retryable lifecycle.
- **FR-013**: The platform MUST stop dispatching further backend work for a target whose
  authorization basis expires or is revoked, including mid-scan.
- **FR-014**: Results and artifacts produced through the backend MUST be scoped to the owning
  organization and MUST NOT be readable across tenants, even when scans share an execution host.
- **FR-015**: Binary and exploitation tooling (e.g. angr, pwntools, ROP tooling, debuggers) are
  in scope as named tools, each gated like any other. The only capability the platform MUST NOT
  depend on is the deferred free-form arbitrary-command path (FR-004); its absence MUST NOT block
  any workflow.

### Constitution-Mandated Requirements *(state explicitly; mark N/A only with a reason)*

- **CR-Tenancy**: This feature creates scan observations, normalized evidence, selected-tool
  records, and generated artifacts (e.g. payloads). All are scoped to the owning organization via
  the existing tenancy model (RLS), keyed through the scan and target that produced them. No
  cross-organization read path is introduced, and shared execution hosts MUST NOT create one.
- **CR-Authorization**: Launching or cancelling a scan, enabling the Burp bridge, and requesting a
  payload are tenant-scoped actions available to the roles already permitted to manage scans on a
  target (per Spec 003/004). An unauthorized or cross-tenant request MUST be refused before any
  backend call, returning the platform's standard not-authorized behavior and emitting an audit
  event; it MUST NOT leak whether the target or scan exists in another tenant.
- **CR-Scanning**: Yes — this feature dispatches traffic (and offensive tooling) to third-party
  targets, and is the primary traffic-generating surface of the platform. It is gated by the Spec
  003 authorization basis (ownership verification or a scoped, evidenced, expiring grant; an
  attestation alone is NEVER sufficient), evaluated at the dispatch layer before any backend
  request. The reserved/critical-infrastructure denylist applies at dispatch regardless of basis
  and is not tenant-overridable. Per-tenant and per-target rate limits are enforced by the worker.
  The basis, its evidence, and the denylist decision travel with the scan record and the audit
  entry. HexStrike itself performs no authorization and MUST NOT be reachable except through this
  gate.
- **CR-Audit**: The feature emits audit events for: scan dispatch (with the authorization basis
  and denylist decision), refusal at the gate (and the reason class), enabling the Burp bridge,
  payload generation requests and their outcome, and expiry/revocation-triggered stops. Events are
  written to the existing append-only audit log.
- **CR-AI**: The backend's "intelligence" tool-selection is HexStrike's own heuristic layer, not
  the Claude API; this feature does not call the Claude API, so the model-grounding rules are N/A.
  Tool selection never overrides the authorization gate: a tool the intelligence layer picks still
  runs only if it is a named tool (not the free-form command path) and the target is eligible.
  (AI-assisted analysis of results remains Spec 008.)

### Key Entities *(include if feature involves data)*

- **Execution Backend Endpoint**: the isolated HexStrike service the platform calls — its network
  location and reachability policy; not tenant data.
- **Deferred-Capability Denylist**: the single backend capability the platform refuses — the
  free-form arbitrary-command path (and unattended autonomy on it). The full named-tool catalog is
  otherwise available.
- **Workflow Run**: a single execution of a reconnaissance or web workflow for a scan — which
  workflow, which tools were selected, which ran, per-tool outcome, timing.
- **Observation / Evidence**: normalized results (assets, hosts, DNS records, technologies,
  candidate findings) with provenance linking back to the workflow run and scan. Reuses the
  platform's result model (finalized in Spec 007).
- **Generated Artifact**: an output such as an MSFVenom payload, retained and attributed to the
  engagement and organization.
- **Bridge Configuration**: per-scan (or per-tenant) settings for the Burp proxy bridge: whether
  enabled and where to route.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of scans dispatched to the execution backend are preceded by a passing
  authorization-and-denylist check; zero backend requests are made for ineligible targets
  (verified by audit records across a test campaign).
- **SC-002**: A researcher can launch a reconnaissance scan on an authorized target and see
  attributed observations without any manual tool operation.
- **SC-003**: Every workflow run records which tools were selected and which ran; the free-form
  command path never executes, across all test runs.
- **SC-004**: The execution backend is not reachable from the public internet (verified from an
  external vantage), and the arbitrary-command capability is never invoked by the platform
  (verified by audit and by the absence of any such call path in integration tests).
- **SC-005**: A partial workflow failure still stores every successful observation and reports the
  failed tools; no job is lost on backend failure.
- **SC-006**: An authorization basis that expires or is revoked mid-scan stops further backend
  dispatch for that target within the platform's defined enforcement window.
- **SC-007**: No result or artifact produced by one organization's scan is readable by another,
  including when scans share an execution host.

## Assumptions

- The HexStrike execution service is deployed by the operator on an isolated host/network that
  only the platform's workers can reach; standing up and hardening that host is an operational
  prerequisite, and its detailed provisioning is addressed at the plan stage.
- The authorization, denylist, eligibility, and audit mechanisms from Specs 003–005 exist and are
  reused unchanged; this feature consumes them and does not redefine them.
- The scan job lifecycle, queue, retry, cancel, and history from Spec 004 are reused; this feature
  changes only how a job's work is executed.
- The full result/findings workspace (search, filtering, visualization) is Spec 007; this feature
  stores normalized observations and evidence but does not build that workspace.
- Claude-API-based analysis of results is Spec 008 and is out of scope here.
- HexStrike is used under its MIT license; the operator is responsible for the licenses and legal
  use of the underlying third-party tools it invokes.
- The full HexStrike tool catalog (including binary/exploitation tooling) is in scope; only the
  free-form arbitrary-command endpoint and fully-unattended autonomy built on it are deferred to a
  later phase that adds command inspection and target extraction. This single exclusion is forced
  by constitution Principle II (denylist enforced at every dispatch), not by product preference.
- "Replacing Phase 6" supersedes the earlier adapter-based Spec 006 approach; that earlier,
  unmerged work is not carried forward.
