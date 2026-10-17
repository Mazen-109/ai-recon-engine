/**
 * T048 — the large-collection pattern, per `specs/003-target-management/contracts/
 * component-states.md` Pattern 2.
 *
 * ## Why there are no page numbers
 *
 * The backend paginates by opaque cursor (`backend/src/api/pagination.py`). `Page` exposes
 * `next_cursor` and nothing else: **no offset, no page count**, deliberately, because offset
 * pagination lets a row created between two requests shift every later row so an item is
 * seen twice or missed. That is the guarantee FR-017 exists to make.
 *
 * So numbered pages are not "not built here" — they are not implementable on this API, and
 * building them would mean giving up the guarantee. This is the case where the component
 * follows the contract rather than the contract bending to the familiar component.
 *
 * ## The count is the announcement
 *
 * Appending rows silently means a screen-reader user presses a button and is told nothing
 * happened. The count is a polite live region and it is a *real* count — `shown` and `total`
 * both come from the caller, and neither is ever derived, estimated or invented here. An
 * absent total renders absent, never `0`; a zero that means "unknown" is the honest-empty
 * mistake the Spec 002 contract already rules on.
 *
 * ## Where the focus goes when the button leaves — found at T048
 *
 * The contract asks for two things that collide on the last press: the control is *removed*
 * rather than disabled when the collection is exhausted, and focus stays on the button. On
 * the final "Load more" the focused element is unmounted, and a browser does not move focus
 * when that happens — it drops to `<body>`, so a keyboard user's next Tab restarts from the
 * top of the document, three hundred rows above where they were.
 *
 * The resolution keeps both rules: focus moves to the count, which is the sentence that
 * explains where the button went ("40 of 40 targets shown"). It moves **only** if the press
 * came from this control and focus has not since gone anywhere else — a pager whose button
 * was never touched, on a page that finished loading, must not steal focus from whatever the
 * user was doing.
 *
 * ### The version of this that passed its tests and did not work
 *
 * The first implementation tracked the claim with `onFocus`/`onBlur` on the button: focused
 * means "focus is ours to move". Every test passed. Driving the real page proved it dead —
 * a browser fires `blur` when a focused element is removed, so the claim was released
 * microseconds before the effect that would have used it, and focus landed on `<body>`
 * anyway. **jsdom does not fire that blur**, so the suite reported the feature working in
 * exactly the environment where it was.
 *
 * What is checked instead is the state that both environments agree on: focus is on `<body>`.
 * It says the same thing — nothing else has claimed focus — without depending on an event
 * whose firing is the difference between the test environment and the product.
 */

import { useEffect, useRef } from 'react';
import type { JSX } from 'react';

import { Button } from './Button';
import { Notice } from './Notice';
import { nounFor } from '../lib/format';
import type { Noun } from '../lib/format';
import { cx } from '../lib/ui';
import styles from './Pager.module.css';

export interface PagerProps {
  /** Rows currently rendered above this control. Supplied by the caller, never counted here. */
  shown: number;
  /** The noun being counted, both forms — `['target', 'targets']`. It agrees with the total when there is one. */
  noun: Noun;
  /**
   * The collection's size, when the endpoint returns one. `Page.total_count` is optional, and
   * an absent total renders absent rather than as `0`.
   */
  total?: number;
  /** There is a next cursor. False removes the control rather than disabling it. */
  hasMore: boolean;
  /** The next page is in flight: the control goes inert and busy, and the rows above stay. */
  loading?: boolean;
  /**
   * The next page failed. Renders inline and leaves every loaded row in place — replacing a
   * loaded list with an error is how a transient failure costs a user their place in it.
   */
  error?: string;
  onLoadMore: () => void;
  className?: string;
}

export function Pager({
  shown,
  noun,
  total,
  hasMore,
  loading = false,
  error,
  onLoadMore,
  className,
}: PagerProps): JSX.Element {
  const countRef = useRef<HTMLParagraphElement>(null);
  const requested = useRef(false);

  useEffect(() => {
    if (hasMore || !requested.current) return;
    requested.current = false;
    // Focus is only ours to move if nothing else holds it. A user who pressed Load more and
    // then went to type in the filter has made a newer claim than ours, and `activeElement`
    // is how that is asked in a way both a browser and jsdom answer the same.
    if (document.activeElement !== document.body) return;
    countRef.current?.focus();
  }, [hasMore]);

  return (
    <div className={cx(styles.pager, className)}>
      {error !== undefined ? (
        // Assertive: it reports something that has just failed, and the retry it is
        // explaining sits immediately below it.
        <Notice tone="error" alert className={cx(styles.notice)}>
          {error}
        </Notice>
      ) : null}

      {/* Live from first paint, so the region is registered before the number changes; a
       * live region inserted at the same moment its content appears announces nothing.
       *
       * `role="status"` rather than a bare `aria-live="polite"`, and `aria-atomic` spelled
       * out rather than left to the role's implicit value: the sentence is assembled from
       * three spans, and a non-atomic region announces only the fragment that changed. The
       * user would hear "3" — not "3 of 40 targets shown" — which is the number without the
       * fact. `tabIndex={-1}` makes it a focus target without putting it in the tab order. */}
      <p
        ref={countRef}
        className={styles.count}
        role="status"
        aria-atomic="true"
        tabIndex={-1}
      >
        <span className={styles.countValue}>{shown}</span>
        {total !== undefined ? <span className={styles.countTotal}>{` of ${String(total)}`}</span> : null}
        <span className={styles.countNoun}>{` ${nounFor(total ?? shown, noun)} shown`}</span>
      </p>

      {hasMore ? (
        <Button
          className={styles.more}
          loading={loading}
          onClick={() => {
            requested.current = true;
            onLoadMore();
          }}
        >
          {/* The label changes with the state rather than a second control appearing beside
           * it: retrying and loading more are the same request, and two buttons that issue
           * one request is a choice the user has to work out the difference between. */}
          {error !== undefined ? 'Try again' : 'Load more'}
        </Button>
      ) : null}
    </div>
  );
}
