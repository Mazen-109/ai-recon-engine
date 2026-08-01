/**
 * The chrome shared by every signed-out screen.
 *
 * Four screens were repeating the same card, heading, and footer markup. That is where
 * inconsistency starts: one of them gains a padding tweak, the other three do not, and
 * the seam shows on exactly the surface where a security product is establishing that it
 * is careful. Centralising it also means the wordmark appears in one place rather than
 * four, so it cannot drift.
 *
 * The `<h1>` lives here, so every screen keeps exactly one — asserted by the existing
 * page-structure suite for all nine screens.
 */

import type { JSX, ReactNode } from 'react';

import { Wordmark } from '../../components/Wordmark';

import styles from './auth.module.css';

interface AuthScreenProps {
  title: string;
  /** Optional supporting line under the heading. */
  lede?: ReactNode;
  /** Optional: the confirmation screens are a heading and a lede with nothing to do. */
  children?: ReactNode;
  /** Recovery routes and cross-links. Rendered quietly, below the action. */
  footer?: ReactNode;
}

export function AuthScreen({ title, lede, children, footer }: AuthScreenProps): JSX.Element {
  return (
    <main className={styles.screen}>
      <div className={styles.card}>
        <Wordmark className={styles.brand} />
        <div className={styles.headings}>
          <h1 className={styles.title}>{title}</h1>
          {lede !== undefined && <p className={styles.lede}>{lede}</p>}
        </div>
        {children}
        {footer !== undefined && <div className={styles.footer}>{footer}</div>}
      </div>
    </main>
  );
}
