/**
 * Spec 005 — the signed-in user's second factors (contracts/openapi.yaml).
 *
 * Every response is parsed, not cast: these screens show a secret and recovery codes
 * exactly once, and a shape the server did not send must fail here rather than render
 * something the user then trusts.
 */
import { api } from './api';
import {
  codeSentSchema,
  factorActivatedSchema,
  pendingEnrollmentSchema,
  recoveryCodesSchema,
  secondFactorOverviewSchema,
} from '@/lib/schemas';
import type {
  CodeSent,
  FactorActivated,
  FactorKind,
  PendingEnrollment,
  SecondFactorMethod,
  SecondFactorOverview,
} from '@/lib/schemas';

export async function getOverview(): Promise<SecondFactorOverview> {
  return secondFactorOverviewSchema.parse(await api.get<unknown>('/me/second-factors'));
}

/** Starting an emailed or texted factor sends its code; SMS needs the number (E.164). */
export async function startEnrollment(
  kind: FactorKind,
  phone?: string,
): Promise<PendingEnrollment> {
  const body = phone === undefined ? { kind } : { kind, phone };
  return pendingEnrollmentSchema.parse(await api.post<unknown>('/me/second-factors', body));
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

/** A code for the confirmation, by email or text, when that is the factor held. */
export async function sendReauthenticationCode(
  method: 'email_code' | 'sms_code',
): Promise<CodeSent> {
  return codeSentSchema.parse(await api.post<unknown>('/me/reauthenticate/send', { method }));
}

/** Cancel a pending delayed recovery from this session (FR-036). Needs no confirmation. */
export async function cancelMyRecovery(): Promise<void> {
  await api.delete<undefined>('/me/recovery');
}

/** A new set of ten recovery codes, every earlier one void (FR-017). Shown once. */
export async function regenerateRecoveryCodes(): Promise<{ codes: string[] }> {
  return recoveryCodesSchema.parse(await api.post<unknown>('/me/recovery-codes'));
}

/** Remove an active factor (FR-021). Removing the last authenticator or SMS factor while
 * email codes are on needs `confirmEmailRemoval`, which removes both (FR-038, D13). */
export async function removeFactor(
  kind: FactorKind,
  confirmEmailRemoval: boolean,
): Promise<SecondFactorOverview> {
  const query = confirmEmailRemoval ? '?confirm_email_removal=true' : '';
  return secondFactorOverviewSchema.parse(
    await api.delete<unknown>(`/me/second-factors/${kind}${query}`),
  );
}
