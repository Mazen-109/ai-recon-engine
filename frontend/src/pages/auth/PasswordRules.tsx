/**
 * T028 / T030 — the password composition rules, shown and ticked.
 *
 * One component rather than a copy on each of the two screens that need it. The array it
 * reads lives in `password-policy.ts`, and the reasoning for both splits is there.
 *
 * ## What is behaviour here, not presentation
 *
 * - `data-met` on each `<li>` — `auth.test.tsx` reads it to assert the ticking, and it is
 *   also the hook an end-to-end check would use.
 * - `aria-live="polite"` — a screen-reader user hears a requirement satisfied as they type
 *   rather than discovering it at submit. Polite, not assertive, because it fires on every
 *   keystroke that changes a rule's state and must not interrupt what is being read.
 * - The met/unmet distinction is the **glyph** — a check against a dot — with colour
 *   reinforcing it (FR-005). The `✓`/`·` characters this replaces were already
 *   `aria-hidden`; the `icons.tsx` glyphs are too, so each label is announced once.
 *
 * The list is rendered into `Field`'s `hint` slot, which is what links it to the input by
 * `aria-describedby`. Both pages wired that by hand before; the primitive derives it now.
 */

import type { JSX } from 'react';

import { PASSWORD_RULES } from './password-policy';
import styles from './auth.module.css';
import { IconCheck, IconDot } from '../../components/icons';

export function PasswordRules({ password }: { password: string }): JSX.Element {
  return (
    <ul className={styles.rules} aria-live="polite">
      {PASSWORD_RULES.map((rule) => {
        const met = rule.test(password);
        return (
          <li key={rule.label} className={styles.rule} data-met={met}>
            {met ? <IconCheck /> : <IconDot />}
            {rule.label}
          </li>
        );
      })}
    </ul>
  );
}
