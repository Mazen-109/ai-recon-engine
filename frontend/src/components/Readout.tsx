/**
 * T019 — the Readout strip.
 *
 * This direction's form for the CR-Tenancy obligation, and the one component in the set
 * that exists for a reason that is not visual.
 *
 * Organizations are a hard tenant boundary on this product, and the scene the design is
 * built for — 23:00, three engagements open, a report due tomorrow — is exactly the one
 * where a consultant acts on the wrong client's asset. So which organization and which
 * project the workspace is currently showing occupies a **fixed** position on every
 * signed-in screen. It may compress. It may not disappear, and it may not scroll away.
 *
 * Three consequences the props encode:
 *
 * - **Overflow truncates visibly, and the full value is available on hover *and* focus.**
 *   Hover alone is never the sole affordance, so each value is a tab stop that expands
 *   when focused. The complete string is always in the DOM, so a screen reader is never
 *   given the clipped form.
 * - **`loading` reserves the strip's full height.** A readout that arrives late and pushes
 *   the page down is how a user clicks the wrong thing — the same failure the skeleton
 *   rules exist to prevent, in the place where it would cost the most.
 * - Values are supplied by the caller from data the page already has. `currentUserSchema`
 *   carries `organization`; this component adds no request.
 */

import type { JSX } from 'react';

import { Skeleton } from './Skeleton';
import { cx } from '../lib/ui';
import styles from './Readout.module.css';

export interface ReadoutItem {
  label: string;
  /** The full value. Clipping is presentational — the string here is never abbreviated. */
  value: string;
  /** Shown in place of a value the workspace does not have yet. */
  placeholder?: string;
  /**
   * Marks this item as the **tenant boundary** — the one value in the strip that decides
   * whose data is on screen.
   *
   * It carries the product's only saturated colour (T051). The accent is spent on three
   * things in total: the primary action, the active navigation state, and this. `PRODUCT.md`
   * names mixing two clients' data as the failure that ends an engagement, so the emphasis
   * goes to the hardest recall problem rather than to a Save button.
   *
   * A flag rather than "the first item is the tenant": positional meaning in a stylesheet is
   * invisible at the call site, and a later caller reordering the strip would move the marker
   * off the tenant without touching anything that looks like a decision.
   *
   * At most one item should set it. Two tenants on screen is the state this component exists
   * to make impossible.
   */
  tenant?: boolean;
}

export interface ReadoutProps {
  /** Names the strip for assistive technology and for the landmark it becomes. */
  label: string;
  items: ReadoutItem[];
  loading?: boolean;
  className?: string;
}

export function Readout({ label, items, loading = false, className }: ReadoutProps): JSX.Element {
  return (
    <section
      className={cx(styles.readout, className)}
      aria-label={label}
      aria-busy={loading || undefined}
    >
      {loading
        ? items.map((item) => (
            <div
              className={cx(styles.item, item.tenant === true ? styles.tenant : undefined)}
              key={item.label}
            >
              <span className={styles.itemLabel}>{item.label}</span>
              {/* Reserves one line at the value's own height, so the strip is the same
                  height loaded and loading. */}
              <Skeleton lines={1} width="12ch" />
            </div>
          ))
        : items.map((item) => {
            const empty = item.value === '';
            return (
              <div
                className={cx(styles.item, item.tenant === true ? styles.tenant : undefined)}
                key={item.label}
              >
                <span className={styles.itemLabel}>{item.label}</span>
                <span
                  className={cx(styles.value, empty ? styles.empty : undefined)}
                  // Focusable so the expand-on-overflow affordance is reachable without a
                  // pointer. `title` covers the hover half.
                  tabIndex={0}
                  title={empty ? undefined : item.value}
                >
                  {empty ? (item.placeholder ?? 'Not set') : item.value}
                </span>
              </div>
            );
          })}
    </section>
  );
}
