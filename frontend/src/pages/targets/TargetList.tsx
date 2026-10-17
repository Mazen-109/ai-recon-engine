/**
 * T057, T059, T060 — a project's targets, at volume (US2).
 *
 * ## The controls are shaped by what the endpoint accepts, not by what looks uniform
 *
 * `status` is repeatable and returns the union, so it is a row of `aria-pressed` toggles.
 * `kind` takes one value, so it is a radio group with an "Any" option. Those are two
 * different controls because they are two different questions, and rendering both as
 * chips would leave a user discovering by experiment that one is multi-select and the
 * other is not.
 *
 * The label filter matches **exactly**. FR-037 is array containment against a `text[]`
 * column, served by a GIN index; a prefix or substring match would both break that
 * exactness and lose the index in one edit. The field says so, because a search box that
 * silently requires an exact value is a search box that looks broken.
 *
 * ## Absent status filters mean "everything except retired"
 *
 * FR-031, and it is the server's default rather than a value this screen sends. Retired
 * targets are asked for by name — the toggle is there, unticked.
 *
 * ## Two presentations, one state
 *
 * Wide: `Table`, with the sort control in the column headers. Narrow: a stack of
 * `ValueCard`s — FR-020's small-screen unit — with the sort control as a radio group,
 * because `aria-sort` is valid on a `<th>` and there is no `<th>` in a card.
 *
 * Both are driven by the **same** `sort`/`order` state and the same `Column[]` array, so
 * the field set, the field order and the current sort cannot differ between them. Only one
 * is mounted; see `lib/useNarrow.ts` for why that is JavaScript here and CSS everywhere
 * else in this product.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import type { JSX } from 'react';

import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { FirstRunEmptyState } from '../../components/EmptyState';
import { Filter } from '../../components/Filter';
import { Notice } from '../../components/Notice';
import { Pager } from '../../components/Pager';
import { StatusPill } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column, SortState } from '../../components/Table';
import { ValueCard } from '../../components/ValueCard';
import { describeEligibility, describeLapse, describeTargetStatus } from '../../lib/format';
import { useNarrow } from '../../lib/useNarrow';
import styles from '../workspace.module.css';
import { listTargets, targetStatuses } from '../../services/targets';
import type {
  Target,
  TargetKind,
  TargetSortKey,
  TargetSortOrder,
  TargetStatus,
} from '../../services/targets';

const PAGE_SIZE = 25;

const KIND_OPTIONS: ChoiceOption<TargetKind | 'any'>[] = [
  { value: 'any', label: 'any' },
  { value: 'domain', label: 'domain' },
  { value: 'address', label: 'address' },
  { value: 'range', label: 'range' },
];

/**
 * The narrow presentation's sort control.
 *
 * One radio group covering both halves of the sort state rather than two — a key and a
 * direction presented separately make the user compose "value, descending" themselves,
 * and three of the four combinations are things nobody asks for by name. These four are
 * the sentences people actually mean.
 */
type SortChoice = 'created_at:desc' | 'created_at:asc' | 'value:asc' | 'value:desc';

const SORT_OPTIONS: ChoiceOption<SortChoice>[] = [
  { value: 'created_at:desc', label: 'newest first' },
  { value: 'created_at:asc', label: 'oldest first' },
  { value: 'value:asc', label: 'value A–Z' },
  { value: 'value:desc', label: 'value Z–A' },
];

export interface TargetListProps {
  projectId: string;
  projectName: string;
  /**
   * Changes when the caller adds a target, which re-reads the first page. A number rather
   * than a callback registry: the list owns its own fetching, and the parent only has to
   * say "something happened".
   */
  refreshToken?: number;
  onOpen: (target: Target) => void;
}

export function TargetList({
  projectId,
  projectName,
  refreshToken = 0,
  onOpen,
}: TargetListProps): JSX.Element {
  const [rows, setRows] = useState<Target[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);

  const [statuses, setStatuses] = useState<TargetStatus[]>([]);
  const [kind, setKind] = useState<TargetKind | 'any'>('any');
  const [label, setLabel] = useState('');
  const [sort, setSort] = useState<TargetSortKey>('created_at');
  const [order, setOrder] = useState<TargetSortOrder>('desc');

  const narrow = useNarrow();

  const query = useCallback(
    (nextCursor?: string) =>
      listTargets(projectId, {
        statuses,
        kind: kind === 'any' ? undefined : kind,
        label: label.trim() === '' ? undefined : label.trim(),
        sort,
        order,
        limit: PAGE_SIZE,
        cursor: nextCursor,
      }),
    [projectId, statuses, kind, label, sort, order],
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
        if (live) setError('This project’s targets could not be loaded. Try again.');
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
      // Appended, never replaced. The rows already on screen are still true, and a user
      // three hundred rows into a list does not get them re-fetched under their scroll.
      setRows((previous) => [...previous, ...page.items]);
      setCursor(page.next_cursor);
    } catch {
      setPageError('The next page could not be loaded. The targets already listed are unaffected.');
    } finally {
      setLoadingMore(false);
    }
  }

  // Memoized because `Table` and `ValueCard` take it by identity; rebuilt on every render
  // it would remount the whole list each keystroke in the filter above.
  const columns = useMemo(() => buildTargetColumns(setLabel), []);
  const sortState: SortState = {
    key: sort,
    direction: order === 'asc' ? 'ascending' : 'descending',
  };

  function applySort(next: SortState): void {
    setSort(next.key as TargetSortKey);
    setOrder(next.direction === 'ascending' ? 'asc' : 'desc');
  }

  const empty = !loading && rows.length === 0;

  return (
    <section aria-labelledby="target-list-heading" className={styles.panel}>
      <div className={styles.panelHead}>
        <h2 id="target-list-heading" className={styles.panelTitle}>
          Targets in {projectName}
        </h2>
      </div>

      <Filter
        id="target-label-filter"
        label="Filter by label"
        value={label}
        onChange={setLabel}
        // Both numbers describe what is on screen, and the second is what has been loaded
        // rather than what exists: the cursor exposes no total, and `Filter` renders an
        // unknown one as absent rather than inventing a number to sit beside.
        resultCount={rows.length}
        noun={['target', 'targets']}
        placeholder="exact label, e.g. prod"
        facets={targetStatuses.map((status) => ({
          value: status,
          label: describeTargetStatus(status).label,
        }))}
        activeFacets={statuses}
        onToggleFacet={(value) => {
          const status = value as TargetStatus;
          setStatuses((previous) =>
            previous.includes(status)
              ? previous.filter((held) => held !== status)
              : [...previous, status],
          );
        }}
      />

      {/* Not "Kind": the add-target form sits beside this list with a group of that name,
          and two fieldsets announced identically leave a screen-reader user unable to tell
          the one that filters what they see from the one that sets what they add. Found by
          T128's range surface, whose selector could not tell them apart either. */}
      <ChoiceGroup
        id="target-kind-filter"
        legend="Filter by kind"
        name="target-kind-filter"
        scale="fixed"
        options={KIND_OPTIONS}
        value={kind}
        onChange={setKind}
      />

      <p className={styles.rowNote}>
        {statuses.length === 0
          ? 'Showing every status except retired. Tick “retired” to include them.'
          : `Showing ${statuses.map((status) => describeTargetStatus(status).label).join(', ')}.`}
      </p>

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {empty && error === null ? (
        // FR-019 — an empty table says "nothing matched" whatever the reason. These are two
        // different facts and only one of them is about the project.
        <FirstRunEmptyState
          title={
            hasFilters(statuses, kind, label) ? 'No targets match those filters' : 'No targets yet'
          }
          message={
            hasFilters(statuses, kind, label)
              ? 'No target in this project matches the filters above. Labels are matched exactly, so a partial label finds nothing.'
              : 'A target is a domain, address or range you have recorded an authorization claim for. Add one above — recording it does not make it scannable on its own.'
          }
        />
      ) : (
        <>
          {narrow ? (
            <>
              <ChoiceGroup
                id="target-sort"
                legend="Sort"
                name="target-sort"
                scale="fixed"
                options={SORT_OPTIONS}
                value={`${sort}:${order}` as SortChoice}
                onChange={(choice) => {
                  const [nextSort, nextOrder] = choice.split(':');
                  setSort(nextSort as TargetSortKey);
                  setOrder(nextOrder as TargetSortOrder);
                }}
              />
              <ul className={styles.cardStack} aria-label={`Targets in ${projectName}`}>
                {rows.map((target) => (
                  <li key={target.id}>
                    <ValueCard
                      id={`target-card-${target.id}`}
                      columns={columns}
                      row={target}
                      onActivate={onOpen}
                    />
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <Table
              caption={`Targets in ${projectName}, with their scan eligibility`}
              columns={columns}
              rows={rows}
              rowKey={(target) => target.id}
              rowData={(target) => ({ status: target.status })}
              loading={loading}
              loadingRows={4}
              sort={sortState}
              onSortChange={applySort}
              onRowActivate={onOpen}
            />
          )}

          <Pager
            shown={rows.length}
            noun={['target', 'targets']}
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

function hasFilters(statuses: TargetStatus[], kind: TargetKind | 'any', label: string): boolean {
  return statuses.length > 0 || kind !== 'any' || label.trim() !== '';
}

/**
 * The field set, shared by both presentations.
 *
 * `sortable` is on the two the endpoint can order by and on nothing else — a header that
 * offers a sort the server cannot perform is a control that lies. Scan eligibility is not
 * sortable for the same reason, though it is the column an operator most wants to sort by;
 * it is a denormalization the query does not index.
 */
function buildTargetColumns(onFilterByLabel: (label: string) => void): Column<Target>[] {
  return [
    {
      key: 'value',
      header: 'Target',
      monumental: true,
      technical: true,
      sortable: true,
      render: (target) => (
        <>
          {target.value}
          <p className={styles.rowNote}>{target.kind}</p>
        </>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (target) => {
        const { tone, label } = describeTargetStatus(target.status);
        return <StatusPill tone={tone} label={label} />;
      },
    },
    {
      key: 'scan_eligible',
      header: 'Scan eligibility',
      // `warning`, not `unavailable`: the capability exists and the user can supply what is
      // missing. `unavailable` means "this cannot be measured yet", which is a different
      // sentence and the one the dashboard's empty panels speak.
      render: (target) => <StatusPill {...describeEligibility(target)} />,
    },
    {
      // T092, FR-044, SC-012 — **which** basis, readable without opening the row.
      //
      // The column beside it answers "is this scannable"; this one answers "on whose
      // authority", and they are different questions with different consequences. A tenant
      // reviewing an inventory before a scan needs to see at a glance which rows stand on
      // somebody else's engagement and when that engagement ends — a fact that is invisible
      // if eligibility is a single yes/no.
      key: 'authorization_basis',
      header: 'Basis',
      render: (target) => {
        const basis = target.authorization_basis;
        // Null is the answer for every target creation can produce: an attestation is never
        // a basis (FR-046). Said in words rather than left blank, because an empty cell in
        // a security inventory reads as a value that failed to load.
        if (basis === null && target.lapsed_grant) {
          return (
            <>
              {target.lapsed_grant.grant_name}
              <p className={styles.rowNote}>grant, {describeLapse(target.lapsed_grant)}</p>
            </>
          );
        }
        if (basis === null) return <span className={styles.rowNote}>None</span>;
        if (basis.form === 'ownership') {
          return (
            <>
              Ownership
              <p className={styles.rowNote}>proved by DNS or HTTP</p>
            </>
          );
        }
        return (
          <>
            {basis.grant_name ?? 'Grant'}
            <p className={styles.rowNote}>
              grant{basis.expires_at ? `, until ${basis.expires_at.slice(0, 10)}` : ''}
            </p>
          </>
        );
      },
    },
    {
      // T103, FR-015 — the *presence* of carve-outs, readable without opening the row.
      //
      // A count rather than a flag, and a dash rather than a zero. "3" and "none" are the
      // two facts a reviewer needs before a scan: a target with exclusions is one whose
      // eligibility column is answering about fewer hosts than the value suggests, and a
      // column of zeroes would bury the rows that say so among the rows that do not.
      key: 'exclusion_count',
      header: 'Exclusions',
      render: (target) =>
        target.exclusion_count === 0 ? (
          <span className={styles.rowNote}>—</span>
        ) : (
          String(target.exclusion_count)
        ),
    },
    {
      // T114, FR-036/FR-037 — the labels, and the filter reachable *from* them.
      //
      // A label is only useful as a grouping if the grouping can be taken, and a filter box
      // that requires an exact string is one a user has to retype a label into character for
      // character — after reading it off the row two inches away. Each label is therefore the
      // control that filters by it. Buttons rather than links: this changes state on the
      // screen already open, and a link would promise a destination.
      //
      // `stopPropagation` because the row itself is activatable and opens the detail panel.
      // Without it, filtering by a label would also open the target whose label was clicked
      // — two things happening for one click, one of them unasked for.
      key: 'labels',
      header: 'Labels',
      render: (target) =>
        target.labels.length > 0 ? (
          <>
            {target.labels.map((label) => (
              <button
                key={label}
                type="button"
                className={styles.labelChip}
                onClick={(event) => {
                  event.stopPropagation();
                  onFilterByLabel(label);
                }}
                aria-label={`Show only targets labelled ${label}`}
              >
                {label}
              </button>
            ))}
          </>
        ) : (
          '—'
        ),
    },
    {
      key: 'created_at',
      header: 'Added',
      sortable: true,
      render: (target) => (
        <span className={styles.timestamp}>{target.created_at.slice(0, 16).replace('T', ' ')}</span>
      ),
    },
  ];
}
