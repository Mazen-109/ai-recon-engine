"""Spec 003's schema: six enums, eight tables, their indexes, and forced tenant RLS.

Built across T014 (`targets`, `target_attestations`), T015 (the grants and the
attachment), T016 (exclusions, verification, derived hosts), T017 (the containment
indexes) and T018 (row-level security on all eight). One revision rather than five,
because a downgrade to any midpoint would leave a schema that is neither the old one
nor the new one.

**T015 — the second authorization basis (constitution v1.1.0, ruling D4).**
`authorization_grants` and `grant_scope_entries` record an external right to test assets
the tenant does not control, and `targets.authorization_grant_id` attaches one as the
basis of record. Three rules carry the design and all three are in the schema rather than
in a Pydantic model, because a validator holds only for the callers that went through it:

* `expires_at` is **NOT NULL**. A nullable expiry means "forever", and an engagement that
  authorizes traffic forever is what this basis degrades into first (FR-041).
* `ck_grants_evidence_present` uses `btrim`, so a required field cannot be satisfied by a
  space — which is the shape a bypassed validator leaves behind (FR-040).
* `ck_targets_authorized_has_grant` is an **implication, not an equality**. `authorized`
  requires an attached grant; a lapsed grant stays attached while the status falls back to
  `unverified`, because it is the record of what authorized the traffic already sent.

**T016 — narrowing, proving, and inheriting.** `target_exclusions` carries FR-013's
absolute precedence at both levels a scope can be narrowed from, `verification_challenges`
and `verification_attempts` carry the ownership basis, and `derived_targets` ships empty
for Spec 005. Two shapes here are worth reading before changing anything:

* `ux_challenges_one_live` cannot express the predicate the data model asked for, because
  `now()` is not immutable. What it does express ignores expiry, so an expired challenge
  still holds its target's slot — see the comment at the index.
* An attempt has **no column a token could be written to**, and a derived target has none
  for an attestation. Both absences are the enforcement, not a convention on top of it.

**T017 — one index shape for three tables, and a contrib dependency.** The GiST indexes
are multicolumn and lead with `organization_id`, which is a `uuid`, and core PostgreSQL
has no GiST operator class for `uuid` — so `btree_gist` is required for the indexes to be
creatable at all, not as an optimisation. It is a trusted extension from PostgreSQL 13,
and `0001` already creates `citext`.

**`retired_from_status` is here because the state machine and the constraints
contradicted each other.** `data-model.md` promised that retirement preserves the prior
state so restore returns a verified target to verified, while
`ck_targets_verified_at_consistent` was written as an equality that forced `verified_at`
to NULL the moment status became `retired`. Both could not be true. The amendment keeps
the proof and the basis intact through retirement and records the interrupted state in
its own column; restore then returns there only if that basis is *still* live, and
downgrades to `unverified` otherwise, because a target must never come back more trusted
than time has left it.

**Every comparison against `retired_from_status` is NULL-safe, and that is load-bearing.**
A CHECK constraint admits a row when it evaluates to UNKNOWN, so `retired_from_status <>
'verified'` on a row where the column is NULL passes the very rows it was written to
reject — and passes them silently, looking exactly like a constraint that worked.
`IS DISTINCT FROM` is what makes the rule total.

Revision ID: 0008_targets
Revises: 0007_maintenance_role
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers.rls import drop_tenant_rls, enable_tenant_rls, grant_app_crud

revision: str = "0008_targets"
down_revision: str | None = "0007_maintenance_role"
branch_labels: str | None = None
depends_on: str | None = None

TARGET_KIND = ("domain", "address", "range")
TARGET_STATUS = ("unverified", "verified", "verification_failed", "authorized", "retired")
GRANT_KIND = ("bounty_program", "pentest_engagement", "customer_authorization")
EVIDENCE_KIND = ("url", "document")
VERIFICATION_METHOD = ("dns_txt", "http_file")
VERIFICATION_OUTCOME = (
    "succeeded",
    "record_absent",
    "record_mismatch",
    "lookup_failed",
    "refused_rate_limit",
)

#: T018 — every table this revision creates, in dependency order. All eight carry an
#: `organization_id`, so all eight get the same forced tenant policy and the same
#: application grant. `src/core/db.py` names them again in `TENANT_TABLES`, and the
#: cross-tenant suite derives the expected set from the schema rather than from either
#: list, so the two cannot drift apart without a test saying so.
TENANT_TABLES = (
    "targets",
    "target_attestations",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
    "verification_challenges",
    "verification_attempts",
    "derived_targets",
)

#: All six are created here even though only two are used by this revision's tables. They
#: are one vocabulary, and splitting their creation across three revisions means a
#: downgrade to any midpoint leaves half of it behind.
_ENUMS = {
    "target_kind": TARGET_KIND,
    "target_status": TARGET_STATUS,
    "grant_kind": GRANT_KIND,
    "evidence_kind": EVIDENCE_KIND,
    "verification_method": VERIFICATION_METHOD,
    "verification_outcome": VERIFICATION_OUTCOME,
}


def upgrade() -> None:
    bind = op.get_bind()
    for name, labels in _ENUMS.items():
        postgresql.ENUM(*labels, name=name, create_type=False).create(bind, checkfirst=True)

    target_kind = postgresql.ENUM(*TARGET_KIND, name="target_kind", create_type=False)
    target_status = postgresql.ENUM(*TARGET_STATUS, name="target_status", create_type=False)

    op.create_table(
        "targets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", target_kind, nullable=False),
        # Kept alongside the normalized form because a confusable name has to be
        # displayable as the user typed it (research R1).
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=True),
        sa.Column("address", postgresql.INET(), nullable=True),
        sa.Column("network", postgresql.CIDR(), nullable=True),
        sa.Column("status", target_status, nullable=False, server_default="unverified"),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_from_status", target_status, nullable=True),
        sa.Column("note", sa.String(2000), nullable=True),
        sa.Column(
            "labels",
            postgresql.ARRAY(sa.String(32)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # Exactly one value column per kind. Without this a single value can occupy two
        # columns, and the uniqueness expression below then sees two different targets.
        sa.CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL"
            " AND address IS NULL AND network IS NULL)"
            " OR (kind = 'address' AND address IS NOT NULL"
            " AND normalized_value IS NULL AND network IS NULL)"
            " OR (kind = 'range' AND network IS NOT NULL"
            " AND normalized_value IS NULL AND address IS NULL)",
            name="ck_targets_kind_value_consistent",
        ),
        sa.CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name="ck_targets_retired_at_consistent",
        ),
        # A retired target must say what it was, and must not claim it was retired — that
        # would make restore a loop and leave `retired_at` answering nothing.
        sa.CheckConstraint(
            "(status = 'retired') = (retired_from_status IS NOT NULL)"
            " AND (retired_from_status IS DISTINCT FROM 'retired')",
            name="ck_targets_retired_from_status_consistent",
        ),
        # Verification survives retirement. `IS NOT DISTINCT FROM` rather than `=` so the
        # NULL `retired_from_status` of every live target yields FALSE and not UNKNOWN.
        sa.CheckConstraint(
            "(verified_at IS NOT NULL)"
            " = (status = 'verified'"
            " OR retired_from_status IS NOT DISTINCT FROM 'verified')",
            name="ck_targets_verified_at_consistent",
        ),
        sa.CheckConstraint("cardinality(labels) <= 16", name="ck_targets_label_count"),
        sa.CheckConstraint("'' <> ALL(labels)", name="ck_targets_label_non_empty"),
    )

    # Per project, over non-retired rows only: retirement frees the value (FR-033), the
    # same argument archival makes for project names in 0005.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_targets_project_value
            ON targets (project_id, kind,
                        COALESCE(normalized_value, host(address), text(network)))
         WHERE status <> 'retired'
        """
    )

    op.execute(
        """
        CREATE INDEX ix_targets_project_status_created
            ON targets (project_id, status, created_at DESC)
        """
    )

    op.create_table(
        "target_attestations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attested_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        # Stored in full rather than referenced by version id: a reference would make the
        # claim mean whatever that version says *today*, and the record is of what the
        # user was actually shown (FR-002, ruling D5).
        sa.Column("statement_text", sa.Text(), nullable=False),
        sa.Column("statement_version", sa.String(32), nullable=False),
        sa.Column(
            "attested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.execute("CREATE INDEX ix_target_attestations_target ON target_attestations (target_id)")

    # ── T015 — authorization grants ───────────────────────────────────────────────────

    grant_kind = postgresql.ENUM(*GRANT_KIND, name="grant_kind", create_type=False)
    evidence_kind = postgresql.ENUM(*EVIDENCE_KIND, name="evidence_kind", create_type=False)

    op.create_table(
        "authorization_grants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("kind", grant_kind, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("evidence_kind", evidence_kind, nullable=False),
        sa.Column("evidence_ref", sa.Text(), nullable=False),
        # The scope as published, verbatim. Human context beside the machine-readable
        # entries below, never a substitute for them — FR-042 cannot be enforced against
        # free text.
        sa.Column("scope_statement", sa.String(4000), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        # No server default. An expiry the caller did not choose is an expiry nobody
        # agreed to, and a default here would make the NOT NULL above unfalsifiable.
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "recorded_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # data-model.md writes this as `length(btrim(evidence_ref)) > 0`. Single-argument
        # `btrim` trims **spaces only**, so that expression admits a tab and a newline —
        # a required field satisfied by an invisible character, which is precisely the
        # defect the CHECK exists to catch. The character set is named explicitly here.
        sa.CheckConstraint(
            r"length(btrim(evidence_ref, E' \t\r\n')) > 0", name="ck_grants_evidence_present"
        ),
        # `>` and not `>=`: a window that closes as it opens authorizes nothing, and a row
        # nobody can act under still reads as authority to whoever compares timestamps
        # with the wrong operator later.
        sa.CheckConstraint("expires_at > effective_from", name="ck_grants_window_ordered"),
    )

    # The resolver asks one question of this table — "live grants for this organization"
    # — so revoked history is kept out of the index rather than filtered after it.
    op.execute(
        """
        CREATE INDEX ix_grants_org_live
            ON authorization_grants (organization_id, expires_at)
         WHERE revoked_at IS NULL
        """
    )

    op.create_table(
        "grant_scope_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "grant_id",
            sa.Uuid(),
            sa.ForeignKey("authorization_grants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", target_kind, nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=True),
        # Addresses fold into `network` as a /32 or /128, so one column and one operator
        # serve both kinds — the shape `targets` and `target_exclusions` share, which is
        # what lets the resolver's containment logic be written once.
        sa.Column("network", postgresql.CIDR(), nullable=True),
        # The unique index below cannot catch a valueless row: its COALESCE is NULL, and
        # NULLs are distinct, so any number of them fit. They would sit in the table
        # looking like scope while authorizing nothing.
        sa.CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL AND network IS NULL)"
            " OR (kind IN ('address', 'range')"
            " AND network IS NOT NULL AND normalized_value IS NULL)",
            name="ck_grant_scope_kind_value_consistent",
        ),
    )

    # Per grant, not per organization: two bounty programs naming the same domain is
    # ordinary, and which one is the basis of record is the resolver's decision.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_grant_scope_value
            ON grant_scope_entries (grant_id, kind,
                                    COALESCE(normalized_value, text(network)))
        """
    )

    # ── T015 — the attachment ─────────────────────────────────────────────────────────

    op.add_column("targets", sa.Column("authorization_grant_id", sa.Uuid(), nullable=True))
    # RESTRICT rather than SET NULL or CASCADE: silently nulling the column would leave a
    # target that looks attested and is authorized by nothing, which is the state FR-046
    # exists to make impossible. Deleting a grant with attachments is refused; revoking is
    # the supported action, and revocation is what FR-041 wants anyway.
    op.create_foreign_key(
        "fk_targets_authorization_grant",
        "targets",
        "authorization_grants",
        ["authorization_grant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    # One direction only: `authorized` needs a grant, an attached grant needs no status.
    #
    # `IS DISTINCT FROM` for consistency with every other comparison against this nullable
    # column — and here, unusually, `<>` would give the *same* verdict on every row, because
    # UNKNOWN and TRUE both admit and the two spellings only diverge where the constraint
    # already admits. That is worth writing down: it is the one place in this file where a
    # reader could "prove" the spelling is cosmetic, and carrying that conclusion across to
    # `ck_targets_verified_at_consistent` — where UNKNOWN admits rows it was written to
    # reject — is exactly the mistake the amended constraint above exists to prevent.
    op.create_check_constraint(
        "ck_targets_authorized_has_grant",
        "targets",
        "authorization_grant_id IS NOT NULL"
        " OR (status <> 'authorized' AND retired_from_status IS DISTINCT FROM 'authorized')",
    )

    # ── T016 — exclusions ─────────────────────────────────────────────────────────────

    verification_method = postgresql.ENUM(
        *VERIFICATION_METHOD, name="verification_method", create_type=False
    )
    verification_outcome = postgresql.ENUM(
        *VERIFICATION_OUTCOME, name="verification_outcome", create_type=False
    )

    op.create_table(
        "target_exclusions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=True,
        ),
        # CASCADE here while the target *attachment* is RESTRICT, deliberately: an
        # exclusion is a narrowing of a grant that no longer exists, where an attachment
        # is the record of authority a target still stands on.
        sa.Column(
            "grant_id",
            sa.Uuid(),
            sa.ForeignKey("authorization_grants.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("kind", target_kind, nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=True),
        sa.Column("network", postgresql.CIDR(), nullable=True),
        # data-model.md gives this column no target. Every other `*_by_user_id` in this
        # schema references `users` with RESTRICT, and a uuid pointing at users with no
        # foreign key is an omission rather than a design — it admits exclusions
        # attributed to a user who does not exist.
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # An ownerless exclusion is reachable by neither delete path and visible to neither
        # list endpoint, so it would narrow scope with nothing able to widen it back.
        sa.CheckConstraint("num_nonnulls(target_id, grant_id) = 1", name="ck_exclusions_one_owner"),
        # A valueless exclusion is worse than a valueless scope entry: scope that matches
        # nothing merely fails to widen, an exclusion that matches nothing is a promise
        # the user believes they made.
        sa.CheckConstraint(
            "(kind = 'domain' AND normalized_value IS NOT NULL AND network IS NULL)"
            " OR (kind IN ('address', 'range')"
            " AND network IS NOT NULL AND normalized_value IS NULL)",
            name="ck_exclusions_kind_value_consistent",
        ),
    )

    # Rows owned by the other side carry NULL in the leading column, and NULLs are
    # distinct, so each index constrains only its own kind of exclusion.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_exclusions_target_value
            ON target_exclusions (target_id, kind,
                                  COALESCE(normalized_value, text(network)))
        """
    )
    # data-model.md specifies only the target-side index, which leaves a program's
    # published out-of-scope list duplicable — and FR-015 shows an exclusion count in the
    # list, so the duplicate reaches the user as a wrong number rather than as redundancy.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_exclusions_grant_value
            ON target_exclusions (grant_id, kind,
                                  COALESCE(normalized_value, text(network)))
        """
    )

    # ── T016 — ownership verification ─────────────────────────────────────────────────

    op.create_table(
        "verification_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("method", verification_method, nullable=False),
        # Secret. Never logged, never copied into an attempt (Principle VI).
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("expected_record", sa.Text(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # One live challenge per target, arbitrated by an index rather than a service check,
    # for the reason `0005_projects` gives about its name index: two concurrent issue
    # requests both pass a check and only one can pass an index.
    #
    # **The predicate is narrower than data-model.md first wanted, and the difference is a
    # trap.** `WHERE consumed_at IS NULL AND expires_at > now()` is not creatable — `now()`
    # is not immutable — so what exists here ignores expiry, and an expired-but-unconsumed
    # challenge holds the slot indefinitely. Reissuing after a timeout therefore fails with
    # a duplicate key unless the issuance path (T068) retires the stale row first. The
    # expiry half of the rule lives in the query, not in this index.
    op.execute(
        """
        CREATE UNIQUE INDEX ux_challenges_one_live
            ON verification_challenges (target_id)
         WHERE consumed_at IS NULL
        """
    )

    op.create_table(
        "verification_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column(
            "target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # SET NULL, not CASCADE: this row is the evidence that a rate limit fired or a
        # proof failed, and cleaning up spent challenges must not delete the history of
        # what was attempted against them.
        sa.Column(
            "challenge_id",
            sa.Uuid(),
            sa.ForeignKey("verification_challenges.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("method", verification_method, nullable=False),
        # `refused_rate_limit` is one of these because FR-023 wants the refusal to perform
        # no outbound lookup *and* every attempt recorded. A refusal that leaves no trace
        # makes the rate limit unauditable.
        sa.Column("outcome", verification_outcome, nullable=False),
        # What was actually found, truncated. There is deliberately no column the token
        # could be written to — the sanitizer and the log config enforce the same rule at
        # call sites, and only this one cannot be forgotten.
        sa.Column("observed_evidence", sa.String(1000), nullable=True),
        sa.Column(
            "attempted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )

    op.execute(
        """
        CREATE INDEX ix_attempts_target_attempted
            ON verification_attempts (target_id, attempted_at DESC)
        """
    )

    # ── T016 — hosts nobody entered ───────────────────────────────────────────────────

    # **Ships empty.** No production path in Spec 003 inserts here (plan Gate I, T124). It
    # exists now because FR-027 must already answer for hosts that are not stored targets,
    # and because giving Spec 005 a compliant place to put them is cheaper than reshaping
    # the resolver later.
    op.create_table(
        "derived_targets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        # FR-011 — inherited authorization cannot outlive its parent.
        sa.Column(
            "parent_target_id",
            sa.Uuid(),
            sa.ForeignKey("targets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("discovered_by", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        # No attestation column, no status, no grant — and that absence is the design
        # (FR-010). A nullable attestation here would eventually be filled in by
        # something, and inheritance would quietly stop being the rule.
    )

    op.execute(
        """
        CREATE UNIQUE INDEX ux_derived_parent_value
            ON derived_targets (parent_target_id, normalized_value)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_derived_org_normalized
            ON derived_targets (organization_id, normalized_value)
        """
    )

    # ── T017 — the containment indexes ────────────────────────────────────────────────

    # **Required, not optional.** Every GiST index below is multicolumn and leads with
    # `organization_id`, which is a `uuid` — and core PostgreSQL ships no GiST operator
    # class for `uuid`. Without this extension every `CREATE INDEX … USING gist
    # (organization_id, …)` fails outright with "data type uuid has no default operator
    # class for access method gist".
    #
    # `btree_gist` is a *trusted* extension from PostgreSQL 13 onward, so a database
    # owner can install it without superuser — and this project already creates `citext`
    # in `0001`, so contrib is an established dependency rather than a new one.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # The three tables share one column shape, so they share one index shape. Each leads
    # with `organization_id` because the RLS policy adds that predicate to every tenant
    # query whether the caller wrote it or not — an index that does not lead with it
    # turns the resolver's first step into a scan of the whole organization.
    op.execute(
        """
        CREATE INDEX ix_targets_org_normalized
            ON targets (organization_id, normalized_value)
        """
    )
    op.execute(
        """
        CREATE INDEX gix_targets_network
            ON targets USING gist (organization_id, network inet_ops)
        """
    )
    op.execute(
        """
        CREATE INDEX gix_targets_address
            ON targets USING gist (organization_id, address inet_ops)
        """
    )
    # FR-037 is an index lookup or it is a scan of every target in the project. `@>` is
    # array containment and no btree can answer it — which is the whole of data-model.md's
    # argument for labels being a column with a GIN index rather than a ninth table.
    op.execute("CREATE INDEX gin_targets_labels ON targets USING gin (labels)")

    op.execute(
        """
        CREATE INDEX ix_grant_scope_domain
            ON grant_scope_entries (organization_id, normalized_value)
        """
    )
    op.execute(
        """
        CREATE INDEX gix_grant_scope_network
            ON grant_scope_entries USING gist (organization_id, network inet_ops)
        """
    )

    # Organization-scoped rather than target-scoped, because FR-013's precedence is
    # evaluated organization-wide: a host excluded on one target and included by another
    # target's inheritance is ineligible, so the resolver's first step asks the question
    # of the whole tenant at once.
    op.execute(
        """
        CREATE INDEX ix_exclusions_org_normalized
            ON target_exclusions (organization_id, normalized_value)
        """
    )
    op.execute(
        """
        CREATE INDEX gix_exclusions_network
            ON target_exclusions USING gist (organization_id, network inet_ops)
        """
    )

    # ── T018 — tenant isolation ───────────────────────────────────────────────────────

    # Applied in one loop rather than beside each `create_table`, so "which tables are
    # protected" is one readable list instead of eight lines scattered through 300. The
    # startup assertion in `src/core/db.py` refuses to serve traffic unless every one of
    # these reports RLS *enabled and forced*.
    for table in TENANT_TABLES:
        enable_tenant_rls(table)
        grant_app_crud(table)


def downgrade() -> None:
    for table in reversed(TENANT_TABLES):
        drop_tenant_rls(table)

    op.drop_index("gix_exclusions_network", table_name="target_exclusions")
    op.drop_index("ix_exclusions_org_normalized", table_name="target_exclusions")
    op.drop_index("gix_grant_scope_network", table_name="grant_scope_entries")
    op.drop_index("ix_grant_scope_domain", table_name="grant_scope_entries")
    op.drop_index("gin_targets_labels", table_name="targets")
    op.drop_index("gix_targets_address", table_name="targets")
    op.drop_index("gix_targets_network", table_name="targets")
    op.drop_index("ix_targets_org_normalized", table_name="targets")
    # Dropped after the four GiST indexes that depend on it, mirroring `0001`'s handling
    # of `citext`.
    #
    # **`IF EXISTS` does not do what it is easy to read it as doing.** It guards the case
    # where the extension is *absent* — it does not skip one an operator installed first,
    # because that one exists. The upgrade's `CREATE EXTENSION IF NOT EXISTS` is silent
    # about which of the two happened, so this line cannot tell "mine" from "theirs" and
    # removes it either way. On a database shared with objects that use `btree_gist` the
    # drop is refused outright (no CASCADE), which fails the rollback rather than breaking
    # them — the loud direction, but still a rollback that will not run. `0001` carries the
    # same shape for `citext`; see the open item in `PROJECT-LOG.md`.
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
    op.drop_index("ix_derived_org_normalized", table_name="derived_targets")
    op.drop_index("ux_derived_parent_value", table_name="derived_targets")
    op.drop_table("derived_targets")
    op.drop_index("ix_attempts_target_attempted", table_name="verification_attempts")
    op.drop_table("verification_attempts")
    op.drop_index("ux_challenges_one_live", table_name="verification_challenges")
    op.drop_table("verification_challenges")
    op.drop_index("ux_exclusions_grant_value", table_name="target_exclusions")
    op.drop_index("ux_exclusions_target_value", table_name="target_exclusions")
    op.drop_table("target_exclusions")
    op.drop_constraint("ck_targets_authorized_has_grant", "targets", type_="check")
    op.drop_constraint("fk_targets_authorization_grant", "targets", type_="foreignkey")
    op.drop_column("targets", "authorization_grant_id")
    op.drop_index("ux_grant_scope_value", table_name="grant_scope_entries")
    op.drop_table("grant_scope_entries")
    op.drop_index("ix_grants_org_live", table_name="authorization_grants")
    op.drop_table("authorization_grants")
    op.drop_index("ix_target_attestations_target", table_name="target_attestations")
    op.drop_table("target_attestations")
    op.drop_index("ix_targets_project_status_created", table_name="targets")
    op.drop_index("ux_targets_project_value", table_name="targets")
    op.drop_table("targets")
    for name in _ENUMS:
        op.execute(f"DROP TYPE IF EXISTS {name}")
