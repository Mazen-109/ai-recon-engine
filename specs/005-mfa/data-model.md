# Data Model: Multi-Factor Authentication

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md) · **Migration**: `0016_second_factors`

Four new tables and three changes to existing ones. Every new table carries a non-nullable
`organization_id`, has row-level security **forced**, and is granted to `recon_app` only for the
operations its service performs. `recon_maint` gains `DELETE` on the two tables with expiring rows,
for the retention purge. `recon_relay` gains nothing: instructions remain ids only.

## Enumerations

| Enum | Values | Notes |
|---|---|---|
| `factor_kind` | `totp`, `email_code`, `sms_code` | D1. Security keys are out of scope |
| `factor_status` | `pending`, `active` | A removed or replaced factor is deleted, not marked: its secret must not outlive it |
| `auth_factor` *(text values in `sessions.auth_factors`)* | `password`, `totp`, `email_code`, `sms_code`, `recovery_code` | Existing column (Spec 001 FR-035). A recovery code is recorded as itself, never as the factor it stood in for |
| `revoked_reason` *(existing)* | + `factor_change`, `recovery_completed` | R10. Distinct from `password_change` so the reason column stays truthful |

## `second_factors`

One enrolled or enrolling factor.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | UUIDv7, as elsewhere |
| `organization_id` | uuid | NOT NULL, FK | RLS key |
| `user_id` | uuid | NOT NULL, FK `users` | |
| `kind` | `factor_kind` | NOT NULL | |
| `status` | `factor_status` | NOT NULL | |
| `sealed_secret` | bytea | NULL; required when `kind = 'totp'` | AES-GCM, AAD = id + `secret` (R3) |
| `sealed_phone` | bytea | NULL; required when `kind = 'sms_code'` | E.164, sealed (FR-031) |
| `phone_last_digits` | char(2) | NULL; set with `sealed_phone` | Display only |
| `last_accepted_step` | bigint | NULL | TOTP replay guard (R1, FR-010): reject any step ≤ this |
| `enrollment_code_hash` | bytea | NULL | Sent code for proving an email/SMS enrollment (R3) |
| `enrollment_code_expires_at` | timestamptz | NULL | |
| `enrollment_codes_sent` | smallint | NOT NULL default 0 | Send cap per enrollment (R5) |
| `expires_at` | timestamptz | NULL; required when `pending` | Unproved enrollment expiry (FR-002): 15 minutes |
| `proved_at` | timestamptz | NULL; required when `active` | |
| `last_used_at` | timestamptz | NULL | |
| `created_at` | timestamptz | NOT NULL default now() | |

**Constraints**
- Unique `(user_id, kind) WHERE status = 'active'`: one active factor of each kind (D8).
- Unique `(user_id, kind) WHERE status = 'pending'`: one enrollment in progress per kind, so two tabs
  cannot race (spec, Edge Cases). Starting again replaces the pending row.
- Check: `kind = 'totp'` ⇔ `sealed_secret IS NOT NULL`; `kind = 'sms_code'` ⇔ `sealed_phone IS NOT
  NULL`.

**Not enforceable as a constraint, enforced in one service method**: an `email_code` factor is
active only while a `totp` or `sms_code` factor is active for the same user (FR-032, FR-038). The
service checks it under a `SELECT … FOR UPDATE` of the user's active factors, and an integration
test drives every path that removes a factor.

**Lifecycle**

```text
           start (reauth)                    prove with valid code
  (none) ─────────────────► pending ──────────────────────────────► active
                              │  expires (15 min) / restart              │
                              ▼                                          │ remove (reauth)
                           deleted ◄──────────────────────────────────────┤ replace: new pending of
                                      delayed recovery completes (FR-037) │ same kind proves → old deleted
```

## `recovery_codes`

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK | |
| `user_id` | uuid | NOT NULL, FK | |
| `set_id` | uuid | NOT NULL | All codes issued together share it |
| `code_hash` | bytea | NOT NULL, UNIQUE | SHA-256 of the normalized code (R3) |
| `used_at` | timestamptz | NULL | Spent once (FR-015) |
| `created_at` | timestamptz | NOT NULL default now() | |

Ten per set (D10). Regenerating deletes every row for the user and inserts the new set in one
transaction (FR-017). Redemption is `UPDATE … SET used_at = now() WHERE code_hash = … AND used_at IS
NULL RETURNING id`. The count of unused codes is what the warning at 3 reads.

## `pending_sign_ins`

The state between a correct password and a valid second factor (R2).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK | Also the cookie's prefix |
| `user_id` | uuid | NOT NULL, FK | |
| `token_hash` | bytea | NOT NULL, UNIQUE | SHA-256 of the whole cookie value |
| `failed_attempts` | smallint | NOT NULL default 0 | Voided at 5 (R5) |
| `sent_code_hash` | bytea | NULL | Latest email/SMS code; a new send replaces it (FR-029) |
| `sent_code_kind` | `factor_kind` | NULL | Which channel the code went to |
| `sent_code_expires_at` | timestamptz | NULL | |
| `codes_sent` | smallint | NOT NULL default 0 | Send cap (R5) |
| `user_agent` | varchar(512) | NULL | Carried to the session it becomes |
| `ip_address` | inet | NULL | |
| `expires_at` | timestamptz | NOT NULL | 5 minutes after creation (D9) |
| `completed_at` | timestamptz | NULL | Set once, atomically (FR-008) |
| `voided_at` | timestamptz | NULL | Throttle, factor change (FR-021) |
| `created_at` | timestamptz | NOT NULL default now() | |

Purged by the retention job one day after `expires_at`. Grants nothing: no route except the three
second-step routes reads it.

## `recovery_requests`

A delayed recovery (D3, FR-033 to FR-037).

| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | uuid | PK | |
| `organization_id` | uuid | NOT NULL, FK | |
| `user_id` | uuid | NOT NULL, FK | |
| `cancel_token_hash` | bytea | NOT NULL, UNIQUE | The announcement's cancel link, `<org>.<secret>` (R2) |
| `started_at` | timestamptz | NOT NULL | |
| `started_ip` | inet | NULL | Shown in the announcement |
| `effective_at` | timestamptz | NOT NULL | `started_at + 7 days` (D12), never changed |
| `reminded_at` | timestamptz | NULL | The 24-hour notice (FR-035) |
| `cancelled_at` | timestamptz | NULL | |
| `cancelled_by` | text | NULL; check in (`second_factor_sign_in`, `session`, `link`) | FR-036 |
| `completed_at` | timestamptz | NULL | |

**Constraints**: unique `(user_id) WHERE cancelled_at IS NULL AND completed_at IS NULL`: one pending
recovery per account, so a second start finds the first and changes nothing (FR-034). Check: not
both `cancelled_at` and `completed_at`.

**Lifecycle**: `pending → cancelled` (any FR-036 action) or `pending → completed` (the
`recovery.complete` instruction at `effective_at`, by compare-and-set; R6). A password change or
reset does not touch the row (D12).

## Changes to existing tables

| Table | Change | Why |
|---|---|---|
| `sessions` | + `reauthenticated_at timestamptz NULL` | D7's 5-minute window (R9) |
| `outbound_messages` | + `channel text NOT NULL default 'email'`, check in (`email`, `sms`); + 11 kinds | R7 |
| `outbox_instructions` | + kinds `recovery.remind`, `recovery.complete`, `message.scrub` | R6; R7's bound on code-bearing messages |

**New message kinds**: `second_factor_code`, `factor_added`, `factor_replaced`, `factor_removed`,
`recovery_code_used`, `recovery_codes_regenerated`, `second_factor_throttled`, `recovery_started`,
`recovery_reminder`, `recovery_cancelled`, `recovery_completed`. Only `second_factor_code` and the
two recovery announcements are sent by SMS (to an enrolled phone); everything else is email.

A `second_factor_code` message's `expires_at` is its code's expiry (5 minutes, FR-005), and a
`message.scrub` instruction is written beside it for that moment (research R7).

## Audit actions (append-only, no code, secret or phone number in metadata)

| Action | Metadata |
|---|---|
| `mfa.enrollment_started` | `kind` |
| `mfa.factor_activated` | `kind`, `sessions_revoked` |
| `mfa.factor_replaced` | `kind`, `sessions_revoked` |
| `mfa.factor_removed` | `kind`, `sessions_revoked`, `cascaded` (email removed with it, FR-038) |
| `mfa.challenge_succeeded` | `method` |
| `mfa.challenge_failed` | `method` |
| `mfa.throttled` | `scope` (`account` / `source`) |
| `mfa.code_send_limited` | `channel` |
| `mfa.recovery_code_used` | `remaining` |
| `mfa.recovery_codes_regenerated` | — |
| `mfa.reauthenticated` | `factors` |
| `recovery.started` | `effective_at` |
| `recovery.reminded` | — |
| `recovery.cancelled` | `cancelled_by` |
| `recovery.completed` | `factors_removed`, `sessions_revoked` |

Fifteen actions. Sessions ended by a factor change are also recorded as the existing
`session.revoked`, with reason `factor_change`. Failures that must survive a rolled-back request
(`mfa.challenge_failed`, `mfa.throttled`) are written through `durable_tenant_transaction`, as
failed sign-ins are.

## Row-level security and roles

| Table | `recon_app` | `recon_maint` | Pre-session reads |
|---|---|---|---|
| `second_factors` | SELECT, INSERT, UPDATE, DELETE | — | Through the pending sign-in's tenant prefix |
| `recovery_codes` | SELECT, INSERT, UPDATE, DELETE | — | Same |
| `pending_sign_ins` | SELECT, INSERT, UPDATE | DELETE | Cookie prefix binds the tenant first (R2) |
| `recovery_requests` | SELECT, INSERT, UPDATE | — | Cancel-link prefix binds the tenant first |

Each policy is `organization_id = current_setting('app.current_org_id')::uuid`, forced, through the
migration helper every tenant table uses. The schema guard (`assert_row_level_security`) gains the
four tables, so the API refuses to start against a database missing any of them.
