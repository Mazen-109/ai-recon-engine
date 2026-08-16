"""T101 — an exclusion denies what it *overlaps*, not only what it contains.

`0009` wrote all four resolver functions with the same operator, which was right for
three of them and wrong for this one. `>>=` asks "does this row cover the whole
candidate", and that is exactly the question inclusion should ask: a grant authorizes a
`/16` only if its declared scope reaches every address in it. Denial is the other
direction. With `>>=`, the candidate `10.0.0.0/16` and an exclusion of `10.0.5.0/24`
inside it produce *no match*, so a range a tenant had partly carved out would resolve
eligible and a dispatcher expanding it would send traffic to the excluded hosts.

`&&` — "overlaps" — is the same answer as `>>=` for every address candidate, because a
single address either falls inside a network or does not. The two differ only where the
candidate is itself a network, which is the case this migration exists for. FR-013 calls
the precedence absolute; a partial overlap that answered "not excluded" would make it
conditional on how the caller phrased the question.

The GiST `inet_ops` opclass indexes `&&` as it does `>>=`, so `gix_exclusions_network`
keeps serving the lookup and no index changes.

Dropped and recreated rather than `CREATE OR REPLACE`d: the function is owned by
`recon_resolver`, and going through `0009`'s exact create-then-hand-over sequence is what
keeps the ownership, the `REVOKE … FROM PUBLIC`, and the single `GRANT EXECUTE` in one
place a reader can check. The temporary `CREATE` on the schema is granted and revoked here
for the same reason it is there.

Revision ID: 0011_exclusion_overlap
Revises: 0010_target_audit_actions
"""

from __future__ import annotations

from alembic import op

revision: str = "0011_exclusion_overlap"
down_revision: str | None = "0010_target_audit_actions"
branch_labels: str | None = None
depends_on: str | None = None

RESOLVER_ROLE = "recon_resolver"
APP_ROLE = "recon_app"

SIGNATURE = "resolve_exclusion_matches(p_organization_id uuid, p_candidate inet)"
IDENTITY = "public.resolve_exclusion_matches(uuid, inet)"
RETURNS = "exclusion_id uuid, target_id uuid, grant_id uuid"

#: Verbatim from `0009`. Repeated rather than imported: a migration describes the schema
#: at one point in history, and one that read its predecessor's constants would change
#: meaning the day that predecessor was edited.
_TENANT_GUARD = """
           p_organization_id IS NOT NULL
       AND p_organization_id = NULLIF(
               pg_catalog.current_setting('app.current_org_id', true), '')::uuid
"""

_BODY = """
        SELECT e.id, e.target_id, e.grant_id
          FROM public.target_exclusions e
         WHERE {guard}
           AND e.organization_id = p_organization_id
           AND e.network {operator} p_candidate
"""

#: Overlaps. See the module docstring — this is the whole of the change.
OVERLAPS = "&&"
#: What `0009` shipped: contains-or-equals.
CONTAINS = ">>="


def _replace(operator: str) -> None:
    op.execute(f"GRANT CREATE ON SCHEMA public TO {RESOLVER_ROLE}")
    op.execute(f"DROP FUNCTION IF EXISTS {IDENTITY}")
    op.execute(
        f"""
        CREATE FUNCTION public.{SIGNATURE}
        RETURNS TABLE ({RETURNS})
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = ''
        AS $function$
        {_BODY.format(guard=_TENANT_GUARD, operator=operator)}
        $function$
        """
    )
    op.execute(f"ALTER FUNCTION {IDENTITY} OWNER TO {RESOLVER_ROLE}")
    # `CREATE FUNCTION` grants EXECUTE to PUBLIC by default; forgetting this revoke is the
    # classic SECURITY DEFINER mistake.
    op.execute(f"REVOKE ALL ON FUNCTION {IDENTITY} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {IDENTITY} TO {APP_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {RESOLVER_ROLE}")


def upgrade() -> None:
    _replace(OVERLAPS)


def downgrade() -> None:
    _replace(CONTAINS)
