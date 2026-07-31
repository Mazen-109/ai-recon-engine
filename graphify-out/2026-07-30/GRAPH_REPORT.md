# Graph Report - ai recon engine  (2026-07-30)

## Corpus Check
- 210 files · ~161,445 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 2211 nodes · 4201 edges · 141 communities (125 shown, 16 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 213 edges (avg confidence: 0.55)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- _service
- sessions.py
- services/projects.py
- PasswordPolicy
- dependencies.py
- test_projects.py
- adapters.py
- compilerOptions
- get_sessionmaker
- AuditAction
- FakeRedis
- tests/conftest.py
- _create
- Projects.tsx
- dashboard-route.test.tsx
- _flush
- readiness.py
- get_settings
- metrics.py
- TestRegister
- test_project_isolation.py
- set_org_context
- _guard_email_dispatch
- password_reset.py
- AuditService
- test_one_time_tokens.py
- RevocationCache
- schemas.ts
- routes.tsx
- _delete
- normalize
- test_auth_session.py
- _fail
- test_project_name_uniqueness.py
- devDependencies
- enable_tenant_rls
- main.py
- v1/auth.py
- test_audit_projects.py
- AsyncSession
- api.ts
- errors.py
- schemas/project.py
- logging.py
- rate_limit.py
- _archive_then_reuse
- .test_actor_from_other_organization_gets_404
- Spec 001 — Project Foundation
- account.ts
- TestResetConfirm
- test_project_concurrent_create.py
- dependencies
- v1/account.py
- test_registration.py
- _login
- common.ps1
- test_audit_auth.py
- test_email_normalization.py
- test_session_idle_expiry.py
- is_session_live
- _reset
- TestAuthRolePrivilegeScope
- ProjectCreateRequest
- Phase 0 Research — 13 Decisions
- test_metrics_emission.py
- Speckit Workflow — specify to implement
- 80% Coverage Gate, Both Trees
- Dashboard.tsx
- CLAUDE.md
- RecordingEmailSender
- TestDocumentedShape
- test_account.py
- Organization as Tenant Boundary
- v1/projects.py
- scripts
- AI Recon Engine Constitution
- env.py
- get_redis
- AuthThrottle
- TestUnconfirmed
- Implementation Plan — Spec 001
- package.json
- 0001_roles.py
- test_pagination_stability.py
- .prettierrc.json
- speckit-analyze/SKILL.md
- _create
- Failure Audits Must Outlive the Failure
- create-new-feature.ps1
- get_engine
- test_dashboard_empty_state.py
- test_password_breach_check.py
- tenant_client_factory
- jsdom
- @testing-library/jest-dom
- @testing-library/react
- @types/node
- typescript
- vite
- vitest
- @vitest/coverage-v8
- vite.config.ts
- recon-engine-backend
- test_onboarding_timings.py
- health.py
- _bearer
- Execution Steps
- _max
- test_session_isolation.py
- eslint-plugin-react-refresh
- test_timezone_validation.py
- test_activity_scoping.py
- get_auth_sessionmaker
- speckit-plan/SKILL.md
- speckit-specify/SKILL.md
- speckit-tasks/SKILL.md
- test_email_dispatch_guard.py
- contract/conftest.py
- speckit-checklist/SKILL.md
- speckit-clarify/SKILL.md
- speckit-implement/SKILL.md
- speckit-constitution/SKILL.md
- speckit-taskstoissues/SKILL.md
- .test_source_threshold_is_configuration_not_a_literal
- TestTokenMaterial
- AGENTS.md
- globals

## God Nodes (most connected - your core abstractions)
1. `get_settings()` - 74 edges
2. `AuthThrottle` - 53 edges
3. `PasswordPolicy` - 38 edges
4. `AuditService` - 37 edges
5. `AuditAction` - 31 edges
6. `new_id()` - 26 edges
7. `User` - 26 edges
8. `SessionService` - 26 edges
9. `Base` - 25 edges
10. `FakeRedis` - 25 edges

## Surprising Connections (you probably didn't know these)
- `Stale Design Documents Are Worse Than None` --semantically_similar_to--> `Spec Quality Checklist`  [INFERRED] [semantically similar]
  PROJECT-LOG.md → specs/001-project-foundation/checklists/requirements.md
- `Pre-Authentication Row Visibility` --semantically_similar_to--> `III. Tenant Isolation by Default`  [INFERRED] [semantically similar]
  specs/001-project-foundation/data-model.md → .specify/memory/constitution.md
- `Failure Audits Must Outlive the Failure` --semantically_similar_to--> `VI. Observability & Auditability`  [INFERRED] [semantically similar]
  PROJECT-LOG.md → .specify/memory/constitution.md
- `MFA Has No Owning Specification` --semantically_similar_to--> `Password Policy — 8 chars + composition`  [INFERRED] [semantically similar]
  plan.md → specs/001-project-foundation/spec.md
- `80% Coverage Gate, Both Trees` --semantically_similar_to--> `Test-First for Auth and Tenancy`  [INFERRED] [semantically similar]
  .github/workflows/ci.yml → specs/001-project-foundation/tasks.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Tenant Isolation Defense in Depth** — specify_memory_constitution_tenant_isolation_by_default, specs_001_project_foundation_research_r2_tenant_isolation, specs_001_project_foundation_spec_tenant_boundary, specs_001_project_foundation_data_model_preauth_row_visibility, specs_001_project_foundation_spec_sc_005_cross_tenant [EXTRACTED 1.00]
- **Authentication Flow** — specs_001_project_foundation_spec_us1, specs_001_project_foundation_data_model_users, specs_001_project_foundation_data_model_sessions, specs_001_project_foundation_data_model_one_time_tokens, specs_001_project_foundation_spec_password_policy, specs_001_project_foundation_spec_session_idle_timeout, specs_001_project_foundation_spec_enumeration_resistance [EXTRACTED 1.00]
- **Quality Gates Before Merge** — github_workflows_ci_ci_pipeline, github_workflows_ci_coverage_gate, specs_001_project_foundation_tasks_test_first_discipline, specs_001_project_foundation_checklists_requirements_requirements_checklist, specify_memory_constitution_risk_tiered_test_discipline [EXTRACTED 1.00]

## Communities (141 total, 16 thin omitted)

### Community 0 - "_service"
Cohesion: 0.37
Nodes (18): archive_project(), create_project(), delete_project(), get_project(), ClientIP, CurrentPrincipal, patch, post (+10 more)

### Community 1 - "sessions.py"
Cohesion: 0.12
Nodes (22): utcnow(), T069 — one authenticated period of access, one device (research.md R1). The…, RevokedReason, Session, build_refresh_token(), IssuedSession, organization_from_refresh_token(), AsyncSession (+14 more)

### Community 2 - "services/projects.py"
Cohesion: 0.07
Nodes (37): CurrentPrincipal, DashboardSummary, get, TenantSession, T105 — the workspace summary endpoint (FR-022). One operation. Mounted by…, summary(), Project, ProjectStatus (+29 more)

### Community 3 - "PasswordPolicy"
Cohesion: 0.10
Nodes (21): AsyncClient, ValidationFailedError, _validate_password(), assert_password_acceptable(), get_password_policy(), PasswordPolicy, PolicyResult, T024, T148 — password policy and compromised-credential screening.… (+13 more)

### Community 4 - "dependencies.py"
Cohesion: 0.07
Nodes (31): _bearer_token(), client_ip(), current_principal(), Principal, AsyncSession, CurrentPrincipal, Request, T018 — request-scoped dependencies, including the tenant boundary.… (+23 more)

### Community 5 - "test_projects.py"
Cohesion: 0.05
Nodes (14): auth(), project(), fixture, parametrize, T082 — contract tests for all seven project operations. Every operation is…, A no-op rename must not collide with itself., FR-021 — creator and timestamps are part of the documented response., TestArchiveAndRestore (+6 more)

### Community 6 - "adapters.py"
Cohesion: 0.12
Nodes (25): ABC, build_email_sender(), _build_mime(), ConsoleEmailSender, FilesystemEmailSender, get_email_sender(), T043 — email adapters: SMTP for real delivery, sinks for development and tests.…, Writes the message to the log. Default in CI, where no SMTP host exists. (+17 more)

### Community 7 - "compilerOptions"
Cohesion: 0.06
Nodes (32): compilerOptions, allowImportingTsExtensions, baseUrl, esModuleInterop, exactOptionalPropertyTypes, isolatedModules, jsx, lib (+24 more)

### Community 8 - "get_sessionmaker"
Cohesion: 0.22
Nodes (9): current_org_context(), get_sessionmaker(), Read back the bound tenant context. Used by the pool-isolation test (T048)., T048 — a pooled connection must carry no residual tenant context. This is the…, The core guarantee: transaction-local, not connection-local., Exercise the pool directly: bind, release, re-acquire, and check., With no context bound, every RLS policy must match nothing. Fail-closed is the…, TestConnectionIsolation (+1 more)

### Community 9 - "AuditAction"
Cohesion: 0.08
Nodes (28): new_id(), UUID, UUIDv7 primary keys. Time-ordered, so they cluster well in B-tree indexes, and…, RFC 9562 §5.7: 48-bit big-endian Unix epoch milliseconds, then random bits., _uuid7_fallback(), AuditAction, AuditEntry, T029 — the append-only audit trail. ``AuditAction`` is the machine-readable… (+20 more)

### Community 10 - "FakeRedis"
Cohesion: 0.11
Nodes (11): FakePipeline, FakeRedis, Any, FakePipeline, fixture, T143 — flat failed-sign-in throttle (FR-010, clarified 2026-07-29). The…, Pin the two behaviours the assertions above actually rely on., Minimal in-memory stand-in for the operations AuthThrottle uses. (+3 more)

### Community 11 - "tests/conftest.py"
Cohesion: 0.20
Nodes (17): Test seam — no test may reach a real host (Constitution Principle IV)., set_email_sender(), _baseline_env(), configured_environment(), database_urls(), organization_a(), organization_b(), outbox() (+9 more)

### Community 12 - "_create"
Cohesion: 0.13
Nodes (10): auth(), _create(), fixture, T086 — every transition in the project state machine (data-model.md, FR-019 to…, FR-021 — record who created each project and when it was last modified., FR-020 — archive already covers "hide but keep". A second soft-delete tier…, TestDeleteFromEitherState, TestForwardTransitions (+2 more)

### Community 13 - "Projects.tsx"
Cohesion: 0.13
Nodes (19): ConfirmDelete(), ConfirmDeleteProps, ProjectsPage(), archiveProject(), createProject(), deleteProject(), listProjects(), Project (+11 more)

### Community 14 - "dashboard-route.test.tsx"
Cohesion: 0.14
Nodes (13): App(), queryClient, Shell(), container, AppRoutes(), useAuth(), Probe(), EMPTY_SUMMARY (+5 more)

### Community 15 - "_flush"
Cohesion: 0.15
Nodes (13): _cap(), _flush(), Rate limits on the mail-sending endpoints (spec Edge Cases; contract 429s).…, Otherwise an attacker gets `cap` sends per endpoint and simply alternates., Keyed on the normalized address — otherwise capitalisation multiplies the…, The 429 boundary must not become the oracle FR-006 closes., Distinct addresses each stay under the per-address cap, so only the per-source…, Clear throttle state, establishing a known baseline for the assertions below. (+5 more)

### Community 16 - "readiness.py"
Cohesion: 0.23
Nodes (13): check_cache(), check_database(), check_schema_version(), current_db_revision(), DependencyStatus, evaluate_readiness(), expected_head_revision(), _has_alembic_table() (+5 more)

### Community 17 - "get_settings"
Cohesion: 0.05
Nodes (36): get_settings(), T013 — typed application settings. Fails fast on missing or malformed…, get_auth_engine(), Immediate access-token revocation. **Design note — a reconciliation made during…, AccessTokenError, decode_access_token(), is_expired(), is_not_yet_valid() (+28 more)

### Community 18 - "metrics.py"
Cohesion: 0.11
Nodes (12): _Histogram, _key(), observe(), Any, T041 — operating metrics. Constitution Principle VI: every phase ships with the…, _Registry, snapshot(), timed() (+4 more)

### Community 19 - "TestRegister"
Cohesion: 0.09
Nodes (10): parametrize, T054 — contract tests for registration, confirmation, and resend. The load-…, All three return the same shape — otherwise the endpoint confirms which tokens…, Same constant response as registration, for the same reason (FR-006)., The confirmation token exists only in the email (research.md R8)., FR-006 — the caller must learn nothing about whether the address exists., The contract documents 429 on this operation, so something must produce it.…, TestConfirmEmail (+2 more)

### Community 20 - "test_project_isolation.py"
Cohesion: 0.10
Nodes (12): fixture, T083 — cross-tenant isolation for every project route (FR-012, FR-015, SC-005).…, The point of the whole file: a refused write must also be a *no* write. Knowing…, Uniqueness is scoped to the organization, so a 409 here would itself leak that…, Register, confirm, and sign in a brand-new organization. Returns its token., Two independent tenants, plus one project id belonging to the first., Even an error body must not echo anything about the other tenant's row., _signed_in_org() (+4 more)

### Community 21 - "set_org_context"
Cohesion: 0.17
Nodes (30): confirm_email(), confirm_password_reset(), login(), logout(), ClientIP, CurrentPrincipal, post, Request (+22 more)

### Community 22 - "_guard_email_dispatch"
Cohesion: 0.20
Nodes (11): _guard_email_dispatch(), Bound how much mail one address can be made to receive, and one source can…, _cap(), asyncio, Each address is under its own cap, so only the source tier catches bulk use., `client_ip` can yield nothing; that must not raise or bypass the address cap., Structural: the signature accepts only an address and a source, so there is no…, Keyed on the normalized address, or capitalisation multiplies the allowance. (+3 more)

### Community 23 - "password_reset.py"
Cohesion: 0.14
Nodes (18): generate_token(), hash_token(), A 256-bit URL-safe random token. Returned to the user exactly once., Digest for storage. The plaintext token exists only in the user's hands., OneTimeToken, T070 — email confirmation and password reset, unified (research.md R8). One…, TokenPurpose, PasswordResetService (+10 more)

### Community 24 - "AuditService"
Cohesion: 0.07
Nodes (42): Base, T014 / T019 — database engines, session factories, and the RLS startup…, Declarative base for all ORM models., get_revocation_cache(), get_password_service(), AuditOutcome, Organization, normalize_email() (+34 more)

### Community 25 - "test_one_time_tokens.py"
Cohesion: 0.11
Nodes (10): _expiry_seconds(), T060 — one-time token semantics (FR-005, FR-011, research.md R8). Confirmation…, Otherwise every link ever mailed stays live, and the oldest leaked one still…, Purpose must be checked, or a confirmation link becomes a password-reset link —…, A reset link is the account-takeover primitive; confirmation is not., The conditional UPDATE ... RETURNING makes this safe without a lock. Two tabs…, TestConfiguredLifetimes, TestResetCompletion (+2 more)

### Community 26 - "RevocationCache"
Cohesion: 0.09
Nodes (24): Redis, UUID, T168 — every key is tenant-namespaced (Constitution III). The organization…, Individual sign-out or a user ending one session from the settings page., Invalidate every access token this user holds that was issued before now. Used…, RevocationCache, _session_key(), _user_cutoff_key() (+16 more)

### Community 27 - "schemas.ts"
Cohesion: 0.15
Nodes (12): loginSchema, passwordSchema, problemSchema, Project, projectFormSchema, projectListSchema, projectSchema, registerSchema (+4 more)

### Community 28 - "routes.tsx"
Cohesion: 0.12
Nodes (21): ConfirmEmailPage(), Status, RegisterPage(), Rule, RULES, CompleteForm(), RequestForm(), ResetPasswordPage() (+13 more)

### Community 29 - "_delete"
Cohesion: 0.15
Nodes (11): auth(), _delete(), project(), fixture, parametrize, T088 — deletion requires the exact current name (FR-020). Deletion is hard and…, The stored name is trimmed, so the comparison trims too — otherwise a user who…, After a rename the old name must stop working — the field exists to prove the… (+3 more)

### Community 30 - "normalize"
Cohesion: 0.24
Nodes (6): normalize(), Strip the ``/api/v1`` server prefix so both sides compare on the same shape., Contract-to-implementation reconciliation. Runs without a database: it compares…, Anything the app serves must appear in the contract. An undocumented…, The inverse direction — closes as the user stories land., TestContractReconciliation

### Community 31 - "test_auth_session.py"
Cohesion: 0.11
Nodes (8): T055 — contract tests for sign-in, refresh, and sign-out. Beyond schema and…, A refresh token readable by JavaScript is a refresh token stealable by any XSS…, FR-006 — the response must not reveal that the address is registered., Refresh is how an *expired* access token is replaced, so it cannot itself…, TestLoginFailureModes, TestLogout, TestRefresh, TestTokenResponseShape

### Community 32 - "_fail"
Cohesion: 0.15
Nodes (10): _fail(), T064 — throttling at the HTTP boundary (FR-010, clarified 2026-07-29). The unit…, CR-Audit item 6 — a throttle trip is the signature of credential stuffing and…, The credential-stuffing case: one guess each against many accounts never trips…, Flat, not exponential — a growing value means the superseded backoff., Otherwise the throttle is bypassed by simply guessing correctly, which is…, A successful sign-in resets the account tier. It deliberately does **not**…, TestAccountThrottle (+2 more)

### Community 33 - "test_project_name_uniqueness.py"
Cohesion: 0.11
Nodes (9): auth(), fixture, parametrize, T084 — project name uniqueness (FR-017, data-model.md). Three deliberate…, The partial index only covers active rows, so history can repeat., Interior whitespace is significant — collapsing it would over-collide., TestAcrossOrganizations, TestArchivingFreesTheName (+1 more)

### Community 34 - "devDependencies"
Cohesion: 0.11
Nodes (19): eslint, @eslint/js, eslint-plugin-react-hooks, devDependencies, eslint, @eslint/js, eslint-plugin-react-hooks, prettier (+11 more)

### Community 35 - "enable_tenant_rls"
Cohesion: 0.20
Nodes (13): drop_tenant_rls(), enable_tenant_rls(), grant_app_append_only(), grant_app_crud(), T017 — reusable row-level-security helper for migrations. Every tenant table…, Enable **and force** RLS on ``table`` and install the tenant policy. ``FORCE``…, Full CRUD for the application role. Not used for ``audit_entries``., Insert and read only — the privilege half of append-only (research.md R5).… (+5 more)

### Community 36 - "main.py"
Cohesion: 0.24
Nodes (12): dispose_engines(), configure_logging(), close_redis(), create_app(), _include_v1_routers(), lifespan(), FastAPI, RuntimeError (+4 more)

### Community 37 - "v1/auth.py"
Cohesion: 0.25
Nodes (14): _login_outcome(), T077 — the eight authentication operations. Cross-cutting rules applied…, T167 — the label on `auth_login_attempts_total`. Low, fixed cardinality:…, AcceptedResponse, ConfirmEmailRequest, EmailRequest, LoginRequest, PasswordResetConfirmRequest (+6 more)

### Community 38 - "test_audit_projects.py"
Cohesion: 0.15
Nodes (10): _actions_written(), auth(), _exercise_every_project_action(), fixture, T089 — audit coverage for CR-Audit items 12-16 (created, renamed, archived,…, `previous_name` and `project_name` are both allowlisted, and a rename entry…, Walk all five transitions that should each produce an audit entry., The row is hard-deleted, so this entry is the only trace left. (+2 more)

### Community 39 - "AsyncSession"
Cohesion: 0.21
Nodes (10): _insert_entry(), AsyncSession, security, T031 — the application cannot modify or delete an audit entry (research.md R5).…, Assert the grant state directly, independent of any statement succeeding., The revoke is what makes it true; the trigger catches a careless re-grant., Create a real tenant for the entry to reference.…, Insert must work, or the append-only guarantee is just "no audit log". (+2 more)

### Community 40 - "api.ts"
Cohesion: 0.12
Nodes (23): Problem, ApiError, bootstrap(), getAccessToken(), Listener, listeners, login(), logout() (+15 more)

### Community 41 - "errors.py"
Cohesion: 0.12
Nodes (22): AppError, ConflictError, ForbiddenError, NotFoundError, problem_response(), Any, Exception, FastAPI (+14 more)

### Community 42 - "schemas/project.py"
Cohesion: 0.11
Nodes (18): ProjectsPanel, BaseModel, T103 — dashboard response models (FR-022, FR-023). Mirrors…, A dashboard area whose data source belongs to a later specification. Note what…, The one panel with real data behind it, so it reports real numbers. `total`…, UnavailablePanel, ProjectActor, ProjectDeleteRequest (+10 more)

### Community 43 - "logging.py"
Cohesion: 0.10
Nodes (25): add_logger_name(), build_processor_chain(), _key_is_sensitive(), Any, T025 / T027 — structured JSON logging with mandatory redaction. Constitution…, Record the emitting module, tolerating loggers that carry no ``name``.…, Assemble the chain. Redaction is always the final dict-level processor., Drop credential material from a fully-assembled event. Runs last by… (+17 more)

### Community 44 - "rate_limit.py"
Cohesion: 0.40
Nodes (3): get_throttle(), T037, T149 — two-tier authentication throttling (FR-010, research.md R6).…, AsyncSession

### Community 45 - "_archive_then_reuse"
Cohesion: 0.17
Nodes (9): _archive_then_reuse(), auth(), fixture, T087 — restoring into an occupied name (FR-019). Archiving frees a name, so a…, Archive a project called `name`, then create a new active one with that name., A refused restore must not half-apply., The documented resolution: move the occupant aside, then restore., TestRestoreConflict (+1 more)

### Community 46 - ".test_actor_from_other_organization_gets_404"
Cohesion: 0.16
Nodes (11): discover_tenant_routes(), _is_public(), parametrize, security, T047 — the generated cross-tenant matrix (SC-005). **Why this is generated…, Guards the generator itself. The original version asserted only that…, An actor in organization B must not distinguish "absent" from "not yours"., Enumerate every route that should be confined to one organization. **Read from… (+3 more)

### Community 47 - "Spec 001 — Project Foundation"
Cohesion: 0.14
Nodes (16): README — Setup Entry Point, Checklist Template, Spec Template, Spec Quality Checklist, projects — Named Container, Quickstart — 9 Validation Scenarios, Project Name — 1 to 64 characters after trim, SC-001 — Under 3 Minutes to Dashboard (+8 more)

### Community 48 - "account.ts"
Cohesion: 0.09
Nodes (30): CurrentUser, currentUserSchema, SecurityActivityEntry, securityActivitySchema, SessionSummary, sessionSummarySchema, describeAction(), formatWhen() (+22 more)

### Community 49 - "TestResetConfirm"
Cohesion: 0.13
Nodes (6): parametrize, T056 — contract tests for the password-reset request and completion endpoints.…, A reset that accepted a weak password would be a way around FR-002 — the policy…, The user cannot sign in — that is why they are here., TestResetConfirm, TestResetRequest

### Community 50 - "test_project_concurrent_create.py"
Cohesion: 0.13
Nodes (8): auth(), fixture, T085 — two browser tabs doing the same thing at once (spec Edge Cases). The…, A unique-violation must be translated, not leaked. FR-034 forbids exposing…, The guard must be the name, not a coarse lock on the table., TestConcurrentCreate, TestConcurrentDelete, TestConcurrentRename

### Community 51 - "dependencies"
Cohesion: 0.13
Nodes (15): dependencies, @hookform/resolvers, react, react-dom, react-hook-form, react-router-dom, @tanstack/react-query, zod (+7 more)

### Community 52 - "v1/account.py"
Cohesion: 0.07
Nodes (49): change_password(), get_me(), list_sessions(), ClientIP, CurrentPrincipal, get, patch, post (+41 more)

### Community 53 - "test_registration.py"
Cohesion: 0.18
Nodes (7): _count(), T057 — registration creates exactly one organization and one owner, atomically.…, FR-006 / US1 scenario 9 — the caller learns nothing, but the real owner is told…, A rejected registration must leave no organization behind. An orphan…, Spec Assumptions: personal organization by default, one member each., TestAtomicCreation, TestAuditAndMail

### Community 54 - "_login"
Cohesion: 0.22
Nodes (6): _login(), T062 — refresh rotation and reuse detection (research.md R1). Rotation alone is…, A replay on one device must not sign the user out everywhere — families are…, TestReuseDetection, TestRotation, TestStorage

### Community 55 - "common.ps1"
Cohesion: 0.22
Nodes (10): Find-SpecifyRoot(), Format-SpecKitCommand(), Get-CurrentBranch(), Get-FeaturePathsEnv(), Get-InvokeSeparator(), Get-Python3Command(), Get-RepoRoot(), Resolve-SpecifyInitDir() (+2 more)

### Community 56 - "test_audit_auth.py"
Cohesion: 0.21
Nodes (7): _actions_written(), _exercise_every_identity_path(), T066 — audit coverage for the eleven identity actions (CR-Audit items 1-11).…, Walk every flow that should produce one of CR-Audit items 1-11., Signing in and resetting a password must not touch project audit actions.…, TestAuditContent, TestIdentityAuditCoverage

### Community 57 - "test_email_normalization.py"
Cohesion: 0.21
Nodes (6): T059 — email identity rules (FR-003, data-model.md). Two decisions are pinned…, Uniqueness is enforced on the normalized form; display keeps the local part as…, TestAliasesAreDistinct, TestCaseInsensitivity, TestDisplayPreservation, _user_count()

### Community 58 - "test_session_idle_expiry.py"
Cohesion: 0.26
Nodes (8): _age_sessions(), _login(), T062a — the 30-minute idle window, end to end (FR-008, clarified 2026-07-29).…, Push every live session back in time rather than waiting for the clock., The half a one-sided test would miss., Without the cap, refreshing inside every idle window keeps a stolen session…, TestAbsoluteCap, TestIdleWindow

### Community 59 - "is_session_live"
Cohesion: 0.10
Nodes (23): absolute_expiry(), _as_utc(), idle_expiry(), is_session_live(), datetime, T146 — session lifetime arithmetic (FR-008, research.md R1). Two independent…, Treat a naive timestamp as UTC. Rows can come back tz-naive depending on the…, When a session goes stale if nothing further happens. (+15 more)

### Community 60 - "_reset"
Cohesion: 0.24
Nodes (6): T063 — a completed reset ends every existing session (FR-009). Enforced by…, The cutoff must not kill the session the user gets by signing in with their new…, core/revocation.py exists for exactly this. "Your stolen session keeps working…, _reset(), TestAfterReset, TestSessionRevocation

### Community 61 - "TestAuthRolePrivilegeScope"
Cohesion: 0.27
Nodes (6): _existing_tables(), AsyncSession, security, T034 — ``recon_auth`` must reach nothing but what sign-in needs. The narrow…, Pins the column list so a future widening is a deliberate, reviewed change., TestAuthRolePrivilegeScope

### Community 62 - "ProjectCreateRequest"
Cohesion: 0.12
Nodes (11): ProjectCreateRequest, parametrize, T084a — the clarified 64-character project name limit (FR-017, clarified…, Trims to empty, so it is a nameless project however it was typed., Trimming must not become a way to smuggle an over-long name past the check., Only the edges are noise; "Acme Corp" is a different name from "Acme Corp" as…, A newline in a project name breaks every list, log line, and export that…, TestBoundary (+3 more)

### Community 63 - "Phase 0 Research — 13 Decisions"
Cohesion: 0.18
Nodes (12): R10 — Structured Logging and Correlation, R13 — Resolved Technical Context Unknowns, R1 — Session and Token Strategy, R4 — Preventing User Enumeration, R6 — Failed-Attempt Throttling, R8 — One-Time Tokens, R9 — Migrations and Startup Schema Check, Phase 0 Research — 13 Decisions (+4 more)

### Community 64 - "test_metrics_emission.py"
Cohesion: 0.18
Nodes (11): _declared_metric_constants(), _emission_sites(), parametrize, T167 — a declared metric that nothing emits is not a metric. Phase 2 shipped…, Module-level `UPPER_CASE: str = "..."` assignments in metrics.py., Files under src/ that reference `metrics.<constant>`, excluding its own module., Guard the guard: if the parse silently returns nothing, every case below would…, Two constants sharing a series name silently merge in `snapshot()`. (+3 more)

### Community 65 - "Speckit Workflow — specify to implement"
Cohesion: 0.18
Nodes (11): Speckit Analyze, Speckit Checklist, Speckit Clarify, Speckit Constitution, Speckit Converge, Speckit Implement, Speckit Plan, Speckit Specify (+3 more)

### Community 66 - "80% Coverage Gate, Both Trees"
Cohesion: 0.20
Nodes (11): Local Infrastructure — Postgres, Redis, Mailpit, Frontend HTML Shell, CI Pipeline — Quality Gates, 80% Coverage Gate, Both Trees, V. Resilient Asynchronous Execution, IV. Risk-Tiered Test Discipline, Accepted Deviation — Celery Deferred, R11 — Frontend Architecture (+3 more)

### Community 67 - "Dashboard.tsx"
Cohesion: 0.11
Nodes (17): FirstRunEmptyState(), FirstRunEmptyStateProps, UnavailableCapability(), UnavailableCapabilityProps, DashboardSummary, dashboardSummarySchema, UnavailablePanel, DashboardPage() (+9 more)

### Community 69 - "RecordingEmailSender"
Cohesion: 0.29
Nodes (5): confirmed_user(), Any, Captures outbound mail so tests can follow a link the way a user would.…, A registered, email-confirmed account, created through the public endpoints.…, RecordingEmailSender

### Community 70 - "TestDocumentedShape"
Cohesion: 0.11
Nodes (10): auth(), fixture, parametrize, T099 — contract test for `GET /dashboard/summary` (FR-022). One operation, so…, `maxItems: 5` in the contract. The dashboard is a summary, not a listing — `GET…, Signing in produced at least one audited event, so this is never empty., FR-032. The dashboard reads the audit trail, which is allowlisted at write time…, TestAuthenticationRequired (+2 more)

### Community 71 - "test_account.py"
Cohesion: 0.06
Nodes (13): auth(), fixture, parametrize, T109 — contract tests for the six account operations (FR-025 to FR-028).…, FR-032. The user row holds `password_hash`; a `from_attributes` model that…, The contract types it `[string, 'null']`, so null is a value, not an omission., `minProperties: 1`. Accepting it returns 200 and an unchanged user, which reads…, TestAuthenticationRequired (+5 more)

### Community 72 - "Organization as Tenant Boundary"
Cohesion: 0.38
Nodes (10): Stale Design Documents Are Worse Than None, III. Tenant Isolation by Default, Phase 1 Data Model — 6 Entities, one_time_tokens — Confirmation and Reset, organizations — Tenant Root, Pre-Authentication Row Visibility, sessions — One Device, One Period, users — Identity Record (+2 more)

### Community 73 - "v1/projects.py"
Cohesion: 0.16
Nodes (13): alias, Cursor, normalize_limit(), Page, T036 — opaque cursor pagination with stable ordering (FR-024). Offset…, list_projects(), get, Query (+5 more)

### Community 74 - "scripts"
Cohesion: 0.22
Nodes (9): scripts, build, dev, format, lint, preview, test, test:coverage (+1 more)

### Community 75 - "AI Recon Engine Constitution"
Cohesion: 0.22
Nodes (9): MFA Has No Owning Specification, Twelve-Phase Development Roadmap, II. Authorized-Use Reconnaissance, AI Recon Engine Constitution, VII. Grounded, Bounded AI, I. Spec-Driven Incremental Delivery, Constitution Template, R3 — Argon2id and Breach Screening (+1 more)

### Community 76 - "env.py"
Cohesion: 0.29
Nodes (6): _migration_url(), T015 — Alembic environment, async. Migrations connect as the **owner** role…, Owner connection string, from the environment or the resolved `.env`. The…, _run_migrations(), run_migrations_online(), Connection

### Community 77 - "get_redis"
Cohesion: 0.29
Nodes (6): get_redis(), Redis, api_client(), clean_redis(), HTTP client bound to the ASGI app, exercising the real middleware stack. In-…, Flush throttle and revocation state between tests. Throttle counters are the…

### Community 78 - "AuthThrottle"
Cohesion: 0.15
Nodes (9): AuthThrottle, Increment the failure counter, applying the flat throttle at the threshold.…, ThrottleState, asyncio, A permanent lock is a denial-of-service primitive against a known address., Otherwise the throttle is bypassed by varying capitalisation., This is the credential-stuffing case the account tier cannot see., TestAccountTier (+1 more)

### Community 79 - "TestUnconfirmed"
Cohesion: 0.25
Nodes (3): T065 — an unconfirmed account cannot sign in (FR-004). The tension worth…, The specific message is only for someone holding the right password. Otherwise…, TestUnconfirmed

### Community 80 - "Implementation Plan — Spec 001"
Cohesion: 0.29
Nodes (8): Phase 2 Exit Gate, Project Log — Decisions and Reversals, Plan Template, Tasks Template, API Contract — 24 Operations, Implementation Plan — Spec 001, Remediation Phases 2R / 3R / 3V, Task List — 168 Tasks, 10 Phases

### Community 81 - "package.json"
Cohesion: 0.29
Nodes (6): name, overrides, vite, private, type, version

### Community 82 - "0001_roles.py"
Cohesion: 0.47
Nodes (4): _password_from_url(), _quote_literal(), Read the role password out of the URL the application will actually use.…, upgrade()

### Community 83 - "test_pagination_stability.py"
Cohesion: 0.15
Nodes (13): auth(), _create(), _page(), Any, fixture, T102 — project listing ordering is stable across pages under concurrent writes.…, Harder than an insert, and the reason the cursor carries `updated_at`. Renaming…, Ignoring a bad cursor silently restarts from page 1, which looks to the user… (+5 more)

### Community 84 - ".prettierrc.json"
Cohesion: 0.33
Nodes (5): arrowParens, printWidth, semi, singleQuote, trailingComma

### Community 85 - "speckit-analyze/SKILL.md"
Cohesion: 0.08
Nodes (25): 1. Initialize Analysis Context, 2. Load Artifacts (Progressive Disclosure), 3. Build Semantic Models, 4. Detection Passes (Token-Efficient Analysis), 5. Severity Assignment, 6. Produce Compact Analysis Report, 7. Provide Next Actions, 8. Offer Remediation (+17 more)

### Community 86 - "_create"
Cohesion: 0.21
Nodes (10): _create(), Any, T101 — dashboard counts are accurate, ordered, and scoped to the caller's…, Archiving removes a project from the default view (FR-019). A dashboard that…, The core assertion of this file. Two tenants, different totals, no bleed., The other aggregate on this endpoint reads `audit_entries`. Scoped to the…, Ordering is `updated_at DESC`, which the composite index already serves.…, _register_and_sign_in() (+2 more)

### Community 87 - "Failure Audits Must Outlive the Failure"
Cohesion: 0.70
Nodes (5): Failure Audits Must Outlive the Failure, VI. Observability & Auditability, audit_entries — Append-Only Trail, R5 — Append-Only Audit Trail, 16 Audited Security Actions (CR-Audit)

### Community 90 - "get_engine"
Cohesion: 0.33
Nodes (7): AsyncEngine, assert_row_level_security(), get_engine(), RuntimeError, Raised when a tenant table is not protected by forced row-level security., T019 — refuse to serve traffic unless RLS is enabled *and forced* everywhere.…, RowLevelSecurityError

### Community 91 - "test_dashboard_empty_state.py"
Cohesion: 0.16
Nodes (10): auth(), _numeric_values(), Any, fixture, parametrize, T100 — the unavailable panels carry no count of any kind (FR-023, US3 scenario…, Every numeric-looking value reachable in `node`, with its path., The contrast that makes FR-023 coherent. Projects **are** implemented, so zero… (+2 more)

### Community 92 - "test_password_breach_check.py"
Cohesion: 0.14
Nodes (17): _hibp_enabled(), _hibp_transport(), _policy(), asyncio, fixture, MonkeyPatch, T142 — the breach check is load-bearing under a composition policy (research.md…, Fail-open is deliberate (research.md R3). An unreachable third party must not… (+9 more)

### Community 93 - "tenant_client_factory"
Cohesion: 0.21
Nodes (10): _organization_from(), Any, fixture, UUID, Fixtures for the security tier. `tenant_client_factory` exists because the…, An `api_client` with one organization's bearer token attached. A thin wrapper…, Produce an authenticated client in a brand-new organization, on demand.…, Read the `org` claim without verifying — this is test-side introspection, not… (+2 more)

### Community 117 - "test_onboarding_timings.py"
Cohesion: 0.33
Nodes (3): T169 — SC-001: landing to a signed-in, empty dashboard in under 3 minutes.…, SC-001 says *empty* dashboard. A first-run user with a seeded example project…, TestFirstRunPath

### Community 118 - "health.py"
Cohesion: 0.33
Nodes (6): health(), Any, get, Response, T039 — liveness and readiness (FR-029, FR-030). The two probes answer different…, ready()

### Community 119 - "_bearer"
Cohesion: 0.19
Nodes (10): _bearer(), T110 — changing a password ends every *other* session and spares the caller…, A failed attempt that still ended every session would be a denial-of-service…, US4 scenario 3. The handler raises, which rolls the transaction back and would…, FR-002 says "at registration and at every password change". A change path with…, The reason column is what an incident responder reads. Recording a forced…, _sign_in(), TestNewPasswordPolicy (+2 more)

### Community 120 - "Execution Steps"
Cohesion: 0.12
Nodes (15): 1. Initialize Convergence Context, 2. Load Artifacts (Progressive Disclosure), 3. Build the Intent Inventory, 4. Assess the Codebase and Classify Findings, 5. Assign Severity, 6. Present the In-Session Findings Summary, 7. Append Convergence Tasks (or report converged), 8. Provide Next Actions (Handoff) (+7 more)

### Community 121 - "_max"
Cohesion: 0.40
Nodes (3): _max(), MonkeyPatch, TestConfiguredLimit

### Community 122 - "test_session_isolation.py"
Cohesion: 0.23
Nodes (9): _bearer(), _new_account(), _own_session_ids(), T111 — one user cannot revoke another's session (FR-012, FR-027). **Test-…, A value that cannot be a session id is a validation failure, not a miss. 400…, The assertion that separates "refused" from "refused *and* had no effect". A…, Absent and not-yours must be indistinguishable, so both are asserted to give…, TestForeignSessionRevocation (+1 more)

### Community 124 - "test_timezone_validation.py"
Cohesion: 0.14
Nodes (9): auth(), fixture, parametrize, T113 — the time zone must be a real IANA identifier (FR-025). Validated against…, The column is `String(64)`. A longer value must fail validation rather than…, Nullable-with-a-default would let a formatter receive `None`; the column is…, TestAccepted, TestDefault (+1 more)

### Community 125 - "test_activity_scoping.py"
Cohesion: 0.23
Nodes (9): _bearer(), _new_account(), T112 — security activity is the caller's own and nobody else's (US4 scenario 5,…, The predicate that Spec 009 will make load-bearing. A second user is inserted…, The audit row carries `correlation_id`, `ip_address` and `audit_metadata`. The…, Asserted against the database rather than by comparing the two responses: a…, TestCrossOrganization, TestNoLeakageInEntries (+1 more)

### Community 126 - "get_auth_sessionmaker"
Cohesion: 0.20
Nodes (12): async_sessionmaker, auth_session(), get_auth_sessionmaker(), AsyncSession, Session on the narrowly-privileged pre-authentication role., app_session(), auth_role_session(), owner_session() (+4 more)

### Community 127 - "speckit-plan/SKILL.md"
Cohesion: 0.18
Nodes (10): Completion Report, Done When, Key rules, Mandatory Post-Execution Hooks, Outline, Phase 0: Outline & Research, Phase 1: Design & Contracts, Phases (+2 more)

### Community 128 - "speckit-specify/SKILL.md"
Cohesion: 0.18
Nodes (10): Completion Report, Done When, For AI Generation, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, Quick Guidelines, Section Requirements (+2 more)

### Community 129 - "speckit-tasks/SKILL.md"
Cohesion: 0.18
Nodes (10): Checklist Format (REQUIRED), Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Phase Structure, Pre-Execution Checks, Task Generation Rules (+2 more)

### Community 130 - "test_email_dispatch_guard.py"
Cohesion: 0.27
Nodes (7): RateLimitedError, fixture, MonkeyPatch, Unit coverage for the mail-dispatch guard (findings N1/N2).…, TestConfiguredPolicy, TestEnumerationParity, throttle()

### Community 131 - "contract/conftest.py"
Cohesion: 0.31
Nodes (8): _application_operations(), contract(), contract_operations(), Any, fixture, T046 — contract-test harness driven by ``contracts/openapi.yaml``. The contract…, Every documented operation as ``"METHOD /path"``., Enumerate what the application actually serves, via its OpenAPI schema. Read…

### Community 132 - "speckit-checklist/SKILL.md"
Cohesion: 0.25
Nodes (7): Anti-Examples: What NOT To Do, Checklist Purpose: "Unit Tests for English", Example Checklist Types & Sample Items, Execution Steps, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 133 - "speckit-clarify/SKILL.md"
Cohesion: 0.29
Nodes (6): Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, User Input

### Community 134 - "speckit-implement/SKILL.md"
Cohesion: 0.29
Nodes (6): Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, User Input

### Community 135 - "speckit-constitution/SKILL.md"
Cohesion: 0.40
Nodes (4): Outline, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 136 - "speckit-taskstoissues/SKILL.md"
Cohesion: 0.40
Nodes (4): Outline, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 137 - ".test_source_threshold_is_configuration_not_a_literal"
Cohesion: 0.40
Nodes (3): MonkeyPatch, R6 records a known risk that the source tier may need raising for NAT. Asserted…, TestConfiguredPolicy

## Knowledge Gaps
- **247 isolated node(s):** `recon-engine-backend`, `_Registry`, `semi`, `singleQuote`, `printWidth` (+242 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **16 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `get_settings()` connect `get_settings` to `test_email_dispatch_guard.py`, `PasswordPolicy`, `adapters.py`, `.test_source_threshold_is_configuration_not_a_literal`, `FakeRedis`, `tests/conftest.py`, `_flush`, `set_org_context`, `_guard_email_dispatch`, `password_reset.py`, `AuditService`, `RevocationCache`, `main.py`, `v1/auth.py`, `schemas/project.py`, `logging.py`, `rate_limit.py`, `v1/account.py`, `is_session_live`, `ProjectCreateRequest`, `env.py`, `get_redis`, `AuthThrottle`, `get_engine`, `test_password_breach_check.py`, `_max`?**
  _High betweenness centrality (0.216) - this node is a cross-community bridge._
- **Why does `AuditAction` connect `AuditAction` to `services/projects.py`, `v1/auth.py`, `errors.py`, `password_reset.py`, `AuditService`, `test_audit_auth.py`?**
  _High betweenness centrality (0.035) - this node is a cross-community bridge._
- **Why does `get_sessionmaker()` connect `get_sessionmaker` to `dependencies.py`, `tests/conftest.py`, `set_org_context`, `AuditService`, `get_engine`, `get_auth_sessionmaker`?**
  _High betweenness centrality (0.026) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `AuthThrottle` (e.g. with `AuthenticationService` and `AuthFailure`) actually correct?**
  _`AuthThrottle` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Are the 17 inferred relationships involving `PasswordPolicy` (e.g. with `AcceptedResponse` and `ConfirmEmailRequest`) actually correct?**
  _`PasswordPolicy` has 17 INFERRED edges - model-reasoned connections that need verification._
- **Are the 13 inferred relationships involving `AuditService` (e.g. with `AuditAction` and `AuditEntry`) actually correct?**
  _`AuditService` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Are the 16 inferred relationships involving `AuditAction` (e.g. with `Base` and `AuditMetadataError`) actually correct?**
  _`AuditAction` has 16 INFERRED edges - model-reasoned connections that need verification._