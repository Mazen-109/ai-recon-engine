/**
 * Spec 004 T047 — the scan status label (`contracts/component-states.md` §1).
 *
 * **Every state carries its word and its glyph**, and the glyphs are distinct silhouettes:
 * clock, arc, arc, tick, cross, shield, slashed circle. Colour is the last cue, never the
 * first (WCAG 1.4.1), and it uses the existing status tokens only.
 *
 * **Blocked and Failed must look different**, which is the point of the clarification that
 * separated them. Blocked is *policy stopped this* — warning tone, shield. Failed is *it
 * broke* — danger tone, cross. Merged, the more important of the two answers disappears
 * into a failure count.
 *
 * **Live, without chatter.** A live state renders inside a polite live region. A change *to*
 * a terminal state is announced once — "Scan succeeded" — and only when this component saw
 * the change happen: a page opened on a finished scan announces nothing, and a poll that
 * re-renders the same terminal state does not announce it again.
 */

import { useEffect, useRef, useState } from 'react';
import type { JSX } from 'react';

import { IconCheck, IconClock, IconCross, IconShield, IconSlash, IconSpinner } from './icons';
import { cx } from '../lib/ui';
import { describeScanOutcome, isTerminal } from '../lib/scanReasons';
import type { ScanReason, ScanState as ScanStateValue } from '../lib/scanReasons';
import styles from './ScanState.module.css';

interface StateLook {
  word: string;
  tone: 'neutral' | 'accent' | 'success' | 'danger' | 'warning';
  Glyph: () => JSX.Element;
  turning?: boolean;
}

const LOOK: Record<ScanStateValue, StateLook> = {
  queued: { word: 'Queued', tone: 'neutral', Glyph: IconClock },
  running: { word: 'Running', tone: 'accent', Glyph: IconSpinner, turning: true },
  cancelling: { word: 'Cancelling', tone: 'neutral', Glyph: IconSpinner, turning: true },
  succeeded: { word: 'Succeeded', tone: 'success', Glyph: IconCheck },
  failed: { word: 'Failed', tone: 'danger', Glyph: IconCross },
  blocked: { word: 'Blocked', tone: 'warning', Glyph: IconShield },
  cancelled: { word: 'Cancelled', tone: 'neutral', Glyph: IconSlash },
};

export interface ScanStateProps {
  state: ScanStateValue;
  reason?: ScanReason | null | undefined;
  eligibilityReason?: string | null | undefined;
  /** The timeline's form: the label alone, without the reason sentence or a live region. */
  compact?: boolean;
  className?: string;
}

export function ScanState({
  state,
  reason,
  eligibilityReason,
  compact = false,
  className,
}: ScanStateProps): JSX.Element {
  const look = LOOK[state];
  const { Glyph } = look;
  const sentence = compact ? null : describeScanOutcome(reason, eligibilityReason);
  const announcement = useTerminalAnnouncement(state, !compact);

  const label = (
    <span
      className={cx(styles.label, styles[look.tone], look.turning && styles.turning)}
      data-scan-state={state}
    >
      <Glyph />
      <span className={styles.word}>{look.word}</span>
    </span>
  );

  if (compact) return <span className={className}>{label}</span>;

  return (
    <div className={cx(styles.root, className)}>
      {/* Polite while the scan is live, so a screen reader hears it move; off once it
          has ended, so a re-render on a finished scan never speaks. */}
      <div aria-live={isTerminal(state) ? 'off' : 'polite'} className={styles.region}>
        {label}
      </div>
      {sentence !== null && <p className={styles.reason}>{sentence}</p>}
      <span className="sr-only" role="status">
        {announcement}
      </span>
    </div>
  );
}

/** "Scan succeeded", once, when this component watched the scan reach a terminal state. */
function useTerminalAnnouncement(state: ScanStateValue, enabled: boolean): string {
  const previous = useRef<ScanStateValue>(state);
  const [message, setMessage] = useState('');

  useEffect(() => {
    const before = previous.current;
    previous.current = state;
    if (!enabled || before === state) return;
    if (!isTerminal(before) && isTerminal(state)) {
      setMessage(`Scan ${LOOK[state].word.toLowerCase()}`);
    }
  }, [state, enabled]);

  return message;
}
