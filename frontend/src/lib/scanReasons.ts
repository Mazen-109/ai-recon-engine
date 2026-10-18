/**
 * Spec 004 T058 — one sentence per scan reason, and one per eligibility reason.
 *
 * `contracts/component-states.md` §1: the UI never shows a raw code. Each sentence says what
 * happened and, where there is one, what the user can do about it. Blocked and Failed are
 * worded differently on purpose — Blocked is *policy stopped this*, Failed is *it broke* —
 * because the clarification that separated the two states is wasted if their sentences
 * read alike.
 *
 * Both tables are `Record`s over the full enum, so a reason added to the type without a
 * sentence is a type error, and `scan-reasons.test.ts` asserts each table against the
 * values the backend's contract lists.
 */

export const scanStates = [
  'queued',
  'running',
  'cancelling',
  'succeeded',
  'failed',
  'blocked',
  'cancelled',
] as const;
export type ScanState = (typeof scanStates)[number];

export const terminalScanStates: readonly ScanState[] = [
  'succeeded',
  'failed',
  'blocked',
  'cancelled',
];

export function isTerminal(state: ScanState): boolean {
  return terminalScanStates.includes(state);
}

export const scanReasons = [
  'target_no_longer_eligible',
  'denied_by_denylist',
  'target_changed',
  'unresolvable',
  'timed_out',
  'retries_exhausted',
  'internal_error',
  'cancelled_by_user',
  'target_deleted',
  'retry_scheduled',
  'worker_lost',
] as const;
export type ScanReason = (typeof scanReasons)[number];

const SCAN_REASON_SENTENCES: Record<ScanReason, string> = {
  target_no_longer_eligible:
    'Stopped because this target was no longer authorized for scanning when the scan reached its next step.',
  denied_by_denylist:
    'Stopped because the target resolved to reserved address space, which is never scanned whatever authorizes the target.',
  target_changed:
    'Stopped because the target’s value was edited after the scan started. Start a new scan of the new value.',
  unresolvable:
    'The name has no address records, so there was nothing to scan. Check the domain is spelled correctly and published.',
  timed_out: 'The scan ran past its time limit and was stopped.',
  retries_exhausted:
    'The scan failed on every attempt it was allowed. The last failure was temporary, so retrying later may work.',
  internal_error: 'Something went wrong on our side. Retrying may work.',
  cancelled_by_user: 'Cancelled at a user’s request.',
  target_deleted: 'Stopped because the target or its project was deleted.',
  retry_scheduled: 'A temporary failure; another attempt is scheduled.',
  worker_lost: 'The worker running this scan stopped responding; another one takes it over.',
};

export function describeScanReason(reason: ScanReason): string {
  return SCAN_REASON_SENTENCES[reason];
}

/** Spec 003's eligibility `Reason`, as `contracts/eligibility.md` lists it. */
export const eligibilityReasons = [
  'verified_domain',
  'grant_authorized',
  'excluded',
  'no_matching_target',
  'no_authorization_basis',
  'target_unverified',
  'grant_expired',
  'grant_revoked',
  'outside_grant_scope',
  'verification_expired',
  'target_retired',
  'project_archived',
  'denylisted',
  'resolution_failed',
] as const;
export type EligibilityReason = (typeof eligibilityReasons)[number];

const ELIGIBILITY_SENTENCES: Record<EligibilityReason, string> = {
  verified_domain: 'Authorized by a current ownership proof.',
  grant_authorized: 'Authorized by a live authorization grant.',
  excluded: 'This host is excluded from scanning by an exclusion on one of your targets or grants.',
  no_matching_target: 'Nothing in this organization’s inventory covers this target.',
  no_authorization_basis:
    'Nothing authorizes scanning this target yet. Prove ownership of the domain, or attach a grant.',
  target_unverified: 'The target has not been verified. Prove ownership, or attach a grant.',
  grant_expired: 'The authorization grant has expired. Renew it, or attach one that is in force.',
  grant_revoked: 'The authorization grant was revoked. Attach one that is in force.',
  outside_grant_scope: 'The attached grant’s scope does not reach this target.',
  verification_expired: 'The ownership proof has expired. Verify the domain again.',
  target_retired: 'The target is retired. Restore it to scan it.',
  project_archived: 'The project is archived. Restore the project to scan its targets.',
  denylisted: 'The target is in reserved address space, which is never scanned.',
  resolution_failed:
    'Authorization could not be checked just now, so the scan was not allowed. Try again shortly.',
};

export function describeEligibilityReason(reason: string): string {
  return (
    (ELIGIBILITY_SENTENCES as Record<string, string | undefined>)[reason] ??
    'This target is not currently authorized for scanning.'
  );
}

/** The sentence for a scan's outcome: the eligibility reason is the more specific one. */
export function describeScanOutcome(
  reason: ScanReason | null | undefined,
  eligibilityReason: string | null | undefined,
): string | null {
  if (reason === 'target_no_longer_eligible' && eligibilityReason) {
    return `${SCAN_REASON_SENTENCES[reason]} ${describeEligibilityReason(eligibilityReason)}`;
  }
  return reason ? SCAN_REASON_SENTENCES[reason] : null;
}

/** Exposed for the test that every enum value has a sentence. */
export const scanReasonSentences: Readonly<Record<string, string>> = SCAN_REASON_SENTENCES;
export const eligibilitySentences: Readonly<Record<string, string>> = ELIGIBILITY_SENTENCES;
