/**
 * T040 — target API calls, and the refusal vocabulary the form speaks (US1).
 *
 * ## Every rule gets its own sentence
 *
 * FR-007 exists because "invalid" tells a user to guess. The server answers with a `rule`
 * — `address_cgnat`, `domain_public_suffix`, `range_overlaps_reserved` — and this module
 * is where each one becomes a sentence that says what happened *and* what to do instead.
 * A generic fallback is kept for a rule this build has never heard of, because a server
 * that grows a category should not blank the form; but the fallback is the exception,
 * and `targets.test.tsx` asserts the table covers every rule the endpoint can produce.
 *
 * ## The attestation is not mirrored client-side
 *
 * The statement text is *not* hardcoded here. It is stored verbatim as shown to the user
 * (FR-002, ruling D5), so the copy shown and the copy stored have to be the same string,
 * which means one source: the server. `fetchAttestationStatement` reads it, and the form
 * cannot submit until it has.
 */

import { z } from 'zod';

import { ApiError, api } from './api';
import { activeScanSchema, lastScanSchema } from './scans';

export const TARGET_VALUE_MAX = 255;
export const TARGET_LABEL_MAX_COUNT = 16;
export const TARGET_LABEL_MAX_LENGTH = 32;

export const targetKinds = ['domain', 'address', 'range'] as const;
export type TargetKind = (typeof targetKinds)[number];

export const authorizationBasisSchema = z.object({
  form: z.enum(['ownership', 'grant']),
  grant_id: z.string().uuid().nullable().optional(),
  grant_name: z.string().nullable().optional(),
  expires_at: z.string().nullable().optional(),
});

/**
 * The attached grant once it is revoked or expired. A separate field rather than a state on
 * the basis: a non-null `authorization_basis` means something authorizes traffic, and every
 * reader that tests it for null relies on that. `.nullish()` because responses written
 * before this field existed omit it, and absent and null both mean "nothing lapsed".
 */
export const lapsedGrantSchema = z.object({
  grant_id: z.string().uuid(),
  grant_name: z.string(),
  state: z.enum(['expired', 'revoked']),
  expires_at: z.string(),
  revoked_at: z.string().nullable().optional(),
});

export const targetSchema = z.object({
  id: z.string().uuid(),
  project_id: z.string().uuid(),
  kind: z.enum(targetKinds),
  value: z.string(),
  status: z.enum(['unverified', 'verified', 'verification_failed', 'authorized', 'retired']),
  authorization_basis: authorizationBasisSchema.nullable(),
  lapsed_grant: lapsedGrantSchema.nullish(),
  scan_eligible: z.boolean(),
  /**
   * How many addresses a range covers. **Null for every other kind, and null for an IPv6
   * range** — research R8 caps IPv6 by prefix length because a /48 is a containment test
   * and never a work queue, so there is no count to report. `.nullish()` rather than
   * `.nullable()`: the field is absent from responses written before T119 and a missing
   * key and an explicit null mean the same thing here.
   */
  address_count: z.number().nullish(),
  exclusion_count: z.number(),
  labels: z.array(z.string()),
  version: z.number(),
  created_at: z.string(),
  updated_at: z.string(),
  /**
   * Spec 004, FR-030 — the Queued, Running or Cancelling scan, and the last one that ended.
   * `.nullish()` because they are additive: a response from before Spec 004 omits both.
   */
  active_scan: activeScanSchema.nullish(),
  last_scan: lastScanSchema.nullish(),
});

export type Target = z.infer<typeof targetSchema>;
export type AuthorizationBasis = z.infer<typeof authorizationBasisSchema>;
export type LapsedGrant = z.infer<typeof lapsedGrantSchema>;

export const targetStatuses = [
  'unverified',
  'verified',
  'verification_failed',
  'authorized',
  'retired',
] as const;
export type TargetStatus = (typeof targetStatuses)[number];

/**
 * T057 — one page of targets.
 *
 * `total_count` is optional and usually absent, which is not an omission: the backend
 * paginates by opaque cursor and a count taken in a second query describes a different
 * instant from the page beside it. `Pager` renders an absent total as absent rather than
 * as `0`, and the schema keeps the distinction rather than defaulting it away.
 */
export const targetPageSchema = z.object({
  items: z.array(targetSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number().nullable().optional(),
});
export type TargetPage = z.infer<typeof targetPageSchema>;

/**
 * T103 — one carve-out (FR-012).
 *
 * Declared here rather than in `services/exclusions.ts` because both detail schemas embed
 * it and that module imports this one for the refusal vocabulary; the other direction
 * would be a cycle. `services/exclusions.ts` re-exports it, so callers still reach it
 * through the module that owns the endpoints.
 */
export const exclusionSchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(targetKinds),
  /** As entered: an address reads `1.0.0.1`, not the `1.0.0.1/32` the column holds. */
  value: z.string(),
  created_at: z.string(),
});
export type Exclusion = z.infer<typeof exclusionSchema>;

export const attestationSchema = z.object({
  attested_by: z.object({ id: z.string().uuid() }),
  attested_at: z.string(),
  statement_text: z.string(),
  statement_version: z.string(),
});

export const targetDetailSchema = targetSchema.extend({
  raw_value: z.string(),
  note: z.string().nullable(),
  attestation: attestationSchema,
  /** Null means no proof has ever been attempted — not "verified at no time". */
  verification: z
    .object({
      verified_at: z.string().nullable(),
      expires_at: z.string().nullable(),
      recent_attempts: z.array(z.unknown()).default([]),
    })
    .nullable(),
  exclusions: z.array(exclusionSchema),
});
export type TargetDetail = z.infer<typeof targetDetailSchema>;

export type TargetSortKey = 'value' | 'created_at';
export type TargetSortOrder = 'asc' | 'desc';

export interface ListTargetsOptions {
  /** Repeatable. Empty or absent means every status except `retired` (FR-031). */
  statuses?: TargetStatus[];
  kind?: TargetKind | undefined;
  /** Matched exactly against the target's labels — see the note on the screen. */
  label?: string | undefined;
  sort?: TargetSortKey;
  order?: TargetSortOrder;
  cursor?: string | undefined;
  limit?: number;
}

export async function listTargets(
  projectId: string,
  options: ListTargetsOptions = {},
): Promise<TargetPage> {
  const params = new URLSearchParams();
  // Repeated rather than comma-joined: the server takes `?status=a&status=b` and returns
  // the union, and a comma-joined value would arrive as one unrecognised status.
  for (const status of options.statuses ?? []) params.append('status', status);
  if (options.kind) params.set('kind', options.kind);
  if (options.label) params.set('label', options.label);
  if (options.sort) params.set('sort', options.sort);
  if (options.order) params.set('order', options.order);
  if (options.cursor) params.set('cursor', options.cursor);
  if (options.limit !== undefined) params.set('limit', String(options.limit));

  const query = params.toString();
  return targetPageSchema.parse(
    await api.get<unknown>(`/projects/${projectId}/targets${query ? `?${query}` : ''}`),
  );
}

export async function fetchTarget(projectId: string, targetId: string): Promise<TargetDetail> {
  return targetDetailSchema.parse(
    await api.get<unknown>(`/projects/${projectId}/targets/${targetId}`),
  );
}

/**
 * T075 — ownership verification (US3).
 *
 * `expected_record` is the **only** place the token is ever disclosed, so it is read once
 * from the issue response and held in component state. Nothing re-fetches it: `GET
 * /targets/{id}` does not return it, and a screen that assumed it could recover the value
 * by reloading would silently show a user the wrong thing to publish.
 */
export const verificationMethods = ['dns_txt', 'http_file'] as const;
export type VerificationMethod = (typeof verificationMethods)[number];

export const challengeSchema = z.object({
  id: z.string().uuid(),
  method: z.enum(verificationMethods),
  expected_record: z.string(),
  record_name: z.string().nullable().optional(),
  expires_at: z.string(),
});
export type Challenge = z.infer<typeof challengeSchema>;

export const verificationOutcomes = [
  'succeeded',
  'record_absent',
  'record_mismatch',
  'lookup_failed',
  'refused_rate_limit',
] as const;
export type VerificationOutcome = (typeof verificationOutcomes)[number];

export const verificationResultSchema = z.object({
  method: z.enum(verificationMethods),
  outcome: z.enum(verificationOutcomes),
  observed_evidence: z.string().nullable().optional(),
  attempted_at: z.string(),
  /**
   * Present on a check, absent on a history entry. An attempt row records what was found,
   * not what the target became — so the server omits it rather than stamping the current
   * status onto every past attempt, and this schema keeps the distinction instead of
   * defaulting it away.
   */
  target_status: z.enum(targetStatuses).nullable().optional(),
});
export type VerificationResult = z.infer<typeof verificationResultSchema>;

function verificationPath(projectId: string, targetId: string): string {
  return `/projects/${projectId}/targets/${targetId}/verification`;
}

export async function issueChallenge(
  projectId: string,
  targetId: string,
  method: VerificationMethod,
): Promise<Challenge> {
  return challengeSchema.parse(
    await api.post<unknown>(verificationPath(projectId, targetId), { method }),
  );
}

export async function checkVerification(
  projectId: string,
  targetId: string,
): Promise<VerificationResult> {
  return verificationResultSchema.parse(
    await api.put<unknown>(verificationPath(projectId, targetId), {}),
  );
}

/**
 * One sentence per outcome, and they are four different sentences on purpose.
 *
 * FR-022 requires the outcome to be visible, and the reason the backend keeps four failure
 * outcomes rather than one is that a user fixes each of them differently: `record_absent`
 * means publish it or wait for propagation, `record_mismatch` means the wrong value is
 * published, `lookup_failed` means the check could not complete at all — which is not the
 * user's fault and must not read like it is. Collapsing these into "verification failed"
 * would throw away the whole point of storing them separately.
 */
const OUTCOME_MESSAGES: Record<VerificationOutcome, string> = {
  succeeded: 'Verified. This target now has an ownership basis and is scan-eligible.',
  record_absent:
    'The record was not found. If you have just published it, DNS can take up to an hour to propagate — wait and check again.',
  record_mismatch:
    'A record is published, but it does not carry this challenge. Check the value below against what your zone serves — a previous challenge does not count.',
  lookup_failed:
    'The check could not be completed. This is a problem with the lookup rather than with your record, so nothing needs changing before trying again.',
  refused_rate_limit:
    'Too many checks in the last hour. No lookup was performed. Wait before checking again.',
};

export function describeOutcome(outcome: VerificationOutcome): string {
  return OUTCOME_MESSAGES[outcome];
}

export const attestationStatementSchema = z.object({
  text: z.string(),
  version: z.string(),
});
export type AttestationStatement = z.infer<typeof attestationStatementSchema>;

export interface CreateTargetInput {
  kind: TargetKind;
  value: string;
  statementVersion: string;
  labels?: string[];
  note?: string | null;
}

export async function createTarget(projectId: string, input: CreateTargetInput): Promise<Target> {
  const body = {
    kind: input.kind,
    value: input.value,
    attestation: { affirmed: true, statement_version: input.statementVersion },
    ...(input.labels && input.labels.length > 0 ? { labels: input.labels } : {}),
    ...(input.note ? { note: input.note } : {}),
  };
  return targetSchema.parse(await api.post<unknown>(`/projects/${projectId}/targets`, body));
}

export async function fetchAttestationStatement(): Promise<AttestationStatement> {
  return attestationStatementSchema.parse(await api.get<unknown>('/attestation-statement'));
}

/**
 * T114 — the four lifecycle operations (FR-030 to FR-034).
 *
 * ## Every one of them carries the version, and it is a required argument
 *
 * The server answers `428` to a mutation with no `If-Match` and `409 version_conflict` to
 * a stale one, so a call that could omit the version would be a runtime failure the type
 * system was in a position to prevent. It is taken as a separate parameter rather than
 * read off a `Target` the caller happens to hold, so it is visible at the call site *which
 * read* the write is conditional on — which is the whole content of the guarantee.
 *
 * ## `note: null` and an absent note are different requests
 *
 * `EditTargetInput` distinguishes them the only way JavaScript can: an absent key leaves
 * the note alone and an explicit `null` clears it. `undefined` is dropped from the body
 * rather than serialized, because `JSON.stringify` omits it — which is the behaviour we
 * want and is worth stating, since relying on it silently is how the two cases get
 * conflated by an innocent-looking refactor.
 */
export interface EditTargetInput {
  value?: string;
  note?: string | null;
  labels?: string[];
}

function targetPath(projectId: string, targetId: string): string {
  return `/projects/${projectId}/targets/${targetId}`;
}

export async function editTarget(
  projectId: string,
  targetId: string,
  version: number,
  input: EditTargetInput,
): Promise<TargetDetail> {
  const body: Record<string, unknown> = {};
  if (input.value !== undefined) body.value = input.value;
  if ('note' in input) body.note = input.note;
  if (input.labels !== undefined) body.labels = input.labels;

  return targetDetailSchema.parse(
    await api.patch<unknown>(targetPath(projectId, targetId), body, version),
  );
}

export async function retireTarget(
  projectId: string,
  targetId: string,
  version: number,
): Promise<Target> {
  return targetSchema.parse(
    await api.put<unknown>(`${targetPath(projectId, targetId)}/retirement`, {}, version),
  );
}

export async function restoreTarget(
  projectId: string,
  targetId: string,
  version: number,
): Promise<Target> {
  return targetSchema.parse(
    await api.delete<unknown>(`${targetPath(projectId, targetId)}/retirement`, undefined, version),
  );
}

export async function deleteTarget(
  projectId: string,
  targetId: string,
  version: number,
): Promise<void> {
  await api.delete<undefined>(targetPath(projectId, targetId), undefined, version);
}

/** The server's category for a refusal, when it sent one. */
export function refusalRule(error: unknown): string | undefined {
  if (error instanceof ApiError) return error.problem.rule;
  return undefined;
}

/**
 * One sentence per rule. Each says what was wrong and what would work instead — a refusal
 * that only restates the rule leaves the user where they started.
 */
const RULE_MESSAGES: Record<string, string> = {
  attestation_not_affirmed:
    'Confirm the authorization statement before adding this target. If the wording changed while this form was open, reload to read the current one.',

  domain_malformed: 'That is not a valid domain name. Enter a hostname such as example.com.',
  domain_single_label:
    'Enter a full domain name. A single label like “localhost” has no registrable suffix, so nobody can authorize testing of it.',
  domain_public_suffix:
    'That is a public suffix — nobody controls it, so nobody can authorize testing of it. Enter a domain registered under it.',
  domain_reserved_use:
    'That suffix is reserved for special use and can never be a real target on the public internet.',

  address_malformed: 'That is not a valid IP address.',
  address_private: 'That address is private-use (RFC 1918) and is never reachable from here.',
  address_loopback: 'That address is loopback — it points back at whatever asks for it.',
  address_link_local: 'That address is link-local and cannot be routed.',
  address_multicast: 'That address is multicast, not a single host.',
  address_cgnat:
    'That address is carrier-grade NAT space (RFC 6598). It is shared infrastructure, not a host you can be authorized for.',
  address_documentation:
    'That address is reserved for documentation and examples, so it belongs to nobody.',
  address_reserved: 'That address is reserved and is not publicly routable.',

  // No example block. `198.18.0.0/24` stood here until T121 and is RFC 2544 benchmarking
  // space — refused by the same validator that produces this message, so following the
  // advice earned a second refusal. See `AddTarget.tsx`'s PLACEHOLDER for why no literal
  // can replace it.
  range_malformed: 'Enter a range in CIDR notation — an address, a slash, and a prefix length.',
  range_too_large: 'That range is larger than this deployment allows. Add a narrower one.',
  range_overlaps_reserved:
    'Part of that range is reserved space that must never be scanned, even though the range itself looks routable. Split it so the reserved part is excluded.',

  value_carries_scheme_or_path:
    'Enter the host on its own — a path, query string or credentials cannot be part of a target.',

  duplicate_target:
    'This project already has a target with that value. Casing, a trailing dot and an internationalized spelling are all the same name.',

  label_count_exceeded: `A target can carry at most ${String(TARGET_LABEL_MAX_COUNT)} labels.`,
  label_too_long: `Labels can be at most ${String(TARGET_LABEL_MAX_LENGTH)} characters.`,

  // T114, FR-034. The one refusal here that is not about what the user typed — it says
  // somebody else got there first — so the sentence names the other editor rather than
  // the field, and asks for a reload rather than a correction. Answering "that value is
  // invalid" would send the user to re-check input that was never the problem.
  version_conflict:
    'Somebody else changed this target while this screen was open. Reload it to see the current state, then make your change again — nothing here has been saved.',
};

export function describeRefusal(error: unknown): string {
  const rule = refusalRule(error);
  const known = rule === undefined ? undefined : RULE_MESSAGES[rule];
  if (known !== undefined) return known;

  // A rule this build does not know about. The server's own sentence is a better answer
  // than a shrug, and blanking the form because the vocabulary grew would be worse than
  // both.
  if (error instanceof ApiError) {
    return error.problem.detail ?? 'That target was refused.';
  }
  return 'Something went wrong adding that target. Please try again.';
}

/** Exposed for the test that asserts the table covers the endpoint's whole vocabulary. */
export const knownRules: readonly string[] = Object.keys(RULE_MESSAGES);
