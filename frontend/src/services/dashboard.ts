/**
 * T173 — dashboard API call (US3).
 *
 * Thin by design, matching `services/projects.ts`: the page does no fetching of its own,
 * so a test can mock this module and render the page without a network layer.
 *
 * The schema is imported from `lib/schemas.ts` rather than redeclared here. Those Zod
 * schemas were written before the backend existed and mirror `contracts/openapi.yaml`
 * field-for-field, which makes them the client-side pin on the response shape — a second
 * copy in this file would be free to drift from both.
 */

import { z } from 'zod';

import { dashboardSummaryBaseSchema } from '../lib/schemas';
import type { UnavailablePanel } from '../lib/schemas';

import { api } from './api';
import { scanSchema } from './scans';

export type { UnavailablePanel };

/**
 * Spec 004 T079, FR-031 — the scan area, live. Blocked and Failed are two counts, and both
 * cover scans that ended in the last 30 days.
 */
export const scansPanelSchema = z.object({
  state: z.literal('available'),
  active_count: z.number().int().nonnegative(),
  recent: z.array(scanSchema).max(5),
  blocked_count_30d: z.number().int().nonnegative(),
  failed_count_30d: z.number().int().nonnegative(),
});
export type ScansPanel = z.infer<typeof scansPanelSchema>;

export const dashboardSummarySchema = dashboardSummaryBaseSchema.extend({
  scans: scansPanelSchema,
});
export type DashboardSummary = z.infer<typeof dashboardSummarySchema>;

export async function fetchDashboardSummary(): Promise<DashboardSummary> {
  return dashboardSummarySchema.parse(await api.get<unknown>('/dashboard/summary'));
}

/*
 * Note on `available_in`: the contract defines it and the server populates it
 * (`spec-006` for findings), but the dashboard deliberately does
 * **not** render it. Formatting it as "Arrives in Spec 3" would put a digit inside a
 * panel whose entire purpose is to avoid showing a number a user could read as a count —
 * "Scans · 3" and "Scans · arrives in Spec 3" are one careless glance apart. The field
 * stays in the response for API consumers and for a future changelog link; the UI says
 * when in words. See `components/EmptyState.tsx`.
 */
