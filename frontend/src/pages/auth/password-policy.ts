/**
 * T028 / T030 — the password composition policy, in one place.
 *
 * `Register.tsx` and `ResetPassword.tsx` each carried their own copy of this array,
 * identical character for character. Two hand-maintained copies of a password policy is a
 * bug waiting for someone to tighten one of them and not the other — and the screen that
 * *creates* a password and the screen that *replaces* it are the one pair in this product a
 * user is most likely to meet minutes apart, so a divergence would be visible as well as
 * wrong.
 *
 * ## This is the client's copy, not the rule
 *
 * The server enforces the policy, and its answer is the one that counts — including the
 * breach check, which cannot be run here at all. What lives here exists so a user is told
 * what is required *before* they submit rather than after, which is the whole reason the
 * rules are shown up front (see `Register.tsx`). If the two ever disagree, the server wins
 * and this file is the thing that is out of date.
 *
 * Separate from `PasswordRules.tsx` so that file exports a component and nothing else,
 * which is what Fast Refresh needs to hot-reload it.
 */

export interface PasswordRule {
  label: string;
  test: (value: string) => boolean;
}

export const PASSWORD_RULES: PasswordRule[] = [
  { label: 'At least 8 characters', test: (v) => v.length >= 8 },
  { label: 'An uppercase letter', test: (v) => /[A-Z]/.test(v) },
  { label: 'A lowercase letter', test: (v) => /[a-z]/.test(v) },
  { label: 'A digit', test: (v) => /[0-9]/.test(v) },
  { label: 'A symbol', test: (v) => /[^A-Za-z0-9]/.test(v) },
];

/** Every rule the given password has not yet satisfied. Empty means it may be submitted. */
export function unmetRules(password: string): PasswordRule[] {
  return PASSWORD_RULES.filter((rule) => !rule.test(password));
}
