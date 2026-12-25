/**
 * Spec 006 T032 — the read side of the HexStrike result store, and the per-scan proxy bridge.
 *
 * Two thin API calls that the scan page uses: the observations a recon scan stored, and the
 * Burp proxy bridge set for a single scan. Each one is where the response is *validated* — a
 * schema that quietly accepted a malformed payload would let a backend change surface as a
 * blank panel three components deeper, so the parse failures are the point, not an extra.
 *
 * The full offensive workspace is Spec 007; this is the minimal surface that proves the
 * backend's observation and bridge endpoints are reachable from the UI.
 */

import { useEffect, useState } from 'react';
import { z } from 'zod';

import { ApiError, api, request } from './api';
import { SCAN_POLL_MS } from './scans';

/** The normalized kinds a tool can produce, mirrored from `schemas/observation.py`. */
export const observationKinds = [
  'asset',
  'host',
  'dns_record',
  'technology',
  'open_port',
  'web_finding',
  'other',
] as const;
export type ObservationKind = (typeof observationKinds)[number];

export const observationSchema = z.object({
  id: z.guid(),
  scan_id: z.guid(),
  target_id: z.guid(),
  kind: z.enum(observationKinds),
  tool: z.string(),
  basis: z.enum(['ownership', 'grant']),
  basis_grant_id: z.guid().nullable().optional(),
  evidence_blob_id: z.guid().nullable().optional(),
  data: z.record(z.string(), z.unknown()),
  created_at: z.string(),
});
export type Observation = z.infer<typeof observationSchema>;

/** The server returns the list directly, not a paged envelope (FR-030 read is small). */
export async function fetchObservations(
  scanId: string,
  signal?: AbortSignal,
): Promise<Observation[]> {
  const body = await request<unknown>(
    `/scans/${encodeURIComponent(scanId)}/observations`,
    signal ? { signal } : {},
  );
  return z.array(observationSchema).parse(body);
}

/**
 * The fields that most distinguish one finding from another, bubbled to the front of a
 * summary. `data` reaches us from a jsonb column whose key order is the store's (by length,
 * then lexical), not the producing tool's — so a blind "first three" dropped exactly the
 * fields that tell two findings apart: a nuclei "Missing Security Headers" row surfaced as
 * `url · host · name` (identical across headers) while `severity` and `matcher_name` fell
 * outside the window. Listing the discriminating keys here makes the order intentional.
 */
const SUMMARY_KEY_ORDER: readonly string[] = [
  'name',
  'severity',
  'matcher_name',
  'template_id',
  'title',
  'status_code',
  'port',
  'service',
  'record',
  'value',
  'host',
  'url',
  'address',
  'ip',
];

/**
 * A one-line, human summary of a row's `data` — the most telling non-null fields first (see
 * `SUMMARY_KEY_ORDER`), then any others — falling back to the humanized kind when `data`
 * carries nothing. Kept here, beside the type, so the list component stays a pure render of
 * already-shaped text.
 */
export function summarize(observation: Observation): string {
  const entries = Object.entries(observation.data).filter(([, value]) => value != null);
  if (entries.length === 0) {
    const [head, ...rest] = observation.kind.split('_');
    return [head ? head.charAt(0).toUpperCase() + head.slice(1) : '', ...rest].join(' ').trim();
  }
  const rank = (key: string): number => {
    const i = SUMMARY_KEY_ORDER.indexOf(key);
    return i === -1 ? SUMMARY_KEY_ORDER.length : i;
  };
  return [...entries]
    .sort(([a], [b]) => rank(a) - rank(b))
    .slice(0, 4)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(' · ');
}

export interface ObservationsState {
  observations: Observation[] | null;
  error: string | null;
}

/**
 * Load a scan's observations, and — while the scan is still running (`live`) — re-read them on
 * the same cadence as the scan itself, because a recon scan writes observations as its tools
 * complete: a one-shot fetch left the list frozen at whatever had landed on mount until the
 * page was reloaded. Polling stops the moment the caller reports the scan terminal, so a
 * finished scan is read exactly once.
 */
export function useObservations(scanId: string | null, live = false): ObservationsState {
  const [observations, setObservations] = useState<Observation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (scanId === null) {
      setObservations(null);
      setError(null);
      return undefined;
    }
    const controller = new AbortController();
    let mounted = true;

    const load = (): void => {
      void fetchObservations(scanId, controller.signal)
        .then((rows) => {
          if (!mounted) return;
          setObservations(rows);
          setError(null);
        })
        .catch((caught: unknown) => {
          if (!mounted) return;
          if (caught instanceof DOMException && caught.name === 'AbortError') return;
          setError(
            caught instanceof ApiError && caught.status === 404
              ? 'That scan does not exist, or it belongs to another organization.'
              : 'The observations could not be loaded.',
          );
        });
    };

    load();
    const timer = live ? setInterval(load, SCAN_POLL_MS) : undefined;

    return () => {
      mounted = false;
      controller.abort();
      if (timer !== undefined) clearInterval(timer);
    };
  }, [scanId, live]);

  return { observations, error };
}

export const bridgeKinds = ['burp'] as const;
export type BridgeKind = (typeof bridgeKinds)[number];

export const bridgeConfigSchema = z.object({
  id: z.guid(),
  scope: z.enum(['tenant_default', 'scan']),
  scan_id: z.guid().nullable().optional(),
  kind: z.enum(bridgeKinds),
  upstream_endpoint: z.string(),
  enabled: z.boolean(),
  created_at: z.string(),
});
export type BridgeConfig = z.infer<typeof bridgeConfigSchema>;

export interface BridgeConfigInput {
  kind?: BridgeKind;
  upstream_endpoint: string;
  enabled: boolean;
}

/**
 * Set (or update) the scan-scoped bridge. An `enabled: false` here is an explicit off that
 * overrides the tenant default, not a removal. The endpoint is validated server-side: a
 * malformed proxy URL is a `422 bridge_endpoint_invalid`, which the caller surfaces.
 */
export async function setScanBridge(
  scanId: string,
  input: BridgeConfigInput,
): Promise<BridgeConfig> {
  const body = await api.put<unknown>(`/scans/${encodeURIComponent(scanId)}/bridge`, {
    kind: input.kind ?? 'burp',
    upstream_endpoint: input.upstream_endpoint,
    enabled: input.enabled,
  });
  return bridgeConfigSchema.parse(body);
}
