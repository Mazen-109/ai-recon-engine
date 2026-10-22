# Tasks: Target Management

**Input**: Design documents from `/specs/003-target-management/`

**Prerequisites**: [plan.md](./plan.md) (required), [spec.md](./spec.md) (7 user stories, 46 FRs),
[research.md](./research.md) (R1–R10), [data-model.md](./data-model.md) (8 tables),
[contracts/](./contracts/) (openapi.yaml · eligibility.md · component-states.md),
[quickstart.md](./quickstart.md)

**Constitution**: **v1.1.0**, amended 2026-08-07 by ruling D4. Principle II now requires an
*authorization basis* — ownership verification **or** a scoped, evidenced, expiring grant — and
states that an attestation is **never** a basis. That amendment is the reason FR-038 to FR-046 and
Phase 6 exist.

**Tests**: Required and risk-tiered per Constitution Principle IV.

- **Test-first (NON-NEGOTIABLE)** — authentication, authorization, tenant scoping, and the
  **authorization-basis path** (attestation, ownership verification, **and grants**, per v1.1.0).
  Every such test task below is marked ⚠️ and **MUST be written and observed failing before** its
  implementation task.
- **Required before merge** — a contract test per endpoint (23 operations in `openapi.yaml`, 20 of
  them id-addressed); an integration test per tenant-isolation boundary; a state test per
  target-status transition.
- **Required where logic is non-trivial** — the validation core is pure functions with no I/O and is
  the cheapest place in this feature to be exhaustive. It is written test-first by choice, not by
  mandate: a validation rule with no failing test is indistinguishable from a comment.
- **No test touches a real third-party host.** DNS and HTTP are faked throughout Phase 5.
- CI enforces ≥80% line coverage on `src/`.

**Three tests exist because measurement contradicted the obvious code** (research R2, R3, R9). They
are called out where they appear; do not simplify them away.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to
- ⚠️: Test-first and NON-NEGOTIABLE — must fail before its implementation task

## Path Conventions

Web app layout per plan.md: `backend/src/`, `backend/tests/`, `frontend/src/`, `frontend/tests/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Dependencies, configuration, and a measured baseline

- [X] T001 Add `idna`, a bundled Public Suffix List package, and `dnspython` to `backend/pyproject.toml` and refresh the lockfile; confirm `pip-audit` stays clean
- [X] T002 [P] Add target policy settings to `backend/src/core/config.py`: IPv4 range address cap (default 1024), IPv6 minimum prefix (default /32), verification validity (default 90 days), verification rate limits, and the attestation statement text + version
- [X] T003 [P] Vendor and pin the Public Suffix List snapshot under `backend/src/services/targets/data/`, with a header recording its date and the refresh procedure — no runtime fetch (research R1)
- [X] T004 [P] Add target and grant factories to `backend/tests/conftest.py`, using **globally routable** values for happy paths (research R9 — documentation ranges are refusal fixtures, never happy-path ones)
- [X] T005 Record the pre-change baseline — backend test count, frontend test count, and both coverage figures — into `PROJECT-LOG.md`, so the Phase 10 delta is measured against a number rather than a memory

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The validation core, the schema, and the resolver skeleton. **No user story can begin until this phase completes.**

**⚠️ CRITICAL**: Plan Phase A (validation) precedes Phase B (schema) deliberately — writing the rules after the schema would mean discovering a normalization decision (R1: which IDN form is stored) after a column already holds the other one.

### Validation core — tests first

- [X] T006 [P] Unit tests for domain normalization in `backend/tests/unit/test_target_validation.py`: A-label output, lowercasing, trailing-dot strip, IDN round-trip (`münchen-fixture.com` ≡ `xn--mnchen-fixture-gsb.com` — **a registrable domain, per ruling D6; the old `münchen.example` is refused by the very list on the end of this line**), single-label refusal, public-suffix refusal, reserved-use names (`.local`, `.internal`, `.test`, `.example`, `.invalid`)
- [X] T007 [P] Unit tests for address classification in `backend/tests/unit/test_target_validation.py`: **must include `100.64.0.1` (CGNAT — `is_private` is False) and `224.0.0.1` / `ff02::1` (multicast — `is_global` is True)**. These two defeat each single-flag shortcut and are the reason the gate is `is_global AND NOT is_multicast` plus a category table (research R2)
- [X] T008 [P] Unit tests for range validation in `backend/tests/unit/test_target_validation.py`: **must include `203.0.112.0/23`, which reports `is_global=True` and `is_private=False` yet contains all of TEST-NET-3** — the partial-overlap case FR-005 names and the one network flags silently pass (research R3). Also the IPv4 size cap, the documentation ranges as refusals (R9), and IPv6 capped by prefix rather than address count (R8)
- [X] T009 [P] Unit tests for input sanitising in `backend/tests/unit/test_target_validation.py`: scheme, port, path, credentials, and query string are stripped to the host or refused with `value_carries_scheme_or_path`, never stored raw (FR-008)
- [X] T010 Implement `backend/src/services/targets/denylist.py`: an ordered `(network, category, message)` table with the stdlib flags as backstop, exposing both a verdict and the specific category. Pure — no database, no network, so Spec 004's worker can import it directly at dispatch
- [X] T011 Implement domain normalization in `backend/src/services/targets/validation.py` using `idna` UTS-46 (not the stdlib IDNA2003 codec) and the pinned PSL (FR-003, research R1)
- [X] T011a Implement input sanitising in `backend/src/services/targets/validation.py` — strip or refuse a scheme, port, path, credentials, or query string ahead of normalization, returning `value_carries_scheme_or_path` (FR-008). Paired to T009, which has no other implementation task: a value like `https://example.com:8443/admin?x=1` must reach the store as a host or not at all, because the spec's edge case is that it is "never stored raw and never passed onward unparsed"
- [X] T012 Implement address and range classification in `backend/src/services/targets/validation.py`, refusing ranges by `ip_network.overlaps()` against the denylist table rather than by the network's own flags (FR-004, FR-005, research R3)
- [X] T013 Mutation-check the validation core: weaken each rule in turn (`is_private` alone, `is_global` alone, flags instead of `overlaps()`) and confirm a **named** test fails for each. A rule that cannot be shown to fail is a comment

### Schema

- [X] T014 Create `backend/migrations/versions/0008_targets.py`: enums (`target_kind`, `target_status`, `grant_kind`, `evidence_kind`, `verification_method`, `verification_outcome`) plus `targets` and `target_attestations` with their CHECK constraints and the partial unique index over non-retired rows. `targets.labels` is `varchar(32)[] NOT NULL DEFAULT '{}'` with `ck_targets_label_count` and `ck_targets_label_non_empty` — labels are a column, not a ninth table, for the reason data-model.md §Why labels are not a ninth table gives (FR-036, FR-037)
- [X] T015 Extend `0008_targets.py` with `authorization_grants` and `grant_scope_entries`, including `ck_grants_evidence_present`, `ck_grants_window_ordered`, and **`expires_at NOT NULL`** — a nullable expiry means "forever", which is what this basis most easily degrades into (FR-041). Also carries `targets.authorization_grant_id` and `ck_targets_authorized_has_grant`, which data-model.md marks for this task because the constraint references a column no earlier revision can have
- [X] T016 Extend `0008_targets.py` with `target_exclusions` (nullable `target_id` / `grant_id`, `ck_exclusions_one_owner`), `verification_challenges`, `verification_attempts`, and `derived_targets`. `ux_challenges_one_live` carries the predicate data-model.md records as uncreatable — it ignores expiry, so **T068's issuance path must retire an expired-but-unconsumed challenge before issuing the next one**, or reissue after a timeout fails with a duplicate key
- [X] T017 Add the GiST and btree indexes from data-model.md across `targets`, `grant_scope_entries`, and `target_exclusions` — the three tables deliberately share one column shape so the resolver's containment and ancestry logic is written once — plus `gin_targets_labels` GIN over `targets.labels`, which is what makes the FR-037 filter an index lookup rather than a scan. Requires the `btree_gist` extension: every GiST index here leads with `organization_id`, and core PostgreSQL has no GiST operator class for `uuid`. **⚠️ The containment half does not currently work for the application role — see D7 below**
- [X] T017a Prove the label bounds are the **database's**, not the form's: insert a 33-character label and a 17th label directly through the session and expect both writes to fail. The per-element bound is carried by the `varchar(32)[]` column type rather than a CHECK, and a bound nobody has watched reject anything is indistinguishable from a comment (FR-036, spec edge case "bounded and enforced in the database, not only in the form"). Asserted twice: on the owner connection in `test_targets_schema.py` (T014) and through the **application role with a tenant context bound** in `test_targets_indexes.py`, which is the connection a request actually travels on

> **✅ D7 — ruled 2026-08-10: a narrow `SECURITY DEFINER` resolver path.** T017's
> measurements found that `>>=` and `@>` are **not leakproof**, and PostgreSQL will not
> evaluate a non-leakproof expression ahead of a row-security qual, so the containment
> indexes were used by the owner and not by `recon_app`: every containment lookup scanned
> the organization's rows, and FR-037's "index lookup rather than a scan" was not true for
> the role that serves requests. `texteq` **is** leakproof, so the domain and ancestry
> lookups (T073, T085) were never affected and are untouched.
>
> **Ruled against** marking built-in functions `LEAKPROOF` — cluster-wide, superuser-only,
> and a security ruling disguised as a migration line — and against accepting unbounded
> scans. Migration `0009_resolver_functions` adds four fixed `LANGUAGE sql`
> `SECURITY DEFINER` functions owned by a new `recon_resolver` role: `NOLOGIN`, no
> `BYPASSRLS`, `SELECT` on four tables and nothing else, `search_path = ''`, `EXECUTE`
> revoked from `PUBLIC` and granted only to `recon_app`. Each takes an `organization_id`
> and returns nothing unless it matches the tenant context bound on the connection.
>
> The index is recovered by the *policy* being constant, not by the role being privileged:
> a permissive `USING (true)` policy folds away and leaves no security qual to be ordered
> behind. Measured on 4,000 rows — RLS path discards 4,013 rows, resolver path discards 0.
>
> **T101, T120 and T053a call `ResolutionRepository`** in
> `backend/src/repositories/resolution.py`; containment SQL is not to be written anywhere
> else. `FORCE ROW LEVEL SECURITY` is untouched on all fourteen tenant tables and
> `recon_app` gained no privilege but four `EXECUTE` grants — both asserted in
> `tests/security/test_resolver_boundary.py`.
- [X] T018 Apply `enable_tenant_rls` and `grant_app_crud` to all eight new tables in `0008_targets.py`, **and extend `TENANT_TABLES` in `backend/src/core/db.py` so the startup assertion covers all eight**. The migration half alone is not the task: `assert_row_level_security()` only checks the tables it is told about, so RLS applied in a migration and absent from that tuple is protection nothing verifies — and it fails open, because a table missing from the list is a table that reports no problems. `backend/tests/integration/test_migration_downgrade.py` kept a second hardcoded copy of the same tuple and now **imports** it; `FORBIDDEN_TABLES` in `tests/security/test_auth_role_scope.py` was the third such list and covers all eight. The lists are no longer trusted at all: the cross-tenant suite derives the expected set from `pg_attribute`, so any table carrying an `organization_id` and missing from `TENANT_TABLES` fails a test
- [X] T019 Write the `downgrade()` path and verify the migration applies from empty **and** round-trips through `downgrade base`. The bodies existed from T014–T018; what did not was a round trip that meant anything for them — `test_migration_downgrade.py` seeded the four tables Spec 001 shipped and left all eight new ones empty, which its own docstring says proves nothing ("an empty schema drops cleanly almost by definition"). The seed now writes a row into each, including an `authorized` target holding the `ON DELETE RESTRICT` grant attachment. Three reversals are asserted that nothing else covers: **`recon_resolver` is gone at base** — a role is cluster-wide, so a leftover keeps a cross-organization `SELECT` on a database the operator believes is rolled back, and the next upgrade skips its creation branch silently; **the four `SECURITY DEFINER` functions come back owned by it**, not by the migration superuser, which would answer identically with none of what confines it; and **no Spec 003 enum survives**, because the re-upgrade adopts a survivor via `checkfirst=True` rather than rebuilding it. The role assertion was proved to bite by removing `DROP ROLE` from `0009` — the downgrade still exited 0, which is why it was invisible
- [X] T020 [P] Create `backend/src/models/target.py` — `Target`, `TargetKind`, `TargetStatus`, with `authorization_grant_id` as `ON DELETE RESTRICT`. **`TargetAttestation` is here too**: no task in this list assigned it a module, and `target_attestations` would otherwise have been the one table in `0008` with no mapping at all. It belongs with the target it attests — created in the same request, cascaded by the same delete. `TargetKind` and its SQLAlchemy type object are defined here and imported by T021 and T022, so the three tables that deliberately share a column shape cannot disagree about the labels of a PostgreSQL type that exists once. `version` is a plain integer, **not** `version_id_col`: R10's precondition arrives as `If-Match` and fails as a 409 (T106, T109), and wiring the ORM mechanism too would fire on writes that carried no precondition
- [X] T021 [P] Create `backend/src/models/authorization_grant.py` — `AuthorizationGrant` and `GrantScopeEntry`
- [X] T022 [P] Create `backend/src/models/target_exclusion.py`
- [X] T023 [P] Create `backend/src/models/target_verification.py` — challenge and attempt
- [X] T024 [P] Create `backend/src/models/derived_target.py` — no attestation column, by design (FR-010)
- [X] T024a Register every model module in `backend/src/models/__init__.py` and gate the mapping against the migrated schema in `backend/tests/integration/test_model_metadata.py`. **`migrations/env.py` imports that package specifically so `Base.metadata` is complete, and it had not been true since Spec 001**: only `audit_entry` was imported, so metadata described one table of six. Nothing broke, because every migration here is hand-written and nothing calls `create_all()` — which is exactly why it went unnoticed, and why T020–T024 declaring eight tables of constraints would have made it eight more unverified copies. The gate asserts columns in **both** directions, nullability, and that every CHECK and index a model names exists. `alembic check` was tried first and rejected: four unique indexes are over `COALESCE(...)` expressions, which alembic compares as unconditionally different, so it can never go green here — and a gate that cannot go green is a gate that gets ignored
- [X] T025 Add the fourteen new `AuditAction` members to `backend/src/models/audit_entry.py` and extend the `sanitize_metadata` allowlist in `backend/src/services/audit.py` — **the sanitizer is where "never log a challenge token" is enforced**, not the call sites, because a call site can be forgotten. The allowlist omits `token` (caught loudly by the forbidden-fragment check), **`expected_record`** (it renders as `recon-verify=<token>`, so the instruction carries the credential) and **`observed_evidence`** (on a successful attempt it *is* the token). Three things the task text does not mention were required to make it work: **`audit_action` is a PostgreSQL enum**, so the fourteen members need migration `0010` or the first `INSERT` fails — nothing earlier would have caught it, which is why `test_model_metadata.py` gained an enum-label parity gate; **`PROJECT_ACTIONS` was a complement** (`frozenset(AuditAction) - IDENTITY_ACTIONS`) and would have silently absorbed all fourteen, with `test_audit_projects.py` then demanding target actions from the project endpoints — the groups are now explicit and `test_audit_grouping.py` asserts they partition the enum; and **`test_audit_completeness.py` checked the enum against Spec 001's document alone**, so it now reads Spec 003's `## Audit actions` list as a second authority rather than being loosened
- [X] T025a Create `backend/migrations/versions/0010_target_audit_actions.py` — `ALTER TYPE audit_action ADD VALUE` for the fourteen. **Enum labels are one-way in PostgreSQL**, so `downgrade()` rebuilds the sixteen-label type and moves the column onto it, and the cast **fails if any row already holds one of the fourteen**. That refusal is the design: `audit_entries` is append-only, and a downgrade that quietly dropped the rows it could not represent would perform the one operation the table exists to prevent, from inside the tooling. Asserted in `test_migration_downgrade.py` by a test that owns its own container — it first proves the rollback *succeeds* while nothing has used the new labels, so a merely broken migration cannot pass as a principled refusal
- [X] T026 Create `backend/src/repositories/target.py`, org-scoped via `OrganizationContext`, mirroring `repositories/project.py`. The list query and label filter are deliberately **not** here — they are T053 and T053a. What is here is what Phase 2 needs and what carries the risk: `find_duplicate` has to see exactly what `ux_targets_project_value` sees, and that index is over `COALESCE(normalized_value, host(address), text(network))` restricted to non-retired rows. `test_target_repository.py` compares the repository's answer against **the database's own verdict** rather than a second Python opinion — the insert either trips the index or it does not — across all three COALESCE branches, the partial predicate, the per-project scope and the `kind` column. Proved to bite by swapping `host` for `text` (which renders `/32` and misses every address duplicate) and dropping the retired filter: exactly two tests failed, each the one written for it. Containment queries are barred from this module by D7 — they go through `ResolutionRepository`. A `count_by_status` was written here mirroring `ProjectRepository`'s and then **removed**: the sibling has a caller, this one would not until T053 builds the view it feeds, and an unexercised method reads as a supported operation to the next caller. Measuring rather than assuming then found two more gaps — `exclude_id` had no test, and it is what stops an edit reporting a target as a duplicate of itself (T109) — closing the file at 100%
- [X] T027 ⚠️ Tenant-isolation test in `backend/tests/security/test_cross_tenant.py` proving RLS is **forced** on all eight tables — the test **must fail when `FORCE` is removed**. `relrowsecurity` reporting true while the owner bypasses the policy looks identical to success from the application. Landed with T018: the removal is performed for real against each of the fourteen tenant tables and restored in a `finally`, and two seeded organizations prove the policies filter rows rather than merely existing

### Eligibility resolver — skeleton and contract

- [X] T028 ⚠️ Integration tests for the resolver's default-deny behaviour in `backend/tests/integration/test_eligibility.py`: an unknown candidate returns `no_matching_target`; a denylisted candidate returns `denylisted` **before** any tenant data is read; every error path resolves ineligible. "Before any tenant data is read" is asserted as an **absence of statements** — a `before_cursor_execute` listener on the engine the session runs on — with a companion test proving the listener *would* have seen a query, because the failure the first test cannot otherwise distinguish is a listener that was never wired. Two more properties land here that no later phase re-tests: a denylisted candidate stays denylisted **while the fixture holds a target covering it** (inserted directly, since creation refuses reserved space — vacuous today and the test that fails if T120 ever enables containment above the denylist), and the never-raises guarantee, fault-injected, because a pipeline of stubs has no other way to fail. The parametrized denylist rows are paired with a **routable control**: without it, a denylist that refused everything would pass every test in the class
- [X] T029 Implement the `Decision` shape and skeleton in `backend/src/services/targets/eligibility.py` per `contracts/eligibility.md` — org-scoped, denylist first, **fails closed**, carrying `reason`, `basis`, and `basis_grant_id`. Every rule is stubbed to ineligible; each user story flips on its own. Two things the task text does not name were needed to make it hold. **`Decision.allow` and `Decision.deny` are the only constructors, and `deny` has no basis parameter** — FR-046's failure mode is then unreachable rather than merely tested, and the ✅/❌ column of the contract's table is executable as `ELIGIBLE_REASONS` rather than decorative. And implementing "any error resolves ineligible" needed a reason the contract did not have: **`resolution_failed`**, added to `contracts/eligibility.md` at this task, because every other reason is a claim about the *tenant's* data and recording an unreadable database as `no_matching_target` writes a false tenant fact into the trail FR-029 exists to make reviewable. `tests/unit/test_eligibility_contract.py` reads the contract's table and fails if the document and the enum disagree in either direction
- [X] T030 [P] Implement the ancestor-set function and its unit tests in `backend/tests/unit/test_target_validation.py`: `a.b.example.com` → `{a.b.example.com, b.example.com, example.com}`, stopping **before** the public suffix so a target can never be matched by a candidate that merely shares a TLD. The boundary is the pinned PSL's `privatesuffix`, which is the same list that refuses a public suffix at creation — one authority, so the two answers cannot drift. The case that separates this from a "strip to the last two labels" implementation is `user.github.io`: `github.io` is a public suffix, so the set is the name alone and two unrelated tenants of the same host cannot inherit from each other. Mutation-checked — replacing the boundary with the TLD fails seven named tests

**Checkpoint**: Validation, schema, and a fail-closed resolver exist. User stories can now begin.

---

## Phase 3: User Story 1 — Register a target under an explicit authorization claim (P1) 🎯 MVP

**Goal**: A user adds a domain or IP to a project and cannot do so without affirming a recorded authorization statement. Invalid, reserved, and non-routable values are refused by name.

**Independent Test**: Add a domain and an IP; confirm both carry an attesting user, timestamp and verbatim statement; confirm every category in quickstart Scenario 2 is refused with its own reason.

### Tests for User Story 1 ⚠️

- [X] T031 [P] [US1] ⚠️ Test-first in `backend/tests/contract/test_targets_api.py`: `POST /projects/{id}/targets` **refuses creation when the attestation is absent or unaffirmed**, and no row is written. This is the attestation path — NON-NEGOTIABLE
- [X] T032 [P] [US1] ⚠️ Test-first in `backend/tests/security/test_cross_tenant.py`: creating a target under another organization's project returns **404, not 403** — a 403 confirms the project exists
- [X] T033 [P] [US1] Contract test in `backend/tests/contract/test_targets_api.py` for `POST /targets`: 201 shape, `Location` header, and every **creation-reachable** `rule` value in the `ValidationProblem` enum reachable by a request — the validation, duplicate, sanitising and label rules. The grant, verification and `version_conflict` rules are not reachable from this endpoint and are asserted by their own phases (T077, T097, T106, T116); T127 is where the union across all endpoints is checked to cover the enum, so no rule ends up defined and unreachable everywhere
- [X] T034 [P] [US1] Integration test in `backend/tests/integration/test_target_lifecycle.py`: normalization and duplicate detection across casing, trailing dot, and IDN forms (FR-006)
- [X] T035 [P] [US1] Integration test asserting a created target is **not** scan-eligible — creation confers no basis (FR-046). The resolver returns `no_authorization_basis`. **This task is why US1 touches `eligibility.py`, which the phase summary at the foot of this file did not anticipate**: `no_authorization_basis` is only reachable if step 3 matched and step 4 refused, so T036 enabled exact-match inclusion and the FR-046 denial together. Without it the answer would be `no_matching_target` — ineligible either way, but a claim that the organization never named the host, which is a different fact and is false. Asserted against the resolver rather than the response's `scan_eligible` flag: a denormalization agreeing with itself proves nothing

### Implementation for User Story 1

- [X] T036 [US1] Implement create in `backend/src/services/targets/lifecycle.py`: validate, normalize, check duplicates advisorily, write target + attestation in one transaction, and catch `IntegrityError` into a clean 409 — the partial unique index is what actually arbitrates, exactly as `services/projects.py` argues
- [X] T037 [P] [US1] Pydantic v2 boundary models for the target resource in **`backend/src/schemas/target.py`** — not in the router as the task text says, because every other resource in this service keeps its boundary models there and one resource shaped differently is a thing the next reader has to check rather than know. Three fields the contract constrains are deliberately *unconstrained* at this layer, all for the same reason: a Pydantic failure is a generic `validation_error` with no `rule`, so `attestation` is optional here (absent and unaffirmed then give the same named refusal) and `labels` carries no bound (`label_count_exceeded` and `label_too_long` stay reachable as categories). `value`'s 255 is enforced here because that bound has no category to name
- [X] T038 [US1] Implement `POST /projects/{project_id}/targets` in `backend/src/api/v1/targets.py` and register the router — **in `main._include_v1_routers`, which is where routers are actually mounted; `api/v1/__init__.py` is empty and always has been**. Mounted at `/api/v1` rather than under the project prefix so the module can also serve `/attestation-statement`. **Registering the first Spec 003 route broke two harnesses that had quietly become single-contract**: `tests/contract/conftest.py` read only Spec 001's `openapi.yaml`, so the new route reconciled as an *undocumented surface* — a true statement about the wrong document — and `test_error_leakage.py` swept that same list, so twenty-two operations would have been outside the leak sweep while it reported clean. Both now read every contract. The reconciliation test also stopped **skipping** when operations are unbuilt: the unbuilt ones are named in `NOT_YET_IMPLEMENTED` and a second test fails if an entry there ships or was never documented, because a skip reports the same green as a pass while the list it hides grows
- [X] T039 [US1] Emit `target.created` to the audit log with the attestation's attesting user and statement version in metadata (FR-045, Principle VI)
- [X] T040 [P] [US1] Create `frontend/src/services/targets.ts` with the create call and typed error handling that surfaces `rule`
- [X] T041 [US1] Build `frontend/src/pages/targets/AddTarget.tsx` using the `Choice` primitive for the authorization affirmation, showing the statement text that will be stored verbatim. **Building it found that the contract had no way to read that text**, so `GET /attestation-statement` was added to `contracts/openapi.yaml` and implemented: FR-002 stores the wording *as shown* and D5 puts it in deployment settings, so a copy in the client would drift on the first change and the record would claim a user read something they never saw — with nothing able to detect it, since the stored text would still be correct. The form cannot submit before the statement loads, and the version it advertises is the one create accepts, asserted as one handshake
- [X] T042 [US1] Render a minimal target list on the project page in `frontend/src/pages/projects/Projects.tsx` so a created target is visible — sorting, filtering and paging are US2
- [X] T043 [P] [US1] Frontend tests in `frontend/tests/targets.test.tsx`: the affirmation blocks submission and is named as the blocking field; each `rule` renders its own message rather than a generic error
- [X] T044 [US1] Verify SC-003 by query, not by form: `SELECT count(*) FROM targets t LEFT JOIN target_attestations a ON a.target_id = t.id WHERE a.id IS NULL` returns 0
- [X] T045 [US1] Extend `frontend/tests/a11y.test.tsx` to cover the add-target screen in both appearances and both densities

**Checkpoint**: A tenant can record a defensible claim of intended scope. Nothing is scannable yet, which is correct.

---

## Phase 4: User Story 2 — Work through a project's targets (P2)

**Goal**: Find a target among hundreds in seconds — sort, filter, page, and open one — and keep the list usable at 375px.

**Independent Test**: Seed more targets than one page holds; sort, filter, page to the end while inserting concurrently, and open a detail view.

**⚠️ Pattern-before-screen ordering is required.** Spec 002's handoff recorded that `Table` has no sort affordance and no large-collection pattern exists, and named this list as what would need them. Building screens first produces a third hand-rolled answer — the drift `Choice` was extracted to end after three copies.

### Component patterns (contracted first)

- [X] T046 [US2] Add the sort affordance to `frontend/src/components/Table.tsx` per `contracts/component-states.md`: a `<button>` **inside** the `<th>`, `aria-sort` on the `<th>` (the only element it is valid on), indicator always present rather than hover-revealed. Three things the task text does not name decided the shape. **The button's label is the column name and nothing else** — "Sort by Asset" reads better in isolation and is wrong, because the `<th>`'s text content is the header every cell in the column is announced against, so the instruction would follow the value into all 500 rows. **The announcement is a sibling of the table, not part of its `<caption>`** — the caption is the table's accessible name, and a live region inside it renames the collection each time it is reordered. And the collapse to cards hides the header band, so **a sortable band un-hides at 640px and becomes a sort bar** above the stack: left as it was, the only control that reorders the list is focusable inside a clipped 1px box, invisible to sight and unreachable by touch at the width FR-012 is about. `contracts/component-states.md` records all three. Sorting is a *request*: the component asks and never reorders, because the query owns the `id` tiebreak that the cursor is cut against
- [X] T047 [P] [US2] Tests in `frontend/tests/table-sort.test.tsx`: three states, ascending↔descending cycle, one sorted column at a time, direction announced, stable order for equal values. "One sorted column at a time" is asserted twice — once as behaviour and once as a **shape**: `sort` is a single `SortState`, so a second sorted column is unstateable rather than merely untested. "Stable for equal values" is asserted as the property this layer can actually hold: sorting changes what the component *asks for* and never what it renders, because a client-side re-sort would break ties differently from the query that cut the next cursor and a row at the boundary would arrive twice or not at all. Mutation-checked — a cycle that never returns to ascending fails the cycle test and nothing else
- [X] T048 [US2] Create `frontend/src/components/Pager.tsx` — "Load more" plus a shown-count. **No page numbers and no offset**: the backend's opaque cursor exposes neither, deliberately, and numbered pages cannot be built without giving up the no-repeat guarantee. Two additions the contract did not have. The count is `role="status"` with **`aria-atomic` spelled out**, because the sentence is three elements and a non-atomic region announces only the fragment that changed — "40", the number with the fact removed. And **focus moves to the count when the button is removed under it**: the contract's own two rules (removed rather than disabled; focus stays on the button) collide on the final press, where the focused element is unmounted and focus drops to `<body>`, restarting the next Tab hundreds of rows above the user
- [X] T049 [P] [US2] Tests in `frontend/tests/pager.test.tsx`: exhausted removes the control rather than disabling it; an unknown total renders absent, never `0`; an error retains loaded rows and offers retry; appended rows are announced politely. Four assert an **absence**, which is the half of a contract that silently stops holding — adding the thing back breaks no test written about what is present. **The focus rule is the one this file could not have caught**: the first implementation tracked its claim with the button's `blur` event, passed all fifteen tests, and was dead in a browser — a browser fires `blur` when a focused element is removed and jsdom does not, so the claim was released microseconds before it was used. Found by driving `/_styleguide` at T050; the mechanism now reads `document.activeElement`, which both environments answer the same
- [X] T050 [US2] Add both patterns in every contracted state to `frontend/src/pages/styleguide/`, and confirm the axe sweep over `/_styleguide` covers them. Eight sort specimens and five pager ones, plus **one working instance of each** — a pinned matrix reviews states and only an operable control reviews the transitions between them, which is how the T048 focus bug surfaced. Each sort specimen is a one-column table: `sort` is a single `SortState`, so one wide table can pin exactly one of the three sort states and the matrix would have reviewed whichever was written last. Axe clean across the styleguide in all four appearance/density combinations

### Backend for User Story 2

- [X] T051 [P] [US2] Contract test in `backend/tests/contract/test_targets_api.py` for `GET /targets`: filters (`status` — each of the five values, repeated values returning the union, and absent meaning "everything but retired" — plus `kind` and `label`), `sort`, `order`, cursor and limit bounds. **Three of the five statuses are written directly to the database by a `set_status` fixture**, because no endpoint in this phase can produce them — `verified` is US3's, `authorized` US4's, `retired` US6's — and deferring FR-031's default exclusion to a story three phases away would ship the parameter with its whole meaning unasserted. The fixture writes the *consistent column set* each status requires, since `ck_targets_retired_at_consistent` and its siblings make a partial write an integrity error rather than merely a wrong row. `authorized` is the one it will not fake: that needs a grant, which is the thing `ck_targets_authorized_has_grant` exists to require
- [X] T052 [P] [US2] Integration test in `backend/tests/integration/test_target_lifecycle.py`: paging to the end **while inserting concurrently** repeats nothing and skips nothing (FR-017). Asserted for both orderings, which is not redundant: a cursor that always encoded `created_at` would still page under `sort=value` — it would compare the wrong column and return a plausible page. The `value` ordering also cannot be tie-tested by construction (FR-006 makes values unique per project), so its stability is asserted as the property that *is* available — the same request twice returns the same page, because a non-total ordering is free to disagree with itself and that disagreement is the skipped row
- [X] T052a [P] [US2] Scale check for SC-004 in `backend/tests/integration/test_target_lifecycle.py`: seed 500 targets in one project, then assert the filtered-and-sorted list query returns within the budget. The budget holds. **The plan assertion this task asks for cannot be made, because it is false**: `ix_targets_project_status_created` is `(project_id, status, created_at DESC)` and cannot order this list — the stable ordering is `(created_at DESC, id DESC)` and `id` is not in the index, and the default filter is an inequality on the middle column. Every list page therefore sorts, and at ten thousand rows the measured plan is a sequential scan feeding a top-N sort, which is genuinely the cheapest way to answer the query as written. The finding is pinned by a test that fails when an ordering index arrives, corrected in `models/target.py`'s comment, and carried as an open item with the migration that fixes it. The seed also found that **the first version's `ANALYZE` was a silent no-op** — the application role does not own `targets`, and PostgreSQL skips an `ANALYZE` it is not entitled to run rather than failing, so the planner went on estimating one row and the plan assertion measured nothing while reporting green
- [X] T053 [US2] Implement the list query in `backend/src/repositories/target.py` reusing `backend/src/api/pagination.py`, with ordering tie-broken by `id` — without the tiebreak, equal values reorder between pages and the guarantee is silently lost. The `status` filter takes the **five target statuses** and is repeatable; absent, it means every status except `retired`, which is how FR-031's default exclusion is expressed without a second parameter competing for the same name
- [X] T053a [US2] Implement the `label` filter in `backend/src/repositories/target.py` as a containment match against `targets.labels`, served by `gin_targets_labels` (FR-037). A label is never matched across organizations — the query is already org- and project-scoped and RLS backstops it, which is the whole of what "scoped to the organization" means now that labels are a column rather than a table
- [X] T054 [US2] Implement `GET /projects/{project_id}/targets` in `backend/src/api/v1/targets.py`. `Cursor` could not serve it — it encodes a timestamp, and this list sorts by `value` too — so `SortCursor` was added beside it, carrying the key as text. **It also carries the ordering it was issued for, and a mismatch is refused**: handed back with a different `sort`, a cursor's key is compared against a column it never described, and the request succeeds, returns a plausible page, and repeats or skips rows with nothing to indicate it. `total_count` stays null for the neighbouring reason — a count taken in a second query describes a different instant from the page beside it, and the contract makes the field nullable so a client can render its absence rather than a number that is wrong undetectably
- [X] T055 [P] [US2] Contract test for `GET /targets/{target_id}` returning attestation, verification state, exclusions and labels. Includes the case the path shape invites: a **real** target id under the **wrong** project id, both owned by the caller, must be a miss — otherwise the project segment is decorative. Cross-tenant is not tested here; the security matrix discovers id-addressed routes from the OpenAPI schema and picked up both new GETs on its own, taking it from seven routes to nine with no test edit
- [X] T056 [US2] Implement `GET /projects/{project_id}/targets/{target_id}` in `backend/src/api/v1/targets.py`. Retired targets are readable here — retirement is reversible, and hiding the row would leave a user unable to look at the thing they are deciding whether to restore. A target whose attestation is missing raises rather than 404s: the row exists, SC-003 says the claim must too, and answering "not found" would hide a data defect behind a routine response

### Frontend for User Story 2

- [X] T057 [US2] Build `frontend/src/pages/targets/TargetList.tsx` using `Table` + `Pager` + `Filter`, showing status and scan-eligibility per row. **The controls are shaped by what the endpoint accepts, not by what looks uniform**: `status` is repeatable and returns the union, so it is a row of `aria-pressed` toggles; `kind` takes one value, so it is a radio group with an "any" option. Rendering both as chips would leave a user discovering by experiment that one is multi-select and the other is not. Building it also made `Filter.totalCount` **optional** — every caller that primitive was written for holds its whole collection in memory and can say "3 of 40", and a cursor-paginated list cannot; `3 of 3` would be a claim about the project rather than about the page, which is the `0`-means-unknown lie in another costume
- [X] T058 [US2] Build `frontend/src/pages/targets/TargetDetail.tsx` showing value, kind, status, attestation, verification history, exclusions and labels (FR-018). The statement text comes from the **record**, never from `GET /attestation-statement`: that endpoint answers "what would a user affirm today" and this screen answers "what did this user affirm", and reading the live setting would make every historical attestation agree with today's copy. `raw_value` is shown beside the canonical value **always**, not only when they differ — research R1's confusable name has to be displayable as typed to be reportable, and hiding it when the two look alike hides it exactly when a homograph is doing its work
- [X] T059 [US2] Use `ValueCard` as the narrow-breakpoint presentation for the list — its **first production caller**, having been built in Spec 002 and carried in the project log as unexercised (FR-020). Two element trees cannot be one DOM, so something has to choose, and this is the first breakpoint in the product decided by JavaScript rather than by a media query. `lib/useNarrow.ts` records why: rendering both and hiding one with `display: none` needs no JavaScript and would leave jsdom — which applies no CSS — seeing *both* presentations in every test and the whole axe sweep. The narrow presentation also needs its own sort control, because `aria-sort` is valid on a `<th>` and a card has none; it is one radio group over the four sort states, driven by the same state as the table's headers
- [X] T060 [US2] Add an honest empty state via `EmptyState` explaining what a target is, rather than an empty table (FR-019). Three states, not one: no targets, no targets *matching these filters*, and a list that failed to load. The middle one exists because "no targets yet" under an active filter is a claim about the project that the filters have made unverifiable from the screen, and the third because an error is not an absence. This also **inverts a US1 test**: the projects page used to refuse to say "no targets" at all, since it could only know what it had just created — the endpoint exists now, so an empty result is an empty project and the page may finally say so
- [X] T061 [P] [US2] Frontend tests in `frontend/tests/target-list.test.tsx` for list, filter, sort, pager and detail; extend `frontend/tests/a11y.test.tsx` with both new screens. Its own file rather than more of `targets.test.tsx`, which is about the add-target form — these are the reading screens and they own different properties. **Most assertions read `listTargets.mock.calls` rather than the render**: every filter and sort is a query parameter, and a control that changes local state without changing the request looks perfect on screen and filters nothing. Driving the running app then found the one thing no test environment can produce — CDP viewport emulation changes what `matchMedia` reports while firing neither a `change` nor a `resize`, so the live switch is unobservable there; a fake media-query list that carries its handler covers it here, and the limitation is recorded in `useNarrow.ts` so the next person does not "fix" it

**Checkpoint**: The inventory is readable at volume, and the two Spec 002 gaps are closed against a contract.

---

## Phase 5: User Story 3 — Prove control of a domain (P3)

**Goal**: A tenant that controls a domain proves it, and the target becomes scan-eligible with an ownership basis.

**Independent Test**: Issue a challenge, verify it against a faked resolver, watch the status transition; confirm a wrong record fails with a specific reason and a rate-limited check performs no lookup.

### Tests for User Story 3 ⚠️

- [X] T062 [P] [US3] ⚠️ Test-first in `backend/tests/integration/test_verification.py`: a successful check moves the target to `verified` and makes it scan-eligible with `basis: "ownership"`. This is the authorization-basis path — NON-NEGOTIABLE
- [X] T063 [P] [US3] ⚠️ Test-first: cross-tenant challenge issuance and checking both return 404, in `backend/tests/security/test_cross_tenant.py`
- [X] T064 [P] [US3] Tests for every `verification_outcome`: `record_absent`, `record_mismatch`, `lookup_failed`, each recorded as an attempt with observed evidence and **never** the token
- [X] T065 [P] [US3] ⚠️ SSRF hardening tests for the HTTP file method in `backend/tests/integration/test_verification.py` (research R6): a redirect is refused outright, a hostname resolving to non-global space is refused, the response is size- and time-capped, and the body is never returned to the caller
- [X] T066 [P] [US3] Test that a rate-limited check is refused **before any outbound lookup**, recorded as `refused_rate_limit`, and returns `Retry-After` (FR-023)
- [X] T067 [P] [US3] State tests in `backend/tests/integration/test_verification.py` for expiry (FR-024) and for a value edit discarding verification (FR-025)

### Implementation for User Story 3

- [X] T068 [US3] Implement challenge issuance in `backend/src/services/targets/verification.py`: CSPRNG token via the `one_time_token` path, one live challenge per target enforced by service guard plus `IntegrityError` catch — the obvious partial index using `now()` is not creatable, as data-model.md records
- [X] T069 [US3] Implement the DNS TXT checker using `dnspython`, faked in all tests
- [X] T070 [US3] Implement the HTTP file checker with **resolve-then-connect**, no redirects, scheme allowlist, and size/time caps — the user supplies the host and the server makes the request, which is the definition of the vulnerability
- [X] T071 [US3] Wire per-target and per-organization rate limiting through `backend/src/core/rate_limit.py`
- [X] T072 [US3] Implement `POST` and `PUT /projects/{project_id}/targets/{target_id}/verification` in `backend/src/api/v1/targets.py`, returning `409 verification_not_applicable` for address and range kinds
- [X] T073 [US3] Enable the `verified_domain` rule in `backend/src/services/targets/eligibility.py`, including **ancestry inheritance (D1)** so `admin.example.com` resolves eligible under a verified apex it was never entered as
- [X] T073a [US3] Enable the derived-host path in `backend/src/services/targets/eligibility.py`: a candidate matching a `derived_targets` row resolves through its **parent's** basis and loses eligibility whenever the parent does — unverification, retirement, deletion, exclusion, or project archival (FR-011). Spec 003 creates no derived rows, so this path is exercised by fixture-inserted rows only; that is the point of defining the storage now, and T124 asserts no *production* path inserts
- [X] T074 [US3] Emit `target.verification_issued` and `target.verification_attempted`, with outcome in metadata and the token excluded by the sanitizer
- [X] T075 [US3] Build `frontend/src/pages/targets/VerifyTarget.tsx` with copy affordances for the record, DNS TXT presented as the default method, and specific failure reasons
- [X] T076 [P] [US3] Frontend tests in `frontend/tests/targets-verify.test.tsx` and a11y coverage for the verification screen in `frontend/tests/a11y.test.tsx`

**Checkpoint**: Domains a tenant controls are scannable. Assets it does not control still are not — which US4 fixes.

---

## Phase 6: User Story 4 — Record an engagement that authorizes what you don't own (P3)

**Goal**: A bug bounty hunter or pentester records an external grant, attaches in-scope targets, and reaches eligibility **without controlling DNS for any of it**.

**Independent Test**: Record a grant with scope, evidence and expiry; attach an in-scope target and confirm eligibility; attach an out-of-scope target and confirm refusal; revoke and confirm immediate ineligibility.

**This phase exists because of constitution v1.1.0.** Under v1.0.0 a bug bounty *domain* could not be added at all, because the hunter cannot publish DNS for a domain they do not own.

### Tests for User Story 4 ⚠️

- [X] T077 [P] [US4] ⚠️ Test-first in `backend/tests/contract/test_grants_api.py`: a grant is refused without an evidence artifact (`grant_evidence_missing`), without scope (`grant_scope_empty`), and without an expiry (`grant_expiry_missing`). These three are what separate a grant from a checkbox — NON-NEGOTIABLE
- [X] T078 [P] [US4] ⚠️ Test-first in `backend/tests/integration/test_eligibility.py`: attaching a target **outside** the grant's declared scope is refused with `outside_grant_scope` (FR-042)
- [X] T079 [P] [US4] ⚠️ Test-first: **a target carrying only an attestation is not scan-eligible** — resolver returns `no_authorization_basis` (FR-046, SC-013). This is the test that catches the grant model degrading back into the checkbox it replaced
- [X] T080 [P] [US4] ⚠️ Test-first in `backend/tests/security/test_cross_tenant.py`: every grant route and the attach/detach route return 404 across tenants
- [X] T081 [P] [US4] Tests for revocation and expiry rendering attached targets ineligible **immediately, with no grace period**, returning `grant_revoked` and `grant_expired` as distinct reasons (FR-041, SC-014)
- [X] T082 [P] [US4] Test in `backend/tests/contract/test_grants_api.py` that a grant scope entry in reserved space is refused — the denylist applies regardless of basis, so a published scope cannot unlock it
- [X] T083 [P] [US4] Integration test in `backend/tests/integration/test_eligibility.py` for the full SC-015 journey: a program scope of domains plus a routable range reaches full eligibility with no DNS control anywhere

### Implementation for User Story 4

- [X] T084 [US4] Implement `backend/src/services/targets/grants.py`: record, amend, revoke, and derive `state` (`live` / `expired` / `revoked`) rather than storing it
- [X] T085 [US4] Validate grant scope entries through `validation.py`, reusing the same rules as targets (FR-039)
- [X] T086 [US4] Implement `GET`/`POST /authorization-grants` and `GET`/`PATCH`/`DELETE /authorization-grants/{grant_id}` in a new `backend/src/api/v1/grants.py`, with `DELETE` performing **revocation, not deletion**
- [X] T087 [US4] Implement `PUT`/`DELETE /projects/{project_id}/targets/{target_id}/authorization` for attach and detach, refusing attachment outside scope and setting status to `authorized`
- [X] T088 [US4] Return `orphaned_target_ids` when an amendment narrows scope — targets falling outside lose eligibility and are surfaced, not silently detached
- [X] T089 [US4] Enable the `grant_authorized` rule in `backend/src/services/targets/eligibility.py`, with **step 3 (in scope?) and step 4 (authorized?) kept as separate steps** per `contracts/eligibility.md` — collapsing them is how an attestation quietly becomes a basis
- [X] T090 [US4] Emit `grant.recorded`, `grant.amended`, `grant.revoked`, `grant.target_attached`, `grant.target_detached` (FR-045)
- [X] T091 [US4] Build `frontend/src/pages/grants/` — list, record form (scope, evidence, expiry), and detail
- [X] T092 [US4] Show the authorization basis in `frontend/src/pages/targets/TargetList.tsx` and `TargetDetail.tsx` — which form, which grant, and when it expires (FR-044)
- [X] T092a [US4] Give address and range targets their route out in `frontend/src/pages/targets/TargetDetail.tsx`: a target that can hold no ownership challenge offers **attaching an authorization grant**, named as its path to eligibility (US3 AS7, FR-026). It is not rendered as a failed or missing verification — the backend already refuses the challenge with `verification_not_applicable` (T072), and a screen that shows that as a failure tells the user the product is broken when the product is working
- [X] T093 [P] [US4] Frontend tests in `frontend/tests/grants.test.tsx` and a11y coverage for the grants screens in `frontend/tests/a11y.test.tsx`
- [X] T094 [US4] Verify the stored invariant by query: no target has status `authorized` without a live grant behind it

**Checkpoint**: Both authorization bases work. The product is usable by the two personas `PRODUCT.md` names.

---

## Phase 7: User Story 5 — Carve out what must not be touched (P4)

**Goal**: Express "all of `example.com` except `legacy.example.com`" and have the exclusion win absolutely.

**Independent Test**: Add an exclusion; confirm the excluded host is ineligible with the exclusion named, and a sibling host is unaffected.

### Tests for User Story 5 ⚠️

- [X] T095 [P] [US5] ⚠️ Test-first in `backend/tests/integration/test_eligibility.py`: an exclusion beats inheritance from a verified apex **and** a grant's declared scope, regardless of creation order
- [X] T096 [P] [US5] ⚠️ Test-first in `backend/tests/integration/test_eligibility.py`: **precedence is organization-wide, not per-target** — a host excluded on target A and included by target B's inheritance stays ineligible. Otherwise the narrowing is defeated by adding a second target
- [X] T097 [P] [US5] Contract tests for **all six** exclusion endpoints — the three under a target and the three under a grant — including the `exclusion_outside_target` and `exclusion_outside_grant_scope` refusals (FR-014, FR-043). The grant-side three were absent from `openapi.yaml` until the scope was reconciled; they are the surface a program's published out-of-scope list is entered through
- [X] T098 [P] [US5] Test grant-level exclusions in `backend/tests/integration/test_eligibility.py` — a program's published out-of-scope list attached to the grant rather than copied onto every target (FR-043)

### Implementation for User Story 5

- [X] T099 [US5] Implement `backend/src/services/targets/exclusions.py` for both target-level and grant-level exclusions, sharing one containment path
- [X] T100 [US5] Implement the exclusion endpoints: `GET`/`POST /projects/{project_id}/targets/{target_id}/exclusions` and `DELETE .../exclusions/{exclusion_id}` in `backend/src/api/v1/targets.py`, and `GET`/`POST /authorization-grants/{grant_id}/exclusions` and `DELETE .../exclusions/{exclusion_id}` in `grants.py`
- [X] T101 [US5] Enable the `excluded` rule in `backend/src/services/targets/eligibility.py` as **step 2** — after the denylist, before every inclusion path
- [X] T101a [US5] Migration `0011_exclusion_overlap`: `resolve_exclusion_matches` asks `&&`, not `>>=`. Found while writing T101 — the operator `0009` gave all four resolver functions is right for the three that *include* and wrong for the one that *denies*. A range candidate with a carved-out sub-range inside it matched no exclusion and resolved eligible, which made FR-013's absolute precedence conditional on how the caller phrased the question. Identical answer for every address candidate; `gix_exclusions_network` serves `&&` unchanged
- [X] T102 [US5] Emit `target.exclusion_added` and `target.exclusion_removed`
- [X] T103 [US5] Add exclusion management to `TargetDetail.tsx` and the grant detail screen, with the count visible in the list (FR-015)
- [X] T104 [P] [US5] Frontend tests in `frontend/tests/targets.test.tsx` and a11y coverage for exclusion management in `frontend/tests/a11y.test.tsx`

**Checkpoint**: Scope can be narrowed as precisely as it can be granted.

---

## Phase 8: User Story 6 — Correct, retire, and remove targets (P5)

**Goal**: Fix a mistyped value, retire what is out of scope, and delete what should never have been added — without losing the audit trail.

**Independent Test**: Edit, retire, restore and delete a target; confirm the value frees on retirement and audit entries survive deletion.

### Tests for User Story 6 ⚠️

- [X] T105 [P] [US6] ⚠️ Test-first in `backend/tests/security/test_cross_tenant.py`: edit, retire, restore and delete all return 404 across tenants
- [X] T106 [P] [US6] Test optimistic locking: a stale `If-Match` is 409 `version_conflict`, an absent one is 428 (FR-034, research R10)
- [X] T107 [P] [US6] State tests in `backend/tests/integration/test_target_lifecycle.py` for retire → restore returning the **prior** status, for a lapsed verification coming back unverified, and for FR-033: retiring or deleting a target frees its value for re-creation in the same project, while restoring a target whose value has since been taken is refused rather than silently duplicating it. The partial unique index over non-retired rows (T014) is what arbitrates, and until now nothing asserted it did
- [X] T108 [P] [US6] Test in `backend/tests/integration/test_audit_targets.py` that audit entries survive target deletion, and that a derived host loses eligibility when its parent is retired or deleted (FR-011). The derived rows are inserted by the fixture, not by any endpoint — Spec 003 has no producer, and T124's empty-table assertion is scoped to `src/` for exactly this reason

### Implementation for User Story 6

- [X] T109 [US6] Implement edit in `backend/src/services/targets/lifecycle.py`: re-validate, re-check duplicates, increment `version`, and discard verification on a value change
- [X] T109a [US6] Implement label and note writes on create and edit in `backend/src/services/targets/lifecycle.py` (FR-036): bounds validated at the Pydantic boundary for a clean `label_count_exceeded` / `label_too_long`, with the column type and CHECK constraints as the backstop that actually holds — the same argument `services/projects.py` makes for letting the index arbitrate uniqueness
- [X] T110 [US6] Implement retire and restore in `backend/src/services/targets/lifecycle.py`, preserving the pre-retirement status
- [X] T111 [US6] Implement delete, refusing when a grant attachment would be orphaned by `ON DELETE RESTRICT`, and emit `target.deleted`
- [X] T112 [US6] Implement `PATCH`/`DELETE /targets/{id}` and `PUT`/`DELETE /targets/{id}/retirement` in `backend/src/api/v1/targets.py`
- [X] T113 [US6] Handle project archival suspending eligibility in `backend/src/services/targets/eligibility.py` and project deletion cascading to targets in `backend/src/services/projects.py` (FR-035)
- [X] T114 [US6] Add edit, retire, restore and delete to the frontend, reusing the existing `ConfirmDelete` modal for deletion, and label/note editing on `TargetDetail.tsx` with the label filter reachable from the list (FR-036, FR-037)
- [X] T115 [P] [US6] Frontend tests in `frontend/tests/targets.test.tsx` for the lifecycle actions and the version-conflict path

**Checkpoint**: The inventory can be maintained over time.

---

## Phase 9: User Story 7 — Add an address range (P6)

**Goal**: Add an allocated netblock as one target rather than 256 individual addresses.

**Independent Test**: Add a routable range within the cap; confirm an over-large block and a straddling block are both refused by name.

### Tests for User Story 7 ⚠️

- [X] T116 [P] [US7] Contract tests for range creation: within-cap success on **routable** space, `range_too_large` naming the cap and the submitted size, and `range_overlaps_reserved` for `203.0.112.0/23`
- [X] T117 [P] [US7] Integration test in `backend/tests/integration/test_eligibility.py` for containment: an address inside a stored range resolves eligible; an excluded sub-range inside it does not, while the remainder stays eligible
- [X] T118 [P] [US7] Test in `backend/tests/unit/test_target_validation.py` that IPv6 ranges are accepted by prefix length and treated as a **membership test, never an enumeration** (research R8)

### Implementation for User Story 7

- [X] T119 [US7] Enable the `range` kind through the create path in `backend/src/services/targets/lifecycle.py`, storing the address count for display
- [X] T120 [US7] Enable range containment in `backend/src/services/targets/eligibility.py` via the GiST-indexed `>>=` operator
- [X] T121 [US7] Add range entry and address-count display to `frontend/src/pages/targets/AddTarget.tsx` and `TargetDetail.tsx`
- [X] T122 [P] [US7] Frontend tests in `frontend/tests/targets.test.tsx` for range entry and its refusal messages

**Checkpoint**: All seven stories complete.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T123 [P] Confirm the cross-tenant matrix covers **all 20 id-addressed operations** of the 22 in `contracts/openapi.yaml` — everything but the two collection-level grant routes, `GET` and `POST /authorization-grants`, which are org-scoped with no id to tamper with. An endpoint outside the matrix is an untested IDOR — **Done**: `TestMatrixCoversSpec003Contract` in `tests/security/test_cross_tenant.py` reads `contracts/openapi.yaml` itself rather than the app, and asserts all 20 id-addressed operations are in the generated matrix and that exactly three (`GET /attestation-statement` plus the two grant collection routes) are left out. Before this, "the matrix covers the contract" held only because two app-reading generators agreed with each other
- [X] T124 [P] Assert `derived_targets` ships empty: **no production code path** in Spec 003 inserts into it (plan Gate I). Test fixtures do — T108 and T073a insert rows directly to exercise FR-011's inheritance, which is the only way to test a rule whose producer is Spec 006. The assertion is about `src/`, not about the test suite — **Done**: `tests/unit/test_derived_targets_ship_empty.py` AST-scans `src/` and the migrations' SQL for construction, `insert/update/delete` builders and raw `INSERT/UPDATE/DELETE/COPY/MERGE` against the table; the one reference found is `find_derived_parents`' read. The detector is shown catching each shape once, so it cannot pass by recognising nothing
- [X] T125 [P] Structured logging across the new services carrying `request_id`, `organization_id`, `user_id`, and target/grant ids — no tokens, no evidence artifacts (Principle VI) — **Done**: `AuditService.record` now emits one `audit_recorded` line per audited action, carrying the *sanitized* metadata only. Every state change the target, verification, grant and exclusion services make is audited, so one site covers all of them; `correlation_id` (the `X-Request-ID`), `organization_id` and `user_id` ride the contextvars. `tests/security/test_target_log_context.py` parses the rendered JSON and asserts the ids are present and the challenge token and the grant evidence reference are absent; it fails with the log line removed
- [X] T126 [P] Operating metrics in `backend/src/core/metrics.py`: target counts per organization, verification attempt outcomes, grant expiry horizon, and eligibility-refusal reasons — **Done**: `verification_attempts_total{method,outcome}` and `eligibility_decisions_total{eligible,reason}` are registry counters (bounded labels). The target counts and the grant expiry horizon are **levels of one organization**, so they are `metrics.gauge` records — log-only, carrying `organization_id` — rather than registry keys, which would be unbounded per tenant or last-writer-wins across tenants (the T171 argument). `services/targets/levels.py` re-reads both after each change, zeros included. `tests/integration/test_target_metrics.py`
- [X] T127 Reconcile `contracts/openapi.yaml` against the implemented routes and update `docs/` — the contract was written before the code and must be checked against it, not assumed. Two specific checks: every route implemented appears in the contract and vice versa (22 operations), and the **union** of the per-endpoint contract tests reaches every `rule` value in the `ValidationProblem` enum. A rule that is defined but reachable from nowhere is an error message no user can ever be shown — **Done**: routes and contract agree both ways — **23** operations, not 22; `GET /attestation-statement` was added in Phase 3 and this line was never updated. **Six** rules were asserted by no contract test — five found by tracing each rule, the sixth (`outside_grant_scope`) by the new union check, `test_every_validation_rule_is_asserted_by_a_contract_test`, on its first run: `verification_not_applicable`, `challenge_already_live`, `grant_revoked`, `grant_expired` and `outside_grant_scope` were all raised by `src/` and asserted only in integration tests, and now have contract tests. The sixth, **`no_authorization_basis`, was returned by no endpoint at all** — it is an eligibility reason, which `eligibility.md` already lists — and was removed from the `ValidationProblem` enum. `docs/operations.md` now covers Spec 003's log fields and metrics
- [X] T128 [P] Extend `frontend/tests/a11y.test.tsx` to every new surface; run the contrast, target-size and overflow sweeps in both appearances and both densities — **Done**: axe surfaces landed with T123–T127. The three sweeps were measured in the page across seven surfaces (add-target form with list and detail, range detail, ownership method chooser, an issued DNS challenge, grants with a revoked grant's detail, the delete dialog) × light/dark × comfortable/compact × 375px/desktop: all clean, after injecting one known failure of each kind to prove the sweep could see it
- [X] T129 Run the full quickstart by hand against a database created empty by `docker compose down -v`, including Scenario 6 end to end with no DNS control — **Done**: API half 59/59 at T127; Scenario 6 walked in the browser. Found and fixed: Redis/SMTP `localhost` hangs (defaults now `127.0.0.1`, test suite too), a grant-form test that proved one field of four, "1 authorizations shown" in `Pager`/`Filter`, four contract body drifts (new body-shape contract test), and three broken quickstart SQL commands. Carried: a revoked grant is invisible on the target screen (`PROJECT-LOG.md` open items)
- [X] T130 Run all six local verification gates listed in `PROJECT-LOG.md` §Running it; confirm coverage stays ≥80% and record the delta from the T005 baseline — **Done**: all six green; figures and deltas in the Phase 10 entry
- [X] T131 Add the Spec 003 entry to `PROJECT-LOG.md`: what was decided, what measurement contradicted, and what the constitution amendment changed — **Done**: the 2026-10-17 Phase 10 entry, §Spec 003 as a whole
- [X] T132 Push and confirm the workflow in `.github/workflows/` is green on a clean Linux checkout — every figure until then is local and unwitnessed — **Done**: run `39027792782` on `c3912c6`, all three jobs green. Backend 1498 tests at 86.85% (local 95.90%), frontend 829. The run before it (`39014174912`) was red on the scan job only, cleared by the pyjwt/urllib3 lock bump

> **Two lines completed T128–T132.** Spec 003's Phase 10 ran twice in parallel after `ed585aa`: once on `003-target-management-qtlxop`, merged to `master` through PRs #1–#3, and once on this branch. They were merged on 2026-10-17; the notes above are this branch's evidence, and `PROJECT-LOG.md` carries both.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies
- **Foundational (Phase 2)**: depends on Setup — **BLOCKS every user story**
- **US1 (Phase 3)**: depends on Foundational only
- **US2 (Phase 4)**: depends on Foundational; reads better after US1 exists but is independently testable with seeded rows
- **US3 (Phase 5)** and **US4 (Phase 6)**: both P3, both depend on Foundational, **independent of each other** — the two authorization bases, buildable in parallel
- **US5 (Phase 7)**: depends on Foundational; its precedence tests are most meaningful once US3 or US4 can produce an eligible host
- **US6 (Phase 8)**, **US7 (Phase 9)**: depend on Foundational
- **Polish (Phase 10)**: depends on all desired stories

### The one shared file, and how stories stay independent

`eligibility.py` is touched by **US1 (T036)**, US3 (T073, T073a), US4 (T089), US5 (T101), US6 (T113) and US7 (T120). T029 builds it **fails-closed with every rule stubbed**, so each story enables exactly one rule plus its truth-table rows. Stories remain independently testable because the default is deny: a story that has not shipped makes its rule unreachable, never wrong.

**US1 was not on that list until T035 was built, and the correction is the useful part.** T035 requires a created target to answer `no_authorization_basis`, which is reachable only once *something* matches — so US1 enables step 3's exact match and step 4's FR-046 refusal together. It is still one rule per story; what the original list got wrong was assuming the MVP's central safety claim could be stated without any inclusion path existing. It cannot: with nothing able to match, "an attestation is not a basis" has nothing to refuse and the resolver answers `no_matching_target`, which says the tenant never claimed the host.

### Within each user story

- ⚠️ tests for authorization, tenant scoping, and the basis path must be **written and failing** before their implementation task (Principle IV)
- Migration and models before repositories; repositories before services; services before endpoints; endpoints before frontend
- **Component patterns before the screens that consume them** (T046–T050 before T057–T059)

### Parallel Opportunities

- T002, T003, T004 in Setup
- T006–T009 (validation tests) all in parallel; T020–T024 (models) all in parallel
- Once Foundational completes: US3 and US4 can be built by two people simultaneously
- Every ⚠️ test task marked [P] within a story runs in parallel

---

## Parallel Example: Foundational validation core

```bash
Task: "Unit tests for domain normalization in backend/tests/unit/test_target_validation.py"
Task: "Unit tests for address classification — CGNAT and multicast traps"
Task: "Unit tests for range validation — the straddling 203.0.112.0/23 case"
Task: "Unit tests for scheme/port/path stripping"
```

## Parallel Example: the two authorization bases

```bash
# After Phase 2, two developers:
Developer A: Phase 5 (US3) — ownership verification, T062–T076
Developer B: Phase 6 (US4) — authorization grants, T077–T094
```

---

## Implementation Strategy

### MVP (User Story 1 only)

Phase 1 → Phase 2 → Phase 3, then **stop and validate**. The result is a defensible record of what a tenant claims the right to scan, with nothing scannable — which is the correct end state for an MVP under Principle II, not a shortfall.

### Recommended increment order

1. **Setup + Foundational** → validation, schema, fail-closed resolver
2. **US1** → targets exist with attestations (MVP)
3. **US2** → the inventory is workable, and the two Spec 002 component gaps close
4. **US4 before US3** if optimising for the primary personas — a bug bounty scope is the more common basis for the users `PRODUCT.md` names, and it unblocks domains *and* ranges at once. US3 is listed first only because ownership is the stronger proof
5. **US5** → scope can be narrowed
6. **US6, US7** → maintenance and netblocks
7. **Polish** → gates, quickstart, CI

### What "done" means here

Not "all boxes ticked". The quickstart's Definition of Done has 16 items, and the two that carry this spec are: **zero targets scan-eligible on an attestation alone** (SC-013), and **a bug bounty scope workable end to end without DNS control** (SC-015). Everything else supports those.
