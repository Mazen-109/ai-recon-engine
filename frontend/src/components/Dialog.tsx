/**
 * Spec 004 T064 — the modal dialog, extracted from `ConfirmDelete` when the second dialog
 * arrived, as the project log's open item asked.
 *
 * Everything that makes a dialog *modal* lives here, and nothing that makes it a *delete*:
 *
 * - **The scrim does not dismiss on click.** Confirmations in this product are deliberately
 *   hard to leave by reflex; Escape and the dialog's own Cancel are the exits.
 * - **Escape cancels, never confirms**, and does nothing while the action is in flight.
 * - **Focus moves in, is trapped, and returns.** `aria-modal="true"` tells assistive
 *   technology that the page behind is inert; until 2026-08-06 the keyboard did not agree,
 *   and Tab walked out into the table behind (see the history in `ConfirmDelete`).
 *   Tab stops are read on every Tab rather than cached, so a control that becomes enabled
 *   later — the typed-name gate's confirm button — joins the cycle only once it is enabled.
 * - **The page behind does not scroll.**
 *
 * `initialFocus` is a selector inside the dialog. Without one, focus goes to the first
 * focusable control, which every caller is expected to make the safe one.
 */

import { useEffect, useRef } from 'react';
import type { JSX, ReactNode } from 'react';

import styles from './Dialog.module.css';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface DialogProps {
  /** The id the heading carries, which `aria-labelledby` points at. */
  titleId: string;
  title: ReactNode;
  /** While true, Escape does nothing: the action the user confirmed is in flight. */
  busy?: boolean;
  onCancel: () => void;
  initialFocus?: string;
  children: ReactNode;
}

export function Dialog({
  titleId,
  title,
  busy = false,
  onCancel,
  initialFocus,
  children,
}: DialogProps): JSX.Element {
  const dialogRef = useRef<HTMLDivElement>(null);
  // Read once: focus is placed on mount only, so a later prop change must not move it.
  const focusOnOpen = useRef(initialFocus);

  // Initial focus, and focus returned on close. Mount-only: re-focusing on a prop change
  // would move the caret mid-typing. `previous` is captured before focus moves, so it is
  // the control that opened the dialog, which may be gone by close.
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const node = dialogRef.current;
    const target =
      focusOnOpen.current !== undefined
        ? node?.querySelector<HTMLElement>(focusOnOpen.current)
        : node?.querySelector<HTMLElement>(FOCUSABLE);
    target?.focus();
    return () => {
      if (previous?.isConnected === true) previous.focus();
    };
  }, []);

  useEffect(() => {
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previous;
    };
  }, []);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      const node = dialogRef.current;
      if (node === null) return;
      if (event.key === 'Escape') {
        if (!busy) onCancel();
        return;
      }
      if (event.key === 'Tab') trapTab(event, node);
    }
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [busy, onCancel]);

  return (
    <div className={styles.scrim}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={styles.dialog}
      >
        <h2 id={titleId} className={styles.title}>
          {title}
        </h2>
        {children}
      </div>
    </div>
  );
}

/** Keep Tab and Shift+Tab inside `node`, wrapping at either end. */
function trapTab(event: KeyboardEvent, node: HTMLElement): void {
  const stops = [...node.querySelectorAll<HTMLElement>(FOCUSABLE)];
  const first = stops.at(0);
  const last = stops.at(-1);
  if (first === undefined || last === undefined) {
    event.preventDefault();
    return;
  }
  const active = document.activeElement;
  if (active === null || !node.contains(active)) {
    event.preventDefault();
    first.focus();
  } else if (event.shiftKey && active === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && active === last) {
    event.preventDefault();
    first.focus();
  }
}
