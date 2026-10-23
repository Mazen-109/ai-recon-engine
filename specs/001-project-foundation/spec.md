# Feature Specification: Project Foundation

**Feature Branch**: `001-project-foundation`

**Created**: 2026-07-29

**Status**: Draft

**Input**: User description: "for Spec 001 in plan.md file"

Roadmap source: `plan.md` → Phase 1 — Foundation → Spec 001 - Project Foundation.
Scope covers: User Registration, User Authentication, User Profiles, Project Management,
Dashboard, Database Initialization, Basic Settings, Logging, Health Check Endpoint.
Deliverable: users can create an account, sign in, create projects, and access their dashboard.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Get an account and sign in (Priority: P1)

A security researcher discovers the platform and wants to start using it. They create an
account with an email address and password, confirm they own that email address, and sign in.
On a later visit they sign back in, and if they have forgotten their password they can reset it
themselves. They can sign out, and signing out ends that session immediately.

**Why this priority**: Nothing else in the platform is reachable without an identity. Every
later story, and every later specification in the roadmap, depends on knowing who is acting and
which organization they belong to. This is the smallest slice that delivers standalone value:
an account the user owns and can return to.

**Independent Test**: Register a new account, confirm the email address, sign out, sign back in,
reset the password, and sign in with the new password — all without any other feature existing.

**Acceptance Scenarios**:

1. **Given** a visitor with no account, **When** they submit a valid email address and a password
   meeting the strength policy, **Then** an unconfirmed account is created and a confirmation
   message is sent to that address.
2. **Given** an unconfirmed account, **When** the user follows the confirmation link before it
   expires, **Then** the account becomes active and the user can sign in.
3. **Given** an unconfirmed account, **When** the user attempts to sign in, **Then** access is
   refused with a message explaining that confirmation is required and offering to resend it.
4. **Given** an active account, **When** the user submits correct credentials, **Then** they are
   signed in and returned to their dashboard.
5. **Given** an active account, **When** the user submits an incorrect password, **Then** access
   is refused with a message that does not reveal whether the email address is registered.
6. **Given** repeated failed sign-in attempts for one account or from one source, **When** the
   threshold is crossed, **Then** further attempts are throttled and the events are recorded.
7. **Given** a signed-in user, **When** they sign out, **Then** the session is ended immediately
   and cannot be reused.
8. **Given** a user who has forgotten their password, **When** they request a reset and follow
   the emailed link before it expires, **Then** they can set a new password, all existing
   sessions are ended, and the reset link cannot be used again.
9. **Given** an email address that is already registered, **When** someone attempts to register
   it again, **Then** the response does not confirm or deny that the address exists, and the
   genuine owner is notified.

---

### User Story 2 - Organize work into projects (Priority: P2)

A signed-in user creates a project to represent a client engagement, a bug bounty program, or an
internal estate. They name it, describe it, and later rename, archive, or delete it. Projects are
the container that targets, scans, and findings will attach to in later specifications.

**Why this priority**: This is the first piece of durable user-owned data and the anchor every
later phase hangs from. It cannot precede US1 because a project must belong to someone.

**Independent Test**: Sign in, create a project, rename it, archive it, restore it, and delete
it. Confirm from a second account that neither the project nor its name is visible.

**Acceptance Scenarios**:

1. **Given** a signed-in user, **When** they create a project with a name, **Then** the project
   is created inside their organization and appears in their project list.
2. **Given** a project name already used within the same organization, **When** the user creates
   another project with that name, **Then** the request is refused with a clear message.
3. **Given** an existing project, **When** the user edits its name or description, **Then** the
   change is saved and immediately reflected in the project list.
4. **Given** an existing project, **When** the user archives it, **Then** it is hidden from the
   default project list, remains retrievable, and can be restored.
5. **Given** an existing project, **When** the user deletes it, **Then** they must confirm the
   action, and after confirmation the project is no longer retrievable.
6. **Given** a project belonging to another organization, **When** a user requests it directly by
   its identifier, **Then** access is refused and the response does not reveal whether that
   project exists.

---

### User Story 3 - See the state of the workspace at a glance (Priority: P3)

After signing in, the user lands on a dashboard summarizing their workspace: their projects,
how many there are, when each was last touched, and clear next actions. Because scanning does not
yet exist, the dashboard presents honest empty states rather than placeholder data.

**Why this priority**: It turns a set of working operations into a usable product and is the
surface later phases extend with scan, finding, and asset summaries. It depends on US2 having
something to display.

**Independent Test**: Sign in with no projects and confirm a first-run empty state with a call to
action; create three projects and confirm all three are summarized with accurate counts and
timestamps.

**Acceptance Scenarios**:

1. **Given** a newly confirmed account with no projects, **When** the user opens the dashboard,
   **Then** they see a first-run empty state explaining what to do next.
2. **Given** a user with several projects, **When** they open the dashboard, **Then** each project
   is listed with its name, description, and last-updated time, and the project count is accurate.
3. **Given** a user with more projects than fit on one screen, **When** they open the dashboard,
   **Then** results are paginated or progressively loaded, and ordering is stable across pages.
4. **Given** capabilities that arrive in later specifications, **When** the user views the
   dashboard, **Then** areas reserved for scan and finding summaries state that no data exists yet
   rather than showing fabricated or zeroed metrics.
5. **Given** a signed-out visitor, **When** they request the dashboard directly, **Then** they are
   sent to sign in and returned to the dashboard afterwards.

---

### User Story 4 - Manage profile and account settings (Priority: P4)

The user maintains their display name and time zone, changes their password, reviews their active
sessions and signs out of any of them, and reviews recent security activity on their account.

**Why this priority**: Necessary for a credible product and for account hygiene, but the platform
is usable without it. It depends only on US1.

**Independent Test**: Sign in, update the display name and time zone, change the password, and
confirm that other sessions are ended and the changes persist across a fresh sign-in.

**Acceptance Scenarios**:

1. **Given** a signed-in user, **When** they update their display name or time zone, **Then** the
   change is saved and reflected wherever their identity or timestamps are shown.
2. **Given** a signed-in user, **When** they change their password after re-entering the current
   one, **Then** the new password takes effect and all other sessions are ended.
3. **Given** a signed-in user, **When** they submit an incorrect current password, **Then** the
   change is refused and the failed attempt is recorded.
4. **Given** a user signed in on more than one device, **When** they view active sessions, **Then**
   each session is listed with its approximate location, device description, and last-active time,
   and any of them can be ended individually.
5. **Given** a signed-in user, **When** they view recent security activity, **Then** they see their
   own sign-ins, password changes, and session terminations, and no activity from any other
   organization.

---

### User Story 5 - Operate and monitor the service (Priority: P5)

An operator or automated monitor needs to know whether the service is alive and whether it can
reach its dependencies, and needs to be able to trace a single user request end to end when
investigating an incident.

**Why this priority**: Required before the platform can be deployed responsibly, and required by
the constitution from this specification onward, but it delivers no direct end-user function.

**Independent Test**: Query the liveness endpoint and confirm a healthy response; make a
dependency unavailable and confirm the readiness endpoint reports not-ready without exposing
internal details; trace one request through the logs by its correlation identifier.

**Acceptance Scenarios**:

1. **Given** a running service, **When** the liveness endpoint is queried, **Then** it responds
   successfully without requiring authentication and without revealing version or dependency
   detail.
2. **Given** a required dependency is unavailable, **When** the readiness endpoint is queried,
   **Then** it reports a not-ready status and names which dependency class is failing, without
   exposing credentials, hostnames, or internal addresses.
3. **Given** any request to the platform, **When** it is processed, **Then** every log record
   produced carries a correlation identifier plus the acting user and organization where one is
   known.
4. **Given** a security-relevant action such as a sign-in, password change, or project deletion,
   **When** it occurs, **Then** an entry is written to an audit trail that the application cannot
   later modify or remove.
5. **Given** any log or audit record, **When** it is inspected, **Then** it contains no password,
   token, session identifier, reset link, or other credential material.

---

### Edge Cases

- A confirmation or password-reset link is followed after it has expired, or a second time after
  it has already been used.
- A user requests confirmation or reset emails repeatedly in a short window.
- Two browser tabs submit the same project creation or deletion at the same time.
- A user's session is ended by a password change while they are mid-action in another tab.
- Email delivery fails or is delayed; the user must have a way to retry without creating a
  duplicate account.
- A user attempts to register with an address that differs only by letter case or by a plus-suffix
  from an existing account.
- A project name is submitted with leading or trailing whitespace, characters from a different
  script, or at the maximum permitted length.
- A user deletes their last remaining project and returns to an empty dashboard.
- The database is unavailable at startup, or the schema is at an older version than the running
  application expects.
- Clock skew causes a token to appear expired or not-yet-valid.

## Clarifications

### Session 2026-07-29

- Q: FR-002 requires a 'published password strength policy' and rejection of compromised credentials, but no concrete rule is specified. What should the policy be? → A: Traditional complexity — minimum 8 characters, must include upper, lower, digit, and symbol, plus a breach-list check.
- Q: FR-008 requires a session that 'expires after a bounded period of inactivity' but no duration is given. What idle timeout should end a session? → A: 30 minutes of inactivity.
- Q: FR-005 and FR-011 say confirmation and password-reset links expire after a 'bounded period' without a value. What expiry duration should apply? → A: Email confirmation links expire after 24 hours; password-reset links expire after 1 hour.
- Q: FR-010 requires throttling repeated failed sign-in attempts 'when the threshold is crossed' but no threshold or lockout duration is specified. What throttle policy should apply? → A: After 5 failed attempts for one account or from one source within 15 minutes, further attempts are throttled for 15 minutes.
- Q: FR-017 requires project names to be unique per organization and enforce 'a documented maximum length' but no value is given. What should the max length be? → A: 64 characters.

## Requirements *(mandatory)*

### Functional Requirements

**Registration and account lifecycle**

- **FR-001**: System MUST allow a visitor to register with an email address and a password.
- **FR-002**: System MUST enforce a password strength policy at registration and at every
  password change — minimum 8 characters, including at least one uppercase letter, one lowercase
  letter, one digit, and one symbol — and MUST reject credentials known to be widely compromised
  (checked against a breached-password list).
- **FR-003**: System MUST treat email addresses as unique and case-insensitive for the purpose of
  identifying an account.
- **FR-004**: System MUST require the user to confirm ownership of their email address before the
  account can be used to sign in.
- **FR-005**: System MUST expire confirmation links after 24 hours and MUST allow the user to
  request a new one.
- **FR-006**: System MUST NOT disclose, through registration or password-reset responses, whether
  a given email address is already registered.

**Authentication and sessions**

- **FR-007**: Users MUST be able to sign in with their email address and password and sign out.
- **FR-008**: System MUST issue a session that expires after 30 minutes of inactivity and MUST be
  revocable by the platform at any time.
- **FR-009**: System MUST end all of a user's sessions when that user's password is changed or
  reset.
- **FR-010**: System MUST throttle further sign-in attempts for 15 minutes after 5 failed
  authentication attempts within a 15-minute window, tracked per account and per source, and MUST
  record each failure.
- **FR-011**: Users MUST be able to request a password reset, set a new password through a
  single-use link that expires after 1 hour, and be notified at their registered address when
  their password changes.
- **FR-012**: System MUST refuse every request to a protected resource that does not carry a valid
  session, and MUST respond identically whether the resource is missing or merely forbidden.

**Organizations and tenancy**

- **FR-013**: System MUST create exactly one organization for each newly registered user and make
  that user its owner.
- **FR-014**: System MUST associate every user-owned record with exactly one organization.
- **FR-015**: System MUST scope every read and write to the acting user's organization, so that no
  request can observe, modify, or infer the existence of another organization's data.

**Projects**

- **FR-016**: Users MUST be able to create a project with a name and an optional description.
- **FR-017**: System MUST require project names to be unique within an organization and MUST
  enforce a maximum length of 64 characters.
- **FR-018**: Users MUST be able to list, view, rename, and re-describe their projects.
- **FR-019**: Users MUST be able to archive a project, which removes it from the default list
  while retaining it, and MUST be able to restore it.
- **FR-020**: Users MUST be able to delete a project after an explicit confirmation step.
- **FR-021**: System MUST record who created each project and when it was last modified.

**Dashboard**

- **FR-022**: System MUST present a dashboard, on successful sign-in, summarizing the acting
  user's projects and their recent activity.
- **FR-023**: System MUST present an explanatory empty state, rather than fabricated or zeroed
  metrics, wherever data from a later specification does not yet exist.
- **FR-024**: System MUST paginate or progressively load project listings with a stable ordering.

**Profile and settings**

- **FR-025**: Users MUST be able to view and update their display name and time zone.
- **FR-026**: Users MUST be able to change their password by supplying the current one.
- **FR-027**: Users MUST be able to view their active sessions and end any of them individually.
- **FR-028**: Users MUST be able to view recent security activity on their own account.

**Platform operations**

- **FR-029**: System MUST expose an unauthenticated liveness endpoint that reports whether the
  service is running.
- **FR-030**: System MUST expose a readiness endpoint that reports whether required dependencies
  are reachable, without disclosing credentials or internal network detail.
- **FR-031**: System MUST emit machine-readable logs for every request, each carrying a
  correlation identifier and, where known, the acting user and organization.
- **FR-032**: System MUST NOT record passwords, tokens, session identifiers, reset links, or other
  credential material in any log or audit entry.
- **FR-033**: System MUST initialize and version its data store through repeatable, reversible
  migrations, and MUST refuse to start against an incompatible schema version rather than
  operating on it.
- **FR-034**: System MUST return user-facing error messages that explain what to do next without
  revealing internal implementation, stack traces, or dependency identities.

**Forward compatibility**

- **FR-035**: The authentication and session model MUST NOT preclude the later addition of a
  second authentication factor. Specifically, sign-in MUST be expressible as a multi-step
  exchange, and a session MUST be able to record which factors were satisfied when it was issued.
  *(Added during clarification on 2026-07-29, which is why its number falls outside the group
  above.)*

### Glossary

| Term | Meaning in this specification |
|---|---|
| **Organization** | The tenant boundary that owns all user data. Persisted as `organization_id`. Used interchangeably with "tenant" in the constitution and research notes; "organization" is the user-facing term and the one used in the API contract. |
| **Project** | A named container within an organization. Holds no targets, scans, or findings in this specification. |
| **Session** | One authenticated period of access for one user on one device, backed by a rotating refresh token. |
| **Owner** | The single role defined in this specification, held by the user who registered the organization. |

### Constitution-Mandated Requirements

- **CR-Tenancy**: This feature introduces users, organizations, projects, sessions, and audit
  entries. Every one of these except the user-identity record itself is owned by exactly one
  organization, and every read and write is scoped to the acting user's organization (FR-013 to
  FR-015). Each registration creates a single-member organization; multi-member organizations and
  invitations are deferred to Phase 9, but the boundary they will use is established here.
- **CR-Authorization**: This specification defines one role, organization owner, held by the
  registering user. An owner may perform every action on their own organization's data. Every
  request is authorized on the combination of acting user, organization, and target resource — a
  cross-organization request is refused with a response indistinguishable from "not found"
  (FR-012, FR-015). Anonymous requests reach only registration, sign-in, password reset, and the
  health endpoints.
- **CR-Scanning**: N/A — this specification dispatches no traffic to any third-party target.
  Target management is Spec 003 and scan execution is Spec 004; the authorization-attestation
  controls required by the constitution attach there. No scanning capability may ship in this
  specification.
- **CR-Audit**: The following **16** actions are each written to an append-only audit trail that
  the application cannot modify or delete (US5 scenario 4, SC-006). This list is the authoritative
  source; design and task artifacts must match it exactly, and `test_audit_completeness.py`
  asserts that they do by parsing this table.

  *(Corrected 2026-08-01: this previously cited FR-032, which forbids recording credential
  material and says nothing about immutability. No FR mandates the audit trail itself — it is
  required by Constitution Principle VI and specified here, in US5 scenario 4, and in SC-006.
  Left as a citation fix rather than a new requirement, because adding an FR is a specification
  change and belongs to whoever owns the spec, not to a polish pass.)*

  | # | Action | # | Action |
  |---|---|---|---|
  | 1 | Registration | 9 | Password reset completed |
  | 2 | Email confirmed | 10 | Session revoked |
  | 3 | Sign-in succeeded | 11 | **Refresh-token reuse detected** |
  | 4 | Sign-in failed | 12 | Project created |
  | 5 | Sign-out | 13 | Project renamed |
  | 6 | **Authentication throttled** | 14 | Project archived |
  | 7 | Password changed | 15 | Project restored |
  | 8 | Password reset requested | 16 | Project deleted |

  Items 6 and 11 are bolded because they are the two an incident responder reaches for first: a
  throttle trip is the signature of a credential-stuffing attempt, and a refresh-token replay is
  the signature of a stolen session.
- **CR-AI**: N/A — this specification makes no model calls. AI analysis is Spec 008. No prompt,
  model client, or AI-derived content appears in this increment.

### Key Entities

- **User**: A person who can sign in. Holds an email address, a credential verifier, confirmation
  state, display name, time zone, and creation and last-sign-in timestamps. Belongs to exactly one
  organization in this specification.
- **Organization**: The tenant boundary that owns all user data. Created automatically with its
  first user, who is its owner. Every other record traces back to exactly one organization.
- **Project**: A named container within an organization for work that later specifications will
  attach targets, scans, and findings to. Holds a name unique within its organization, an optional
  description, lifecycle state (active or archived), and creation and modification metadata.
- **Session**: An authenticated period of access for one user on one device. Holds issue time,
  last-active time, expiry, device and approximate-location description, and revocation state.
- **Audit Entry**: An immutable record of a security-relevant action. Holds the acting user, the
  organization, the action, the affected resource, the time, and the request correlation
  identifier.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A new visitor can go from landing on the product to a signed-in, empty dashboard in
  under 3 minutes, excluding time spent waiting for their email.
- **SC-002**: A signed-in user can create their first project in under 30 seconds and fewer than
  four interactions.
- **SC-003**: 95% of sign-in attempts and dashboard loads complete without a perceptible wait
  under normal operating conditions.
- **SC-004**: Confirmation and password-reset messages reach the user's inbox within 60 seconds in
  95% of cases.
- **SC-005**: No user can observe, modify, or infer the existence of any data belonging to another
  organization — verified by an automated cross-tenant test suite that must pass with zero
  exceptions before release.
- **SC-006**: 100% of the security-relevant actions listed in CR-Audit produce an audit entry that
  cannot subsequently be altered or removed by the application.
- **SC-007**: An operator can trace any single user request end to end through the logs using only
  its correlation identifier.
- **SC-008**: An automated inspection of logs and audit entries finds zero occurrences of
  passwords, tokens, session identifiers, or reset links.
- **SC-009**: 90% of first-time users complete registration through to a confirmed, signed-in
  account without needing help or support contact.
- **SC-010**: The service can be started from an empty data store to a ready state by following
  the documented setup procedure, with no manual data manipulation.

## Assumptions

- **Open self-serve registration** *(confirmed 2026-07-29)*: Anyone may register without an
  invitation, waitlist, or operator approval. There is no pending-account state and no approval
  surface in this specification. The platform's protection against abusive use is not the signup
  gate but the target-authorization attestation in Spec 003 and the reserved-range denylist and
  rate limits in Spec 004 — both mandated by Principle II of the constitution. Those controls are
  therefore load-bearing, not optional hardening.
- **No multi-factor authentication in this specification** *(confirmed 2026-07-29)*: Sign-in is
  password-only. FR-035 requires the design to leave room for a second factor, but no enrollment,
  challenge, or recovery-code flow ships here. MFA is owned by **Spec 005** *(scheduled
  2026-10-22)*, ahead of the recon pipeline, so it lands before the platform holds real customer
  data.
- **Personal organization by default**: Registration silently creates a single-member organization
  for the new user. Multi-member organizations, invitations, roles beyond owner, and team
  management are Spec 011, team collaboration, and are explicitly out of scope here. `plan.md`
  does not yet give that specification a roadmap phase.
- **Email delivery is an external dependency**: A transactional email provider is available for
  confirmation, password-reset, and security-notification messages. Choosing the provider is a
  planning concern; this specification only requires that delivery is observable and retryable.
- **Password-based authentication only**: Single-sign-on and SCIM are Spec 013, enterprise
  features, and are out of scope; `plan.md` does not yet give that specification a roadmap phase.
  The account model must not preclude adding them later.
- **English-only interface**: Localization is not in scope for this specification.
- **Projects are containers only**: A project holds no targets, scans, or findings in this
  specification, because those entities do not yet exist. Targets arrive in Spec 003.
- **Dashboard shows only what exists**: Scan, asset, and finding areas of the dashboard are
  reserved with explanatory empty states, not built with placeholder data.
- **Standard retention**: Audit entries are retained for at least one year; expired sessions and
  consumed one-time links are purged on a routine schedule.
- **No billing**: Subscription, plan, quota, and payment handling are not in scope.
- **Account deletion**: Users can delete individual projects. Whole-account and organization
  deletion, including data-export obligations, is deferred to a later specification.

## Dependencies

- A transactional email delivery service, for confirmation and password-reset messages.
- A relational data store and a queue/cache service, provisioned before first run, per the
  technology constraints in the project constitution.
- No dependency on any other specification in `plan.md`. This specification is the root of the
  roadmap and every subsequent specification depends on it.

## Out of Scope

Explicitly deferred, with the specification that owns each:

- Targets, target validation, and target metadata — Spec 003
- Scan creation, queueing, workers, and lifecycle — Spec 004
- Reconnaissance tooling and pipeline execution — Spec 006
- Findings, assets, technologies, ports, and vulnerability storage — Spec 007
- AI analysis, summarization, and prioritization — Spec 008
- Report generation and export — Spec 009
- Scheduled scans, monitoring, and alerting — Spec 010
- Teams, invitations, roles beyond owner, and shared organizations — Spec 011
- Third-party integrations, webhooks, and the public API — Spec 012
- Single-sign-on, SCIM, advanced RBAC, and compliance features — Spec 013
- Plugins and the extension marketplace — Spec 014
- Multi-factor authentication — Spec 005; see Assumptions. FR-035 keeps the door open.
- Signup gating (waitlist, approval queue, invitations) — not planned; see Assumptions.
