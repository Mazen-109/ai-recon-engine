/**
 * T091 — authorization-grant API calls, and the vocabulary the grant form speaks (US4).
 *
 * ## `state` is read, never computed here
 *
 * A grant is live, expired or revoked, and the server derives that on every read by
 * comparing its window against the clock. This module does **not** re-derive it from
 * `expires_at`: the browser's clock is the user's, it can be wrong by hours, and a screen
 * that told someone their engagement was still live when the server disagreed would be
 * wrong in the direction that gets acted on. The dates are rendered beside the state so a
 * reader can see *why*, but the answer is the server's.
 *
 * ## Three refusals, three sentences
 *
 * `grant_evidence_missing`, `grant_scope_empty` and `grant_expiry_missing` are what
 * separate a grant from the checkbox constitution v1.1.0 replaced, so each gets a sentence
 * that says what the field is *for* rather than restating that it is required. A user who
 * is told "scope is required" fills in the scope statement — the free-text one, which
 * authorizes nothing.
 *
 * Scope entries are validated by the same rules as targets, so a scope refusal can be any
 * target rule. Those live in `services/targets.ts` and are reused rather than copied;
 * `describeGrantRefusal` falls through to `describeRefusal` for exactly that reason.
 */

import { z } from 'zod';

import { ApiError, api } from './api';
import { describeRefusal, exclusionSchema, refusalRule, targetKinds } from './targets';

export const grantKinds = ['bounty_program', 'pentest_engagement', 'customer_authorization'] as const;
export type GrantKind = (typeof grantKinds)[number];

export const evidenceKinds = ['url', 'document'] as const;
export type EvidenceKind = (typeof evidenceKinds)[number];

export const grantStates = ['live', 'expired', 'revoked'] as const;
export type GrantState = (typeof grantStates)[number];

export const GRANT_NAME_MAX = 120;
export const GRANT_SCOPE_STATEMENT_MAX = 4000;

export const evidenceSchema = z.object({
  kind: z.enum(evidenceKinds),
  ref: z.string(),
});

export const grantSchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(grantKinds),
  name: z.string(),
  evidence: evidenceSchema,
  scope_statement: z.string().nullable().optional(),
  effective_from: z.string(),
  expires_at: z.string(),
  revoked_at: z.string().nullable().optional(),
  state: z.enum(grantStates),
  scope_count: z.number(),
  attached_target_count: z.number(),
});
export type Grant = z.infer<typeof grantSchema>;

export const scopeEntrySchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(targetKinds),
  value: z.string(),
});
export type ScopeEntry = z.infer<typeof scopeEntrySchema>;

export const grantDetailSchema = grantSchema.extend({
  scope: z.array(scopeEntrySchema),
  /** The program's published out-of-scope list (FR-043) — the same shape a target's is. */
  exclusions: z.array(exclusionSchema),
});
export type GrantDetail = z.infer<typeof grantDetailSchema>;

/**
 * **`PATCH /authorization-grants/{id}` has no client here, deliberately.**
 *
 * The endpoint exists and is tested on the server, and amending a scope is the operation
 * that produces `orphaned_target_ids` — the list of targets a narrowing just made
 * ineligible without detaching them. A binding for it would sit in this module today with
 * nothing calling it and nothing measuring whether its response shape is right, which is
 * the failure `repositories/target.py` records for `count_by_status`: an unexercised
 * function reads as a supported operation to the next caller.
 *
 * It ships with the screen that narrows a scope, and that screen has to be designed around
 * the orphan list rather than around the form — a control that quietly costs a user four
 * attachments is worse than no control.
 */
export const grantPageSchema = z.object({
  items: z.array(grantSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number().nullable().optional(),
});
export type GrantPage = z.infer<typeof grantPageSchema>;

export type GrantStateFilter = GrantState | 'all';

export interface ListGrantsOptions {
  state?: GrantStateFilter;
  cursor?: string | undefined;
  limit?: number;
}

export async function listGrants(options: ListGrantsOptions = {}): Promise<GrantPage> {
  const params = new URLSearchParams();
  if (options.state) params.set('state', options.state);
  if (options.cursor) params.set('cursor', options.cursor);
  if (options.limit !== undefined) params.set('limit', String(options.limit));

  const query = params.toString();
  return grantPageSchema.parse(await api.get<unknown>(`/authorization-grants${query ? `?${query}` : ''}`));
}

export async function fetchGrant(grantId: string): Promise<GrantDetail> {
  return grantDetailSchema.parse(await api.get<unknown>(`/authorization-grants/${grantId}`));
}

/**
 * A pasted scope block to entries, one per line.
 *
 * Lives here rather than in the form because it is a property of what the endpoint takes,
 * not of how the field looks. Blank lines are dropped rather than refused: a trailing
 * newline in a paste is not a value the user meant, and the server would answer an empty
 * entry with a refusal the user cannot see the cause of.
 */
export function splitScope(raw: string): string[] {
  return raw
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '');
}

export interface RecordGrantInput {
  kind: GrantKind;
  name: string;
  evidenceKind: EvidenceKind;
  evidenceRef: string;
  /** One entry per line as typed; split and trimmed here, refused empty by the server. */
  scope: string[];
  scopeStatement?: string | null;
  expiresAt: string;
}

export async function recordGrant(input: RecordGrantInput): Promise<Grant> {
  return grantSchema.parse(
    await api.post<unknown>('/authorization-grants', {
      kind: input.kind,
      name: input.name,
      evidence: { kind: input.evidenceKind, ref: input.evidenceRef },
      scope: input.scope,
      ...(input.scopeStatement ? { scope_statement: input.scopeStatement } : {}),
      expires_at: input.expiresAt,
    }),
  );
}

/** Revocation, not deletion. The record of what authorized past traffic survives (FR-041). */
export async function revokeGrant(grantId: string): Promise<Grant> {
  return grantSchema.parse(await api.delete<unknown>(`/authorization-grants/${grantId}`));
}

function authorizationPath(projectId: string, targetId: string): string {
  return `/projects/${projectId}/targets/${targetId}/authorization`;
}

/**
 * Attaching and detaching mutate the **target**, so both carry its version (T114).
 *
 * These two are target mutations that happen to be about grants — they write
 * `authorization_grant_id` and `status` on the target row — so the contract guards them
 * with the same `If-Match` as the other four (FR-034). The version is the target's, never
 * the grant's, which is worth being explicit about here because this module is otherwise
 * entirely about grants.
 */
export async function attachGrant(
  projectId: string,
  targetId: string,
  grantId: string,
  targetVersion: number,
): Promise<unknown> {
  return api.put<unknown>(
    authorizationPath(projectId, targetId),
    { grant_id: grantId },
    targetVersion,
  );
}

export async function detachGrant(
  projectId: string,
  targetId: string,
  targetVersion: number,
): Promise<unknown> {
  return api.delete<unknown>(authorizationPath(projectId, targetId), undefined, targetVersion);
}

/** One line per grant kind, in the user's words rather than the enum's. */
const KIND_LABELS: Record<GrantKind, string> = {
  bounty_program: 'Bug bounty program',
  pentest_engagement: 'Penetration test engagement',
  customer_authorization: 'Customer authorization',
};

export function describeGrantKind(kind: GrantKind): string {
  return KIND_LABELS[kind];
}

/**
 * The tone each state is drawn in, shared by the list and the detail so they cannot
 * disagree. `expired` and `revoked` are both "this authorizes nothing", and they are still
 * two labels: one is renewed, the other is reinstated.
 */
export function describeGrantState(state: GrantState): { tone: 'verified' | 'warning' | 'unavailable'; label: string } {
  if (state === 'live') return { tone: 'verified', label: 'Live' };
  if (state === 'expired') return { tone: 'warning', label: 'Expired' };
  return { tone: 'unavailable', label: 'Revoked' };
}

const GRANT_RULE_MESSAGES: Record<string, string> = {
  grant_evidence_missing:
    'Record where this authorization is retained — the program’s page, or the reference of the signed document. A grant without an artifact is an assertion nobody can check later.',
  grant_scope_empty:
    'Declare what this grant covers, one entry per line. The scope statement above is human context; these entries are what actually authorizes a target.',
  grant_expiry_missing:
    'Give this grant an expiry. An authorization without one authorizes traffic forever, which is what this record exists to prevent.',
  grant_window_invalid:
    'The expiry has to be after the date this grant takes effect — a window that closes as it opens authorizes nothing.',
  grant_expired:
    'That grant is outside its effective window, so it cannot authorize anything. Amend its expiry, or record the renewed engagement.',
  grant_revoked:
    'That grant has been revoked. Record the new authorization rather than reviving the withdrawn one.',
  outside_grant_scope:
    'This target is not inside the scope that grant declares. Amend the grant’s scope, or attach a grant that actually covers this asset.',
};

/**
 * A grant refusal, or a target refusal — because a scope entry is validated by exactly the
 * rules a target is (FR-039), and a program page naming `127.0.0.1` is refused by the same
 * sentence that refuses it as a target.
 *
 * That sentence was written for one value, so a refused scope entry is named ahead of it:
 * in a long scope, "private-use space" alone left the user to find the line.
 */
export function describeGrantRefusal(error: unknown): string {
  const rule = refusalRule(error);
  const known = rule === undefined ? undefined : GRANT_RULE_MESSAGES[rule];
  if (known !== undefined) return known;
  const sentence = describeRefusal(error);
  const entry = error instanceof ApiError ? error.problem.entry : undefined;
  return entry === undefined ? sentence : `Scope entry “${entry}”: ${sentence}`;
}

/** Exposed for the test that asserts the table covers every grant rule the API can send. */
export const knownGrantRules: readonly string[] = Object.keys(GRANT_RULE_MESSAGES);
