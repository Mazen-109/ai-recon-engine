/**
 * Spec 005 — what each kind of second factor is called.
 *
 * A module of its own so the settings pages can share it without exporting non-components
 * from a component file, which breaks fast refresh for that file. Enrollment links are
 * written out where they are used, as literals, because `route-reachability.test.ts` finds
 * a route's links by reading them.
 */
import type { FactorKind } from '../../lib/schemas';

export const FACTOR_LABELS: Record<FactorKind, string> = {
  totp: 'Authenticator app',
  email_code: 'Email codes',
  sms_code: 'Text message codes',
};

/** How a phone is shown: its last two digits only (FR-031). */
export function maskedPhone(lastDigits: string | null): string {
  return `•• ${lastDigits ?? '??'}`;
}

/** How a session's factors read (FR-022): `password` alone, or plus what joined it. */
const AUTH_FACTOR_NAMES: Readonly<Record<string, string>> = {
  totp: 'authenticator app',
  email_code: 'email code',
  sms_code: 'text message code',
  recovery_code: 'recovery code',
};

export function describeAuthFactors(factors: readonly string[]): string {
  const extra = factors.filter((f) => f !== 'password').map((f) => AUTH_FACTOR_NAMES[f] ?? f);
  return extra.length === 0 ? 'Password' : `Password + ${extra.join(' + ')}`;
}
