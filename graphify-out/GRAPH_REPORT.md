# Graph Report - .  (2026-07-30)

## Corpus Check
- 99 files · ~168,059 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 2381 nodes · 3926 edges · 175 communities (147 shown, 28 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 152 edges (avg confidence: 0.58)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Auth Request & Response Schemas
- Account API — Profile, Password, Sessions
- Access-Token Revocation Cache
- Project Contract Tests
- Account Contract Tests
- Auth Pages — Confirm & Register
- Structured Logging & Redaction
- Frontend TypeScript Config
- Session Idle Window Policy
- Auth API — Eight Operations
- Projects API — Seven Operations
- Audit Actions & Entries
- Dashboard API — Workspace Summary
- ORM Base & UUIDv7 Identifiers
- Settings Pages — Profile & Sessions
- Engines, Sessions & RLS Assertions
- Request Correlation Middleware
- Throttle Unit Tests & Redis Double
- Two-Tier Authentication Throttle
- Projects Page & Delete Confirmation
- Frontend Zod Schemas
- Speckit Workflow Definitions
- Project Model & Lifecycle States
- Test Fixtures & Containers
- Project Lifecycle Tests
- Liveness & Readiness Endpoints
- Email Dispatch Guard
- Session Issue, Rotation & Reuse
- Correlation Propagation Tests
- Log Leakage Tests
- API Client & Refresh Interceptor
- Mail Rate-Limit Tests
- Empty States & Unavailable Panels
- Email Adapters & Templates
- Registration Contract Tests
- Readiness Degradation Tests
- Project Tenant-Isolation Tests
- One-Time Token Tests
- Password Change Tests
- Delete Confirmation Tests
- Cursor Pagination
- Tenant Context & Audit Immutability
- Application Factory & Startup Checks
- One-Time Token Model
- Tenant-Scoped Repository Base
- Project Name Validation
- Session Contract Tests
- Dashboard Contract Tests
- Sign-In Throttling Tests
- Pagination Stability Tests
- Project Name Uniqueness Tests
- ESLint & Frontend Tooling
- Problem Responses & Error Types
- Project Service & Conflicts
- Throttle Metrics & Login Outcomes
- Application Shell & Routing
- get redis
- TestReadiness
- Project Audit Tests
- Dashboard Count Tests
- Infrastructure & CI Quality Gates
- Execution Steps
- archive then reuse
- test cross tenant py
- test session isolation py
- enable tenant rls
- dependencies py
- get settings
- AccessTokenError
- TestResetConfirm
- test dashboard empty state
- test project concurrent create
- test timezone validation py
- tenant client factory
- dependencies
- security py
- test project name length
- RegistrationService
- test registration py
- login
- test activity scoping py
- common ps1
- Spec 001
- preauth py
- metrics py
- test email normalization py
- TestLivenessIsIndependent
- test session idle expiry
- 0006 alembic version grant
- is expired
- update
- reset
- TestLeewayBounds
- TestAuthRolePrivilegeScope
- test metrics emission py
- speckit plan SKILL md
- speckit specify SKILL md
- speckit tasks SKILL md
- ProfileService
- hash token
- session policy py
- RecordingEmailSender
- Speckit Workflow
- config py
- normalize
- contract conftest py
- test user enumeration py
- scripts
- AI Recon Engine Constitution
- Organization as Tenant Boundary
- speckit checklist SKILL md
- env py
- TestUnconfirmed
- speckit clarify SKILL md
- speckit implement SKILL md
- PasswordResetService
- package json
- Quickstart
- 0001 roles py
- test onboarding timings py
- TestReadinessOnMismatch
- TestConfiguredPolicy
- prettierrc json
- speckit constitution SKILL md
- speckit taskstoissues SKILL md
- profile py
- test source threshold is
- TestGuardStaysQuietWhenCorrect
- test control characters are
- audit entries
- create new feature ps1
- mismatched head
- Non Sequential Task IDs
- AGENTS md
- CLAUDE md
- eslint plugin react refresh
- globals
- prettier
- testing library react
- types node
- types react
- typescript
- typescript eslint
- vite
- vite config ts
- DashboardSummary
- Project
- FastAPI
- RuntimeError
- model validator
- DashboardSummary
- Project
- security
- CurrentUser
- Phase 2 Exit Gate
- recon engine backend
- SessionSummary
- Plan Template
- Tasks Template

## God Nodes (most connected - your core abstractions)
1. `AuthThrottle` - 53 edges
2. `PasswordPolicy` - 37 edges
3. `get_settings()` - 34 edges
4. `AuditService` - 34 edges
5. `SessionService` - 25 edges
6. `FakeRedis` - 25 edges
7. `compilerOptions` - 22 edges
8. `Spec 001 — Project Foundation` - 21 edges
9. `Base` - 19 edges
10. `ProjectService` - 19 edges

## Surprising Connections (you probably didn't know these)
- `The HIBP Breach Screen Had No Production Callers` --rationale_for--> `assert_password_acceptable()`  [EXTRACTED]
  PROJECT-LOG.md → backend/src/services/password_policy.py
- `Middleware Order Was The Reverse Of Its Own Comment` --references--> `CorrelationMiddleware`  [EXTRACTED]
  PROJECT-LOG.md → backend/src/core/correlation.py
- `Readiness Failed Everywhere: The Missing alembic_version Grant` --rationale_for--> `check_schema_version()`  [EXTRACTED]
  PROJECT-LOG.md → backend/src/services/readiness.py
- `Pre-Authentication Row Visibility` --semantically_similar_to--> `III. Tenant Isolation by Default`  [INFERRED] [semantically similar]
  specs/001-project-foundation/data-model.md → .specify/memory/constitution.md
- `MFA Has No Owning Specification` --semantically_similar_to--> `Password Policy — 8 chars + composition`  [INFERRED] [semantically similar]
  plan.md → specs/001-project-foundation/spec.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Verification That Reported Success While Asserting Nothing** — project_log_guard_that_always_fires, project_log_inert_cross_tenant_matrix, project_log_alembic_version_grant_defect, project_log_ci_gates_never_executed, project_log_mocked_module_coverage_hole [EXTRACTED 0.95]
- **Code Written And Never Invoked** — project_log_defined_but_never_emitted, project_log_breach_screen_never_wired, project_log_fr031_no_request_logging [EXTRACTED 0.90]
- **Runbook Decisions An Operator Acts On** — docs_operations_liveness_never_checks_dependencies, docs_operations_redis_outage_is_a_security_event, docs_operations_nat_throttle_false_positive, docs_operations_probe_bodies_name_classes_only [EXTRACTED 0.90]
- **Tenant Isolation Defense in Depth** — specify_memory_constitution_tenant_isolation_by_default, specs_001_project_foundation_research_r2_tenant_isolation, specs_001_project_foundation_spec_tenant_boundary, specs_001_project_foundation_data_model_preauth_row_visibility, specs_001_project_foundation_spec_sc_005_cross_tenant [EXTRACTED 1.00]
- **Authentication Flow** — specs_001_project_foundation_spec_us1, specs_001_project_foundation_data_model_users, specs_001_project_foundation_data_model_sessions, specs_001_project_foundation_data_model_one_time_tokens, specs_001_project_foundation_spec_password_policy, specs_001_project_foundation_spec_session_idle_timeout, specs_001_project_foundation_spec_enumeration_resistance [EXTRACTED 1.00]
- **Quality Gates Before Merge** — github_workflows_ci_ci_pipeline, github_workflows_ci_coverage_gate, specs_001_project_foundation_checklists_requirements_requirements_checklist, specify_memory_constitution_risk_tiered_test_discipline [EXTRACTED 1.00]

## Communities (175 total, 28 thin omitted)

### Community 0 - "Auth Request & Response Schemas"
Cohesion: 0.06
Nodes (47): AsyncClient, AcceptedResponse, ConfirmEmailRequest, EmailRequest, LoginRequest, PasswordResetConfirmRequest, BaseModel, T072 — request and response models for the auth endpoints. Mirrors… (+39 more)

### Community 1 - "Account API — Profile, Password, Sessions"
Cohesion: 0.07
Nodes (52): change_password(), get_me(), list_sessions(), ClientIP, CurrentPrincipal, get, Organization, patch (+44 more)

### Community 2 - "Access-Token Revocation Cache"
Cohesion: 0.08
Nodes (28): Redis, UUID, Immediate access-token revocation. **Design note — a reconciliation made during…, T168 — every key is tenant-namespaced (Constitution III). The organization…, Individual sign-out or a user ending one session from the settings page., Invalidate every access token this user holds that was issued before now. Used…, RevocationCache, _session_key() (+20 more)

### Community 3 - "Project Contract Tests"
Cohesion: 0.05
Nodes (14): auth(), project(), fixture, parametrize, T082 — contract tests for all seven project operations. Every operation is…, A no-op rename must not collide with itself., FR-021 — creator and timestamps are part of the documented response., TestArchiveAndRestore (+6 more)

### Community 4 - "Account Contract Tests"
Cohesion: 0.06
Nodes (13): auth(), fixture, parametrize, T109 — contract tests for the six account operations (FR-025 to FR-028).…, FR-032. The user row holds `password_hash`; a `from_attributes` model that…, The contract types it `[string, 'null']`, so null is a value, not an omission., `minProperties: 1`. Accepting it returns 200 and an unchanged user, which reads…, TestAuthenticationRequired (+5 more)

### Community 5 - "Auth Pages — Confirm & Register"
Cohesion: 0.10
Nodes (24): RFC-9457, ConfirmEmailPage(), Status, RegisterPage(), Rule, RULES, ResetPasswordPage(), RULES (+16 more)

### Community 6 - "Structured Logging & Redaction"
Cohesion: 0.09
Nodes (26): add_logger_name(), build_processor_chain(), configure_logging(), _key_is_sensitive(), Any, T025 / T027 — structured JSON logging with mandatory redaction. Constitution…, Record the emitting module, tolerating loggers that carry no ``name``.…, Assemble the chain. Redaction is always the final dict-level processor. (+18 more)

### Community 7 - "Frontend TypeScript Config"
Cohesion: 0.06
Nodes (33): @testing-library/jest-dom, compilerOptions, allowImportingTsExtensions, baseUrl, esModuleInterop, exactOptionalPropertyTypes, isolatedModules, jsx (+25 more)

### Community 8 - "Session Idle Window Policy"
Cohesion: 0.08
Nodes (15): _at(), datetime, parametrize, T144 — session idle window (FR-008, clarified 2026-07-29). A session expires…, Finding N4 — rotation must be distinguishable from a sign-out., The two drifted before: the model declared reasons the database never had.…, Rows read back from PostgreSQL can arrive tz-naive depending on the driver…, The superseded 14-day refresh lifetime is a *different* rule, not a looser… (+7 more)

### Community 9 - "Auth API — Eight Operations"
Cohesion: 0.17
Nodes (29): AcceptedResponse, confirm_email(), confirm_password_reset(), login(), logout(), ClientIP, CurrentPrincipal, post (+21 more)

### Community 10 - "Projects API — Seven Operations"
Cohesion: 0.19
Nodes (29): alias, archive_project(), create_project(), delete_project(), get_project(), list_projects(), ClientIP, CurrentPrincipal (+21 more)

### Community 11 - "Audit Actions & Entries"
Cohesion: 0.11
Nodes (20): AuditAction, AuditEntry, AuditOutcome, AuditAction, The 16 auditable actions. Order matches the CR-Audit table in spec.md., AuditMetadataError, _current_correlation_uuid(), Any (+12 more)

### Community 12 - "Dashboard API — Workspace Summary"
Cohesion: 0.11
Nodes (24): CurrentPrincipal, get, TenantSession, T105 — the workspace summary endpoint (FR-022). One operation. Mounted by…, summary(), DashboardSummary, ProjectsPanel, BaseModel (+16 more)

### Community 13 - "ORM Base & UUIDv7 Identifiers"
Cohesion: 0.11
Nodes (21): Base, Declarative base for all ORM models., new_id(), UUID, UUIDv7 primary keys. Time-ordered, so they cluster well in B-tree indexes, and…, RFC 9562 §5.7: 48-bit big-endian Unix epoch milliseconds, then random bits., _uuid7_fallback(), AuditEntry (+13 more)

### Community 14 - "Settings Pages — Profile & Sessions"
Cohesion: 0.11
Nodes (21): describeAction(), formatWhen(), SessionsPage(), SettingsPage(), changePassword(), fetchCurrentUser(), listSecurityActivity(), listSessions() (+13 more)

### Community 15 - "Engines, Sessions & RLS Assertions"
Cohesion: 0.11
Nodes (22): async_sessionmaker, AsyncEngine, assert_row_level_security(), current_org_context(), durable_tenant_transaction(), get_auth_engine(), get_engine(), get_sessionmaker() (+14 more)

### Community 16 - "Request Correlation Middleware"
Cohesion: 0.10
Nodes (16): bind_request_context(), _coerce_request_id(), CorrelationMiddleware, get_correlation_id(), Request, Response, T026 — request correlation. FR-031 and SC-007: an operator must be able to…, Reuse a caller-supplied identifier only when it is a well-formed UUID. A… (+8 more)

### Community 17 - "Throttle Unit Tests & Redis Double"
Cohesion: 0.11
Nodes (11): FakePipeline, FakeRedis, Any, FakePipeline, fixture, T143 — flat failed-sign-in throttle (FR-010, clarified 2026-07-29). The…, Pin the two behaviours the assertions above actually rely on., Minimal in-memory stand-in for the operations AuthThrottle uses. (+3 more)

### Community 18 - "Two-Tier Authentication Throttle"
Cohesion: 0.15
Nodes (9): AuthThrottle, Increment the failure counter, applying the flat throttle at the threshold.…, ThrottleState, asyncio, A permanent lock is a denial-of-service primitive against a known address., Otherwise the throttle is bypassed by varying capitalisation., This is the credential-stuffing case the account tier cannot see., TestAccountTier (+1 more)

### Community 19 - "Projects Page & Delete Confirmation"
Cohesion: 0.13
Nodes (19): ConfirmDelete(), ConfirmDeleteProps, ProjectsPage(), archiveProject(), createProject(), deleteProject(), listProjects(), Project (+11 more)

### Community 20 - "Frontend Zod Schemas"
Cohesion: 0.10
Nodes (25): CurrentUser, currentUserSchema, DashboardSummary, dashboardSummarySchema, loginSchema, passwordSchema, Problem, problemSchema (+17 more)

### Community 21 - "Speckit Workflow Definitions"
Cohesion: 0.08
Nodes (25): 1. Initialize Analysis Context, 2. Load Artifacts (Progressive Disclosure), 3. Build Semantic Models, 4. Detection Passes (Token-Efficient Analysis), 5. Severity Assignment, 6. Produce Compact Analysis Report, 7. Provide Next Actions, 8. Offer Remediation (+17 more)

### Community 22 - "Project Model & Lifecycle States"
Cohesion: 0.13
Nodes (17): Project, ProjectStatus, Base, T090 — a named container within an organization (FR-016 to FR-021). Holds no…, normalize_name(), ProjectRepository, datetime, Project (+9 more)

### Community 23 - "Test Fixtures & Containers"
Cohesion: 0.13
Nodes (25): api_client(), app_session(), auth_role_session(), _baseline_env(), clean_redis(), configured_environment(), database_urls(), organization_a() (+17 more)

### Community 24 - "Project Lifecycle Tests"
Cohesion: 0.13
Nodes (10): auth(), _create(), fixture, T086 — every transition in the project state machine (data-model.md, FR-019 to…, FR-021 — record who created each project and when it was last modified., FR-020 — archive already covers "hide but keep". A second soft-delete tier…, TestDeleteFromEitherState, TestForwardTransitions (+2 more)

### Community 25 - "Liveness & Readiness Endpoints"
Cohesion: 0.13
Nodes (21): health(), Any, get, Response, T039 — liveness and readiness (FR-029, FR-030). The two probes answer different…, ready(), check_cache(), check_database() (+13 more)

### Community 26 - "Email Dispatch Guard"
Cohesion: 0.17
Nodes (13): _guard_email_dispatch(), Bound how much mail one address can be made to receive, and one source can…, _cap(), asyncio, Unit coverage for the mail-dispatch guard (findings N1/N2).…, Each address is under its own cap, so only the source tier catches bulk use., `client_ip` can yield nothing; that must not raise or bypass the address cap., Structural: the signature accepts only an address and a source, so there is no… (+5 more)

### Community 27 - "Session Issue, Rotation & Reuse"
Cohesion: 0.15
Nodes (15): build_refresh_token(), IssuedSession, AsyncSession, datetime, Exception, Session, UUID, T075 — session issue, rotation, reuse detection, and revocation (research.md… (+7 more)

### Community 28 - "Correlation Propagation Tests"
Cohesion: 0.12
Nodes (14): _json_lines(), Any, parametrize, T126 — correlation identifiers propagate into the logs (FR-031, SC-007).…, `clear_contextvars` on the way in is what makes this true. Without it a pooled…, Constitution VI requires `organization_id` and `user_id` on log records where…, FR-031. The regression that motivated this file: this asserted nothing for four…, The line an operator actually goes looking for. (+6 more)

### Community 29 - "Log Leakage Tests"
Cohesion: 0.16
Nodes (12): _assert_absent(), _capture(), T127 — no credential material reaches the logs (SC-008, FR-032). SC-008 asks…, The throttle path writes an audit entry and a warning — both are places a…, A reset token in a log line is a full account takeover for anyone with log…, Complements the value scan: a key named `password` whose value was redacted to…, TestForbiddenKeys, TestPasswordChange (+4 more)

### Community 30 - "API Client & Refresh Interceptor"
Cohesion: 0.14
Nodes (17): ApiError, bootstrap(), getAccessToken(), Listener, listeners, login(), logout(), notify() (+9 more)

### Community 31 - "Mail Rate-Limit Tests"
Cohesion: 0.15
Nodes (13): _cap(), _flush(), Rate limits on the mail-sending endpoints (spec Edge Cases; contract 429s).…, Otherwise an attacker gets `cap` sends per endpoint and simply alternates., Keyed on the normalized address — otherwise capitalisation multiplies the…, The 429 boundary must not become the oracle FR-006 closes., Distinct addresses each stay under the per-address cap, so only the per-source…, Clear throttle state, establishing a known baseline for the assertions below. (+5 more)

### Community 32 - "Empty States & Unavailable Panels"
Cohesion: 0.11
Nodes (14): FirstRunEmptyState(), FirstRunEmptyStateProps, UnavailableCapability(), UnavailableCapabilityProps, DashboardPage(), describeAction(), formatWhen(), GuardProps (+6 more)

### Community 33 - "Email Adapters & Templates"
Cohesion: 0.15
Nodes (16): ABC, build_email_sender(), ConsoleEmailSender, FilesystemEmailSender, get_email_sender(), T043 — email adapters: SMTP for real delivery, sinks for development and tests.…, Test seam — no test may reach a real host (Constitution Principle IV)., Writes the message to the log. Default in CI, where no SMTP host exists. (+8 more)

### Community 34 - "Registration Contract Tests"
Cohesion: 0.09
Nodes (10): parametrize, T054 — contract tests for registration, confirmation, and resend. The load-…, All three return the same shape — otherwise the endpoint confirms which tokens…, Same constant response as registration, for the same reason (FR-006)., The confirmation token exists only in the email (research.md R8)., FR-006 — the caller must learn nothing about whether the address exists., The contract documents 429 on this operation, so something must produce it.…, TestConfirmEmail (+2 more)

### Community 35 - "Readiness Degradation Tests"
Cohesion: 0.11
Nodes (13): _assert_no_internals(), broken_cache(), broken_database(), fixture, MonkeyPatch, T124 — readiness under a failed dependency names classes only (US5 scenario 2,…, A body that grows under failure is a body accumulating error text. The healthy…, Without this, a permanently-cached `not_ready` would satisfy every assertion… (+5 more)

### Community 36 - "Project Tenant-Isolation Tests"
Cohesion: 0.10
Nodes (12): fixture, T083 — cross-tenant isolation for every project route (FR-012, FR-015, SC-005).…, The point of the whole file: a refused write must also be a *no* write. Knowing…, Uniqueness is scoped to the organization, so a 409 here would itself leak that…, Register, confirm, and sign in a brand-new organization. Returns its token., Two independent tenants, plus one project id belonging to the first., Even an error body must not echo anything about the other tenant's row., _signed_in_org() (+4 more)

### Community 37 - "One-Time Token Tests"
Cohesion: 0.11
Nodes (10): _expiry_seconds(), T060 — one-time token semantics (FR-005, FR-011, research.md R8). Confirmation…, Otherwise every link ever mailed stays live, and the oldest leaked one still…, Purpose must be checked, or a confirmation link becomes a password-reset link —…, A reset link is the account-takeover primitive; confirmation is not., The conditional UPDATE ... RETURNING makes this safe without a lock. Two tabs…, TestConfiguredLifetimes, TestResetCompletion (+2 more)

### Community 38 - "Password Change Tests"
Cohesion: 0.19
Nodes (10): _bearer(), T110 — changing a password ends every *other* session and spares the caller…, A failed attempt that still ended every session would be a denial-of-service…, US4 scenario 3. The handler raises, which rolls the transaction back and would…, FR-002 says "at registration and at every password change". A change path with…, The reason column is what an incident responder reads. Recording a forced…, _sign_in(), TestNewPasswordPolicy (+2 more)

### Community 39 - "Delete Confirmation Tests"
Cohesion: 0.15
Nodes (11): auth(), _delete(), project(), fixture, parametrize, T088 — deletion requires the exact current name (FR-020). Deletion is hard and…, The stored name is trimmed, so the comparison trims too — otherwise a user who…, After a rename the old name must stop working — the field exists to prove the… (+3 more)

### Community 40 - "Cursor Pagination"
Cohesion: 0.20
Nodes (9): ValidationFailedError, Cursor, normalize_limit(), Page, T036 — opaque cursor pagination with stable ordering (FR-024). Offset…, parametrize, Unit tests for the security primitives (T021-T023) and pagination (T036). These…, TestIdentifiers (+1 more)

### Community 41 - "Tenant Context & Audit Immutability"
Cohesion: 0.20
Nodes (12): Bind the tenant context for the remainder of the current transaction. Uses…, set_org_context(), _insert_entry(), AsyncSession, security, T031 — the application cannot modify or delete an audit entry (research.md R5).…, Assert the grant state directly, independent of any statement succeeding., The revoke is what makes it true; the trigger catches a careless re-grant. (+4 more)

### Community 42 - "Application Factory & Startup Checks"
Cohesion: 0.20
Nodes (15): close_redis(), create_app(), _include_v1_routers(), lifespan(), T038 / T020 — application factory, middleware wiring, and startup assertions.…, Attach `/api/v1` routers that exist in this build. Imported lazily and…, Raised when the service must not begin serving traffic., StartupCheckError (+7 more)

### Community 43 - "One-Time Token Model"
Cohesion: 0.17
Nodes (13): OneTimeToken, Base, T070 — email confirmation and password reset, unified (research.md R8). One…, TokenPurpose, Password reset completion (FR-011, FR-009). Completing a reset ends every…, IssuedToken, OneTimeTokenService, AsyncSession (+5 more)

### Community 44 - "Tenant-Scoped Repository Base"
Cohesion: 0.15
Nodes (11): OrganizationContext, Any, AsyncSession, UUID, T044 — the tenant-scoped repository base (Constitution Principle III). This…, Proof that the caller established a tenant boundary. Constructed only from an…, Every query starts here. There is no unscoped entry point by design., Stamp the tenant on the way in so a caller cannot create a row elsewhere. The… (+3 more)

### Community 45 - "Project Name Validation"
Cohesion: 0.16
Nodes (7): ProjectCreateRequest, Trims to empty, so it is a nameless project however it was typed., Trimming must not become a way to smuggle an over-long name past the check., Only the edges are noise; "Acme Corp" is a different name from "Acme Corp" as…, TestBoundary, TestDescription, TestLengthIsMeasuredAfterTrimming

### Community 46 - "Session Contract Tests"
Cohesion: 0.11
Nodes (8): T055 — contract tests for sign-in, refresh, and sign-out. Beyond schema and…, A refresh token readable by JavaScript is a refresh token stealable by any XSS…, FR-006 — the response must not reveal that the address is registered., Refresh is how an *expired* access token is replaced, so it cannot itself…, TestLoginFailureModes, TestLogout, TestRefresh, TestTokenResponseShape

### Community 47 - "Dashboard Contract Tests"
Cohesion: 0.11
Nodes (10): auth(), fixture, parametrize, T099 — contract test for `GET /dashboard/summary` (FR-022). One operation, so…, `maxItems: 5` in the contract. The dashboard is a summary, not a listing — `GET…, Signing in produced at least one audited event, so this is never empty., FR-032. The dashboard reads the audit trail, which is allowlisted at write time…, TestAuthenticationRequired (+2 more)

### Community 48 - "Sign-In Throttling Tests"
Cohesion: 0.15
Nodes (10): _fail(), T064 — throttling at the HTTP boundary (FR-010, clarified 2026-07-29). The unit…, CR-Audit item 6 — a throttle trip is the signature of credential stuffing and…, The credential-stuffing case: one guess each against many accounts never trips…, Flat, not exponential — a growing value means the superseded backoff., Otherwise the throttle is bypassed by simply guessing correctly, which is…, A successful sign-in resets the account tier. It deliberately does **not**…, TestAccountThrottle (+2 more)

### Community 49 - "Pagination Stability Tests"
Cohesion: 0.15
Nodes (13): auth(), _create(), _page(), Any, fixture, T102 — project listing ordering is stable across pages under concurrent writes.…, Harder than an insert, and the reason the cursor carries `updated_at`. Renaming…, Ignoring a bad cursor silently restarts from page 1, which looks to the user… (+5 more)

### Community 50 - "Project Name Uniqueness Tests"
Cohesion: 0.11
Nodes (9): auth(), fixture, parametrize, T084 — project name uniqueness (FR-017, data-model.md). Three deliberate…, The partial index only covers active rows, so history can repeat., Interior whitespace is significant — collapsing it would over-collide., TestAcrossOrganizations, TestArchivingFreesTheName (+1 more)

### Community 51 - "ESLint & Frontend Tooling"
Cohesion: 0.11
Nodes (19): eslint, @eslint/js, eslint-plugin-react-hooks, devDependencies, eslint, @eslint/js, eslint-plugin-react-hooks, jsdom (+11 more)

### Community 52 - "Problem Responses & Error Types"
Cohesion: 0.16
Nodes (15): AppError, ForbiddenError, problem_response(), Any, Exception, FastAPI, Request, RateLimitedError (+7 more)

### Community 53 - "Project Service & Conflicts"
Cohesion: 0.32
Nodes (8): ConflictError, NotFoundError, ProjectService, AsyncSession, Project, UUID, Convert a unique-index violation into the same 409 the pre-check gives. The…, Missing and belonging-to-another-tenant are the same answer (FR-012). RLS…

### Community 54 - "Throttle Metrics & Login Outcomes"
Cohesion: 0.14
Nodes (11): _login_outcome(), T167 — the label on `auth_login_attempts_total`. Low, fixed cardinality:…, get_throttle(), T037, T149 — two-tier authentication throttling (FR-010, research.md R6).…, AuthenticationService, AuthFailure, AuthResult, AsyncSession (+3 more)

### Community 55 - "Application Shell & Routing"
Cohesion: 0.15
Nodes (12): App(), queryClient, Shell(), container, AppRoutes(), useAuth(), EMPTY_SUMMARY, mockedApi (+4 more)

### Community 56 - "get redis"
Cohesion: 0.16
Nodes (9): get_redis(), Redis, _actions_written(), _exercise_every_identity_path(), T066 — audit coverage for the eleven identity actions (CR-Audit items 1-11).…, Walk every flow that should produce one of CR-Audit items 1-11., Signing in and resetting a password must not touch project audit actions.…, TestAuditContent (+1 more)

### Community 57 - "TestReadiness"
Cohesion: 0.12
Nodes (9): parametrize, T123 — contract tests for `GET /health` and `GET /ready` (FR-029, FR-030). Both…, An operator probe cannot hold a bearer token, and a probe that 401s reads to an…, US5 scenario 1. A version string tells an unauthenticated caller which CVEs to…, `ready` must be the conjunction, not an independent flag. The two disagreeing…, The containers are up and migrated, so this is the positive case. Without it…, TestLiveness, TestReadiness (+1 more)

### Community 58 - "Project Audit Tests"
Cohesion: 0.15
Nodes (10): _actions_written(), auth(), _exercise_every_project_action(), fixture, T089 — audit coverage for CR-Audit items 12-16 (created, renamed, archived,…, `previous_name` and `project_name` are both allowlisted, and a rename entry…, Walk all five transitions that should each produce an audit entry., The row is hard-deleted, so this entry is the only trace left. (+2 more)

### Community 59 - "Dashboard Count Tests"
Cohesion: 0.21
Nodes (10): _create(), Any, T101 — dashboard counts are accurate, ordered, and scoped to the caller's…, Archiving removes a project from the default view (FR-019). A dashboard that…, The core assertion of this file. Two tenants, different totals, no bleed., The other aggregate on this endpoint reads `audit_entries`. Scoped to the…, Ordering is `updated_at DESC`, which the composite index already serves.…, _register_and_sign_in() (+2 more)

### Community 60 - "Infrastructure & CI Quality Gates"
Cohesion: 0.13
Nodes (17): Local Infrastructure — Postgres, Redis, Mailpit, Frontend HTML Shell, CI Pipeline — Quality Gates, 80% Coverage Gate, Both Trees, V. Resilient Asynchronous Execution, IV. Risk-Tiered Test Discipline, R10 — Structured Logging and Correlation, R11 — Frontend Architecture (+9 more)

### Community 61 - "Execution Steps"
Cohesion: 0.12
Nodes (15): 1. Initialize Convergence Context, 2. Load Artifacts (Progressive Disclosure), 3. Build the Intent Inventory, 4. Assess the Codebase and Classify Findings, 5. Assign Severity, 6. Present the In-Session Findings Summary, 7. Append Convergence Tasks (or report converged), 8. Provide Next Actions (Handoff) (+7 more)

### Community 62 - "archive then reuse"
Cohesion: 0.17
Nodes (9): _archive_then_reuse(), auth(), fixture, T087 — restoring into an occupied name (FR-019). Archiving frees a name, so a…, Archive a project called `name`, then create a new active one with that name., A refused restore must not half-apply., The documented resolution: move the occupant aside, then restore., TestRestoreConflict (+1 more)

### Community 63 - "test cross tenant py"
Cohesion: 0.16
Nodes (11): discover_tenant_routes(), _is_public(), parametrize, T047 — the generated cross-tenant matrix (SC-005). **Why this is generated…, Guards the generator itself. The original version asserted only that…, An actor in organization B must not distinguish "absent" from "not yours"., Enumerate every route that should be confined to one organization. **Read from…, RouteUnderTest (+3 more)

### Community 64 - "test session isolation py"
Cohesion: 0.23
Nodes (9): _bearer(), _new_account(), _own_session_ids(), T111 — one user cannot revoke another's session (FR-012, FR-027). **Test-…, A value that cannot be a session id is a validation failure, not a miss. 400…, The assertion that separates "refused" from "refused *and* had no effect". A…, Absent and not-yours must be indistinguishable, so both are asserted to give…, TestForeignSessionRevocation (+1 more)

### Community 65 - "enable tenant rls"
Cohesion: 0.21
Nodes (11): drop_tenant_rls(), enable_tenant_rls(), grant_app_append_only(), grant_app_crud(), T017 — reusable row-level-security helper for migrations. Every tenant table…, Enable **and force** RLS on ``table`` and install the tenant policy. ``FORCE``…, Full CRUD for the application role. Not used for ``audit_entries``., Insert and read only — the privilege half of append-only (research.md R5).… (+3 more)

### Community 66 - "dependencies py"
Cohesion: 0.19
Nodes (14): _bearer_token(), client_ip(), current_principal(), Principal, AsyncSession, CurrentPrincipal, Request, T018 — request-scoped dependencies, including the tenant boundary.… (+6 more)

### Community 67 - "get settings"
Cohesion: 0.28
Nodes (12): get_settings(), _build_mime(), EmailMessage, confirmation_email(), duplicate_registration_email(), _hours(), _link(), password_changed_email() (+4 more)

### Community 68 - "AccessTokenError"
Cohesion: 0.20
Nodes (10): AccessTokenError, decode_access_token(), issue_access_token(), Any, Exception, Raised when an access token is absent, malformed, expired, or forged., Mint a short-lived access token. Returns ``(token, expires_in_seconds)``.…, `alg: none` is the classic JWT bypass; the decoder pins the algorithm. (+2 more)

### Community 69 - "TestResetConfirm"
Cohesion: 0.13
Nodes (6): parametrize, T056 — contract tests for the password-reset request and completion endpoints.…, A reset that accepted a weak password would be a way around FR-002 — the policy…, The user cannot sign in — that is why they are here., TestResetConfirm, TestResetRequest

### Community 70 - "test dashboard empty state"
Cohesion: 0.16
Nodes (10): auth(), _numeric_values(), Any, fixture, parametrize, T100 — the unavailable panels carry no count of any kind (FR-023, US3 scenario…, Every numeric-looking value reachable in `node`, with its path., The contrast that makes FR-023 coherent. Projects **are** implemented, so zero… (+2 more)

### Community 71 - "test project concurrent create"
Cohesion: 0.13
Nodes (8): auth(), fixture, T085 — two browser tabs doing the same thing at once (spec Edge Cases). The…, A unique-violation must be translated, not leaked. FR-034 forbids exposing…, The guard must be the name, not a coarse lock on the table., TestConcurrentCreate, TestConcurrentDelete, TestConcurrentRename

### Community 72 - "test timezone validation py"
Cohesion: 0.14
Nodes (9): auth(), fixture, parametrize, T113 — the time zone must be a real IANA identifier (FR-025). Validated against…, The column is `String(64)`. A longer value must fail validation rather than…, Nullable-with-a-default would let a formatter receive `None`; the column is…, TestAccepted, TestDefault (+1 more)

### Community 73 - "tenant client factory"
Cohesion: 0.21
Nodes (10): _organization_from(), Any, fixture, UUID, Fixtures for the security tier. `tenant_client_factory` exists because the…, An `api_client` with one organization's bearer token attached. A thin wrapper…, Produce an authenticated client in a brand-new organization, on demand.…, Read the `org` claim without verifying — this is test-side introspection, not… (+2 more)

### Community 74 - "dependencies"
Cohesion: 0.13
Nodes (15): dependencies, @hookform/resolvers, react, react-dom, react-hook-form, react-router-dom, @tanstack/react-query, zod (+7 more)

### Community 75 - "security py"
Cohesion: 0.20
Nodes (9): get_password_service(), is_not_yet_valid(), PasswordHashService, datetime, T021 / T022 / T023 — password hashing, token material, and timing equalization.…, Argon2id hashing with transparent rehash-on-login., T023 — burn an equivalent amount of work for a user that does not exist.…, utcnow() (+1 more)

### Community 76 - "test project name length"
Cohesion: 0.19
Nodes (8): ProjectUpdateRequest, A PATCH with no fields is a request to change nothing. The contract marks this…, _max(), MonkeyPatch, T084a — the clarified 64-character project name limit (FR-017, clarified…, A PATCH with no fields is a request to change nothing — the contract marks it…, TestConfiguredLimit, TestUpdateAppliesTheSameRules

### Community 77 - "RegistrationService"
Cohesion: 0.20
Nodes (9): AsyncSession, User, UUID, T073 — registration (FR-001, FR-013, FR-006). Two properties shape this module:…, Resend. ``None`` for unknown or already-confirmed addresses., Create the organization and its owner in one transaction. ``organization_id``…, RegistrationOutcome, RegistrationService (+1 more)

### Community 78 - "test registration py"
Cohesion: 0.18
Nodes (7): _count(), T057 — registration creates exactly one organization and one owner, atomically.…, FR-006 / US1 scenario 9 — the caller learns nothing, but the real owner is told…, A rejected registration must leave no organization behind. An orphan…, Spec Assumptions: personal organization by default, one member each., TestAtomicCreation, TestAuditAndMail

### Community 79 - "login"
Cohesion: 0.22
Nodes (6): _login(), T062 — refresh rotation and reuse detection (research.md R1). Rotation alone is…, A replay on one device must not sign the user out everywhere — families are…, TestReuseDetection, TestRotation, TestStorage

### Community 80 - "test activity scoping py"
Cohesion: 0.23
Nodes (9): _bearer(), _new_account(), T112 — security activity is the caller's own and nobody else's (US4 scenario 5,…, The predicate that Spec 009 will make load-bearing. A second user is inserted…, The audit row carries `correlation_id`, `ip_address` and `audit_metadata`. The…, Asserted against the database rather than by comparing the two responses: a…, TestCrossOrganization, TestNoLeakageInEntries (+1 more)

### Community 81 - "common ps1"
Cohesion: 0.22
Nodes (10): Find-SpecifyRoot(), Format-SpecKitCommand(), Get-CurrentBranch(), Get-FeaturePathsEnv(), Get-InvokeSeparator(), Get-Python3Command(), Get-RepoRoot(), Resolve-SpecifyInitDir() (+2 more)

### Community 82 - "Spec 001"
Cohesion: 0.15
Nodes (14): Checklist Template, Spec Template, Spec Quality Checklist, API Contract — 24 Operations, projects — Named Container, Project Name — 1 to 64 characters after trim, SC-001 — Under 3 Minutes to Dashboard, SC-002 — First Project Under 30 Seconds (+6 more)

### Community 83 - "preauth py"
Cohesion: 0.23
Nodes (12): auth_session(), get_auth_sessionmaker(), AsyncSession, Session on the narrowly-privileged pre-authentication role., normalize_email(), Lowercase and trim. Deliberately nothing else — see the module docstring., find_organization_for_email(), find_organization_for_token() (+4 more)

### Community 84 - "metrics py"
Cohesion: 0.21
Nodes (9): _Histogram, increment(), _key(), observe(), Any, T041 — operating metrics. Constitution Principle VI: every phase ships with the…, _Registry, snapshot() (+1 more)

### Community 85 - "test email normalization py"
Cohesion: 0.21
Nodes (6): T059 — email identity rules (FR-003, data-model.md). Two decisions are pinned…, Uniqueness is enforced on the normalized form; display keeps the local part as…, TestAliasesAreDistinct, TestCaseInsensitivity, TestDisplayPreservation, _user_count()

### Community 86 - "TestLivenessIsIndependent"
Cohesion: 0.17
Nodes (8): everything_down(), fixture, MonkeyPatch, T125 — liveness stays green while dependencies are down (FR-029, US5 scenario…, The other half of the same assertion: if readiness also stayed 200, the probes…, Stated as one assertion because it is the actual requirement: under a…, Stronger than "returns 200": it must not *check*. A liveness handler that…, TestLivenessIsIndependent

### Community 87 - "test session idle expiry"
Cohesion: 0.26
Nodes (8): _age_sessions(), _login(), T062a — the 30-minute idle window, end to end (FR-008, clarified 2026-07-29).…, Push every live session back in time rather than waiting for the clock., The half a one-sided test would miss., Without the cap, refreshing inside every idle window keeps a stolen session…, TestAbsoluteCap, TestIdleWindow

### Community 88 - "0006 alembic version grant"
Cohesion: 0.17
Nodes (9): 0006 — let the application role read `alembic_version` (FR-030, FR-033). **This…, An Aggregate Leaks A Number, Not A Row, Readiness Failed Everywhere: The Missing alembic_version Grant, The HIBP Breach Screen Had No Production Callers, Four CI Gate Conditions Were Red And Unexecuted, Defined But Never Called: A Recurring Defect Class, A Guard That Always Fires Is Indistinguishable From A Broken One, The Cross-Tenant Matrix Generated Zero Cases (+1 more)

### Community 89 - "is expired"
Cohesion: 0.23
Nodes (6): is_expired(), Expiry check with a bounded tolerance for clock disagreement. Spec Edge Cases:…, Spec Edge Cases — clock skew must not reject a token that is genuinely valid., A few seconds of drift between client and server must not lock a user out., Storage is timestamptz, but a naive value must not silently invert the check., TestClockSkewLeeway

### Community 90 - "update"
Cohesion: 0.23
Nodes (7): Organization, User, The user and their organization. RLS scopes both to the bound tenant., Apply only the fields the request actually named. `fields_set` rather than "is…, Revoke one session **belonging to this user**, reporting whether it did. The…, Revoke every live session and return the ids that were revoked. Returning the…, RevokedReason

### Community 91 - "reset"
Cohesion: 0.24
Nodes (6): T063 — a completed reset ends every existing session (FR-009). Enforced by…, The cutoff must not kill the session the user gets by signing in with their new…, core/revocation.py exists for exactly this. "Your stolen session keeps working…, _reset(), TestAfterReset, TestSessionRevocation

### Community 92 - "TestLeewayBounds"
Cohesion: 0.17
Nodes (4): T061 — clock skew must not invalidate a good token (spec Edge Cases). A small,…, A naive value read as local time would shift expiry by the server's offset —…, TestExpiredTokensAtTheBoundary, TestLeewayBounds

### Community 93 - "TestAuthRolePrivilegeScope"
Cohesion: 0.27
Nodes (6): _existing_tables(), AsyncSession, security, T034 — ``recon_auth`` must reach nothing but what sign-in needs. The narrow…, Pins the column list so a future widening is a deliberate, reviewed change., TestAuthRolePrivilegeScope

### Community 94 - "test metrics emission py"
Cohesion: 0.18
Nodes (11): _declared_metric_constants(), _emission_sites(), parametrize, T167 — a declared metric that nothing emits is not a metric. Phase 2 shipped…, Module-level `UPPER_CASE: str = "..."` assignments in metrics.py., Files under src/ that reference `metrics.<constant>`, excluding its own module., Guard the guard: if the parse silently returns nothing, every case below would…, Two constants sharing a series name silently merge in `snapshot()`. (+3 more)

### Community 95 - "speckit plan SKILL md"
Cohesion: 0.18
Nodes (10): Completion Report, Done When, Key rules, Mandatory Post-Execution Hooks, Outline, Phase 0: Outline & Research, Phase 1: Design & Contracts, Phases (+2 more)

### Community 96 - "speckit specify SKILL md"
Cohesion: 0.18
Nodes (10): Completion Report, Done When, For AI Generation, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, Quick Guidelines, Section Requirements (+2 more)

### Community 97 - "speckit tasks SKILL md"
Cohesion: 0.18
Nodes (10): Checklist Format (REQUIRED), Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Phase Structure, Pre-Execution Checks, Task Generation Rules (+2 more)

### Community 98 - "ProfileService"
Cohesion: 0.25
Nodes (7): get_revocation_cache(), ProfileService, AsyncSession, UUID, Verify, re-hash, and end every other session. Returns the count revoked., End one of the caller's own sessions (FR-027)., Outside the request transaction, because the 401 rolls that back.

### Community 99 - "hash token"
Cohesion: 0.24
Nodes (7): generate_token(), hash_token(), A 256-bit URL-safe random token. Returned to the user exactly once., Digest for storage. The plaintext token exists only in the user's hands., Constant-time comparison — never use ``==`` on secret material., tokens_equal(), TestTokenMaterial

### Community 100 - "session policy py"
Cohesion: 0.35
Nodes (10): absolute_expiry(), _as_utc(), idle_expiry(), is_session_live(), datetime, T146 — session lifetime arithmetic (FR-008, research.md R1). Two independent…, Treat a naive timestamp as UTC. Rows can come back tz-naive depending on the…, When a session goes stale if nothing further happens. (+2 more)

### Community 101 - "RecordingEmailSender"
Cohesion: 0.25
Nodes (6): confirmed_user(), outbox(), Any, Captures outbound mail so tests can follow a link the way a user would.…, A registered, email-confirmed account, created through the public endpoints.…, RecordingEmailSender

### Community 102 - "Speckit Workflow"
Cohesion: 0.18
Nodes (11): Speckit Analyze, Speckit Checklist, Speckit Clarify, Speckit Constitution, Speckit Converge, Speckit Implement, Speckit Plan, Speckit Specify (+3 more)

### Community 103 - "config py"
Cohesion: 0.24
Nodes (8): T013 — typed application settings. Fails fast on missing or malformed…, _clean_name(), ProjectActor, ProjectDeleteRequest, ProjectResponse, BaseModel, T092 — project request and response models. Mirrors `contracts/openapi.yaml`.…, FR-020 — the user reproduces the name rather than clicking through a modal.

### Community 104 - "normalize"
Cohesion: 0.24
Nodes (6): normalize(), Strip the ``/api/v1`` server prefix so both sides compare on the same shape., Contract-to-implementation reconciliation. Runs without a database: it compares…, Anything the app serves must appear in the contract. An undocumented…, The inverse direction — closes as the user stories land., TestContractReconciliation

### Community 105 - "contract conftest py"
Cohesion: 0.31
Nodes (8): _application_operations(), contract(), contract_operations(), Any, fixture, T046 — contract-test harness driven by ``contracts/openapi.yaml``. The contract…, Every documented operation as ``"METHOD /path"``., Enumerate what the application actually serves, via its OpenAPI schema. Read…

### Community 106 - "test user enumeration py"
Cohesion: 0.22
Nodes (4): T058 — the account-enumeration surface (FR-006, research.md R4). Every public…, Constant-shape responses with variable timing still leak. The comparison is…, TestResponseParity, TestTimingParity

### Community 107 - "scripts"
Cohesion: 0.22
Nodes (9): scripts, build, dev, format, lint, preview, test, test:coverage (+1 more)

### Community 108 - "AI Recon Engine Constitution"
Cohesion: 0.22
Nodes (9): MFA Has No Owning Specification, Twelve-Phase Development Roadmap, II. Authorized-Use Reconnaissance, AI Recon Engine Constitution, VII. Grounded, Bounded AI, I. Spec-Driven Incremental Delivery, Constitution Template, R3 — Argon2id and Breach Screening (+1 more)

### Community 109 - "Organization as Tenant Boundary"
Cohesion: 0.42
Nodes (9): III. Tenant Isolation by Default, Phase 1 Data Model — 6 Entities, one_time_tokens — Confirmation and Reset, organizations — Tenant Root, Pre-Authentication Row Visibility, sessions — One Device, One Period, users — Identity Record, R2 — Tenant Isolation Enforcement (+1 more)

### Community 110 - "speckit checklist SKILL md"
Cohesion: 0.25
Nodes (7): Anti-Examples: What NOT To Do, Checklist Purpose: "Unit Tests for English", Example Checklist Types & Sample Items, Execution Steps, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 111 - "env py"
Cohesion: 0.29
Nodes (6): _migration_url(), T015 — Alembic environment, async. Migrations connect as the **owner** role…, Owner connection string, from the environment or the resolved `.env`. The…, _run_migrations(), run_migrations_online(), Connection

### Community 112 - "TestUnconfirmed"
Cohesion: 0.25
Nodes (3): T065 — an unconfirmed account cannot sign in (FR-004). The tension worth…, The specific message is only for someone holding the right password. Otherwise…, TestUnconfirmed

### Community 113 - "speckit clarify SKILL md"
Cohesion: 0.29
Nodes (6): Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, User Input

### Community 114 - "speckit implement SKILL md"
Cohesion: 0.29
Nodes (6): Completion Report, Done When, Mandatory Post-Execution Hooks, Outline, Pre-Execution Checks, User Input

### Community 115 - "PasswordResetService"
Cohesion: 0.33
Nodes (4): PasswordResetService, AsyncSession, User, ``None`` for an unknown address — the caller still returns 202 (FR-006).

### Community 116 - "package json"
Cohesion: 0.29
Nodes (6): name, overrides, vite, private, type, version

### Community 117 - "Quickstart"
Cohesion: 0.29
Nodes (7): README — Setup Entry Point, Quickstart — 9 Validation Scenarios, R4 — Preventing User Enumeration, R8 — One-Time Tokens, Account-Enumeration Resistance, Link Expiry — 24h confirm / 1h reset, SC-005 — Zero Cross-Tenant Observability

### Community 118 - "0001 roles py"
Cohesion: 0.47
Nodes (4): _password_from_url(), _quote_literal(), Read the role password out of the URL the application will actually use.…, upgrade()

### Community 119 - "test onboarding timings py"
Cohesion: 0.33
Nodes (3): T169 — SC-001: landing to a signed-in, empty dashboard in under 3 minutes.…, SC-001 says *empty* dashboard. A first-run user with a seeded example project…, TestFirstRunPath

### Community 120 - "TestReadinessOnMismatch"
Cohesion: 0.33
Nodes (3): The detail belongs in the log. `/ready` is unauthenticated, and a revision…, The operator needs exactly what the caller must not get., TestReadinessOnMismatch

### Community 121 - "TestConfiguredPolicy"
Cohesion: 0.33
Nodes (4): fixture, MonkeyPatch, TestConfiguredPolicy, throttle()

### Community 122 - "prettierrc json"
Cohesion: 0.33
Nodes (5): arrowParens, printWidth, semi, singleQuote, trailingComma

### Community 123 - "speckit constitution SKILL md"
Cohesion: 0.40
Nodes (4): Outline, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 124 - "speckit taskstoissues SKILL md"
Cohesion: 0.40
Nodes (4): Outline, Post-Execution Checks, Pre-Execution Checks, User Input

### Community 125 - "profile py"
Cohesion: 0.40
Nodes (4): CurrentPasswordIncorrectError, Exception, T115 — profile updates and password change (FR-025, FR-026). **The password…, Raised so the router can answer 401 without deciding what to audit.

### Community 126 - "test source threshold is"
Cohesion: 0.40
Nodes (3): MonkeyPatch, R6 records a known risk that the source tier may need raising for NAT. Asserted…, TestConfiguredPolicy

### Community 128 - "test control characters are"
Cohesion: 0.50
Nodes (3): parametrize, A newline in a project name breaks every list, log line, and export that…, TestControlCharacters

### Community 129 - "audit entries"
Cohesion: 0.67
Nodes (4): VI. Observability & Auditability, audit_entries — Append-Only Trail, R5 — Append-Only Audit Trail, 16 Audited Security Actions (CR-Audit)

### Community 133 - "mismatched head"
Cohesion: 0.67
Nodes (3): mismatched_head(), fixture, MonkeyPatch

### Community 134 - "Non Sequential Task IDs"
Cohesion: 0.67
Nodes (3): analyze Compares Documents; converge Compares Documents To Code, Non-Sequential Task IDs Are Deliberate, The Word 'Phase' Means Two Different Things

## Knowledge Gaps
- **243 isolated node(s):** `semi`, `singleQuote`, `printWidth`, `trailingComma`, `arrowParens` (+238 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **28 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `get_redis()` connect `get redis` to `Access-Token Revocation Cache`, `Throttle Metrics & Login Outcomes`, `Test Fixtures & Containers`, `Liveness & Readiness Endpoints`, `Mail Rate-Limit Tests`?**
  _High betweenness centrality (0.140) - this node is a cross-community bridge._
- **Why does `create_app()` connect `Application Factory & Startup Checks` to `contract conftest py`, `test cross tenant py`, `Test Fixtures & Containers`?**
  _High betweenness centrality (0.075) - this node is a cross-community bridge._
- **Why does `get_settings()` connect `get settings` to `Account API — Profile, Password, Sessions`, `Email Adapters & Templates`, `AccessTokenError`, `session policy py`, `Structured Logging & Redaction`, `config py`, `security py`, `One-Time Token Model`, `test project name length`, `Engines, Sessions & RLS Assertions`, `env py`, `is expired`?**
  _High betweenness centrality (0.052) - this node is a cross-community bridge._
- **Are the 13 inferred relationships involving `AuthThrottle` (e.g. with `AuthenticationService` and `AuthFailure`) actually correct?**
  _`AuthThrottle` has 13 INFERRED edges - model-reasoned connections that need verification._
- **Are the 16 inferred relationships involving `PasswordPolicy` (e.g. with `AcceptedResponse` and `ConfirmEmailRequest`) actually correct?**
  _`PasswordPolicy` has 16 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `AuditService` (e.g. with `AuthenticationService` and `AuthFailure`) actually correct?**
  _`AuditService` has 10 INFERRED edges - model-reasoned connections that need verification._
- **Are the 3 inferred relationships involving `SessionService` (e.g. with `PasswordResetService` and `CurrentPasswordIncorrectError`) actually correct?**
  _`SessionService` has 3 INFERRED edges - model-reasoned connections that need verification._