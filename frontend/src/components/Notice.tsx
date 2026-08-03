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
  className,
}: NoticeProps): JSX.Element {
  const Glyph = TONE_GLYPH[tone];

  return (
    <div
      className={cx(styles.notice, TONE_CLASS[tone], className)}
      role={alert ? 'alert' : undefined}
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
