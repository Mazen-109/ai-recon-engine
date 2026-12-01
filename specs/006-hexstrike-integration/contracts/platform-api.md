# Contract: Platform API changes

New and changed endpoints the platform exposes to its own authenticated, tenant-scoped users.
All authorize on (actor, org, resource) exactly like existing scan endpoints; all are RLS-scoped.
Shapes are described at contract level; field-exact schemas live in `backend/src/schemas`.

## Changed

### `POST /api/v1/scans` (create scan)

- **Adds** an optional `profile` field: `recon` (default) | `web` | `exploit`.
- Behavior unchanged otherwise: creation still records the authorization basis; an ineligible
  target is refused here and never reaches the backend.
- **Audit**: on dispatch, emits `scan.dispatched` with `{scan_id, profile, basis, basis_grant_id,
  denylist_decision}`. On gate refusal, emits `scan.refused` with a reason class and no target
  existence leak across tenants.

### `GET /api/v1/scans/{id}/observations`

- Returns the normalized observations for a scan (paginated), org-scoped. This is a **minimal**
  read to prove the feature end-to-end; the full results workspace (search/filter/visualize) is
  Spec 007.

## New

### `POST /api/v1/payloads`

- Body: `{engagement_target_id, kind: "msfvenom_payload", parameters}`.
- Refused unless `engagement_target_id` resolves to a valid, in-scope, unexpired basis.
- Emits audit `payload.requested` and `payload.generated|payload.failed`.
- Returns the `generated_artifact` metadata; content is fetched via a separate, org-scoped download.

### `GET /api/v1/payloads` / `GET /api/v1/payloads/{id}`

- List/read generated artifacts for the org/engagement.

### `PUT /api/v1/scans/{id}/bridge` (and tenant-default variant)

- Body: `{kind: "burp", upstream_endpoint, enabled}`.
- Enables/updates the proxy bridge for a scan (or tenant default). Emits audit `bridge.configured`.
- When a scan requests the bridge but the proxy is unreachable at run time, the scan surfaces a
  clear status; it does not silently run direct.

## Audit event summary (append-only log)

| Event | When |
|-------|------|
| `scan.dispatched` | a scan is dispatched to the backend (with basis + denylist decision) |
| `scan.refused` | the gate refuses a scan before any backend call |
| `scan.expiry_stopped` | basis expired/revoked mid-scan ⇒ further dispatch stopped |
| `bridge.configured` | a Burp bridge is enabled/changed |
| `payload.requested` / `payload.generated` / `payload.failed` | MSFVenom lifecycle |

## Authorization matrix

Actions (create scan, read observations, configure bridge, request payload, read artifact) are
available to the roles already permitted to manage scans/targets on the resource (per Spec
003/004). Cross-tenant or unauthorized requests return the standard not-authorized behavior,
emit an audit event, and never reveal whether the resource exists in another tenant.
