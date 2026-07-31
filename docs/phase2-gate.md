# Phase 2 Exit Gate — Spec 001

**Task**: T053 · **Status**: recorded 2026-07-29

This gate exists because several foundational tests are written to be red or empty
until later phases populate them. Without an explicit record of *which* ones and
*why*, "correctly pending" and "actually broken" look identical on a test report —
and the second one hides inside the first.

## Must be green before Phase 3 begins

| Test | Task | Proves |
|---|---|---|
| `tests/unit/test_log_redaction.py` | T028 | Redaction is the final dict-level processor and cannot be bypassed by an upstream one (FR-032) |
| `tests/unit/test_audit_metadata.py` | T033 | No credential-shaped key can reach `audit_entries.metadata` (SC-008) |
| `tests/security/test_audit_immutable.py` | T031 | `recon_app` holds no `UPDATE`/`DELETE`/`TRUNCATE` on `audit_entries`, and the trigger is installed (research.md R5) |
| `tests/security/test_auth_role_scope.py` | T034 | `recon_auth` cannot bypass RLS, cannot create objects, and cannot read `audit_entries` (research.md R2) |
| `tests/integration/test_connection_isolation.py` | T048 | Tenant context is transaction-local; a recycled connection carries none; an unscoped session sees zero rows |
| `tests/contract/test_contract_coverage.py` | T046 | Every route the app serves is documented in `contracts/openapi.yaml` |

## Expected to report nothing — and why

| Test | Task | Expected state | Clears in |
|---|---|---|---|
| `tests/security/test_cross_tenant.py` | T047 | Parametrized cases **skip**: no tenant-scoped routes exist yet, so the generator finds none. `test_route_discovery_is_wired` still runs and must pass — it proves the generator itself works. | Phase 3 (T077) attaches the first router |
| `test_contract_coverage.py::test_documented_operations_are_implemented` | T046 | **Skips** with a count of unimplemented operations | Progressively, through Phase 7 |
| `test_auth_role_scope.py::test_permitted_user_columns_are_the_documented_set` | T034 | **Skips** — `users` arrives in migration 0003 | Phase 3 (T071) |

## The rule

Any red test **not** in the second table blocks the phase. A test moving from the
second table to the first is progress; a test moving the other way is a regression
and must be explained before Phase 3 continues.

`test_route_discovery_is_wired` is the specific guard against the failure this gate
worries about: once routes exist, an empty discovery list would mean the cross-tenant
generator silently stopped finding them, and the security suite would report success
while testing nothing.
