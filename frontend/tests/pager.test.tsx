/**
 * T049 — the large-collection pattern, against `specs/003-target-management/contracts/
 * component-states.md` Pattern 2.
 *
 * Four of these assert an *absence*, which is unusual enough to say why. Each one is a thing
 * the familiar version of this component does and this one must not: a disabled button left
 * behind when there is nothing left to load, a `0` standing in for a total nobody returned,
 * an error that replaces the rows it failed to add to, and a page number. Absences are the
 * part of a contract that silently stops holding, because adding the thing back breaks no
 * test that was only ever written about what is present.
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import type { JSX } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Pager } from '../src/components/Pager';

/**
 * The composition the contract actually rules on: rows, and the pager under them.
 *
 * "Existing rows stay" is not a property `Pager` can have on its own — it renders no rows.
 * It is a property of the list plus the pager, so the tests that assert it render both.
 */
function Collection({
  rows,
  hasMore,
  loading = false,
  error,
  total,
  onLoadMore = () => undefined,
}: {
  rows: string[];
  hasMore: boolean;
  loading?: boolean;
  error?: string;
  total?: number;
  onLoadMore?: () => void;
}): JSX.Element {
  return (
    <div>
      <ul aria-label="Targets">
        {rows.map((row) => (
          <li key={row}>{row}</li>
        ))}
      </ul>
      <Pager
        shown={rows.length}
        noun={['target', 'targets']}
        hasMore={hasMore}
        loading={loading}
        {...(total !== undefined ? { total } : {})}
        {...(error !== undefined ? { error } : {})}
        onLoadMore={onLoadMore}
      />
    </div>
  );
}

const PAGE_ONE = ['app.example.com', 'api.example.com'];
const PAGE_TWO = ['mail.example.com'];

/**
 * The count, as one element.
 *
 * Found by its role rather than by its text, and that is not a convenience: the sentence is
 * assembled from three spans — the figure, the total, the qualifier — and Testing Library
 * matches text against an element's *direct* text nodes, so `getByText` can only ever return
 * the fragment holding the last two words. Asserting the sentence against that fragment
 * would let the number and the noun drift apart with every test still green.
 */
function count(): HTMLElement {
  return screen.getByRole('status');
}

/* ------------------------------------------------------------------ *
 * The count.
 * ------------------------------------------------------------------ */

describe('the shown-count', () => {
  it('counts what is shown, and names what is being counted', () => {
    render(<Collection rows={PAGE_ONE} hasMore total={40} />);

    expect(count()).toHaveTextContent('2 of 40 targets shown');
  });

  // Found by hand at T129: the first grant a user records announced "1 authorizations shown".
  // The noun agrees with the number the sentence is about — the total when there is one.
  it.each([
    [['only.example.com'], undefined, '1 target shown'],
    [['only.example.com'], 1, '1 of 1 target shown'],
    [['only.example.com'], 40, '1 of 40 targets shown'],
  ])('agrees in number with %j of %s', (rows, total, sentence) => {
    render(<Collection rows={rows} hasMore={false} {...(total !== undefined ? { total } : {})} />);

    expect(count()).toHaveTextContent(new RegExp(`^${sentence}$`));
  });

  it('renders an unknown total as absent, never as zero', () => {
    // `Page.total_count` is optional. A `0` that means "we were not told" is a number the
    // reader has no way to distinguish from a collection that is empty — the same lie the
    // Spec 002 contract rules on for empty states, in numeric form.
    render(<Collection rows={PAGE_ONE} hasMore />);

    const shown = count();
    expect(shown).toHaveTextContent('2 targets shown');
    expect(shown.textContent).not.toMatch(/\b0\b/);
    expect(shown.textContent).not.toMatch(/ of /);
  });

  it('is a live region from first paint rather than one that appears with its news', () => {
    // A region inserted at the same moment its text appears is announced by roughly no
    // screen reader: the change has to happen inside a region the AT was already watching.
    render(<Collection rows={PAGE_ONE} hasMore />);

    expect(count()).toBeInTheDocument();
  });

  it('re-reads the whole sentence, not the digit that changed', () => {
    // The count is three spans. Without `aria-atomic`, a polite region announces only the
    // fragment that changed — the user hears "3", which is the number with the fact
    // removed. Asserted explicitly because `role="status"` implies atomic and an implied
    // value is one no test can see, on an attribute AT support for the implication varies on.
    render(<Collection rows={PAGE_ONE} hasMore total={40} />);

    expect(count()).toHaveAttribute('aria-atomic', 'true');
  });

  it('announces the appended rows by growing, without moving focus', async () => {
    // "Newly appended rows are announced; focus stays on the button." The count *is* the
    // announcement — a second live region saying "3 rows added" would tell the user the same
    // fact twice and disagree with the visible number the first time a request half-failed.
    function Growing(): JSX.Element {
      const [rows, setRows] = useState(PAGE_ONE);
      return (
        <Collection
          rows={rows}
          hasMore
          total={40}
          onLoadMore={() => {
            setRows([...PAGE_ONE, ...PAGE_TWO]);
          }}
        />
      );
    }

    render(<Growing />);
    const more = screen.getByRole('button', { name: 'Load more' });
    await userEvent.click(more);

    expect(count()).toHaveTextContent('3 of 40 targets shown');
    expect(document.activeElement).toBe(more);
  });
});

/* ------------------------------------------------------------------ *
 * The control.
 * ------------------------------------------------------------------ */

describe('the load-more control', () => {
  it('asks for the next page once per press', async () => {
    const onLoadMore = vi.fn();
    render(<Collection rows={PAGE_ONE} hasMore onLoadMore={onLoadMore} />);

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    expect(onLoadMore).toHaveBeenCalledTimes(1);
  });

  it('goes inert and busy while the next page is in flight, and keeps the loaded rows', async () => {
    // No skeleton over loaded content: the rows already on screen are still true. A
    // placeholder drawn over them would be the interface unlearning something it knows.
    const onLoadMore = vi.fn();
    render(<Collection rows={PAGE_ONE} hasMore loading onLoadMore={onLoadMore} />);

    const more = screen.getByRole('button', { name: 'Load more' });
    expect(more).toBeDisabled();
    expect(more).toHaveAttribute('aria-busy', 'true');

    await userEvent.click(more);
    expect(onLoadMore).not.toHaveBeenCalled();

    expect(within(screen.getByRole('list', { name: 'Targets' })).getAllByRole('listitem')).toHaveLength(
      2,
    );
  });

  it('is removed when the collection is exhausted, not disabled', () => {
    // The contract's sharpest rule, and the one a "tidy" refactor most often reverses. A
    // permanently disabled control is a dead affordance the user keeps returning to, and
    // `queryByRole` with no name filter is deliberate: any button here fails this.
    render(<Collection rows={[...PAGE_ONE, ...PAGE_TWO]} hasMore={false} total={3} />);

    expect(screen.queryByRole('button')).toBeNull();
    expect(count()).toHaveTextContent('3 of 3 targets shown');
  });

  it('offers no page numbers to press', () => {
    // Not an oversight and not a later phase: the cursor encodes no offset and no page
    // count, so a numbered pager cannot be built without giving up FR-017's no-repeat,
    // no-skip guarantee. This is the assertion that fails when someone adds them anyway.
    render(<Collection rows={PAGE_ONE} hasMore total={40} />);

    const buttons = screen.getAllByRole('button');
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toHaveAccessibleName('Load more');
  });
});

/* ------------------------------------------------------------------ *
 * Failure.
 * ------------------------------------------------------------------ */

describe('a failed next page', () => {
  it('keeps every loaded row and offers the request again', async () => {
    // Replacing a loaded list with an error is how a transient failure costs a user their
    // scroll position and their place in a 500-row collection.
    const onLoadMore = vi.fn();
    render(
      <Collection
        rows={PAGE_ONE}
        hasMore
        error="Could not load the next page."
        onLoadMore={onLoadMore}
      />,
    );

    expect(within(screen.getByRole('list', { name: 'Targets' })).getAllByRole('listitem')).toHaveLength(
      2,
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load the next page.');
    expect(count()).toHaveTextContent('2 targets shown');

    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(onLoadMore).toHaveBeenCalledTimes(1);
  });

  it('offers one control, not a retry beside a load-more', () => {
    // Retrying and loading more are the same request. Two buttons issuing it is a
    // difference the user has to work out and there is none.
    render(<Collection rows={PAGE_ONE} hasMore error="Could not load the next page." />);

    expect(screen.getAllByRole('button')).toHaveLength(1);
  });
});

/* ------------------------------------------------------------------ *
 * Focus, when the control is removed.
 * ------------------------------------------------------------------ */

describe('focus on the last page', () => {
  function Exhausting(): JSX.Element {
    const [rows, setRows] = useState(PAGE_ONE);
    const done = rows.length > PAGE_ONE.length;
    return (
      <Collection
        rows={rows}
        hasMore={!done}
        total={3}
        onLoadMore={() => {
          setRows([...PAGE_ONE, ...PAGE_TWO]);
        }}
      />
    );
  }

  it('moves focus to the count when the button is removed out from under it', async () => {
    // Found at T048. The two contract rules — removed rather than disabled, and focus stays
    // on the button — collide on the final press: a browser does not move focus when the
    // focused element is unmounted, it drops to `<body>`, so the next Tab restarts from the
    // top of the document. The count is where focus goes because it is the sentence that
    // explains where the button went.
    //
    // This assertion passed against an implementation that did not work in a browser — the
    // first one tracked the claim with `onBlur`, which jsdom never fires on removal and
    // Chrome does. It was caught by driving the real page, not here. What makes the test
    // meaningful now is that the mechanism underneath it no longer depends on an event the
    // two environments disagree about; see the note in `Pager.tsx`.
    render(<Exhausting />);

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    expect(screen.queryByRole('button')).toBeNull();
    expect(document.activeElement).toBe(count());
    expect(document.activeElement).not.toBe(document.body);
  });

  it('does not take focus from a user who was never on the button', () => {
    // A collection that arrives already exhausted, or a page that finishes loading while the
    // user is typing somewhere else, must not have focus yanked into it.
    render(
      <div>
        <input aria-label="Elsewhere" />
        <Collection rows={PAGE_ONE} hasMore={false} total={2} />
      </div>,
    );

    const elsewhere = screen.getByLabelText('Elsewhere');
    elsewhere.focus();

    expect(document.activeElement).toBe(elsewhere);
  });

  it('yields to a user who moved on while the page was in flight', async () => {
    // The half the "never pressed it" test cannot reach: pressed Load more, then went to
    // type somewhere else before the response landed. That is a newer claim on focus than
    // the pager's, and the finished request must not pull them back out of it.
    function Harness({ done }: { done: boolean }): JSX.Element {
      return (
        <div>
          <input aria-label="Elsewhere" />
          <Collection rows={PAGE_ONE} hasMore={!done} total={2} />
        </div>
      );
    }

    const { rerender } = render(<Harness done={false} />);
    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    const elsewhere = screen.getByLabelText('Elsewhere');
    await userEvent.click(elsewhere);
    rerender(<Harness done />);

    expect(screen.queryByRole('button')).toBeNull();
    expect(document.activeElement).toBe(elsewhere);
  });

  it('leaves the count out of the tab order it was made reachable for', () => {
    // `tabIndex={-1}` and not `0`. The count is a focus *destination*, not a stop on the
    // way to anything — a keyboard user tabbing through a list should not land on its
    // running total.
    render(<Collection rows={PAGE_ONE} hasMore total={40} />);

    expect(count()).toHaveAttribute('tabindex', '-1');
  });
});
