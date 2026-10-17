/**
 * T017 — the Filter primitive: the specimen's inline search-with-result-count.
 *
 * A specimen sheet tells you how many instances it is showing. So does this: the count sits
 * *inside* the control, not in a heading somewhere else, because the question a filter
 * raises — "did that actually narrow anything?" — is answered in the same glance that asks
 * it.
 *
 * ## The count is polite, and it is a real count
 *
 * `aria-live="polite"` announces it after the user stops typing rather than on every
 * keystroke. Both numbers come from the caller: this component never derives, estimates or
 * invents one. On a product that has run zero scans, a fabricated count is not a cosmetic
 * lie (FR-023).
 *
 * ## Toggles are toggles
 *
 * The optional facets are `<button aria-pressed>`, not styled `<div>`s and not links. That
 * gives a keyboard user the control for free and reports the on/off state to assistive
 * technology, which a class name called `.selected` does not.
 */

import type { JSX } from 'react';

import { IconSearch } from './icons';
import { nounFor } from '../lib/format';
import type { Noun } from '../lib/format';
import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Filter.module.css';

export interface FilterFacet {
  value: string;
  label: string;
  disabled?: boolean;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
}

export interface FilterProps {
  /** Ties the visible label to the input. Must be unique on the page. */
  id: string;
  /** The visible label — "Filter projects", not "Search". */
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** Rows currently shown, and rows before filtering. Both supplied by the caller. */
  resultCount: number;
  /**
   * Rows before filtering, when the caller knows how many there are.
   *
   * Optional since T057, and the reason is the same one the `Pager` contract gives for its
   * own total: a cursor-paginated collection has no count to state. Every caller this
   * component was built for holds its whole collection in memory and can say "3 of 40";
   * the target list holds one page of an unknown number, and `3 of 3` would be a claim
   * about the project rather than about the page. An absent total renders **absent**,
   * never as `0` — a zero that means "unknown" is the honest-empty mistake the Spec 002
   * contract already rules on, in numeric form.
   */
  totalCount?: number;
  /** The noun being counted, both forms — `['project', 'projects']`. */
  noun: Noun;
  placeholder?: string;
  disabled?: boolean;
  facets?: FilterFacet[];
  /** Which facets are on. Absent means the facet row is display-only. */
  activeFacets?: string[];
  onToggleFacet?: (value: string) => void;
  /** Styleguide only — pins the input's pseudo-class state. */
  demoState?: DemoState;
  className?: string;
}

export function Filter({
  id,
  label,
  value,
  onChange,
  resultCount,
  totalCount,
  noun,
  placeholder,
  disabled = false,
  facets,
  activeFacets = [],
  onToggleFacet,
  demoState,
  className,
}: FilterProps): JSX.Element {
  const countId = `${id}-count`;

  return (
    <div className={cx(styles.filter, className)}>
      <div className={styles.row}>
        <label className={styles.label} htmlFor={id}>
          {label}
        </label>

        <div className={styles.control}>
          <IconSearch />
          <input
            id={id}
            // `search` rather than `text`: it is what the platform offers a clear affordance
            // and the correct on-screen keyboard for.
            type="search"
            className={styles.input}
            value={value}
            placeholder={placeholder}
            disabled={disabled}
            aria-describedby={countId}
            data-demo-state={demoState}
            onChange={(event) => { onChange(event.target.value); }}
          />
        </div>

        <p className={styles.count} id={countId} aria-live="polite">
          <span className={styles.countValue}>{resultCount}</span>
          <span className={styles.countOf}>
            {totalCount === undefined
              ? ` ${nounFor(resultCount, noun)}`
              : ` of ${String(totalCount)} ${nounFor(totalCount, noun)}`}
          </span>
        </p>
      </div>

      {facets !== undefined && facets.length > 0 ? (
        <div className={styles.facets}>
          {facets.map((facet) => {
            const active = activeFacets.includes(facet.value);
            return (
              <button
                key={facet.value}
                type="button"
                className={styles.facet}
                aria-pressed={active}
                disabled={facet.disabled === true || disabled}
                data-demo-state={facet.demoState}
                onClick={() => { onToggleFacet?.(facet.value); }}
              >
                {facet.label}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
