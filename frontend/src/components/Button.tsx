/**
 * T011 — the Button primitive.
 *
 * Renders a real `<button>`, always. The element is not a prop and cannot be swapped by a
 * caller: 194 existing tests find every action with `getByRole('button', { name })`, and a
 * styled `<div onClick>` is the most common way a restyle silently removes keyboard access
 * while every visual review still passes.
 *
 * ## `loading` does not replace the label
 *
 * `ConfirmDelete` swaps its own text ("Delete permanently" → "Deleting…") and
 * `a11y.test.tsx` reads that accessible name, so a primitive that substituted a spinner
 * for its children would break the very assertion it exists to preserve. Busy is signalled
 * three ways instead, none of them colour: `aria-busy`, the control going inert, and a
 * rule along the bottom edge.
 *
 * ## Why the default variant is `secondary`
 *
 * `design/design-brief.md` §3 gives the accent to **one** intentional action per view. A
 * primitive that defaulted to primary would spend it on whichever button was written
 * first; making the emphatic case the explicit one keeps that budget visible at the call
 * site.
 */

import type { ButtonHTMLAttributes, JSX } from 'react';

import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Button.module.css';

export type ButtonVariant = 'primary' | 'secondary' | 'destructive';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  /** The action is in flight: sets `aria-busy`, makes the control inert, keeps the label. */
  loading?: boolean;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
}

const VARIANT_CLASS: Record<ButtonVariant, string | undefined> = {
  primary: styles.primary,
  secondary: styles.secondary,
  destructive: styles.destructive,
};

export function Button({
  variant = 'secondary',
  loading = false,
  demoState,
  // Defaulted because the HTML default is `submit`: a button written inside a form without
  // an explicit type submits it, which is a behaviour change disguised as a styling change.
  type = 'button',
  className,
  disabled = false,
  children,
  ...rest
}: ButtonProps): JSX.Element {
  return (
    <button
      {...rest}
      type={type}
      className={cx(styles.button, VARIANT_CLASS[variant], className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      data-demo-state={demoState}
    >
      <span className={styles.label}>{children}</span>
      {loading ? <span className={styles.busy} aria-hidden="true" /> : null}
    </button>
  );
}
