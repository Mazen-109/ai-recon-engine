---
description: "Task list for Spec 006 — HexStrike Execution Backend"
---

# Tasks: HexStrike Execution Backend

**Input**: Design documents from `/specs/006-hexstrike-integration/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: REQUIRED and risk-tiered per Constitution Principle IV. Test-first (NON-NEGOTIABLE) for
the authorization gate, tenant scoping, and the `/api/command` non-exposure. CI tests against a
HexStrike **contract double** — never a live offensive host.

**Organization**: grouped by user story (US1 recon, US2 web, US3 Burp bridge, US4 MSFVenom).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: parallelizable (different files, no dependency on an incomplete task)
- Paths are repo-relative; web-app layout (`backend/src`, `backend/tests`).

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Add the HexStrike deployment under `deploy/hexstrike/` (compose service on an internal, ingress-less network attached only to the worker; non-root; CPU/memory/pids caps; healthcheck on `/health`).
- [X] T002 [P] Add worker settings in `backend/src/core/config.py`: `HEXSTRIKE_BASE_URL`, optional `HEXSTRIKE_TOKEN`, per-tool timeout, evidence byte cap, default profile intensity. Never logged.
- [X] T003 [P] Add a HexStrike **contract double** test fixture in `backend/tests/doubles/hexstrike_double.py` implementing only the called endpoints (health, intelligence, recon/web tools, payloads) with canned success/failure/timeout/oversized/malformed responses; it records every request for assertion.

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ No user-story work begins until this phase is complete.**

- [X] T004 Create the typed HexStrike client in `backend/src/services/scans/backends/hexstrike/client.py` (httpx): methods for health, intelligence select-tools/analyze-target, named-tool run, and payload generate. **No method may construct a call to `/api/command`.**
- [X] T005 [P] [TEST-FIRST] Contract test `backend/tests/contract/test_hexstrike_client_no_command.py`: asserts the client exposes no path reaching `/api/command` and rejects any attempt to pass a free-form command; fails the build otherwise.
- [X] T006 [P] Define scan **profiles** in `backend/src/services/scans/backends/hexstrike/profiles.py` (`recon`, `web`, `exploit`) mapping each to a fixed list of named-tool routes; `/api/command` appears in none. Include per-profile default intensity.
- [X] T007 Create the normalization layer `backend/src/services/scans/backends/hexstrike/normalize.py`: HexStrike responses → typed observation payloads + bounded evidence; oversized/malformed input rejected or truncated with a marker.
- [X] T008 [P] Add models + migration for `observations`, `evidence_blobs`, `generated_artifacts`, `bridge_configs` (per data-model.md): non-null `organization_id`, RLS policies, FKs. Add nullable `scans.profile` column. Files: `backend/src/models/{observation,evidence_blob,generated_artifact,bridge_config}.py` + Alembic migration.
- [X] T009 [P] [TEST-FIRST] Tenant-isolation integration test `backend/tests/integration/test_observation_rls.py`: one org cannot read another org's observations/evidence/artifacts/bridge configs, even for the same scan id.
- [X] T010 [P] Add repositories for the new models in `backend/src/repositories/` (org-scoped, mirroring existing repo patterns).

---

## Phase 3: User Story 1 — Gated reconnaissance (P1, MVP)

**Goal**: an authorized target runs a recon profile through the backend and stores attributed
observations; an ineligible target never reaches the backend.

**Independent test**: create an authorized target → `POST /scans profile=recon` → observations
appear; attestation-only/denylisted target → refused, zero backend calls.

- [X] T011 [US1] [TEST-FIRST] Integration test `backend/tests/integration/test_recon_gate.py`: ineligible target (attestation-only) and denylisted target produce **zero** requests to the HexStrike double and emit `scan.refused`.
- [X] T012 [US1] [TEST-FIRST] Integration test `backend/tests/integration/test_recon_happy_path.py`: authorized target → scan reaches `completed`, recon observations stored with provenance (scan_id, tool, basis), `scan.dispatched` audit carries basis + denylist decision.
- [X] T013 [US1] Wire the HexStrike step into `backend/src/services/scans/execution.py`: after `preflight(...) == Clear` and the guard, run the profile's recon tools via the client, within the existing lease/attempt loop; renew the lease while awaiting.
- [X] T014 [US1] Persist results: map normalized output into `observations`/`evidence_blobs` via the repositories, inside the step's transaction, attributed to the scan and basis.
- [X] T015 [US1] Record per-tool outcomes on the scan attempt; a partial failure stores successful observations and marks failed tools; backend error/timeout maps to `AttemptOutcome` so the Spec 004 retry/terminal lifecycle governs.
- [X] T016 [US1] Emit audit events `scan.dispatched`, `scan.refused`, `scan.expiry_stopped` from the step/gate path (append-only log).
- [X] T017 [US1] Enforce the per-target intensity cap + existing per-org concurrency in the worker before dispatch (not via tool flags). Add unit test `backend/tests/unit/test_intensity_cap.py`.
- [X] T018 [US1] Add `profile` to `POST /api/v1/scans` and `GET /api/v1/scans/{id}/observations` in `backend/src/api/v1/scans.py` + schemas; contract test `backend/tests/contract/test_scans_profile_and_observations.py` (schema, status, authz failure modes).
- [X] T019 [US1] [P] Unit test `backend/tests/unit/test_normalize_recon.py` for recon normalization (incl. oversized/malformed rejection).

**Checkpoint**: US1 is a shippable MVP — gated recon with stored, attributed results.

---

## Phase 4: User Story 2 — Web-vulnerability workflow with recorded tool selection (P2)

**Goal**: authorized web target runs the `web` profile using intelligence tool-selection over named
tools; selection and runs recorded.

- [X] T020 [US2] [TEST-FIRST] Integration test `backend/tests/integration/test_web_workflow.py`: authorized web target → selected tool set recorded, only named tools run, web observations stored; a selection naming the free-form command path is refused and recorded.
- [X] T021 [US2] Implement the `web` profile path in `execution.py`/`profiles.py`: call intelligence select-tools, intersect with the profile's named tools, run and record selected-vs-ran.
- [X] T022 [US2] [P] Web-observation normalization in `normalize.py` (technologies, endpoints, candidate web findings) + unit test `backend/tests/unit/test_normalize_web.py`.
- [X] T023 [US2] Extend the observations read endpoint/schema to surface web observation kinds (still minimal; full workspace is Spec 007).

**Checkpoint**: US2 adds active web assessment on US1's gated path.

---

## Phase 5: User Story 3 — Burp Suite bridge (P3)

**Goal**: route an authorized web scan's traffic through a configured Burp proxy; clear status when
unavailable.

- [X] T024 [US3] [TEST-FIRST] Integration test `backend/tests/integration/test_burp_bridge.py`: enabled bridge → the double receives the proxy param; unreachable proxy → scan surfaces a clear status, no silent direct run.
- [X] T025 [US3] Implement `PUT /api/v1/scans/{id}/bridge` (+ tenant-default variant) in `backend/src/api/v1/scans.py` with `bridge_config` persistence + `bridge.configured` audit; contract test `backend/tests/contract/test_bridge_config.py`.
- [X] T026 [US3] Pass the enabled bridge's `upstream_endpoint` into the client's proxy-aware calls; detect an unreachable proxy and set a clear scan status.

**Checkpoint**: US3 adds proxy routing to the web path.

---

## Phase 6: User Story 4 — MSFVenom payload generation (P3)

**Goal**: generate a payload for an authorized engagement; refuse without a valid basis.

- [X] T027 [US4] [TEST-FIRST] Integration test `backend/tests/integration/test_payload_generation.py`: authorized engagement → artifact generated, retained, attributed; no valid basis → refused with `payload.failed`, nothing generated.
- [X] T028 [US4] Implement `POST /api/v1/payloads`, `GET /api/v1/payloads`, `GET /api/v1/payloads/{id}` + org-scoped download in `backend/src/api/v1/payloads.py` + schemas; basis check at request time; audit `payload.requested|generated|failed`. Contract test `backend/tests/contract/test_payloads_api.py`.
- [X] T029 [US4] Wire the client's payload-generate call + `generated_artifacts` persistence; bound artifact size.

**Checkpoint**: US4 adds the first gated offensive-artifact path.

---

## Phase 7: Polish & Cross-Cutting

- [X] T030 [P] Per-tool duration/outcome metrics + structured logs (correlation_id, org, scan, tool), no secrets, shipped with the feature.
- [X] T031 [P] Update `docs/operations.md`: HexStrike backend deploy/isolation, config keys, the `/api/command` exclusion and why, and the operator isolation check from quickstart.
- [X] T032 [P] Frontend: minimal observations list + a bridge toggle in `frontend/src` (full workspace deferred to Spec 007); Vitest coverage for the new components.
- [X] T033 Run the quickstart scenarios end-to-end against the contract double; confirm coverage ≥80% on `src/` and the `/api/command` non-exposure assertion is green.
- [X] T034 [P] PROJECT-LOG.md entry recording the HexStrike-backend decision and the single `/api/command` deferral.

---

## Dependencies & order

- Phase 1 → Phase 2 → Phases 3–6 (US1 first; US2 depends on US1's step; US3 depends on US2; US4 is
  independent of US2/US3 but needs Phase 2). Phase 7 last.
- **Test-first gates**: T005 before T004 use in profiles; T009 before T010 use; T011/T012 before
  T013–T016; T020 before T021; T024 before T025–T026; T027 before T028–T029.

## Parallel opportunities

- Setup: T002, T003 in parallel after T001.
- Foundational: T005, T006, T008, T009, T010 are largely parallel once T004 exists.
- Within US1: T019 parallel to endpoint work; normalization unit tests parallel to persistence.

## MVP scope

**User Story 1 (Phase 3)** — gated reconnaissance through the isolated HexStrike backend with
stored, attributed observations — is the shippable MVP. US2–US4 layer on it.

## Format validation

All tasks use `- [ ] Tnnn [P?] [US?] description + path`; setup/foundational/polish carry no story
label; user-story tasks carry US1–US4; every task names a file path.
