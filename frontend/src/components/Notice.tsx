/**
 * T015 — the Notice primitive.
 *
 * A message about the page rather than about one field — a failed load, a saved change, a
 * warning that ending every session will sign the user out here too. Icon and text always,
 * never colour alone.
 *
 * ## `alert` is a prop, and defaults off
 *
 * `role="alert"` makes an assertive live region: assistive technology interrupts whatever
 * it was saying to read it. That is correct for something that just went wrong and wrong
 * for a notice present on first render, which would be announced before the page's own
 * heading. So the caller says which one it is, and the existing pages that already pass
 * `role="alert"` on their error paragraphs keep that behaviour exactly.
 *
 * ## `status` is the polite half, added at T033
 *
 * The settings screen carries three messages that are announced but must not interrupt: a
 * restored draft, a saved profile, a changed password. All three were `<p role="status">`
 * before the restyle, and a primitive with a `success` tone but no way to announce a
 * success politely would have forced them to stay outside the system or to become `alert`s
 * — and a confirmation that cuts across whatever a screen reader was reading is worse than
 * one that waits its turn.
 *
 * The two are separate booleans rather than one mode because `alert` already ships and
 * renaming it would churn every existing caller for no behavioural gain. Setting both is a
 * caller error; `alert` wins, because the assertive reading of an ambiguous pair is the
 * safe one.
 */

import type { JSX, ReactNode } from 'react';

import { IconCheck, IconInfo, IconOctagon, IconTriangle } from './icons';
import { cx } from '../lib/ui';
import styles from './Notice.module.css';

export type NoticeTone = 'info' | 'success' | 'warning' | 'error';

export interface NoticeProps {
  tone: NoticeTone;
  /** Optional short heading above the body. */
  title?: string;
  children: ReactNode;
  /** Announce assertively. Use for something that just failed, not for standing copy. */
  alert?: boolean;
  /** Announce politely — a confirmation, a restored draft. Ignored when `alert` is set. */
  status?: boolean;
  className?: string;
}

const TONE_GLYPH: Record<NoticeTone, () => JSX.Element> = {
  info: IconInfo,
  success: IconCheck,
  warning: IconTriangle,
  error: IconOctagon,
};

const TONE_CLASS: Record<NoticeTone, string | undefined> = {
  info: styles.info,
  success: styles.success,
  warning: styles.warning,
  error: styles.error,
};

export function Notice({
  tone,
  title,
  children,
  alert = false,
  status = false,
  className,
}: NoticeProps): JSX.Element {
  const Glyph = TONE_GLYPH[tone];
  const role = alert ? 'alert' : status ? 'status' : undefined;

  return (
    <div
      className={cx(styles.notice, TONE_CLASS[tone], className)}
      role={role}
      data-tone={tone}
    >
      <Glyph />
      <div className={styles.body}>
        {title !== undefined ? <p className={styles.title}>{title}</p> : null}
        {children}
      </div>
    </div>
  );
}
