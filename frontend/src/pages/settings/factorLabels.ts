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
