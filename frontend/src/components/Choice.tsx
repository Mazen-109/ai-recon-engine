/**
 * The Choice primitive — the "Checkbox / radio" row of `contracts/component-states.md`.
 *
 * ## Why this exists after Spec 002 closed
 *
 * The contract gave this pattern a full required-state row — default, hover, focus-visible,
 * selected, disabled, error — and nothing was built. Three screens hand-rolled it instead:
 * `InstrumentPanel.tsx`, `Projects.tsx` and `Styleguide.tsx`. The stylesheets had already
 * noticed: `workspace.module.css` carries the comment *"Same correction as `.stop` in
 * InstrumentPanel.module.css — these are the same control doing the same job"*, written
 * while fixing the identical 24px target bug in the second of three copies. A comment
 * saying two files must stay in step is a missing component with extra steps, and the third
 * copy never got the fix at all.
 *
 * That is three implementations of one pattern inside the specification whose stated purpose
 * is preventing exactly that. It is fixed here, before Spec 003's target screens make it
 * four.
 *
 * ## The control stays a native control
 *
 * No hidden input drawn over with a styled `<span>`, which is the usual way this pattern is
 * made to look bespoke. That technique loses the arrow-key group behaviour, the focus ring,
 * and the checked state assistive technology reads — all of which arrive free here and none
 * of which this control is important enough to spend. `accent-color` is the one hook the
 * platform gives for tinting a native control and it is enough.
 *
 * This is the reasoning the three call sites already recorded independently. Extracting it
 * means it is argued once.
 *
 * ## Selected is not carried by colour
 *
 * FR-005, and the direction's own rule: colour is never the only difference between two
 * states. The non-colour carrier here is the native control's own mark — a radio's dot, a
 * checkbox's tick — which is a glyph difference present in greyscale, in a screenshot, and
 * under any colour deficiency. The text colour shift beside it is reinforcement, not the
 * signal. That is why the mark is never hidden.
 *
 * ## Two scales, because one caller must not ride the density axis
 *
 * `scale="fixed"` is for a control that *changes* the density preference. `InstrumentPanel`
 * established the rule and the reason: a panel that resized itself the instant it was
 * operated would move the stop out from under the pointer that just clicked it, and on the
 * keyboard would shift the thing holding focus. Everything else takes `scale="density"` and
 * sizes from `--density-*` like the rest of the system.
 *
 * It is a variant rather than a caller override because the distinction is real and shared —
 * any future instrument for a display preference wants it, and discovering that by reading a
 * prop is better than discovering it by shipping a control that squirms.
 *
 * ## What callers may still style, and how
 *
 * Layout that belongs to the *surround* rather than to the pattern — the AccountMenu sheet's
 * one-stop-per-line at mobile widths, the projects filter's capitalized lifecycle words —
 * stays with the caller. Those are reached through the `[data-choice-stops]` hook and plain
 * `label` / `input` descendant selectors, both of which are part of this component's
 * contract and are documented in `Choice.module.css`.
 */

import type { InputHTMLAttributes, JSX, ReactNode } from 'react';

import { IconOctagon } from './icons';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Choice.module.css';

/**
 * `fixed` pins the micro-scale for chrome instruments that must not resize as they are
 * operated. See the header.
 */
export type ChoiceScale = 'density' | 'fixed';

export interface ChoiceProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'id' | 'children'> {
  /** Required: it is what ties the message and any caller description to the input. */
  id: string;
  /** `radio` belongs to a named group; `checkbox` stands on its own. */
  type: 'radio' | 'checkbox';
  label: ReactNode;
  /** Present means invalid. Announced, described, and drawn with a glyph. */
  error?: string | null;
  scale?: ChoiceScale;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
  /**
   * Class for the wrapper. `className` on the input itself is `inputClassName`.
   *
   * `| undefined` is explicit because this project sets `exactOptionalPropertyTypes` *and*
   * `noUncheckedIndexedAccess`, which together type every `styles.foo` as
   * `string | undefined` — so the ordinary call `className={styles.filter}` would not
   * compile against a bare `className?: string`.
   */
  className?: string | undefined;
  inputClassName?: string | undefined;
}

/**
 * The message block, shared by the single control and the group.
 *
 * Same shape as `Field`'s: `role="alert"` so it is announced when it appears rather than
 * only when focus reaches the control, and a glyph beside the sentence because
 * `contracts/component-states.md` forbids an error that is only a colour.
 */
function ChoiceMessage({ id, children }: { id: string; children: ReactNode }): JSX.Element {
  return (
    <p className={styles.error} id={id} role="alert">
      <IconOctagon />
      <span>{children}</span>
    </p>
  );
}

/** One checkbox or radio, with its label. */
export function Choice({
  id,
  type,
  label,
  error = null,
  scale = 'density',
  demoState,
  className,
  inputClassName,
  'aria-describedby': callerDescribedBy,
  ...rest
}: ChoiceProps): JSX.Element {
  const errorId = `${id}-error`;
  const invalid = error !== null;

  // Merged rather than replaced, for the reason `Field` records: a caller that supplies its
  // own description is explaining something this component cannot see, and dropping it
  // silently removes the sentence the user needed.
  const describedBy = cx(invalid ? errorId : undefined, callerDescribedBy) || undefined;

  return (
    <div className={cx(styles.choice, className)}>
      <ChoiceControl
        {...rest}
        id={id}
        type={type}
        label={label}
        scale={scale}
        demoState={demoState}
        invalid={invalid}
        describedBy={describedBy}
        className={inputClassName}
      />

      {invalid ? <ChoiceMessage id={errorId}>{error}</ChoiceMessage> : null}
    </div>
  );
}

interface ChoiceControlProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'id' | 'children'> {
  id: string;
  type: 'radio' | 'checkbox';
  label: ReactNode;
  scale: ChoiceScale;
  demoState: DemoState | undefined;
  invalid: boolean;
  describedBy: string | undefined;
}

/**
 * The label-wrapped input both exports render.
 *
 * The label wraps the input rather than pointing at it with `for`. Both give the same
 * accessible name; wrapping additionally extends the hit area across the word without a
 * second element, which is half of how the 24×24px target below is met.
 *
 * `data-demo-state` sits on the label because the states it pins are split across the two
 * elements — hover and selected paint the word, focus rings the control — and one attribute
 * above both can drive either. See `lib/ui.ts` for why the demo hook rides in the same
 * declaration block as the real pseudo-class.
 */
function ChoiceControl({
  id,
  type,
  label,
  scale,
  demoState,
  invalid,
  describedBy,
  className,
  ...rest
}: ChoiceControlProps): JSX.Element {
  return (
    <label className={styles.option} data-scale={scale} data-demo-state={demoState}>
      <input
        {...rest}
        id={id}
        type={type}
        className={cx(styles.input, className)}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        data-invalid={invalid || undefined}
      />
      <span className={styles.label}>{label}</span>
    </label>
  );
}

export interface ChoiceOption<Value extends string> {
  value: Value;
  label: ReactNode;
  disabled?: boolean;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
}

export interface ChoiceGroupProps<Value extends string> {
  /** Required: it is what ties the hint and message ids to the group. */
  id: string;
  legend: ReactNode;
  /** The shared `name`. It is what makes the browser treat these as one group. */
  name: string;
  options: readonly ChoiceOption<Value>[];
  /** `null` means nothing is chosen yet — a legitimate state for a filter with no default. */
  value: Value | null;
  onChange: (value: Value) => void;
  /** Persistent guidance, above the message. */
  hint?: ReactNode;
  /** Present means the group is invalid. Announced once for the group, not per option. */
  error?: string | null;
  scale?: ChoiceScale;
  /** Disables every option. Individual options carry their own `disabled`. */
  disabled?: boolean;
  /** See `ChoiceProps.className` for why `| undefined` is spelled out. */
  className?: string | undefined;
}

/**
 * A `<fieldset>` of radios: exactly one of these, in the platform's own vocabulary.
 *
 * A fieldset and legend report the group's name to assistive technology without any ARIA of
 * ours, and arrive with arrow-key navigation already working. The alternative every design
 * system reaches for — a row of `<button aria-pressed>` styled as a segmented control — has
 * to reimplement the roving tabindex, and reports "three toggles" where the truth is "one
 * choice among three".
 *
 * Radios only. A multi-select group is a different control with different semantics
 * (`role="group"` of checkboxes, no arrow-key roving, an array value), and no screen wants
 * one today. When one does, it gets built from `Choice` rather than by adding a mode here —
 * a component that is two controls behind a `type` prop is how a pattern library starts
 * lying about what it has.
 */
export function ChoiceGroup<Value extends string>({
  id,
  legend,
  name,
  options,
  value,
  onChange,
  hint,
  error = null,
  scale = 'density',
  disabled = false,
  className,
}: ChoiceGroupProps<Value>): JSX.Element {
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const invalid = error !== null;

  const describedBy =
    cx(hint != null ? hintId : undefined, invalid ? errorId : undefined) || undefined;

  return (
    <fieldset
      className={cx(styles.group, className)}
      data-scale={scale}
      aria-describedby={describedBy}
      aria-invalid={invalid || undefined}
    >
      <legend className={styles.legend}>{legend}</legend>

      {hint != null ? (
        <p className={styles.hint} id={hintId}>
          {hint}
        </p>
      ) : null}

      {/* The stops container is a documented styling hook: a caller may reach it in a media
          query to restack the row, which is layout belonging to the surround rather than to
          the pattern. `AccountMenu`'s sheet is the case this exists for. */}
      <div className={styles.stops} data-choice-stops="">
        {options.map((option) => (
          <ChoiceControl
            key={option.value}
            id={`${id}-${option.value}`}
            type="radio"
            name={name}
            value={option.value}
            label={option.label}
            scale={scale}
            demoState={option.demoState}
            invalid={invalid}
            // Left to the fieldset: repeating it per input would have a screen reader read
            // the same error once for every option in the group.
            describedBy={undefined}
            checked={value === option.value}
            disabled={disabled || option.disabled === true}
            onChange={() => {
              onChange(option.value);
            }}
          />
        ))}
      </div>

      {invalid ? <ChoiceMessage id={errorId}>{error}</ChoiceMessage> : null}
    </fieldset>
  );
}
