/**
 * T103 — exclusion API calls, for the two owners a scope can be narrowed from (US5).
 *
 * ## One module, two owners, one shape
 *
 * A target exclusion and a grant exclusion differ in the path and in nothing a screen
 * renders, which is why the contract defines a single `Exclusion` schema. Splitting this
 * into two modules would have produced two copies of the same parser and two chances to
 * disagree about how an address is displayed.
 *
 * ## The kind is not sent
 *
 * It is inferred server-side from the shape of the value, so a program's published
 * out-of-scope list can be pasted a line at a time without the user classifying each one.
 * The response carries the kind the server decided, which is what the list displays — if
 * it disagrees with what the user meant, that is visible immediately rather than after a
 * scan.
 *
 * ## Two refusals, two sentences
 *
 * `exclusion_outside_target` and `exclusion_outside_grant_scope` are the same rule at two
 * levels, and they are kept apart here because the *fix* differs: one moves the exclusion
 * to the target that contains it, the other amends the grant. Everything else a value can
 * be refused for is a target rule — exclusions are validated by the same rules targets are
 * — so this falls through to `describeRefusal` rather than restating that table.
 */

import { ApiError, api } from './api';
import { describeRefusal, exclusionSchema, refusalRule } from './targets';
import type { Exclusion } from './targets';

export const EXCLUSION_VALUE_MAX = 255;

// Re-exported rather than declared here, because `TargetDetail` and `GrantDetail` both
// embed the shape and importing it from this module would make the two files a cycle.
// The backend's `schemas/exclusion.py` re-exports it from `schemas/target.py` for the
// same reason, and one contract schema deserves one parser.
export { exclusionSchema };
export type { Exclusion };

/** Which owner a call is about. The path is the only thing that differs. */
export type ExclusionOwner =
  | { level: 'target'; projectId: string; targetId: string }
  | { level: 'grant'; grantId: string };

function ownerPath(owner: ExclusionOwner): string {
  return owner.level === 'target'
    ? `/projects/${owner.projectId}/targets/${owner.targetId}/exclusions`
    : `/authorization-grants/${owner.grantId}/exclusions`;
}

/**
 * **`GET .../exclusions` has no client here, deliberately.**
 *
 * The endpoint exists and is tested on the server, and it is the right shape for a client
 * that wants the set back without re-reading its owner. This app is not that client: both
 * detail responses already embed the list, so a binding would sit in this module with
 * nothing calling it and nothing measuring whether its parsing is right — the failure
 * `services/grants.ts` records for `PATCH`, and `repositories/target.py` for
 * `count_by_status`. An unexercised function reads as a supported operation to the next
 * caller. It ships with the screen that needs it.
 */
export async function addExclusion(owner: ExclusionOwner, value: string): Promise<Exclusion> {
  return exclusionSchema.parse(await api.post<unknown>(ownerPath(owner), { value }));
}

export async function removeExclusion(owner: ExclusionOwner, exclusionId: string): Promise<void> {
  await api.delete<unknown>(`${ownerPath(owner)}/${exclusionId}`);
}

const OUTSIDE_TARGET =
  'That value is not inside this target, so excluding it here would narrow the whole organization from a row nobody would think to open. Add it to the target that actually contains it.';
const OUTSIDE_GRANT_SCOPE =
  'That value is not inside what this authorization declares. Amend the scope, or record the exclusion on the target it belongs to.';
const DUPLICATE = 'That value is already excluded here.';

export function describeExclusionRefusal(error: unknown): string {
  const rule = refusalRule(error);
  if (rule === 'exclusion_outside_target') return OUTSIDE_TARGET;
  if (rule === 'exclusion_outside_grant_scope') return OUTSIDE_GRANT_SCOPE;
  // The 409 carries no rule — the contract answers it with a plain `Problem`, because a
  // duplicate is not a category of malformed value. Matched on the status instead of
  // inventing a rule the server does not send.
  if (error instanceof ApiError && error.status === 409) return DUPLICATE;
  return describeRefusal(error);
}
