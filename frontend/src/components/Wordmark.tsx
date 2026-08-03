/**
 * T020 — the Wordmark.
 *
 * Typographic, set in the product's own display face. `PRODUCT.md` binds the name to **AI
 * Recon Engine** with no rebrand and no purchased logo, and FR-002 rules out the shield,
 * the sparkle and the robot glyph this category reaches for — a security product that
 * looks like it bought its trust marks has said something about itself.
 *
 * So the mark is the name, drawn the way the rest of the interface draws a monumental
 * value: light display weight against a tracked uppercase label, which is the same
 * two-register relationship every screen in this direction is built on. It is the product's
 * own type system, applied to its own name.
 *
 * The text is real text in reading order, not an `aria-label` over decorative spans — it
 * stays selectable, searchable, translatable, and identical to what a screen reader reads.
 */

import type { JSX } from 'react';

import { cx } from '../lib/ui';
import styles from './Wordmark.module.css';

export interface WordmarkProps {
  /** `lg` is the signed-out frame; `sm` is the workspace shell. */
  size?: 'sm' | 'lg';
  className?: string;
}

export function Wordmark({ size = 'sm', className }: WordmarkProps): JSX.Element {
  return (
    <span className={cx(styles.wordmark, size === 'lg' ? styles.lg : styles.sm, className)}>
      <span className={styles.prefix}>AI</span>{' '}
      <span className={styles.name}>Recon</span>{' '}
      <span className={styles.suffix}>Engine</span>
    </span>
  );
}
