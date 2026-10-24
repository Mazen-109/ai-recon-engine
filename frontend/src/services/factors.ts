/**
 * Spec 005 — the signed-in user's second factors (contracts/openapi.yaml).
 *
 * Every response is parsed, not cast: these screens show a secret and recovery codes
 * exactly once, and a shape the server did not send must fail here rather than render
 * something the user then trusts.
 */
import { api } from './api';
import {
  factorActivatedSchema,
  pendingEnrollmentSchema,
  secondFactorOverviewSchema,
} from '@/lib/schemas';
import type {
  FactorActivated,
  FactorKind,
  PendingEnrollment,
  SecondFactorMethod,
  SecondFactorOverview,
} from '@/lib/schemas';

export async function getOverview(): Promise<SecondFactorOverview> {
  return secondFactorOverviewSchema.parse(await api.get<unknown>('/me/second-factors'));
}

export async function startEnrollment(kind: FactorKind): Promise<PendingEnrollment> {
  return pendingEnrollmentSchema.parse(await api.post<unknown>('/me/second-factors', { kind }));
}

export async function proveEnrollment(kind: FactorKind, code: string): Promise<FactorActivated> {
  return factorActivatedSchema.parse(
    await api.post<unknown>(`/me/second-factors/${kind}/proof`, {
      code,
      acknowledged_recovery_terms: true,
    }),
  );
}

/** The five-minute confirmation (D7). The second factor is needed once one is active. */
export async function reauthenticate(
  password: string,
  factor?: { method: SecondFactorMethod; code: string },
): Promise<void> {
  await api.post<undefined>('/me/reauthenticate', { password, ...(factor ?? {}) });
}
