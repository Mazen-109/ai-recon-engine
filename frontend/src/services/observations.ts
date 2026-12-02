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
 * A one-line, human summary of a row's `data` — the first few non-null fields — falling back
 * to the humanized kind when `data` carries nothing. Kept here, beside the type, so the list
 * component stays a pure render of already-shaped text.
 */
export function summarize(observation: Observation): string {
  const entries = Object.entries(observation.data).filter(([, value]) => value != null);
  if (entries.length === 0) {
    const [head, ...rest] = observation.kind.split('_');
    return [head ? head.charAt(0).toUpperCase() + head.slice(1) : '', ...rest].join(' ').trim();
  }
  return entries
    .slice(0, 3)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(' · ');
}

export interface ObservationsState {
  observations: Observation[] | null;
  error: string | null;
}

/**
 * Load a scan's observations once per scan id. Unlike the scan itself these do not poll:
 * they are written as tools complete and the page is already re-read on any scan change, so
 * a fetch on mount (and on scan-id change) is enough for this minimal surface.
 */
export function useObservations(scanId: string | null): ObservationsState {
  const [observations, setObservations] = useState<Observation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (scanId === null) {
      setObservations(null);
      setError(null);
      return undefined;
    }
    const controller = new AbortController();
    let live = true;

    void fetchObservations(scanId, controller.signal)
      .then((rows) => {
        if (!live) return;
        setObservations(rows);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!live) return;
        if (caught instanceof DOMException && caught.name === 'AbortError') return;
        setError(
          caught instanceof ApiError && caught.status === 404
            ? 'That scan does not exist, or it belongs to another organization.'
            : 'The observations could not be loaded.',
        );
      });

    return () => {
      live = false;
      controller.abort();
    };
  }, [scanId]);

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
