/**
 * T012 — the Field primitive.
 *
 * A real `<label for>` and a real `<input>`, never a placeholder standing in for a label.
 * A placeholder disappears the moment a user types — which is exactly when they need to
 * check what they are filling in — and several assistive technologies never expose it at
 * all. The existing suite finds every input with `getByLabelText`, so the pairing is load
 * bearing twice over.
 *
 * ## Description wiring
 *
 * `hint` and `error` are joined into one `aria-describedby`, and any `aria-describedby` a
 * caller passes is **merged rather than replaced** — `ConfirmDelete` already supplies its
 * own, and silently dropping it would remove the sentence explaining why the confirm
 * button is dead.
 *
 * The error carries `role="alert"` so it is announced when it appears rather than only
 * when focus reaches the field. `a11y.test.tsx` asserts that; it is not decoration.
 *
 * ## The error is never a red border
 *
 * `contracts/component-states.md`: an error state carries an icon and text. A coloured
 * outline alone is invisible to a red-green colour deficiency, invisible in greyscale, and
 * says nothing about what is wrong even when it is seen.
 */

import type { InputHTMLAttributes, JSX, ReactNode } from 'react';

import { IconOctagon } from './icons';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Field.module.css';

export interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  /** Required: it is what ties the label to the input. */
  id: string;
  label: ReactNode;
  /** Persistent guidance — a password-rules list, a format note. */
  hint?: ReactNode;
  /** Present means invalid. Announced, described, and drawn with a glyph. */
  error?: string | null;
  /** Class for the wrapper. `className` on the input itself is `inputClassName`. */
  className?: string;
  inputClassName?: string;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
}

export function Field({
  id,
  label,
  hint,
  error = null,
  className,
  inputClassName,
  demoState,
  'aria-describedby': callerDescribedBy,
  ...rest
}: FieldProps): JSX.Element {
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const invalid = error !== null;

  const describedBy =
    cx(hint != null ? hintId : undefined, invalid ? errorId : undefined, callerDescribedBy) ||
    undefined;

  return (
    <div className={cx(styles.field, className)}>
      <label className={styles.label} htmlFor={id}>
        {label}
      </label>

      <input
        {...rest}
        id={id}
        className={cx(styles.input, inputClassName)}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        data-invalid={invalid || undefined}
        data-demo-state={demoState}
      />

      {/* A `<div>`, not a `<p>`: the register and reset screens pass a `<ul>` of password
          rules as the hint, and a list inside a paragraph is invalid markup the browser
          silently reshapes — moving the list out from under the id this describes. */}
      {hint != null ? (
        <div className={styles.hint} id={hintId}>
          {hint}
        </div>
      ) : null}

      {invalid ? (
        <p className={styles.error} id={errorId} role="alert">
          <IconOctagon />
          <span>{error}</span>
        </p>
      ) : null}
    </div>
  );
}
