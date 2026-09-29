/**
 * T014 — the StatusPill primitive (R7, FR-005, SC-004).
 *
 * **Glyph and text label, always.** Colour is reinforcement and nothing else. A pill has
 * to survive being screenshotted into a client ticket, printed, and read by someone with a
 * colour-vision deficiency — roughly one man in twelve, which is a meaningful fraction of
 * a security-practitioner audience. A red dot survives none of those.
 *
 * The label is a prop rather than derived from the tone, because the same tone carries
 * different words in different places: `pending` is "Awaiting verification" on a target and
 * "In progress" on a scan. Deriving it would force every future screen to accept whichever
 * wording this file happened to pick first.
 *
 * ## `unavailable` is not a severity
 *
 * It means *the capability does not exist yet*, which is a different kind of statement from
 * "this failed" — and rendering the two alike tells a security practitioner the system
 * checked and found nothing when in fact it never ran. It is drawn with a dashed boundary
 * and a hatched, uninstrumented mark rather than a severity shape, and it is the one tone
 * that never appears beside a count (FR-011).
 */

import type { JSX } from 'react';

import { IconCheck, IconClock, IconDot, IconHatch, IconOctagon, IconTriangle } from './icons';
import { cx } from '../lib/ui';
import styles from './StatusPill.module.css';

export type StatusTone =
  | 'verified'
  | 'pending'
  | 'warning'
  | 'danger'
  | 'neutral'
  | 'unavailable';

export interface StatusPillProps {
  tone: StatusTone;
  /** The word a reader sees. Required — there is no colour-only form of this component. */
  label: string;
  className?: string;
}

/**
 * One glyph per tone, and every shape distinct from every other: tick, circle-with-hand,
 * triangle, octagon, filled dot, dashed hatch. Distinguishable as silhouettes, which is
 * the test that matters once hue is gone.
 */
const TONE_GLYPH: Record<StatusTone, () => JSX.Element> = {
  verified: IconCheck,
  pending: IconClock,
  warning: IconTriangle,
  danger: IconOctagon,
  neutral: IconDot,
  unavailable: IconHatch,
};

const TONE_CLASS: Record<StatusTone, string | undefined> = {
  verified: styles.verified,
  pending: styles.pending,
  warning: styles.warning,
  danger: styles.danger,
  neutral: styles.neutral,
  unavailable: styles.unavailable,
};

export function StatusPill({ tone, label, className }: StatusPillProps): JSX.Element {
  const Glyph = TONE_GLYPH[tone];

  return (
    <span className={cx(styles.pill, TONE_CLASS[tone], className)} data-status={tone}>
      <Glyph />
      <span className={styles.label}>{label}</span>
    </span>
  );
}
