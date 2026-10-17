/**
 * T091 — the grants a tenant holds, and what each one is worth right now (US4).
 *
 * ## The default filter is `live`, and it is the server's default rather than this screen's
 *
 * The question this list answers is "what authorizes us today", so an engagement that ended
 * two years ago is history. The other three states are one radio away — a filter that
 * hides rows without saying so is the failure `TargetList` avoids by naming its default in
 * a sentence, and the same sentence is here.
 *
 * ## `state` is displayed, never computed
 *
 * `expires_at` is beside it so a reader can see why, but the verdict is the server's: it
 * compares the window against *its* clock, and a browser whose clock is wrong by a day
 * would otherwise draw a dead engagement as live. That is the failure direction that gets
 * acted on.
 *
 * ## Attached targets are a count, and revocation says it out loud
 *
 * A grant with eleven targets standing on it is eleven targets that stop being scannable
 * the moment it is revoked, with no grace period (FR-041). The count is on the row so that
 * consequence is visible before the action rather than in the response to it.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';

import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { FirstRunEmptyState } from '../../components/EmptyState';
import { Notice } from '../../components/Notice';
import { Pager } from '../../components/Pager';
import { StatusPill } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import { ValueCard } from '../../components/ValueCard';
import { formatWhen } from '../../lib/format';
import { useNarrow } from '../../lib/useNarrow';
import styles from '../workspace.module.css';
import { describeGrantKind, describeGrantState, listGrants } from '../../services/grants';
import type { Grant, GrantStateFilter } from '../../services/grants';

const PAGE_SIZE = 25;

const STATE_OPTIONS: ChoiceOption<GrantStateFilter>[] = [
  { value: 'live', label: 'live' },
  { value: 'expired', label: 'expired' },
  { value: 'revoked', label: 'revoked' },
  { value: 'all', label: 'all' },
];

const STATE_NOTE: Record<GrantStateFilter, string> = {
  live: 'Showing authorizations that are in force now. Expired and revoked ones are still recorded — switch the filter to read them.',
  expired: 'Showing authorizations whose window has closed. These authorize nothing.',
  revoked: 'Showing authorizations that were withdrawn. These authorize nothing.',
  all: 'Showing every authorization ever recorded, in force or not.',
};

export interface GrantListProps {
  /** Bumped by the caller when a grant is recorded or revoked, to re-read the first page. */
  refreshToken?: number;
  onOpen: (grant: Grant) => void;
}

export function GrantList({ refreshToken = 0, onOpen }: GrantListProps): JSX.Element {
  const [rows, setRows] = useState<Grant[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [state, setState] = useState<GrantStateFilter>('live');

  const narrow = useNarrow();

  const query = useCallback(
    (nextCursor?: string) => listGrants({ state, limit: PAGE_SIZE, cursor: nextCursor }),
    [state],
  );

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    setPageError(null);
    void query()
      .then((page) => {
        if (!live) return;
        setRows(page.items);
        setCursor(page.next_cursor);
      })
      .catch(() => {
        if (live) setError('Your authorization grants could not be loaded. Try again.');
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [query, refreshToken]);

  async function loadMore(): Promise<void> {
    if (cursor === null) return;
    setLoadingMore(true);
    setPageError(null);
    try {
      const page = await query(cursor);
      setRows((previous) => [...previous, ...page.items]);
      setCursor(page.next_cursor);
    } catch {
      setPageError('The next page could not be loaded. The grants already listed are unaffected.');
    } finally {
      setLoadingMore(false);
    }
  }

  const empty = !loading && rows.length === 0;

  return (
    <section aria-labelledby="grant-list-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="grant-list-heading" className={styles.panelTitle}>
          Authorizations
        </h2>
      </div>

      <ChoiceGroup
        id="grant-state-filter"
        legend="State"
        name="grant-state-filter"
        scale="fixed"
        options={STATE_OPTIONS}
        value={state}
        onChange={setState}
      />

      <p className={styles.rowNote}>{STATE_NOTE[state]}</p>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {empty && error === null ? (
        <FirstRunEmptyState
          title={state === 'live' ? 'No authorizations in force' : 'Nothing recorded in that state'}
          message={
            state === 'live'
              ? 'A grant records a right to test assets you do not control — a bug bounty program, an engagement, a customer’s authorization. Record one above; it is the only way an asset you cannot publish DNS for becomes scannable.'
              : 'Nothing has been recorded that is in this state. Switch the filter to see the authorizations you do hold.'
          }
        />
      ) : (
        <>
          {narrow ? (
            <ul className={styles.cardStack} aria-label="Authorizations">
              {rows.map((grant) => (
                <li key={grant.id}>
                  <ValueCard
                    id={`grant-card-${grant.id}`}
                    columns={grantColumns}
                    row={grant}
                    onActivate={onOpen}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <Table
              caption="Authorization grants, with the state and scope of each"
              columns={grantColumns}
              rows={rows}
              rowKey={(grant) => grant.id}
              rowData={(grant) => ({ status: grant.state })}
              loading={loading}
              loadingRows={3}
              onRowActivate={onOpen}
            />
          )}

          <Pager
            shown={rows.length}
            noun={['authorization', 'authorizations']}
            hasMore={cursor !== null}
            loading={loadingMore}
            {...(pageError !== null ? { error: pageError } : {})}
            onLoadMore={() => {
              void loadMore();
            }}
          />
        </>
      )}
    </section>
  );
}

/**
 * The field set, shared by both presentations.
 *
 * Nothing is `sortable`: the endpoint orders by recording time and takes no sort parameter,
 * and a header offering a sort the server cannot perform is a control that lies —
 * `TargetList` makes the same argument about its eligibility column.
 */
const grantColumns: Column<Grant>[] = [
  {
    key: 'name',
    header: 'Authorization',
    monumental: true,
    render: (grant) => (
      <>
        {grant.name}
        <p className={styles.rowNote}>{describeGrantKind(grant.kind)}</p>
      </>
    ),
  },
  {
    key: 'state',
    header: 'State',
    render: (grant) => {
      const { tone, label } = describeGrantState(grant.state);
      return <StatusPill tone={tone} label={label} />;
    },
  },
  {
    key: 'scope_count',
    header: 'In scope',
    render: (grant) => `${String(grant.scope_count)} ${grant.scope_count === 1 ? 'entry' : 'entries'}`,
  },
  {
    key: 'attached_target_count',
    header: 'Targets',
    render: (grant) =>
      grant.attached_target_count === 0
        ? 'None attached'
        : `${String(grant.attached_target_count)} attached`,
  },
  {
    key: 'expires_at',
    header: 'Expires',
    render: (grant) => <span className={styles.timestamp}>{formatWhen(grant.expires_at)}</span>,
  },
];
