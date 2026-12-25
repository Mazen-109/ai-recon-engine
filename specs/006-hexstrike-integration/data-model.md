# Phase 1 Data Model: HexStrike Execution Backend

All tenant-owned tables carry a non-nullable `organization_id` and enforce RLS, consistent with
the existing schema. Timestamps are `timestamptz`. IDs follow the project's `new_id()` convention.

## New entities

### `observations`

A normalized result produced by one tool during one scan.

| Field | Type | Notes |
|-------|------|-------|
| `id` | uuid PK | |
| `organization_id` | uuid, not null | RLS scope |
| `project_id` | uuid, not null | FK → projects |
| `scan_id` | uuid, not null | FK → scans; provenance |
| `target_id` | uuid, not null | FK → targets |
| `kind` | enum | `asset`, `host`, `dns_record`, `technology`, `open_port`, `web_finding`, `other` |
| `tool` | text, not null | producing HexStrike tool name |
| `data` | jsonb, not null | normalized, validated payload for `kind` |
| `basis` | text, not null | authorization basis in force at dispatch (copied from scan) |
| `basis_grant_id` | uuid, null | if the basis was a grant |
| `evidence_blob_id` | uuid, null | FK → evidence_blobs |
| `created_at` | timestamptz, not null | |

- **Validation**: `data` must satisfy the Pydantic model selected by `kind`; unknown/extra tool
  output is dropped, not stored raw here.
- **Relationships**: many observations per scan; optional one evidence blob per observation.
- RLS: readable/writable only within `organization_id`.

### `evidence_blobs`

Bounded raw evidence (tool stdout, a report fragment, a screenshot reference).

| Field | Type | Notes |
|-------|------|-------|
| `id` | uuid PK | |
| `organization_id` | uuid, not null | RLS scope |
| `scan_id` | uuid, not null | FK → scans |
| `tool` | text, not null | |
| `content_ref` | text, not null | object-store key or large-object id |
| `byte_size` | int, not null | enforced ≤ cap |
| `truncated` | bool, not null | true if the tool output exceeded the cap |
| `created_at` | timestamptz, not null | |

- **Validation**: `byte_size` ≤ configured cap; over-cap content is truncated and flagged, never
  stored unbounded.

### `generated_artifacts`

An offensive artifact generated on the backend (v1: MSFVenom payloads).

| Field | Type | Notes |
|-------|------|-------|
| `id` | uuid PK | |
| `organization_id` | uuid, not null | RLS scope |
| `project_id` | uuid, not null | |
| `engagement_target_id` | uuid, not null | the authorized target/engagement |
| `kind` | enum | `msfvenom_payload` (extensible) |
| `parameters` | jsonb, not null | request parameters (platform, format, options) |
| `basis` | text, not null | authorization basis |
| `content_ref` | text, not null | stored artifact reference |
| `byte_size` | int, not null | |
| `created_by_user_id` | uuid, not null | |
| `created_at` | timestamptz, not null | |

- **Validation**: creation refused unless `engagement_target_id` resolves to a valid, in-scope,
  unexpired basis at request time.

### `bridge_configs`

Per-scan (or per-tenant default) proxy bridge settings.

| Field | Type | Notes |
|-------|------|-------|
| `id` | uuid PK | |
| `organization_id` | uuid, not null | RLS scope |
| `scope` | enum | `tenant_default`, `scan` |
| `scan_id` | uuid, null | set when `scope = scan` |
| `kind` | enum | `burp` (extensible: `zap`, …) |
| `upstream_endpoint` | text, not null | proxy host:port the worker passes to tools |
| `enabled` | bool, not null | |
| `created_at` | timestamptz, not null | |

- **Validation**: `upstream_endpoint` is a reachable host:port the worker can resolve; it is a
  proxy, not a scan target, and is not denylist-checked (it is operator-controlled infrastructure).

## Reused entities (unchanged)

- **`scans`** (Spec 004): already carries `state`, `basis`, `basis_grant_id`, `correlation_id`,
  `attempt_count`, lease fields. The HexStrike step reuses the attempt/lease lifecycle as-is. A new
  nullable `profile` column (enum: `recon`, `web`, `exploit`) records which profile ran.
- **`targets`, `authorization_grant`, `target_exclusion`** (Spec 003): consumed by the gate; not
  modified.
- **`audit_entry`** (Spec 001/005): new event types appended (see contracts/platform-api.md).

## Audit actions

Six new `audit_action` labels (CR-Audit, FR-033). The first two are emitted from the worker's
HexStrike step — not from an API endpoint, because the dispatch and the expiry stop are decisions
the worker makes while a scan is `RUNNING`. Each scan entry carries `resource_type='scan'`,
`resource_id`, the scan's `correlation_id`, and the same metadata shape Spec 004's scan entries
use, plus the HexStrike descriptors below. The basis travels in metadata for the same reason it
does on every scan entry: FR-034 requires an entry to say which basis authorized the traffic even
after the scan row is gone.

| Action | When | Actor |
|---|---|---|
| `scan.dispatched` | The gate cleared and the profile's tools were run against the backend | system. Metadata names the `profile`, the per-tool run/fail counts, and the selected/refused counts |
| `scan.expiry_stopped` | Authority lapsed between take and step, so the step did not run | system. The originating user is in metadata |
| `bridge.configured` | A Burp proxy bridge was set for a scan or as the tenant default (US3) | the user who set it. Metadata names the `scope`, `scan_id`, `kind` and `enabled` — never the upstream endpoint |
| `payload.requested` | An MSFVenom payload was requested for an engagement (US4) | the user who requested it. Metadata names the `engagement_target_id`, `project_id`, `kind` and `payload_format` |
| `payload.generated` | The payload was generated and retained as an attributed artifact (US4) | the user. Metadata adds the `basis`, `basis_grant_id` and `byte_size` — never the payload content |
| `payload.failed` | A payload was refused for want of a valid engagement basis, or generation failed; nothing was retained (US4) | the user. Metadata names the `reason`/`eligibility_reason` |

`sanitize_metadata`'s allowlist gains `profile`, `tools_ran`, and `tools_failed` on top of the scan
keys, and the payload keys above for the three `payload.*` actions. Spec 001 made that allowlist
the reason no raw payload can enter an audit row — the generated payload content never does.

## State & lifecycle

The HexStrike step introduces **no new scan states**. It runs within `RUNNING`, produces
observations/evidence on success, and maps backend failure to the existing `AttemptOutcome`
(retry/blocked/failed) so the Spec 004 lifecycle governs terminal state. Per-tool outcomes within a
workflow are recorded on the attempt so a partial failure still stores successful observations.
