/**
 * T024 — the signed-out frame.
 *
 * The narrower peer of `WorkspaceShell`: the mark, one monumental heading, the form, and
 * the recovery route. `design/design-brief.md` §6 requires the signed-out screens to be
 * *recognisably the same product* as the signed-in workspace, which is a stronger claim
 * than "same colours". Three things carry it, and each is the same decision the shell
 * makes rather than a matching one:
 *
 * - the same `Wordmark`, in the display register rather than the workspace's small one;
 * - the same two-register relationship — a monumental anchor over a dense field — which is
 *   §3's structural rule, not a flourish;
 * - the same hairline-ruled, unrounded, unshadowed frame.
 *
 * ## It renders the `<main>` and the `<h1>`
 *
 * Both belong here rather than in the four pages, because "one monumental heading per
 * screen" is a property of the frame — a page free to render its own would eventually
 * render two. The heading text stays the page's to choose: 194 existing tests find these
 * screens with `getByRole('heading', { name: /sign in/i })` and friends, so the string
 * passed as `title` must be the string the page rendered before it adopted this frame.
 *
 * Consequently the pages drop their own `<main>` when they adopt it (T027–T030). Two
 * nested `<main>` elements is a landmark error axe reports, and `a11y.test.tsx` runs axe
 * over these screens.
 *
 * ## Consumed by T027–T030
 *
 * It has no caller until those tasks restyle the four auth pages onto it. That window is
 * deliberate and short; this project has a documented habit of growing well-written code
 * nobody invokes (`check_fixed_window`, four metrics, `clear_user`), so it is worth
 * naming that this one has four callers already scheduled rather than an assumed future.
 */

import type { JSX, ReactNode } from 'react';

import { Wordmark } from '../../components/Wordmark';
import styles from './auth.module.css';

export interface AuthScreenProps {
  /** The monumental heading, rendered as the screen's `<h1>`. */
  title: string;
  /** Optional supporting sentence beneath the heading. Long-form, so it sets in the sans register. */
  intro?: ReactNode;
  /** The form. */
  children: ReactNode;
  /** The way out of this screen: forgotten password, create an account, back to sign in. */
  footer?: ReactNode;
}

export function AuthScreen({ title, intro, children, footer }: AuthScreenProps): JSX.Element {
  return (
    <main className={styles.screen}>
      <div className={styles.frame}>
        <div className={styles.mark}>
          <Wordmark size="lg" />
        </div>

        <h1 className={styles.title}>{title}</h1>

        {intro !== undefined ? (
          <p className={styles.intro} data-register="sans">
            {intro}
          </p>
        ) : null}

        <div className={styles.body}>{children}</div>

        {footer !== undefined ? <div className={styles.footer}>{footer}</div> : null}
      </div>
    </main>
  );
}
