"""D7 — a narrow `SECURITY DEFINER` boundary so containment can use its indexes.

**The problem, measured in T017.** PostgreSQL will not evaluate a non-leakproof
expression ahead of a row-security qual, because a non-leakproof function could reveal a
row the policy was about to hide. An index condition is evaluated inside the access
method, ahead of everything. `>>=` (`network_supeq`) and `@>` (`arraycontains`) are not
marked leakproof, so under RLS they are demoted to filters and every containment lookup
scans the tenant's whole inventory:

    recon_app   Seq Scan on targets, Rows Removed by Filter: 10000   7.7 ms
    owner       Index Scan using gix_targets_network, cost 8.29      0.0 ms

`texteq` **is** leakproof, which is why the domain and ancestry lookups index normally and
why this gap was invisible until the plans were read closely.

**The mechanism this migration uses, and why it is not the obvious one.** A permissive
policy whose qual is the constant `true` is folded away by the planner, leaving no
security qual for the containment operator to be ordered behind. Measured, on the same
10,000-row fixture: a role with `USING (true)` gets `Index Cond: (organization_id = … AND
network >>= …)`; the *same role* with a tenant-shaped policy is back to a filter. The
index recovery comes from the policy being constant, not from the role being privileged.

So this migration does **not**:

* mark any built-in function `LEAKPROOF` — cluster-wide, superuser-only, and a security
  ruling rather than a migration detail;
* grant `BYPASSRLS` to anyone, least of all `recon_app`;
* relax `FORCE ROW LEVEL SECURITY` anywhere.

**What it does cost, stated plainly.** `recon_resolver` can read every row of four tables
in every organization. Four things confine that:

* it is `NOLOGIN` — nothing connects as it; it exists to own functions;
* it holds `SELECT` and nothing else, on four tables and no others;
* the only code that runs as it is four fixed `LANGUAGE sql` functions, a language that
  *cannot* execute dynamic SQL;
* each function takes an `organization_id` and returns nothing unless it equals the
  tenant context bound on the connection — the same GUC every RLS policy compares
  against — so `EXECUTE` confers no reach beyond the caller's own organization.

`tests/security/test_resolver_boundary.py` asserts every one of those, and
`tests/integration/test_resolution.py` asserts the plans that justify the trade.

**One privilege is taken and given back.** `ALTER FUNCTION … OWNER TO` requires the new
owner to hold `CREATE` on the function's schema, so `CREATE` is granted to
`recon_resolver` for the length of this migration and revoked at the end. A test asserts
it does not survive.

Revision ID: 0009_resolver_functions
Revises: 0008_targets
"""

from __future__ import annotations

from alembic import op

revision: str = "0009_resolver_functions"
down_revision: str | None = "0008_targets"
branch_labels: str | None = None
depends_on: str | None = None

RESOLVER_ROLE = "recon_resolver"
APP_ROLE = "recon_app"

#: Read by the resolver functions and by nothing else. Deliberately not the attestations,
#: challenges, attempts or derived hosts — a challenge row holds a live secret.
RESOLVER_TABLES = (
    "targets",
    "authorization_grants",
    "grant_scope_entries",
    "target_exclusions",
)

#: The whole of the tenant check, repeated verbatim in every function.
#:
#: `p_organization_id` arrives from the caller, so on its own it is an argument and not an
#: authorization. The second line is what makes it one: the value must equal the context
#: bound on this connection, which the request pipeline sets from an authenticated
#: principal and every RLS policy already trusts. Without it, `EXECUTE` on these functions
#: would be a complete cross-tenant read.
#:
#: `NULLIF(…, '')` for the reason `migrations/helpers/rls.py` gives at length: a GUC set
#: with `set_config(…, is_local => true)` reverts to the empty string rather than NULL,
#: and `''::uuid` raises instead of comparing.
_TENANT_GUARD = """
           p_organization_id IS NOT NULL
       AND p_organization_id = NULLIF(
               pg_catalog.current_setting('app.current_org_id', true), '')::uuid
"""


def _create_function(signature: str, returns: str, body: str) -> None:
    """One function, created and then handed to the resolver role.

    `SET search_path = ''` with every identifier schema-qualified. A SECURITY DEFINER
    function that inherits the caller's search path can be redirected by anything the
    caller can create earlier on that path, and then the definer's privileges execute
    someone else's object. `pg_catalog` is still searched implicitly, which is why the
    built-in operators and types below resolve without qualification.
    """
    op.execute(
        f"""
        CREATE FUNCTION public.{signature}
        RETURNS TABLE ({returns})
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = ''
        AS $function$
        {body}
        $function$
        """
    )
    name = signature.split("(")[0]
    argument_types = signature.split("(", 1)[1].rstrip(")")
    identity = f"public.{name}({_argument_types(argument_types)})"

    op.execute(f"ALTER FUNCTION {identity} OWNER TO {RESOLVER_ROLE}")
    # `CREATE FUNCTION` grants EXECUTE to PUBLIC by default. Forgetting this revoke is
    # the classic SECURITY DEFINER mistake: a carefully written function that every role
    # in the cluster can call.
    op.execute(f"REVOKE ALL ON FUNCTION {identity} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {identity} TO {APP_ROLE}")


def _argument_types(arguments: str) -> str:
    """`p_organization_id uuid, p_candidate inet` -> `uuid, inet`."""
    return ", ".join(part.strip().split(" ", 1)[1].strip() for part in arguments.split(","))


FUNCTIONS: tuple[tuple[str, str, str], ...] = (
    (
        "resolve_target_matches(p_organization_id uuid, p_candidate inet)",
        "target_id uuid, project_id uuid, kind public.target_kind,"
        " status public.target_status, authorization_grant_id uuid",
        # UNION ALL rather than `OR`, so each branch gets its own index. The two are
        # disjoint by `ck_targets_kind_value_consistent` — a target populates exactly one
        # value column — so this cannot duplicate a row.
        f"""
        SELECT t.id, t.project_id, t.kind, t.status, t.authorization_grant_id
          FROM public.targets t
         WHERE {_TENANT_GUARD}
           AND t.organization_id = p_organization_id
           AND t.network >>= p_candidate
         UNION ALL
        SELECT t.id, t.project_id, t.kind, t.status, t.authorization_grant_id
          FROM public.targets t
         WHERE {_TENANT_GUARD}
           AND t.organization_id = p_organization_id
           AND t.address >>= p_candidate
        """,
    ),
    (
        "resolve_grant_scope_matches(p_organization_id uuid, p_candidate inet)",
        "grant_id uuid, scope_entry_id uuid",
        # The liveness filter is here rather than in the caller because FR-041 admits no
        # grace period: a revoked or expired grant must not reach a decision at all, and a
        # boundary that returned it would make every caller responsible for remembering.
        f"""
        SELECT s.grant_id, s.id
          FROM public.grant_scope_entries s
          JOIN public.authorization_grants g ON g.id = s.grant_id
         WHERE {_TENANT_GUARD}
           AND s.organization_id = p_organization_id
           AND g.organization_id = p_organization_id
           AND g.revoked_at IS NULL
           AND g.effective_from <= pg_catalog.now()
           AND g.expires_at > pg_catalog.now()
           AND s.network >>= p_candidate
        """,
    ),
    (
        "resolve_exclusion_matches(p_organization_id uuid, p_candidate inet)",
        "exclusion_id uuid, target_id uuid, grant_id uuid",
        # Both levels in one result set. FR-013's precedence is organization-wide and
        # neither level outranks the other, so the resolver asks once.
        f"""
        SELECT e.id, e.target_id, e.grant_id
          FROM public.target_exclusions e
         WHERE {_TENANT_GUARD}
           AND e.organization_id = p_organization_id
           AND e.network >>= p_candidate
        """,
    ),
    (
        "resolve_labelled_target_ids(p_organization_id uuid, p_project_id uuid,"
        " p_labels character varying[])",
        "target_id uuid",
        f"""
        SELECT t.id
          FROM public.targets t
         WHERE {_TENANT_GUARD}
           AND t.organization_id = p_organization_id
           AND t.project_id = p_project_id
           AND t.labels @> p_labels
        """,
    ),
)


def upgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{RESOLVER_ROLE}') THEN
                CREATE ROLE {RESOLVER_ROLE} NOLOGIN;
            END IF;
        END $$;
        """
    )
    # Stated as an ALTER as well as at creation, so re-running against a role someone
    # created by hand cannot leave it more privileged than this migration intends.
    op.execute(
        f"ALTER ROLE {RESOLVER_ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {RESOLVER_ROLE}")

    for table in RESOLVER_TABLES:
        op.execute(f"GRANT SELECT ON {table} TO {RESOLVER_ROLE}")
        # Permissive, and permissive policies are ORed — so this widens what
        # `recon_resolver` sees and changes nothing for any other role. The constant
        # `true` is the point: it folds away, leaving no security qual for the
        # containment operator to be ordered behind.
        op.execute(
            f"""
            CREATE POLICY {table}_resolver_read ON {table}
                FOR SELECT TO {RESOLVER_ROLE}
                USING (true)
            """
        )

    # Required by `ALTER FUNCTION … OWNER TO`, and revoked below. See the module docstring.
    op.execute(f"GRANT CREATE ON SCHEMA public TO {RESOLVER_ROLE}")
    for signature, returns, body in FUNCTIONS:
        _create_function(signature, returns, body)
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {RESOLVER_ROLE}")


def downgrade() -> None:
    for signature, _, _ in FUNCTIONS:
        name = signature.split("(")[0]
        arguments = _argument_types(signature.split("(", 1)[1].rstrip(")"))
        op.execute(f"DROP FUNCTION IF EXISTS public.{name}({arguments})")

    for table in RESOLVER_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_resolver_read ON {table}")
        op.execute(f"REVOKE ALL ON {table} FROM {RESOLVER_ROLE}")

    op.execute(f"REVOKE ALL ON SCHEMA public FROM {RESOLVER_ROLE}")
    # Every policy, grant and owned object above has to be gone first: PostgreSQL refuses
    # to drop a role that anything still depends on.
    op.execute(f"DROP ROLE IF EXISTS {RESOLVER_ROLE}")
