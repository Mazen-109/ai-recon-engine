/**
 * T031 / T034 — server values as display strings.
 *
 * `formatWhen` and `describeAuditAction` were defined twice, identically, in `Dashboard.tsx`
 * and `Sessions.tsx`. The restyle was about to add a third copy and, worse, a *divergence*:
 * both screens render the same audit entries, and the moment an outcome is drawn as a
 * `StatusPill` the word inside it becomes a visible contract. "Failed" on one screen and
 * "Failure" on the other is the kind of drift that makes two pages look like two products,
 * and it is invisible to every test that greps for one of them.
 *
 * So there is one module and one set of words.
 */

import type { StatusTone } from '../components/StatusPill';
import type { SecurityActivityEntry } from '../services/account';
import type { LapsedGrant, Target, TargetStatus } from '../services/targets';

/** The closed set the server sends. Widening it here would hide a contract change. */
type AuditOutcome = SecurityActivityEntry['outcome'];

/**
 * An ISO timestamp in the reader's own locale and zone.
 *
 * An unparseable value is returned untouched rather than rendered as "Invalid Date". On an
 * audit log the raw string is at least evidence of what the server sent; the browser's
 * error message is evidence of nothing.
 */
export function formatWhen(iso: string): string {
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? iso : parsed.toLocaleString();
}

/**
 * Spec 004 T078 — how long a scan ran, from its start to its end, as `1h 4m`, `3m 12s` or
 * `8s`. Null when either end is missing or unparseable: a scan that has not started, or has
 * not ended, has no duration yet, and the caller says which in words.
 */
export function formatDuration(
  startIso: string | null | undefined,
  endIso: string | null | undefined,
): string | null {
  if (!startIso || !endIso) return null;
  const elapsed = new Date(endIso).getTime() - new Date(startIso).getTime();
  if (Number.isNaN(elapsed) || elapsed < 0) return null;
  const seconds = Math.round(elapsed / 1000);
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (hours > 0) return `${String(hours)}h ${String(minutes)}m`;
  if (minutes > 0) return `${String(minutes)}m ${String(seconds % 60)}s`;
  return `${String(seconds)}s`;
}

/** A countable noun in both forms — `['target', 'targets']`. */
export type Noun = readonly [one: string, other: string];

const englishPlural = new Intl.PluralRules('en');

/**
 * The form of `noun` that agrees with `count`. Counts were rendered with a plural noun
 * alone, so a one-row page read "1 targets shown" — on every list, the first time a user
 * had exactly one of anything, which is the first thing every user has.
 */
export function nounFor(count: number, noun: Noun): string {
  return englishPlural.select(count) === 'one' ? noun[0] : noun[1];
}

/**
 * Spec 005's actions, named outright. Dropping the prefix would turn all four `recovery.*`
 * entries into a bare verb ("Started", "Cancelled") and `mfa.factor_activated` into jargon,
 * on the very screen an owner reads to learn whether someone else touched their account.
 */
const SECOND_FACTOR_ACTIONS: Readonly<Record<string, string>> = {
  'mfa.enrollment_started': 'Second factor setup started',
  'mfa.factor_activated': 'Second factor added',
  'mfa.factor_replaced': 'Second factor replaced',
  'mfa.factor_removed': 'Second factor removed',
  'mfa.challenge_succeeded': 'Second-factor code accepted',
  'mfa.challenge_failed': 'Second-factor code refused',
  'mfa.throttled': 'Too many wrong codes',
  'mfa.code_send_limited': 'Code sending limited',
  'mfa.recovery_code_used': 'Recovery code used',
  'mfa.recovery_codes_regenerated': 'New recovery codes generated',
  'mfa.reauthenticated': 'Identity confirmed',
  'recovery.started': 'Delayed recovery started',
  'recovery.reminded': 'Delayed recovery reminder sent',
  'recovery.cancelled': 'Delayed recovery cancelled',
  'recovery.completed': 'Delayed recovery completed',
};

/**
 * `auth.login_succeeded` → `Login succeeded`.
 *
 * The audit action names are machine identifiers; showing them raw makes a security log
 * look like a stack trace, which is the one thing a user reading their own account history
 * should not have to parse.
 */
export function describeAuditAction(action: string): string {
  const named = SECOND_FACTOR_ACTIONS[action];
  if (named !== undefined) return named;
  const withoutPrefix = action.includes('.') ? action.slice(action.indexOf('.') + 1) : action;
  const spaced = withoutPrefix.replace(/_/g, ' ');
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

/**
 * An audit outcome as a tone and a word, for `StatusPill`.
 *
 * `failure` is `danger` rather than `warning`: on an activity log the entry a user is
 * scanning for is the one that did not succeed. The two are distinguished by glyph before
 * colour, which is what makes the column readable in greyscale (R7).
 *
 * ## There is no fallback branch, deliberately
 *
 * The first draft took a `string` and returned a neutral pill for anything unrecognised.
 * Coverage immediately showed that branch at zero, and it is unreachable rather than merely
 * untested: `outcome` is `z.enum(['success', 'failure'])` in `schemas.ts`, so a third value
 * fails the response parse and never arrives here. A new outcome will make this function a
 * type error — which is where the failure belongs, rather than shipping as a grey pill
 * nobody notices.
 *
 * This codebase's recurring defect is paths nobody runs, and the fix for a speculative
 * branch is to not write it.
 */
export function describeAuditOutcome(outcome: AuditOutcome): { tone: StatusTone; label: string } {
  return outcome === 'success'
    ? { tone: 'verified', label: 'Succeeded' }
    : { tone: 'danger', label: 'Failed' };
}

/**
 * A target's lifecycle state as a tone and a word — T075, and the same argument as above.
 *
 * This lived in `TargetList.tsx` as a private helper until the detail panel needed it too.
 * The panel had its own inline ternary, which was correct while `verified` was unreachable
 * and drew a *verified* target as a warning the moment US3 made it reachable — the exact
 * divergence this module's header describes, arriving from the direction nobody watches:
 * not a second copy written by hand, but one copy that stopped being complete.
 *
 * `authorized` shares `verified`'s tone because the question the column answers is "does
 * something authorize this", and both say yes. Which basis it is belongs in the basis
 * column, not in the colour of this one.
 */
export function describeTargetStatus(status: TargetStatus): { tone: StatusTone; label: string } {
  switch (status) {
    case 'verified':
      return { tone: 'verified', label: 'verified' };
    case 'authorized':
      return { tone: 'verified', label: 'authorized' };
    case 'verification_failed':
      return { tone: 'danger', label: 'verification failed' };
    case 'retired':
      return { tone: 'neutral', label: 'retired' };
    case 'unverified':
      return { tone: 'warning', label: 'unverified' };
  }
}

/**
 * Whether a target may be scanned, as a tone and a word — shared by the list and the detail.
 *
 * A lapsed grant gets its own word because "it was revoked" and "there never was one" send
 * the reader to different places: the first to whoever pulled the engagement, the second to
 * the verify or attach controls. The resolver already tells them apart (`grant_revoked`,
 * `grant_expired`, `no_authorization_basis`); a pill that did not would contradict it.
 */
export function describeEligibility(target: Pick<Target, 'scan_eligible' | 'lapsed_grant'>): {
  tone: StatusTone;
  label: string;
} {
  if (target.scan_eligible) return { tone: 'verified', label: 'Scannable' };
  if (target.lapsed_grant?.state === 'revoked') return { tone: 'warning', label: 'Grant revoked' };
  if (target.lapsed_grant?.state === 'expired') return { tone: 'warning', label: 'Grant expired' };
  return { tone: 'warning', label: 'No authorization basis' };
}

/**
 * When a lapsed grant stopped authorizing, as a short phrase: "revoked 2026-10-17".
 *
 * The server calls a grant whose window has not opened yet `expired` too, so a future
 * `expires_at` is said as "not yet in force" rather than as an expiry that has not happened.
 */
export function describeLapse(lapsed: LapsedGrant, now: Date = new Date()): string {
  if (lapsed.state === 'revoked') {
    return lapsed.revoked_at ? `revoked ${lapsed.revoked_at.slice(0, 10)}` : 'revoked';
  }
  if (new Date(lapsed.expires_at) > now) return 'not yet in force';
  return `expired ${lapsed.expires_at.slice(0, 10)}`;
}
