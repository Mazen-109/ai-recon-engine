# Data Model: Local AI tool gateway

This feature adds **one** tenant-owned table and a small set of audit actions. It creates no
new offensive-result store: scans, observations, generated artifacts, and audit entries are
the existing Spec 004/006 tables, reached through their existing repositories under the MCP
session's organization context.

## New table: `mcp_access_tokens`

A revocable, expiring credential an MCP client presents to authenticate a session. The secret
is shown once at issuance and stored only as a hash.

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID PK | |
| `organization_id` | UUID, NOT NULL | Tenant owner. RLS predicate column. |
| `user_id` | UUID, NOT NULL | The user the session acts as; FK to users. |
| `name` | text, NOT NULL | Human label the user gives the token ("Claude Desktop, laptop"). |
| `token_hash` | text, NOT NULL | Hash of the secret (never the secret). Unique. |
| `token_prefix` | text, NOT NULL | Short non-secret prefix, so the user can tell tokens apart in a list. |
| `created_at` | timestamptz, NOT NULL | |
| `expires_at` | timestamptz, NOT NULL | Mandatory expiry (FR-005). |
| `revoked_at` | timestamptz, NULL | Set on revoke; a revoked token authenticates nothing. |
| `last_used_at` | timestamptz, NULL | Updated on use, for the user's own visibility. |

**Rules**
- RLS forces `organization_id = current_setting('app.current_org_id')`, like every tenant
  table (Principle III).
- A token authenticates iff it exists, is not revoked, and `expires_at` is in the future.
- It resolves to its `user_id` + `organization_id` and the user's current role — it grants
  nothing the user does not already have.
- The secret has enough entropy that `token_prefix` leaks nothing useful.

## Audit actions (append to the `audit_action` enum)

Added by migration `0021_mcp_tokens` (an `ALTER TYPE ... ADD VALUE` per label, following the
Spec 006 pattern; revision id ≤ 32 chars):

| Action | Emitted when |
|--------|--------------|
| `mcp_token.issued` | A user issues an MCP token. The token id is the entry's `resource_id`, the user its `actor_user_id`; metadata adds `prefix`, `name`, `expires_at`. Never the secret. |
| `mcp_token.revoked` | A user (or expiry sweep) revokes one. Token id in `resource_id`; metadata adds `prefix`. |
| `mcp.session.authenticated` | A valid token authenticates an MCP session. Token id in `resource_id`, user in `actor_user_id`, org on the entry; metadata adds `prefix`. |

Tool dispatches, refusals, and backend failures made through MCP reuse the **existing**
Spec 004/006 audit actions (`scan.*`, `payload.*`, tool outcomes, refusals) unchanged, so a
dispatch is attributable to user + tenant + basis identically to the API path (FR-006).

## Metadata allowlist

The three new actions' metadata keys (`token_id`, `token_prefix`, `name`, `expires_at`,
`user_id`) are added to `services/audit.py`'s per-action allowlist. None is a forbidden-key
fragment (no password/token/secret/hash value is ever placed in metadata — `token_prefix` is
non-secret by construction).
