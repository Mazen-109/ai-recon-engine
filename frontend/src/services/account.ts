/**
 * Account API calls (US4).
 *
 * Thin, matching `services/projects.ts` and `services/dashboard.ts`: the pages do no
 * fetching of their own, so a test can mock this module and render the real component.
 * Responses are parsed through the Zod schemas in `lib/schemas.ts`, which mirror
 * `contracts/openapi.yaml`.
 */

import { z } from 'zod';

import { currentUserSchema, securityActivitySchema, sessionSummarySchema } from '../lib/schemas';
import type { CurrentUser, SecurityActivityEntry, SessionSummary } from '../lib/schemas';

import { api } from './api';

// Re-exported, not redeclared. `lib/schemas.ts` already mirrors `openapi.yaml` for all
// three of these; a second copy here would be free to drift from both.
export type { CurrentUser, SecurityActivityEntry, SessionSummary };

export const sessionListSchema = z.object({ items: z.array(sessionSummarySchema) });

export const securityActivityPageSchema = z.object({
  items: z.array(securityActivitySchema),
  next_cursor: z.string().nullable(),
});

export type SecurityActivityPage = z.infer<typeof securityActivityPageSchema>;

export async function fetchCurrentUser(): Promise<CurrentUser> {
  return currentUserSchema.parse(await api.get<unknown>('/me'));
}

export async function updateProfile(input: {
  display_name?: string | null;
  timezone?: string;
}): Promise<CurrentUser> {
  return currentUserSchema.parse(await api.patch<unknown>('/me', input));
}

export async function changePassword(input: {
  current_password: string;
  new_password: string;
}): Promise<void> {
  await api.post<unknown>('/me/password', input);
}

export async function listSessions(): Promise<SessionSummary[]> {
  return sessionListSchema.parse(await api.get<unknown>('/me/sessions')).items;
}

export async function revokeSession(id: string): Promise<void> {
  await api.delete<undefined>(`/me/sessions/${id}`);
}

export async function listSecurityActivity(cursor?: string): Promise<SecurityActivityPage> {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : '';
  return securityActivityPageSchema.parse(await api.get<unknown>(`/me/security-activity${query}`));
}
