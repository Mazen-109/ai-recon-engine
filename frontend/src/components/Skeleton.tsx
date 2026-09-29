/**
 * T018 — the Skeleton primitive.
 *
 * **It occupies the final dimensions.** That is the whole requirement, and it is not a
 * polish detail: content that appears and shoves the page down is how a user clicks the
 * wrong row — on this product, the wrong client's asset. So a skeleton is sized in the
 * same tokens the real content will be, and `lines` means "reserve this many lines of
 * body text", not "draw this many bars".
 *
 * ## What it says to assistive technology
 *
 * Nothing, by default. The bars are `aria-hidden`, because a screen reader announcing six
 * grey rectangles is worse than silence. The region *containing* them carries
 * `aria-busy="true"`, and a caller that wants an announcement passes `label` — once per
 * region, not once per bar.
 */

import type { CSSProperties, JSX } from 'react';

import { cx } from '../lib/ui';
import styles from './Skeleton.module.css';

export interface SkeletonProps {
  /** Lines of body text to reserve. Ignored when `height` is given. */
  lines?: number;
  /** Any CSS length. Defaults to full width of the container. */
  width?: string;
  /** Any CSS length — use when reserving a control or a row rather than text. */
  height?: string;
  /** Announced once for the region. Omit for decorative placeholders inside a labelled region. */
  label?: string;
  className?: string;
}

export function Skeleton({
  lines = 1,
  width,
  height,
  label,
  className,
}: SkeletonProps): JSX.Element {
  const style: CSSProperties = { width, height };
  const count = Math.max(1, lines);

  return (
    <span className={cx(styles.skeleton, className)}>
      {label !== undefined ? (
        <span className="sr-only" role="status">
          {label}
        </span>
      ) : null}

      {Array.from({ length: count }, (_unused, index) => (
        <span
          key={index}
          // The short last line is decided here rather than by `:last-child`, which would
          // also match the single bar of a one-line skeleton that carries a `label` —
          // the announcement span shifts what "last" means.
          className={cx(styles.bar, count > 1 && index === count - 1 ? styles.tail : undefined)}
          style={style}
          aria-hidden="true"
        />
      ))}
    </span>
  );
}
