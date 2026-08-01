/**
 * T022 — the form field primitive.
 *
 * A real `<label for>` paired with a real `<input>`. Never a placeholder standing in for
 * a label: a placeholder disappears the moment the user types, is invisible to some
 * assistive technology, and cannot be clicked to focus the control. `getByLabelText`
 * keeps matching precisely because the pairing is real.
 *
 * `aria-describedby` is *merged*, not overwritten. Register points its password input at
 * an external rules list while this component may also own a hint and an error; dropping
 * either association would silence content a screen-reader user depends on. The caller's
 * ids come first because they are the content the caller considered primary.
 */

import type { InputHTMLAttributes, JSX } from 'react';

import styles from './Field.module.css';

interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  id: string;
  label: string;
  /** Persistent guidance. Shown whether or not the field is in error. */
  hint?: string;
  /**
   * Announced through `role="alert"` as well as shown, and always rendered with a glyph
   * beside the text — a red border alone communicates nothing to a screen reader and
   * nothing to a user who cannot distinguish the hue.
   */
  error?: string;
}

export function Field({
  id,
  label,
  hint,
  error,
  className,
  'aria-describedby': describedBy,
  ...input
}: FieldProps): JSX.Element {
  const hintId = hint === undefined ? null : `${id}-hint`;
  const errorId = error === undefined ? null : `${id}-error`;

  const described = [describedBy, hintId, errorId].filter(Boolean).join(' ');

  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        className={[styles.input, className].filter(Boolean).join(' ')}
        aria-invalid={error === undefined ? undefined : true}
        aria-describedby={described === '' ? undefined : described}
        {...input}
      />
      {hint !== undefined && (
        <p className={styles.hint} id={hintId ?? undefined}>
          {hint}
        </p>
      )}
      {error !== undefined && (
        <p className={styles.error} id={errorId ?? undefined} role="alert">
          <span aria-hidden="true">⊘</span> {error}
        </p>
      )}
    </div>
  );
}
