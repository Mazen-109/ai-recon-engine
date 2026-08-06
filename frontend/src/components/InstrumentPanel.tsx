/**
 * T039 — the instrument panel: appearance and density, on every signed-in screen (FR-007,
 * FR-017, FR-018, R10).
 *
 * Two axes, now rendered inside `AccountMenu` rather than laid out in the masthead itself.
 *
 * This header used to argue the other way: "always visible rather than behind a disclosure.
 * A popover would need focus management, an escape key, an outside-click, and a decision
 * about where focus lands when it closes — new behaviour nothing scheduled, in service of
 * hiding two controls that are the direction's own motif." That argument was answered rather
 * than overruled — the disclosure exists, it pays all four costs, and `AccountMenu`'s header
 * records what it bought. Nothing in *this* file changed for the move: it is the same
 * fieldsets, the same radios, and the same guarantee about focus.
 *
 * ## Both axes are radio groups, and neither is a drag target
 *
 * Appearance has three mutually exclusive states and density has two. A `<fieldset>` of
 * radios says "exactly one of these" in the platform's own vocabulary, reports the selected
 * state to assistive technology without any ARIA of ours, and arrives with arrow-key
 * navigation already working.
 *
 * A slider was the other option the task allows. With two stops it is a worse control —
 * harder to hit, ambiguous about which end is which, and unreadable to a screen reader
 * without a `aria-valuetext` that restates what two radio labels say for free. The rule
 * the task actually binds is **never an unlabelled drag target**, and this clears it by not
 * being a drag target at all.
 *
 * ## Changing either must not move focus
 *
 * Nothing here unmounts on change. The setters write one attribute on `<html>` and the
 * component updates its own `useState` — React re-renders the same DOM nodes, so the radio
 * the user just operated keeps focus and the arrow keys keep working through the group.
 *
 * The failure being guarded is the obvious implementation: re-mounting the tree, or keying
 * a wrapper on the appearance so React discards and recreates it. Either would drop focus
 * to `<body>` mid-interaction, which on a keyboard is losing your place in the page.
 *
 * ## Reading density here is not "branching on density"
 *
 * R10 forbids a component branching on the density preference in JavaScript — a density
 * prop threaded into a table row, a `if (compact)` deciding a padding. This component reads
 * it to say which radio is checked, which is what a control for a setting does. No layout
 * decision anywhere reads it; the five custom properties in `tokens.css` do all of that
 * through one root attribute, with no re-render.
 *
 * ## Why "System" says what it currently resolves to
 *
 * The CSS follows the OS on its own — `data-appearance="system"` matches neither attribute
 * block and falls through to the `prefers-color-scheme` query. But a user who picked
 * "System" and then changed their OS has no way to tell from the control whether the app
 * noticed. The caption reports the resolved appearance and updates live, which is the one
 * thing `watchAppearance` exists for.
 */

import { useEffect, useState } from 'react';
import type { JSX } from 'react';

import styles from './InstrumentPanel.module.css';
import {
  APPEARANCES,
  DENSITIES,
  effectiveAppearance,
  readAppearance,
  readDensity,
  setAppearance,
  setDensity,
  watchAppearance,
} from '../services/preferences';
import type { Appearance, Density, EffectiveAppearance } from '../services/preferences';

const APPEARANCE_LABEL: Record<Appearance, string> = {
  light: 'Light',
  dark: 'Dark',
  system: 'System',
};

const DENSITY_LABEL: Record<Density, string> = {
  comfortable: 'Comfortable',
  compact: 'Compact',
};

export function InstrumentPanel(): JSX.Element {
  // Seeded from storage rather than from a default, so the control agrees with what the
  // pre-paint script already put on screen. Starting at the default would flip the checked
  // radio on mount for anyone who had chosen anything else.
  const [appearance, setAppearanceState] = useState<Appearance>(() => readAppearance());
  const [density, setDensityState] = useState<Density>(() => readDensity());
  const [resolved, setResolved] = useState<EffectiveAppearance>(() =>
    effectiveAppearance(readAppearance()),
  );

  useEffect(() => {
    // Re-resolved on every change, not only on the subscribed path: switching from dark to
    // system must update the caption immediately, before any OS event arrives.
    setResolved(effectiveAppearance(appearance));
    return watchAppearance(appearance, setResolved);
  }, [appearance]);

  function chooseAppearance(value: Appearance): void {
    setAppearance(value);
    setAppearanceState(value);
  }

  function chooseDensity(value: Density): void {
    setDensity(value);
    setDensityState(value);
  }

  return (
    <div className={styles.panel}>
      <fieldset className={styles.axis}>
        <legend className={styles.legend}>Appearance</legend>

        <div className={styles.stops}>
          {APPEARANCES.map((value) => (
            <label key={value} className={styles.stop}>
              <input
                type="radio"
                name="appearance"
                value={value}
                checked={appearance === value}
                onChange={() => { chooseAppearance(value); }}
              />
              {APPEARANCE_LABEL[value]}
            </label>
          ))}
        </div>

        {/* Polite, and only present in system mode: a caption that appeared and disappeared
            under an explicit choice would announce a change the user did not make. */}
        {appearance === 'system' ? (
          <p className={styles.caption} aria-live="polite">
            Following your device: {resolved}.
          </p>
        ) : null}
      </fieldset>

      <fieldset className={styles.axis}>
        <legend className={styles.legend}>Density</legend>

        <div className={styles.stops}>
          {DENSITIES.map((value) => (
            <label key={value} className={styles.stop}>
              <input
                type="radio"
                name="density"
                value={value}
                checked={density === value}
                onChange={() => { chooseDensity(value); }}
              />
              {DENSITY_LABEL[value]}
            </label>
          ))}
        </div>
      </fieldset>
    </div>
  );
}
