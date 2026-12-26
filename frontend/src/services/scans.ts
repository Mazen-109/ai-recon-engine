/**
 * Spec 004 T049 — scan API calls, and the polling that makes a scan page live.
 *
 * ## Polling, not push (research R8)
 *
 * A live scan is re-read every two seconds and polling stops the moment it is terminal, so
 * an idle tab costs nothing. SC-003 allows five seconds from change to screen: the relay's
 * 500 ms plus one 2 s interval fits with room to spare.
 *
 * ## `useState` and `useEffect`, not TanStack Query
 *
 * R8 names `refetchInterval`. This codebase mounts a `QueryClientProvider` but no page calls
 * `useQuery`, and `shell.test.tsx` renders the routes without a client, so the first page to
 * use it would throw there. The hook below is the service-module shape every other page
 * uses, with a timer that is cleared on unmount and on a terminal state.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { z } from 'zod';

import { ApiError, api, request } from './api';
import { isTerminal, scanReasons, scanStates } from '../lib/scanReasons';
import type { ScanState as ScanStateValue } from '../lib/scanReasons';

/** How often a live scan is re-read (research R8). */
export const SCAN_POLL_MS = 2_000;

const userRefSchema = z.object({ id: z.guid(), display_name: z.string() });

export const scanSchema = z.object({
  id: z.guid(),
  project_id: z.guid(),
  target_id: z.guid(),
  target_value: z.string(),
  state: z.enum(scanStates),
  reason: z.enum(scanReasons).nullable().optional(),
  eligibility_reason: z.string().nullable().optional(),
  basis: z.object({
    form: z.enum(['ownership', 'grant']),
    grant_id: z.guid().nullable().optional(),
  }),
  created_by: userRefSchema,
  cancelled_by: userRefSchema.nullable().optional(),
  retry_of_scan_id: z.guid().nullable().optional(),
  attempt_count: z.number(),
  correlation_id: z.guid(),
  created_at: z.string(),
  started_at: z.string().nullable().optional(),
  finished_at: z.string().nullable().optional(),
});
export type Scan = z.infer<typeof scanSchema>;

export const scanTransitionSchema = z.object({
  from_state: z.enum(scanStates).nullable().optional(),
  to_state: z.enum(scanStates),
  reason: z.enum(scanReasons).nullable().optional(),
  attempt: z.number().nullable().optional(),
  occurred_at: z.string(),
});
export type ScanTransition = z.infer<typeof scanTransitionSchema>;

export const scanAttemptSchema = z.object({
  number: z.number(),
  started_at: z.string(),
  ended_at: z.string().nullable().optional(),
  outcome: z
    .enum(['succeeded', 'transient_error', 'failed', 'blocked', 'cancelled', 'lease_lost'])
    .nullable()
    .optional(),
  error_code: z.string().nullable().optional(),
  resolved_addresses: z.array(z.string()),
  /** Per-tool run result for the attempt (Spec 006): which tools ran and which failed. */
  tool_outcomes: z
    .array(z.object({ tool: z.string(), ok: z.boolean(), reason: z.string().nullish() }))
    .optional()
    .default([]),
});
export type ScanAttempt = z.infer<typeof scanAttemptSchema>;

export const scanDetailSchema = scanSchema.extend({
  retried_by_scan_id: z.guid().nullable().optional(),
  transitions: z.array(scanTransitionSchema),
  attempts: z.array(scanAttemptSchema),
});
export type ScanDetail = z.infer<typeof scanDetailSchema>;

/** `Target.active_scan` / `Target.last_scan` (FR-030), as the target endpoints send them. */
export const activeScanSchema = z.object({ id: z.guid(), state: z.enum(scanStates) });
export const lastScanSchema = activeScanSchema.extend({
  reason: z.enum(scanReasons).nullable().optional(),
  finished_at: z.string().nullable().optional(),
});
export type ActiveScanSummary = z.infer<typeof activeScanSchema>;
export type LastScanSummary = z.infer<typeof lastScanSchema>;

/** T078 — one page of a history list (FR-029). `next_cursor` is null on the last page. */
export const scanPageSchema = z.object({
  items: z.array(scanSchema),
  next_cursor: z.string().nullable(),
});
export type ScanPage = z.infer<typeof scanPageSchema>;

export interface ScanHistoryOptions {
  /** Repeated on the wire, and the server returns the union. Empty means every state. */
  states?: readonly ScanStateValue[];
  cursor?: string | undefined;
  limit?: number;
}

/** Whose history: one target's, or a whole project's across its targets. */
export type ScanHistoryScope =
  { kind: 'target'; projectId: string; targetId: string } | { kind: 'project'; projectId: string };

export async function listScans(
  scope: ScanHistoryScope,
  options: ScanHistoryOptions = {},
): Promise<ScanPage> {
  const params = new URLSearchParams();
  for (const state of options.states ?? []) params.append('state', state);
  if (options.cursor) params.set('cursor', options.cursor);
  if (options.limit !== undefined) params.set('limit', String(options.limit));
  const project = `/projects/${encodeURIComponent(scope.projectId)}`;
  const path =
    scope.kind === 'target'
      ? `${project}/targets/${encodeURIComponent(scope.targetId)}/scans`
      : `${project}/scans`;
  const query = params.toString();
  return scanPageSchema.parse(await api.get<unknown>(`${path}${query ? `?${query}` : ''}`));
}

export async function fetchScan(scanId: string, signal?: AbortSignal): Promise<ScanDetail> {
  const body = await request<unknown>(
    `/scans/${encodeURIComponent(scanId)}`,
    signal ? { signal } : {},
  );
  return scanDetailSchema.parse(body);
}

/**
 * Start a scan. The `Idempotency-Key` is minted per press, so a double submit, or a retry
 * after a dropped response, returns the scan the first press created (FR-007).
 */
export async function startScan(
  projectId: string,
  targetId: string,
  idempotencyKey: string = crypto.randomUUID(),
): Promise<Scan> {
  const body = await request<unknown>(
    `/projects/${encodeURIComponent(projectId)}/targets/${encodeURIComponent(targetId)}/scans`,
    { method: 'POST', headers: { 'Idempotency-Key': idempotencyKey } },
  );
  return scanSchema.parse(body);
}

/**
 * Spec 004 T061 — cancel a scan. Queued ends at once; Running becomes Cancelling and a
 * worker stops it at its next check. A scan that already ended answers `409
 * scan_terminal` with the state it reached, which `cancelRefusal` turns into a sentence.
 */
export async function cancelScan(scanId: string): Promise<Scan> {
  const body = await request<unknown>(`/scans/${encodeURIComponent(scanId)}/cancellation`, {
    method: 'POST',
  });
  return scanSchema.parse(body);
}

/**
 * Spec 004 T070 — retry a Failed or Blocked scan as a **new** scan. Eligibility is asked
 * again, so a basis that lapsed since is `422`; an active scan on the target is `409`.
 */
export async function retryScan(
  scanId: string,
  idempotencyKey: string = crypto.randomUUID(),
): Promise<Scan> {
  const body = await request<unknown>(`/scans/${encodeURIComponent(scanId)}/retry`, {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
  });
  return scanSchema.parse(body);
}

/** The state a refused cancellation reports, or `null` when the error was not that. */
export function cancelRefusal(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.problem.rule !== 'scan_terminal') return null;
  const state = (error.problem as { state?: unknown }).state;
  return typeof state === 'string' ? state : 'ended';
}

/**
 * Why a start was refused, as a sentence — or `null` when the error was not a refusal.
 * `409` and `422` mean the target changed under the user, so the caller refetches it.
 */
export function startRefusal(error: unknown): { rule: string; eligibilityReason?: string } | null {
  if (!(error instanceof ApiError)) return null;
  const rule = error.problem.rule;
  if (rule !== 'scan_already_active' && rule !== 'scan_target_ineligible') return null;
  const extra = error.problem as { eligibility_reason?: unknown };
  return typeof extra.eligibility_reason === 'string'
    ? { rule, eligibilityReason: extra.eligibility_reason }
    : { rule };
}

export interface ScanPoll {
  scan: ScanDetail | null;
  error: string | null;
  reload: () => void;
}

/** One scan, re-read every `SCAN_POLL_MS` while it is live and never after (R8, FR-028). */
export function useScan(scanId: string | null): ScanPoll {
  const [scan, setScan] = useState<ScanDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const reload = useCallback(() => {
    setTick((n) => n + 1);
  }, []);

  useEffect(() => {
    if (scanId === null) return undefined;
    const controller = new AbortController();
    let live = true;

    void fetchScan(scanId, controller.signal)
      .then((loaded) => {
        if (!live) return;
        setScan(loaded);
        setError(null);
        if (!isTerminal(loaded.state)) {
          timer.current = setTimeout(reload, SCAN_POLL_MS);
        }
      })
      .catch((caught: unknown) => {
        if (!live) return;
        setError(
          caught instanceof ApiError && caught.status === 404
            ? 'That scan does not exist, or it belongs to another organization.'
            : 'The scan could not be loaded. Retrying shortly.',
        );
        if (!(caught instanceof ApiError && caught.status === 404)) {
          timer.current = setTimeout(reload, SCAN_POLL_MS);
        }
      });

    return () => {
      live = false;
      controller.abort();
      if (timer.current !== null) clearTimeout(timer.current);
      timer.current = null;
    };
  }, [scanId, tick, reload]);

  return { scan, error, reload };
}
