# Feature Specification: Target Management

**Feature Branch**: `003-target-management`

**Created**: 2026-08-07

**Status**: Draft

**Input**: User description: "Target Management — roadmap Phase 3 / Spec 003 (per plan.md). Allow users to manage reconnaissance targets within their projects. Features: Add Domain, Add IP Address, Add CIDR Range (optional), Edit Target, Delete Target, Target Validation, Target Metadata. Deliverable: users can organize and manage all scan targets. Context to respect: targets belong to projects (Spec 001 US2 shipped Projects, migration 0005); the app is multi-tenant with Postgres RLS and an audit log; Spec 002's approved design handoff already covers target screens and its component inventory; targets are the input to the Spec 004 scan engine, so validation must be strict enough that a target is safe to hand to a scanner — including authorization/ownership scoping of what a user is allowed to scan."

## Overview

A **target** is a piece of third-party infrastructure a tenant intends to perform reconnaissance
against. This specification is where the platform first records what a customer claims the right to
scan — so it is the specification that carries Principle II (Authorized-Use Reconnaissance) of the
constitution.

The deliverable is not "a CRUD screen for hostnames". It is a defensible record, per target, of
**who claimed the right to scan it, when, and on what evidence** — plus the validation that makes a
target safe to hand to the Spec 004 scan engine. No scan is dispatched in this specification; the
scan engine does not exist yet. What ships here is the gate that engine will be required to consult.

**Two distinct controls, deliberately kept separate throughout:**

| Control | What it asserts | Who supplies it | What it gates |
|---|---|---|---|
| **Authorization attestation** | "I intend to test this, and I say I may" | The user, at creation | Target creation — every target type |
| **Authorization basis** | Proof of *authority to test* | An ownership proof **or** a recorded grant | Traffic-generating scans (Spec 004) |

An attestation is a claim; a basis is evidence. Conflating them would let a checkbox authorize
active traffic — the specific failure mode Principle II exists to prevent, and the reason the
constitution now says in as many words that an attestation alone is never a basis.

**A basis takes one of two forms** (constitution v1.1.0, ruling D4):

| Form | For | Evidence |
|---|---|---|
| **Ownership verification** | Assets the tenant owns or controls | DNS TXT or HTTP file challenge (this spec); PTR and RDAP are available under the same model |
| **Authorization grant** | Assets the tenant is authorized to test but does **not** control | A named scope + a retained artifact + an expiry |

The second form is why this product exists. `PRODUCT.md` defines both primary users — the
penetration tester and the bug bounty hunter — as practitioners "working outward at infrastructure
they have been **authorized to test**". A bug bounty program's published scope authorizes a hunter
who can never complete an ownership challenge, because they are not the owner. Requiring one would
have made this spec unusable for the people it is for, and would have left an unsatisfiable rule to
be worked around rather than met.

### Scope is a question, not a lookup

Three of the four rulings below (D1, D3, D4) change what "is this in scope?" means. It is no longer
"find the target row" — a host may be **derived** from a verified parent domain it inherits
authorization from, may be covered by a **grant's declared scope**, and may be **excluded** by a
rule the user wrote. The single eligibility answer in FR-027 therefore resolves an arbitrary
candidate host against the tenant's stored scope: inclusions, inheritance, grants, and exclusions
together. That shape is what Spec 004 and Spec 006 consume.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Register a target under an explicit authorization claim (Priority: P1)

A security engineer opens one of their projects, adds `example.com` (or an IP address), and cannot
complete the action without affirming — in specific, recorded language — that they are authorized to
perform reconnaissance against it. The system rejects anything that is not a well-formed, publicly
routable, non-reserved target and explains precisely why. On success the target is listed as
**Unverified**, which is an honest label rather than a warning: it has been claimed but not proven.

**Why this priority**: Nothing else in this specification has meaning without a stored target, and
no target may exist without an attestation. This is the smallest slice that is both useful and
constitutionally complete — it delivers the Principle II record on day one rather than retrofitting
it once scanning arrives.

**Independent Test**: Add a domain and an IP to a project, confirm both appear with an attesting
user and timestamp, and confirm that reserved, private, and malformed inputs are refused with a
specific reason. Delivers value with no other story implemented: the tenant now has a defensible
record of intended scope.

**Acceptance Scenarios**:

1. **Given** an active project, **When** the user submits `example.com` with the authorization
   affirmation checked, **Then** the target is created with status **Unverified**, and the
   attesting user, timestamp, and the exact attestation text presented are stored.
2. **Given** the add-target form, **When** the user submits without checking the authorization
   affirmation, **Then** creation is refused and the affirmation is identified as the blocking field.
3. **Given** the add-target form, **When** the user submits `192.168.1.1`, `127.0.0.1`, `localhost`,
   `10.0.0.5`, `169.254.1.1`, or `test.local`, **Then** creation is refused with a message naming
   the category (private, loopback, link-local, reserved-use name) rather than a generic error.
4. **Given** the add-target form, **When** the user submits `EXAMPLE.COM.` or `Example.Com`,
   **Then** the target is stored in one normalized form and a second submission of any casing
   variant is reported as a duplicate.
5. **Given** a target that already exists in the project, **When** the user adds the same value
   again, **Then** creation is refused as a duplicate and the existing target is offered.
6. **Given** a user authenticated to organization A, **When** they attempt to add a target to a
   project belonging to organization B, **Then** the request is refused as not-found and no target
   is created.

---

### User Story 2 - Work through a project's targets (Priority: P2)

A bug bounty hunter with several hundred targets in one project needs to find the ones that matter
in seconds: filter to unverified domains, sort by when they were added, page through the rest, and
open one to see everything known about it. On a phone the same list stays usable without horizontal
scrolling.

**Why this priority**: The value of a target inventory is proportional to how quickly it can be
read. The design brief names this persona explicitly, and Spec 002's handoff flagged that the
existing table has neither a sort affordance nor a pattern for a collection larger than one
screen — a target list is the first collection in the product that is genuinely large.

**Independent Test**: Seed a project with more targets than fit on one page, then filter by type and
status, sort by added-date and by value, page to the end, and open a target's detail view. Testable
without editing, verification, or CIDR support.

**Acceptance Scenarios**:

1. **Given** a project with more targets than one page holds, **When** the user reaches the end of a
   page, **Then** the next page is retrievable and no target is shown twice or skipped, even if
   another target is added between page requests.
2. **Given** a target list, **When** the user sorts by a column, **Then** the sorted column reports
   its direction to assistive technology, and the order is stable for equal values.
3. **Given** a target list, **When** the user filters by type (domain / IP / range) or status
   (unverified / verified / verification failed / **authorized** / retired), **Then** only matching
   targets are listed and the active filter is visible and clearable. `authorized` is in that list
   because D4 made a grant-backed target the primary personas' normal case — a filter that cannot
   name it cannot answer "what is scannable, and on what basis".
4. **Given** a project with no targets, **When** the user opens it, **Then** an empty state
   explains what a target is and offers the add action — it does not display a zero in a table.
5. **Given** a target, **When** the user opens its detail view, **Then** the value, type, status,
   attestation record, verification state, labels, notes, and creation/update history are shown.
6. **Given** the target list at a 375px-wide viewport, **When** it renders, **Then** each target is
   presented as a value card and the page does not scroll horizontally.

---

### User Story 3 - Prove control of a domain before anything scans it (Priority: P3)

Before the Spec 004 engine will send traffic at a **domain**, the tenant must prove control of it.
The user opens an unverified domain, receives a unique DNS TXT record (or an HTTP file challenge),
publishes it, and clicks **Check now**. On success the target becomes **Verified** and is eligible
for active scanning, as are its subdomains (D1). On failure the reason is specific enough to fix —
record absent, wrong value, DNS not yet propagated.

IP and range targets have no verification step (D2) and are never part of this story.

**Why this priority**: Principle II makes ownership verification a hard gate on traffic-generating
scans, and Spec 002's design handoff assigns the verification step to this specification by name.
It ships here so that Spec 004 inherits a gate rather than building one. It is P3 rather than P1
because no scan can be dispatched until Spec 004 exists, so its enforcement value is latent — but
its user-facing value is not: a tenant can establish verified scope in advance.

**Independent Test**: Create a domain target, read the issued challenge, publish the record in a
controlled test zone (faked in automated tests — no test touches a real third-party host), verify,
and observe the status transition. Also verify that a wrong or absent record fails with a specific
reason and does not change status.

**Acceptance Scenarios**:

1. **Given** an unverified domain target, **When** the user requests verification, **Then** a unique
   per-target challenge token and the exact record to publish are shown, with copy affordances.
2. **Given** a published, correct challenge record, **When** the user checks verification, **Then**
   the target becomes **Verified**, and the method, time, and evidence observed are recorded.
3. **Given** a missing or incorrect record, **When** the user checks verification, **Then** the
   target remains unverified, the specific reason is shown, and the attempt is recorded.
4. **Given** repeated verification checks, **When** the user checks faster than the permitted rate,
   **Then** the check is refused with a retry-after indication and no outbound lookup is performed.
5. **Given** a verified target, **When** its verification passes its validity window without being
   re-confirmed, **Then** it returns to unverified and is no longer eligible for active scanning.
6. **Given** a verified target, **When** the user edits its value, **Then** verification is
   discarded and the target returns to unverified — a proof is bound to the value that was proven.
7. **Given** an IP or range target, **When** the user opens it, **Then** no DNS or HTTP ownership
   challenge is offered, and the screen offers attaching it to an authorization grant instead —
   naming that as its route to scan-eligibility rather than presenting it as a failure.

---

### User Story 4 - Record an engagement that authorizes what you don't own (Priority: P3)

A bug bounty hunter joins a program whose published scope lists three domains and a `/24`. They
record it once as an **authorization grant** — naming the program, pasting the scope, attaching the
program page as the retained artifact, and setting an expiry — then attach targets to it. A
penetration tester does the same with a signed engagement letter and the engagement's end date.
Neither can complete an ownership challenge for any of it, and neither needs to.

**Why this priority**: Equal to ownership verification, because it is the *other half of the same
gate*. For this product's two named users it is the more common half — `PRODUCT.md` defines both as
working outward at infrastructure they are authorized to test rather than infrastructure they own.
Without it, a bug bounty domain cannot be added at all and an IP range has no route to eligibility.

**Independent Test**: Record a grant with a scope and an artifact, attach an in-scope target, and
confirm it becomes eligible; attach an out-of-scope target and confirm refusal; expire the grant and
confirm every target it authorized becomes ineligible. No scan engine and no ownership proof needed.

**Acceptance Scenarios**:

1. **Given** the grants screen, **When** the user records a grant with a kind, a declared scope, an
   evidence artifact, and an expiry, **Then** it is stored and available to attach targets to.
2. **Given** the grant form, **When** the user submits without an evidence artifact, **Then** it is
   refused — a grant with nothing to produce later is not a grant (FR-040).
3. **Given** a grant scoped to `example.com`, **When** the user attaches a target for
   `shop.example.com`, **Then** the attachment succeeds and the target becomes scan-eligible with
   its basis shown as that grant.
4. **Given** the same grant, **When** the user attaches a target for `unrelated.test`, **Then** the
   attachment is refused as outside the grant's declared scope (FR-042).
5. **Given** a target authorized only by a grant, **When** the grant expires or is revoked, **Then**
   the target becomes scan-ineligible immediately, with the reason naming expiry or revocation.
6. **Given** a grant carrying the program's out-of-scope list as exclusions, **When** eligibility is
   asked about an excluded host, **Then** it is ineligible even though the grant's scope covers it.
7. **Given** any target, **When** it carries only an attestation and no basis, **Then** it is
   **not** scan-eligible (FR-046) — and the list says so without the user opening it.
8. **Given** a target, **When** the user views the list or the detail screen, **Then** the
   authorization basis is named — ownership proof, or which grant (FR-044).

---

### User Story 5 - Carve out what must not be touched (Priority: P4)

A user whose authorization reads "all of `example.com` except `legacy.example.com` and the payment
subnet" writes exactly that. They add exclusion entries to a target — a hostname, an address, or a
subnet — and the excluded infrastructure becomes permanently scan-ineligible regardless of what any
inclusion, inheritance rule, or future discovery says about it.

**Why this priority**: D1 makes a verified apex authorize every subdomain beneath it, including
hosts nobody has seen yet. Without exclusions that authorization cannot be narrowed at all, and the
first host Spec 006 discovers under a partially-authorized domain would be scannable with no way to
say no. Exclusions are the counterweight that ruling requires, so they ship in the same
specification rather than after it.

**Independent Test**: Add an exclusion to a target, then ask the eligibility answer about the
excluded host and about a sibling host — the first is ineligible with the exclusion named as the
reason, the second is unaffected. Testable with no scan engine and no discovery.

**Acceptance Scenarios**:

1. **Given** a domain target, **When** the user adds `legacy.example.com` as an exclusion, **Then**
   that host is reported scan-ineligible and the exclusion is named as the reason.
2. **Given** a target with an exclusion, **When** eligibility is asked about a host that is not
   excluded, **Then** it is unaffected by the exclusion.
3. **Given** an exclusion and an inclusion that both match one host, **When** eligibility is
   evaluated, **Then** the exclusion wins — precedence is absolute and does not depend on which was
   created first.
4. **Given** a range target, **When** the user excludes an address or a sub-range inside it,
   **Then** the excluded portion is ineligible while the remainder of the range stays eligible.
5. **Given** an exclusion, **When** the user submits one that is malformed or lies entirely outside
   the target it is attached to, **Then** it is refused with a reason.
6. **Given** a target with exclusions, **When** the user views the list and the detail screen,
   **Then** the presence and count of exclusions is visible without opening a separate screen.
7. **Given** an exclusion, **When** the user removes it, **Then** the previously excluded host
   becomes eligible again and both the addition and the removal are audited.

---

### User Story 6 - Correct, retire, and remove targets (Priority: P5)

Scope changes. A user renames a mistyped domain, adds labels and a note explaining why a target is
in scope, retires a target that is out of scope without losing its history, and permanently deletes
one that should never have been added.

**Why this priority**: Lifecycle hygiene matters, but a wrong target that merely sits in a list
causes no harm until something scans it — and nothing does, yet. It follows the stories that
establish, read, prove, and bound targets.

**Independent Test**: Edit a target's value, labels, and notes; retire it and confirm it leaves the
default list while remaining retrievable; delete it and confirm it is gone and the audit record is
not. Each action is independently observable.

**Acceptance Scenarios**:

1. **Given** an existing target, **When** the user edits its value, **Then** the same validation and
   duplicate rules as creation apply, and the change is recorded with actor and timestamp.
2. **Given** a target, **When** the user adds labels and a note, **Then** both persist and labels are
   available as a list filter.
3. **Given** a target, **When** the user retires it, **Then** it is excluded from the default list
   and from scan eligibility, remains retrievable under a filter, and can be restored.
4. **Given** a target, **When** the user deletes it, **Then** deletion is confirmed through the
   modal pattern, the target is removed, and the audit entries recording its creation, attestation,
   and deletion remain.
5. **Given** a retired or deleted target, **When** its value is added again, **Then** creation is
   permitted — retirement frees the value, matching how project archival frees a project name.
6. **Given** a verified domain with derived hosts recorded beneath it, **When** the user retires or
   deletes it, **Then** its derived hosts lose eligibility with it — an inherited authorization
   cannot outlive the authorization it inherited from.

---

### User Story 7 - Add an address range (Priority: P6)

A user with an allocated netblock adds it — a `/24` they hold — as a single target rather than 256
individual addresses. The range is validated, capped at a policy-defined maximum size, and rejected
if any part of it overlaps a reserved or non-routable block.

> **No literal example appears here, deliberately.** This story originally used `203.0.113.0/24`,
> which is TEST-NET-3 — a documentation range, and therefore one this feature is required to
> **refuse**. Every RFC 5737 / RFC 3849 range reserved for use in examples is non-routable, so a
> correct example of a valid target cannot be written with one. Measured in research R9; the
> consequence for implementation is that happy-path fixtures must use routable space and the
> documentation ranges belong in the refusal tests.

**Why this priority**: `plan.md` marks CIDR support optional for this phase. It multiplies scan
volume by up to the size of the block, so it is the piece most safely deferred and the one whose
absence blocks nothing else.

**Independent Test**: Add a valid /24, confirm it is stored as one target reporting its address
count; confirm an over-large block and a block overlapping reserved space are both refused with a
specific reason.

**Acceptance Scenarios**:

1. **Given** the add-target form, **When** the user submits a valid CIDR within the size cap,
   **Then** it is stored as a single target of type range, reporting its address count.
2. **Given** the add-target form, **When** the user submits a block larger than the policy cap,
   **Then** creation is refused, naming the cap and the submitted size.
3. **Given** the add-target form, **When** the user submits a block that wholly or partly covers
   reserved, private, or non-routable space, **Then** creation is refused identifying the
   offending portion.
4. **Given** a stored range, **When** the user submits a host address already inside that range,
   **Then** the overlap is surfaced before creation is completed.

---

### Edge Cases

- **Internationalized domains**: `münchen-fixture.com` and its punycode form
  `xn--mnchen-fixture-gsb.com` are the same target and must not both be storable.
  > The example is a **registrable** domain on purpose (ruling D6). It read
  > `münchen.example` until 2026-08-09, and `.example` is on FR-003's own reserved-use
  > refusal list — so the canonical illustration of a name that must round-trip was a name
  > that must be refused, and the test written from it could not pass.
- **Trailing dot, mixed case, surrounding whitespace**: all normalize to one stored form.
- **Deceptive input**: a value containing a scheme, port, path, credentials, or query string
  (`https://example.com:8443/admin?x=1`) is either normalized to its host or refused — never stored
  raw and never passed onward unparsed.
- **Homograph and confusable names**: visually deceptive lookalikes are stored as given but
  displayed in a form that reveals the difference.
- **A domain resolving into reserved space**: `internal.example.com` resolving to `10.0.0.5` passes
  name validation. Creation-time resolution is not required, so this is caught at scan dispatch —
  the enforcement point Principle II names.
- **Public suffix as target**: submitting `com`, `co.uk`, or another public suffix is refused.
- **Duplicate across projects**: the same value in two projects of one organization is permitted
  and surfaced as an informational notice, not an error.
- **Project archived or deleted with targets present**: targets follow the project — archival hides
  them and suspends scan eligibility; deletion removes them while audit entries persist.
- **Concurrent edit**: two users editing one target — the second write is refused with a conflict
  rather than silently overwriting.
- **Verification challenge for a target whose project is later archived**: the challenge is not
  checkable while the project is archived.
- **Very long label sets and notes**: bounded and enforced in the database, not only in the form.
- **Deletion during verification**: an in-flight verification check for a deleted target completes
  without recreating it.
- **Exclusion that swallows its own target**: excluding `example.com` from the target `example.com`
  leaves nothing eligible — permitted, and surfaced plainly rather than silently producing a target
  that can never be scanned.
- **Overlapping exclusions across two targets**: a host excluded on one target and included by
  another target's inheritance is **ineligible** — FR-013's precedence is absolute and evaluated
  organization-wide, not per target, or the narrowing could be defeated by adding a second target.
- **Exclusion of an address inside a range**: splits the range's eligible set without splitting the
  stored target.
- **A derived host that is later added explicitly**: the explicit target takes over, carries its own
  attestation, and the derived record does not produce a duplicate.
- **Grant-authorized address and a domain resolving into it**: an IP covered by a grant is eligible
  while a domain resolving to that same address may be ineligible for want of any basis. Both
  answers are correct for their own candidate, and FR-029's reason is what makes the difference
  legible.
- **A grant expires mid-scan-window**: every target it authorized becomes ineligible at expiry.
  There is no grace period — an engagement that ended does not authorize traffic, and a grace
  period is indistinguishable from a shorter engagement nobody agreed to.
- **A target inside two grants**: eligible while at least one live grant covers it, and it survives
  the expiry of the other. The basis recorded against a scan is the grant that authorized *that*
  dispatch.
- **A grant whose declared scope is narrowed after targets are attached**: targets that fall
  outside the new scope lose eligibility immediately and are surfaced, not silently detached.

## Requirements *(mandatory)*

### Functional Requirements

**Creating and validating targets**

- **FR-001**: Users MUST be able to add a target of type **domain** or **IP address** to a project
  they can access, and MUST be able to add type **range (CIDR)** where enabled.
- **FR-002**: The system MUST refuse creation unless the user affirms an explicit authorization
  statement, and MUST store the attesting user, the timestamp, and the exact statement text shown.
  An attestation permits the target to **exist**; it never makes it scan-eligible (FR-038).
  **The wording is fixed by ruling D5** and is stored verbatim with the version that was in force.
- **FR-003**: The system MUST validate domains for syntactic correctness, normalize them to a single
  canonical form (lowercase, trailing dot removed, IDN resolved to one representation), and refuse
  single-label names, public suffixes, and reserved-use names (`localhost`, `.local`, `.internal`,
  `.test`, `.example`, `.invalid`).
- **FR-004**: The system MUST validate IP addresses as IPv4 or IPv6 and refuse addresses that are
  private, loopback, link-local, multicast, broadcast, unspecified, carrier-grade NAT, documentation,
  or otherwise non-publicly-routable.
- **FR-005**: The system MUST validate ranges as well-formed CIDR notation, refuse ranges exceeding
  a policy-defined maximum address count, and refuse ranges overlapping reserved or non-routable
  space.
- **FR-006**: The system MUST refuse a value that duplicates an existing non-retired target in the
  same project, and MUST report the conflict against the normalized form.
- **FR-007**: Validation failures MUST identify the specific rule violated in language the user can
  act on, and MUST NOT reveal whether a value exists in another organization.
- **FR-008**: The system MUST strip or refuse schemes, ports, paths, credentials, and query strings
  rather than storing them as part of a target value.

**Scope: inheritance and exclusions** *(D1, D3)*

- **FR-009**: A verified domain's authorization MUST extend to hosts beneath it, because a DNS TXT
  record at the apex is publishable only by the zone's controller.
- **FR-010**: The system MUST be able to record a **derived target** — a host attributable to a
  parent target, carrying its own identity and audit trail while inheriting the parent's
  authorization rather than holding an attestation of its own.
- **FR-011**: A derived target MUST identify its parent, MUST NOT be independently verifiable, and
  MUST lose eligibility whenever its parent loses it — through unverification, retirement,
  deletion, exclusion, or project archival.
- **FR-012**: Users MUST be able to attach **exclusion entries** — a hostname, an address, or a
  subnet — to a target.
- **FR-013**: An exclusion MUST take absolute precedence over every inclusion, inheritance rule, and
  derived target it matches, regardless of creation order.
- **FR-014**: Exclusions MUST be validated for form and MUST be refused if they fall entirely
  outside the target they are attached to.
- **FR-015**: The presence and count of a target's exclusions MUST be visible in the list and on
  the detail screen; adding and removing an exclusion MUST be audited.

**Reading and organizing**

- **FR-016**: Users MUST be able to list a project's targets with stable ordering, filter by type,
  status, and label, and sort by value and by creation time.
- **FR-017**: The list MUST support collections larger than one screen without shifting, repeating,
  or skipping rows when targets are added concurrently.
- **FR-018**: Users MUST be able to open a target and see its value, type, status, attestation
  record, verification state and history, exclusions, derived hosts, labels, notes, and creation and
  modification history.
- **FR-019**: The system MUST present an honest empty state for a project with no targets,
  explaining what a target is rather than displaying an empty table.
- **FR-020**: Target screens MUST be usable at the narrow breakpoint without horizontal scrolling,
  using the value card as the small-screen presentation.

**Ownership verification** *(one of the two authorization bases — for assets the tenant controls)*

- **FR-021**: The system MUST issue a unique, unguessable, per-target verification challenge for
  domain targets and display the exact record or file the user must publish.
- **FR-022**: The system MUST verify a published challenge on user request, record the method,
  outcome, time, and observed evidence of every attempt, and set the target's status accordingly.
- **FR-023**: Verification checks MUST be rate-limited per target and per organization, and a
  refused check MUST perform no outbound lookup.
- **FR-024**: Verification MUST expire after a defined validity window, returning the target to
  unverified.
- **FR-025**: Editing a target's value MUST discard its verification and return it to unverified.
- **FR-026**: IP and range targets MUST NOT be offered a DNS or HTTP ownership challenge, and MUST
  NOT be displayed as failing verification for lacking one. Their route to scan-eligibility is an
  authorization grant (FR-038 to FR-046) or a future address-appropriate ownership proof.

**Authorization grants** *(the second basis — for assets the tenant does not control. D4)*

- **FR-038**: Users MUST be able to record an **authorization grant** representing an external
  right to test: a bug bounty program's published scope, a penetration-test engagement, or a
  written customer authorization.
- **FR-039**: A grant MUST carry a **declared scope** — one or more domains, addresses, or ranges —
  validated by the same rules as targets (FR-003 to FR-005).
- **FR-040**: A grant MUST carry a **retained evidence artifact**: a reference to the published
  scope, or an uploaded authorization document. A grant without one MUST NOT be recordable.
- **FR-041**: A grant MUST carry an **expiry**, MUST be revocable at any time, and MUST render its
  targets scan-ineligible immediately on expiry or revocation.
- **FR-042**: A target MUST be attachable to a grant, and the system MUST refuse the attachment
  unless the target falls **within that grant's declared scope**.
- **FR-043**: A grant MUST be able to carry exclusions of its own — a program's published
  out-of-scope list — with the same absolute precedence as target exclusions (FR-013).
- **FR-044**: A target's authorization basis MUST be visible wherever the target is: the list, the
  detail screen, and the audit entry — naming which form authorized it and which grant, if any.
- **FR-045**: Recording, amending, revoking, and expiring a grant, and attaching or detaching a
  target, MUST be audited.
- **FR-046**: An attestation MUST NOT satisfy the basis requirement. A target carrying only an
  attestation is **not** scan-eligible.

**The eligibility answer** *(what Spec 004 consults)*

- **FR-027**: The system MUST expose a single machine-readable answer to "may traffic-generating
  reconnaissance be sent to this host or address?", resolving an arbitrary candidate against the
  organization's stored scope — inclusions, inheritance (FR-009), grants (FR-042), and exclusions
  (FR-013) together.
- **FR-028**: That answer MUST be false for any candidate that is excluded, that has no
  authorization basis, whose basis is unverified, expired, or revoked, or whose target is retired,
  deleted, or in an archived project.
- **FR-029**: The answer MUST state the reason it is false, so the scan engine and the audit log
  record why a dispatch was refused rather than only that it was.

**Editing and lifecycle**

- **FR-030**: Users MUST be able to edit a target's value, labels, and notes, subject to the same
  validation and duplicate rules as creation.
- **FR-031**: Users MUST be able to retire a target, excluding it from the default list and from
  scan eligibility while keeping it retrievable and restorable.
- **FR-032**: Users MUST be able to permanently delete a target through an explicit confirmation,
  after which audit entries for its creation, attestation, verification, and deletion remain.
- **FR-033**: Retiring or deleting a target MUST free its value for re-creation in the same project.
- **FR-034**: Concurrent modification of one target MUST be detected and refused rather than
  silently overwriting.
- **FR-035**: Archiving a project MUST suspend its targets' scan eligibility; deleting a project
  MUST remove its targets.

**Metadata**

- **FR-036**: Users MUST be able to attach labels and a free-text note to a target, both bounded in
  length and count, enforced at the storage layer.
- **FR-037**: Labels MUST be usable as a list filter, and a label MUST NOT be readable or
  filterable across organizations — their scoping is inherited from the target that carries them
  rather than declared on a label record of their own.

### Constitution-Mandated Requirements

- **CR-Tenancy**: This feature creates targets, authorization attestations, authorization grants and
  their scope entries, exclusions, verification challenges and attempts, and derived-target storage.
  Every one of these rows carries a non-nullable `organization_id` and is reachable only through its
  parent project or grant, which is itself organization-scoped. All reads and writes go through the
  tenant-scoped session layer, with PostgreSQL Row-Level Security enabled on every new table as the
  defense-in-depth backstop. Verification challenge tokens are tenant-namespaced. No new table is
  exempt. **Labels are the one thing here that is not a row**: they are a bounded array column on
  the target, so their tenant scoping is inherited from the target rather than declared on a table
  of their own, and the target's RLS policy is what protects them.

- **CR-Authorization**: Spec 001 ships one user per organization and no role model, so every action
  here is available to the organization's authenticated member and to nobody else. Authorization is
  evaluated on `(actor, organization, target)` — never on target ID alone. A cross-tenant request
  for any target, project, or challenge returns not-found rather than forbidden, so the endpoint
  cannot be used to test for the existence of another tenant's data. Every id-addressed route added
  here joins the existing cross-tenant test matrix. When roles arrive, target deletion and
  attestation are the two actions expected to narrow first.

- **CR-Scanning**: **Yes — this feature is the authorization gate for scanning, though it dispatches
  no scan itself.** No reconnaissance traffic is generated by this specification. Two outbound
  behaviors exist and are both scoped tightly: a DNS TXT lookup and an HTTP file fetch, performed
  only against the domain the tenant is attempting to verify, only on explicit user request, and
  rate-limited per target and per organization. Attestation is recorded at creation for every target
  type (FR-002); ownership verification is required before any traffic-generating scan against a
  **domain** (FR-021 to FR-025); and the eligibility answer in FR-027 to FR-029 is what the Spec 004
  dispatcher must consult. The reserved and critical-infrastructure denylist is applied here at
  creation time for immediate user feedback, but creation-time validation is **not** the enforcement
  point the constitution names — Spec 004 MUST re-apply it at dispatch, because a name that
  validates today may resolve into reserved space tomorrow, and because a non-overridable control
  cannot live only in the layer the user is talking to.

  **Compliant with constitution v1.1.0 (amended 2026-08-07).** Every target resolves to exactly one
  recorded authorization basis before it is scan-eligible: ownership verification for assets the
  tenant controls (FR-021 to FR-025), or an authorization grant for assets it is authorized to test
  but does not control (FR-038 to FR-046). An attestation alone is explicitly not a basis (FR-046),
  which is the clause that keeps the grant form from collapsing into the checkbox it replaced.

  Grants are constrained by the three things a checkbox cannot supply: a declared scope the target
  must fall inside (FR-042), a retained evidence artifact (FR-040), and an expiry (FR-041).
  The reserved and critical-infrastructure denylist applies **regardless of basis** — a bug bounty
  program that lists a shared range does not unlock it, which matters because third-party assets
  inside published scopes are a well-documented way to reach infrastructure whose owner agreed to
  nothing.

  *Superseded: ruling D2 made address targets scannable on attestation alone and was recorded here
  as a knowing violation of Principle II v1.0.0. The plan gate failed on it, and the failure
  indicted the principle rather than the spec — see D4.*

- **CR-Audit**: Target creation with its attestation, target value edits, retirement, restoration,
  deletion, verification challenge issuance, and every verification attempt with its outcome are
  written to the append-only audit log, each carrying actor, organization, target, and correlation
  ID. Target creation is named in the constitution's own list of security-relevant events.

- **CR-AI**: N/A — this specification uses no model inference. Targets are validated by
  deterministic rules. AI-assisted analysis begins at Spec 007 (results and findings).

### Key Entities

- **Target**: A piece of third-party infrastructure claimed for reconnaissance. Belongs to exactly
  one project and one organization. Carries a type (domain, IP address, range), a raw value as
  entered, a normalized canonical value, a status (unverified, verified, verification failed,
  **authorized** — basis is a grant — or retired), timestamps, and the user who created it.
- **Authorization Grant**: An external right to test assets the tenant does not control. Carries a
  kind (bug bounty program, pentest engagement, customer authorization), a declared scope, a
  retained evidence artifact, an expiry, and a revocation state. Authorizes **a scope, not a
  target** — which is what distinguishes it from an ownership proof, and what lets one grant cover
  the many targets a single program's published scope names.
- **Derived Target**: A host attributable to a parent target rather than claimed directly. Carries
  its own identity, discovery source, and audit trail, but no attestation of its own — it inherits
  the parent's, and loses eligibility whenever the parent does. Created by Spec 006's discovery;
  this specification defines the concept, the inheritance rule, and the storage for it, so that the
  discovery which produces them has somewhere compliant to put them.
- **Exclusion**: A hostname, address, or subnet that must never be scanned, attached to a target.
  Absolute precedence over every inclusion and inheritance rule. The counterweight to D1.
- **Authorization Attestation**: The immutable record of a user's claim of the right to scan a
  target — attesting user, timestamp, and the verbatim statement text presented to them. Stored so
  that the claim can be reproduced exactly as it was worded when made, not as it is worded today.
- **Verification Challenge**: A unique, unguessable token issued for a target, with the method
  required (DNS TXT or HTTP file), the expected record value, issuance time, and expiry.
- **Verification Attempt**: One check of a challenge — method, time, outcome, and the evidence
  observed. Retained as history, since a target that verified once and now fails is a different
  situation from one that never verified.
- **Label**: A short tag applied to a target for filtering, bounded in length and in count per
  target. Not an entity with a life of its own — it is created and destroyed with the target that
  carries it and is queried by equality, so it is stored on the target rather than in a table of its
  own. It is organization-scoped by inheritance from that target. No shared label vocabulary exists
  in this specification: no rename, no list-all, no autocomplete. Whichever specification wants one
  is where a label table earns its place.
- **Target Note**: Bounded free text explaining why a target is in scope.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can add a first target to a project, including the authorization affirmation,
  in under 60 seconds from opening the project.
- **SC-002**: 100% of attempts to create a target that is private, loopback, link-local, reserved,
  non-routable, a public suffix, or a reserved-use name are refused, with a reason naming the
  specific category.
- **SC-003**: Every stored target carries an attestation identifying who claimed the right to scan
  it and when — zero targets exist without one, verified by a query over the whole table.
- **SC-004**: A project containing 500 targets can be filtered and sorted to a specific target in
  under 5 seconds of user effort, and paging through the full list neither repeats nor skips a
  target while targets are being added.
- **SC-005**: A user who publishes the issued challenge record can move a domain from unverified to
  verified without consulting documentation outside the screen.
- **SC-006**: 100% of targets report scan-ineligible while they carry no authorization basis, or
  while retired or in an archived project — the single answer the Spec 004 dispatcher consults is
  never optimistic.
- **SC-013**: Zero targets are scan-eligible on an attestation alone, verified by a query over the
  whole table rather than by inspecting a form. This is the measurable form of FR-046, and the one
  criterion that would catch the grant model degrading back into a checkbox.
- **SC-014**: 100% of targets authorized by a grant become ineligible within one evaluation of that
  grant's expiry or revocation — no grace period.
- **SC-015**: A bug bounty hunter can take a program's published scope — domains and ranges — and
  reach a state where every in-scope target is eligible and every out-of-scope host is not, without
  controlling DNS for any of it.
- **SC-007**: 100% of excluded hosts report scan-ineligible, including hosts that would otherwise be
  eligible by inheritance from a verified parent, and the answer names the exclusion as the reason.
- **SC-008**: The eligibility answer resolves a candidate host that is not itself a stored target —
  correctly returning eligible when it sits under a verified parent and ineligible when it is
  excluded — so that Spec 006's discovery output can be evaluated without creating rows first.
- **SC-009**: Every target creation, edit, retirement, deletion, exclusion change, and verification
  attempt appears in the audit log attributed to an actor and an organization.
- **SC-010**: Zero cross-tenant reads or writes are possible against any target, challenge,
  exclusion, or label, demonstrated by the cross-tenant test matrix covering every id-addressed
  route added.
- **SC-011**: All target screens meet the Spec 002 contract in both appearances and both densities:
  contrast, target size, keyboard reachability, and no horizontal scrolling at the narrow
  breakpoint.
- **SC-012**: A user can determine, from the target list alone, which targets are eligible for
  scanning and which are not, without opening any of them.

## Assumptions

- **Roles**: Spec 001 ships a single user per organization with no membership or role model, so
  every capability here is granted to the organization's authenticated user. Role-based narrowing of
  target deletion and attestation is deferred to whichever specification introduces memberships.
- **Verification methods**: DNS TXT and an HTTP file challenge are the two supported proofs for
  domains, matching the constitution's wording. Verification validity defaults to 90 days. Address
  targets have no proof at all — see D2.
- **Derived targets are defined here, produced later**: FR-010 and FR-011 ship the concept, the
  inheritance rule, and the storage; nothing in this specification creates a derived target, because
  the discovery that produces them is Spec 006. This is the narrowest reading of D1 that still obeys
  Principle I's "work that only makes sense once a future specification lands does not belong in the
  current one" — the *rule* is needed now because FR-027 must answer for hosts that are not stored
  targets; the *rows* are not.
- **Subdomains**: Settled by ruling D1 — no longer an assumption.
- **CIDR size cap**: A policy default of 1,024 addresses (IPv4 `/22` and narrower) is assumed, set
  by operator configuration rather than tenant preference. **IPv6 ranges are capped by prefix
  length, not by address count, and are never enumerated** — a minimum prefix of `/32` is the
  assumed default, which admits the netblocks registries actually allocate. Corrected 2026-08-07
  from "the same address count", which research R8 measured as incoherent: 1,024 IPv6 addresses is a
  `/118`, a prefix no registry allocates, so the rule as originally written excluded every real IPv6
  netblock. An IPv6 range is meaningful only as a containment test — *is this discovered address
  inside my allocation?* — which the eligibility answer already performs at any prefix size.
- **No resolution at creation**: Domains are not resolved to addresses at creation time. A name that
  resolves into reserved space is caught at scan dispatch, which is where the constitution places
  the non-overridable control.
- **Wildcard values**: Wildcard notation (`*.example.com`) is not a storable target value in this
  specification; a domain target's scope is expressed by the subdomain rule above rather than by
  wildcard syntax.
- **Bulk import**: Adding targets from a pasted list or file upload is out of scope. Targets are
  added one at a time. Bulk operations are a natural follow-on once the list pattern exists.
- **Design**: Spec 002's approved handoff governs all target screens. `ValueCard` — built during
  Spec 002 and until now without a production caller — is the small-screen presentation. The
  `Choice` primitive shipped 2026-08-06 serves the authorization affirmation and filter controls.
- **Two known design gaps**: Spec 002's handoff recorded that `Table` has no sort affordance and the
  component set has no pattern for a collection larger than one screen. Both were deferred with the
  note that a target list would need them. This specification is that list; both patterns must be
  contracted before they are invented ad hoc.
- **Pagination**: The backend's existing opaque-cursor pagination is assumed reusable, which is what
  makes the no-repeat/no-skip guarantee in FR-017 achievable.
- **Scan engine**: Spec 004 consumes FR-027's eligibility answer and re-applies the denylist at
  dispatch. Nothing in this specification depends on Spec 004 existing.

## Resolved Decisions

Six decisions were not safely defaultable. D1–D4 materially changed scope and were ruled by the
product owner on **2026-08-07**; **D4 supersedes D2** and carries a constitution amendment with it.
D5 and D6 were ruled on **2026-08-09**, during Phase 1 implementation, and change no requirement —
D5 fixes wording the requirements had always assumed existed, and D6 corrects an example that
contradicted a rule. All are folded into the requirements above.

### D1 — A verified apex authorizes its subdomains, and discovered hosts are recorded as derived targets

**Ruled**: apex verification covers subdomains; each discovered host is recorded as a derived target
inheriting the parent's authorization. *(FR-009 to FR-011)*

Keeps the usability of a single proof — which is how bug bounty scopes are written and the only
thing that makes `subfinder` output actionable at volume — while preserving a per-host audit trail,
so "what was scanned and under whose authorization" is answerable per host rather than per zone.

The cost is a derived-target concept in the data model before the discovery that produces one
exists. That cost is bounded deliberately: this specification defines the rule and the storage and
creates no derived targets. The rule cannot wait for Spec 006, because FR-027 must already answer
for hosts that are not stored targets.

### ~~D2 — IP and range targets are scannable on attestation alone~~ — SUPERSEDED by D4

*Retained because the reasoning that overturned it is worth reading, and because the plan gate
failing on it is what produced D4.*

**Was ruled**: attestation-only. No proof of control for address targets; a terminal **Attested**
state and scan-eligible. *(then FR-026)*

**Recorded at the time as an exception to Principle II, not a reading of it.** The principle
required ownership verification to gate traffic-generating scans, and it is marked NON-NEGOTIABLE —
which the constitution says means such principles "are resolved, not justified" and admit no
Complexity Tracking exception. The specification therefore did not comply, and said so rather than
dressing the gap as a design choice. Closing it was to require either an amendment PR to
`.specify/memory/constitution.md` naming the exception, or a later ruling supplying an equivalent
proof for address-based targets — RDAP/WHOIS abuse-contact challenge, reverse-DNS PTR challenge, and
manual operator review were the three alternatives considered and set aside.

**What actually happened**: the plan gate failed on it, as intended. Then the failure was examined
rather than worked around, and it turned out to indict **the principle**, not the ruling — see D4.
The instruction "carry this into the plan gate explicitly; a reviewer must not wave it through" did
its whole job. A violation that had been laundered into a Complexity Tracking row would have been
waved through, and the product assumption underneath it would still be there.

### D3 — Exclusions are built now

**Ruled**: a target may carry exclusion entries, and the eligibility answer accounts for them.
*(FR-012 to FR-015, User Story 5)*

This is D1's counterweight, and the two were ruled together for that reason. D1 makes a verified
apex authorize every host beneath it including ones nobody has seen; without exclusions that
authorization could not be narrowed at all, and the first host Spec 006 discovered under a
partially-authorized domain would be scannable with no way to say no. Real authorizations are
written as inclusions *and* exclusions, and the eligibility answer now expresses both.

The cost is a larger data model, UI, and validation surface in this specification. Deferring it
would have been cheaper here and would have made D1 unsafe.

### D4 — Authorization, not ownership, is the requirement — and the constitution was amended

**Ruled**: Principle II conflated *authorization to test* with *ownership of the asset*. It now
distinguishes **ownership verification** from an **authorization grant**, and either is a valid
basis. The minimum for a grant is a **named scope plus a retained evidence artifact**.
*(FR-038 to FR-046; constitution v1.1.0)*

**The product definition had said this all along.** `PRODUCT.md` describes both primary users as
practitioners "working outward at infrastructure they have been **authorized to test**", and states
the purpose as registering "targets they are authorized to test". The word *own* appears nowhere.
Principle II introduced ownership as the gate and, in doing so, contradicted the document that
defines who this product is for. This was drift, not a new decision — which is why the amendment is
a MINOR version and not a change of direction.

**Why the ownership-only rule was actively harmful, not merely strict.** A bug bounty program
publishes a scope containing domains and IP ranges. The hunter is authorized by the program and is
structurally incapable of completing any ownership challenge, because they are not the owner. Under
D2, address targets were exempted and domains were not — meaning **a bug bounty domain could not be
added at all**. The rule did not make the platform safer; it made the principle unsatisfiable for
the primary personas, which is the condition under which a non-negotiable control gets worked
around instead of met.

**What stops this being D2 with a better name.** A grant must supply three things a checkbox
cannot, and FR-046 says the quiet part explicitly:

| Requirement | What it prevents |
|---|---|
| A **declared scope** the target must fall inside (FR-042) | A grant that authorizes everything |
| A **retained artifact** (FR-040) | A claim with nothing to produce later |
| An **expiry**, revocable (FR-041) | An engagement that authorizes traffic forever |
| **An attestation is never a basis** (FR-046) | The rename this ruling could have become |

The denylist remains non-overridable **regardless of basis** — a program listing a shared range does
not unlock it. That floor matters here specifically: third-party assets inside published bug bounty
scopes (shadow IT, shared hosting, SaaS subdomains) are a well-documented way to reach
infrastructure whose owner agreed to nothing.

**What it unblocked beyond the IP case**: a hunter can now add a bug bounty *domain* under a program
grant without controlling its DNS. That was impossible in every prior version of this spec, and
nobody had noticed, because the debate was about IP ranges.

### D5 — The authorization attestation wording, fixed verbatim at version `2026-08-09`

**Ruled**: the statement a user affirms under FR-002 is the text below, at statement version
`2026-08-09`. It is a product decision, not an implementation detail, because FR-002 stores it
**verbatim** — what a user was shown is the whole content of the record.

> I confirm that I am authorized to perform reconnaissance and security testing against this
> target, either because my organization owns or controls it or because a named engagement or
> published program scope authorizes it, and I accept responsibility for the activity this platform
> performs against it on my behalf.

**Why it names both bases.** A wording that spoke only of ownership would ask the user to affirm
something D4 and constitution v1.1.0 explicitly do not require, and would put the checkbox back in
the position the amendment removed it from — asking bug bounty hunters and pentesters, this
product's two named personas, to claim ownership of assets they are authorized to test and do not
own. The two clauses in the statement are the two bases, in the user's own words.

**Why it names responsibility.** An attestation is not a basis (FR-046) and never authorizes
traffic. What it does is attach a person and a moment to the claim, which is only meaningful if the
person understands they are the one making it.

**Changing it is a versioned change, and the version must move with the text.** Two different
wordings sharing one `statement_version` makes the column useless for the one thing it exists for —
grouping attestations by what was in force — and nothing in the schema can catch it, because the
stored text will be correct and only the label on it will be wrong. The wording lives in `Settings`
so it is deployment-visible, and an empty one is refused at startup.

### D6 — The IDN example is a registrable domain; the reserved-use rule stands

**Ruled**: the internationalized-domain example is `münchen-fixture.com` ≡
`xn--mnchen-fixture-gsb.com`. **FR-003 is unchanged** — `.example` remains on the reserved-use
refusal list, and the reserved-use rule was never the thing in question.

**What was wrong.** Four artifacts — the Edge Cases above, quickstart Scenario 3, research R1, and
task T006 — illustrated the IDN round-trip with `münchen.example`, while FR-003 requires refusing
`.example` by name. T006 was therefore written to assert, in one line, that a value both round-trips
and is refused. It could not have passed.

**Measured before ruling.** The pinned Public Suffix List answers
`publicsuffix('xn--mnchen-3ya.example') = 'example'` under its wildcard default rule, so the
public-suffix check does not catch this either way: the reserved-use check is the only thing that
answers, and FR-003 requires it to refuse.

**Why the example moved rather than the rule.** The rule is a safety property and the example is a
convenience. `.example`, `.test`, `.invalid` and the RFC 5737 address ranges are *reserved for being
examples*, which is precisely what disqualifies them from illustrating anything a validator accepts.
This is research R9 one layer up: there the trap was that the obvious "valid CIDR" is a
documentation range the validator must reject; here it was that the obvious "valid IDN" is a
reserved-use name the validator must reject. Both are cases where the most quotable example is the
one guaranteed to fail, and where the cheap-looking fix is to weaken the validator instead.
