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

export const targetSchema = z.object({
  id: z.string().uuid(),
  project_id: z.string().uuid(),
  kind: z.enum(targetKinds),
  value: z.string(),
  status: z.enum(['unverified', 'verified', 'verification_failed', 'authorized', 'retired']),
  authorization_basis: authorizationBasisSchema.nullable(),
  scan_eligible: z.boolean(),
  exclusion_count: z.number(),
  labels: z.array(z.string()),
  version: z.number(),
  created_at: z.string(),
  updated_at: z.string(),
});

export type Target = z.infer<typeof targetSchema>;
export type AuthorizationBasis = z.infer<typeof authorizationBasisSchema>;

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
  exclusions: z.array(z.unknown()),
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

  range_malformed: 'Enter a range in CIDR notation, for example 198.18.0.0/24.',
  range_too_large: 'That range is larger than this deployment allows. Add a narrower one.',
  range_overlaps_reserved:
    'Part of that range is reserved space that must never be scanned, even though the range itself looks routable. Split it so the reserved part is excluded.',

  value_carries_scheme_or_path:
    'Enter the host on its own — a path, query string or credentials cannot be part of a target.',

  duplicate_target:
    'This project already has a target with that value. Casing, a trailing dot and an internationalized spelling are all the same name.',

  label_count_exceeded: `A target can carry at most ${String(TARGET_LABEL_MAX_COUNT)} labels.`,
  label_too_long: `Labels can be at most ${String(TARGET_LABEL_MAX_LENGTH)} characters.`,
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
