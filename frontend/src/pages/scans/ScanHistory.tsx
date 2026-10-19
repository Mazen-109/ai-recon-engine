/**
 * Spec 004 T078 — a target's or a project's scans, newest first (US5, FR-029).
 *
 * `contracts/component-states.md` §4: the existing `Table`, `ValueCard` below 768 px and
 * `Pager`, unchanged. Columns are the state label, the target (project history only), who
 * started it, when it started, and how long it ran.
 *
 * ## The state filter lives in the address (US5 AS3)
 *
 * So it survives a reload and can be sent to someone. Each list names its own parameter,
 * because the target page sits inside the project page and two lists sharing `?state=`
 * would filter each other. Written with `replace`, so choosing a filter is not a history
 * entry the back button has to step through.
 *
 * The control is one radio group, not seven toggles. The endpoint takes a repeatable
 * `state`, and "Active" is the one union people actually ask for — Queued, Running and
 * Cancelling are three words for *still going* — so it is an option of its own, and the
 * terminal states are one each.
 *
 * ## A list holding a live scan polls; one holding none does not (research R8)
 *
 * The poll re-reads the **first page only** and merges it in front of whatever was paged
 * in after it. Re-reading every loaded page would cost one request per page every two
 * seconds, and a live scan is nearly always on the first page: FR-008 allows one per
 * target, and it is that target's newest. Rows past the first page are left as they were.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { JSX } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { Notice } from '../../components/Notice';
import { Pager } from '../../components/Pager';
import { ScanState } from '../../components/ScanState';
import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import { ValueCard } from '../../components/ValueCard';
import { formatDuration, formatWhen } from '../../lib/format';
import { describeScanOutcome, isTerminal } from '../../lib/scanReasons';
import type { ScanState as ScanStateValue } from '../../lib/scanReasons';
import { useNarrow } from '../../lib/useNarrow';
import { SCAN_POLL_MS, listScans } from '../../services/scans';
import type { Scan, ScanHistoryScope, ScanPage } from '../../services/scans';
import styles from '../workspace.module.css';

const PAGE_SIZE = 25;

type FilterChoice = 'all' | 'active' | 'succeeded' | 'failed' | 'blocked' | 'cancelled';

const FILTER_OPTIONS: ChoiceOption<FilterChoice>[] = [
  { value: 'all', label: 'all' },
  { value: 'active', label: 'active' },
  { value: 'succeeded', label: 'succeeded' },
  { value: 'failed', label: 'failed' },
  { value: 'blocked', label: 'blocked' },
  { value: 'cancelled', label: 'cancelled' },
];

const FILTER_STATES: Record<FilterChoice, readonly ScanStateValue[]> = {
  all: [],
  active: ['queued', 'running', 'cancelling'],
  succeeded: ['succeeded'],
  failed: ['failed'],
  blocked: ['blocked'],
  cancelled: ['cancelled'],
};

function isFilterChoice(value: string | null): value is FilterChoice {
  return value !== null && value in FILTER_STATES;
}

export interface ScanHistoryProps {
  scope: ScanHistoryScope;
  /** The visible heading, e.g. "Scans of example.com". */
  heading: string;
  /** The search parameter this list's filter is kept in. Unique per list on a page. */
  filterParam: string;
  /** 2 on a page of its own, 3 inside a panel that already has an `h2`. */
  headingLevel?: 2 | 3;
  /** Changes when the caller knows a scan started or ended, which re-reads the list. */
  refreshToken?: number;
}

export function ScanHistory({
  scope,
  heading,
  filterParam,
  headingLevel = 2,
  refreshToken = 0,
}: ScanHistoryProps): JSX.Element {
  const [params, setParams] = useSearchParams();
  const requested = params.get(filterParam);
  const filter: FilterChoice = isFilterChoice(requested) ? requested : 'all';

  const [rows, setRows] = useState<Scan[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const pagedInRef = useRef(false);

  const narrow = useNarrow();
  const navigate = useNavigate();

  // Primitives rather than `scope` itself: callers build the object inline, and a fresh
  // object each render would restart the list on every render.
  const { projectId } = scope;
  const targetId = scope.kind === 'target' ? scope.targetId : null;

  const query = useCallback(
    (nextCursor?: string) =>
      listScans(
        targetId === null
          ? { kind: 'project', projectId }
          : { kind: 'target', projectId, targetId },
        { states: FILTER_STATES[filter], cursor: nextCursor, limit: PAGE_SIZE },
      ),
    [projectId, targetId, filter],
  );

  // A new scope or filter starts the list again, from a skeleton.
  useEffect(() => {
    setLoading(true);
    setRows([]);
    setCursor(null);
    pagedInRef.current = false;
  }, [query, refreshToken]);

  useEffect(() => {
    let live = true;
    setError(null);
    void query()
      .then((page) => {
        if (!live) return;
        if (pagedInRef.current) {
          setRows((previous) => mergeFirstPage(page, previous));
        } else {
          setRows(page.items);
          setCursor(page.next_cursor);
        }
      })
      .catch(() => {
        if (live) setError('These scans could not be loaded. Try again shortly.');
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [query, refreshToken, tick]);

  const hasLive = rows.some((scan) => !isTerminal(scan.state));
  useEffect(() => {
    if (!hasLive) return undefined;
    const timer = setTimeout(() => {
      setTick((n) => n + 1);
    }, SCAN_POLL_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [hasLive, rows]);

  async function loadMore(): Promise<void> {
    if (cursor === null) return;
    setLoadingMore(true);
    setPageError(null);
    try {
      const page = await query(cursor);
      setRows((previous) => [...previous, ...page.items]);
      setCursor(page.next_cursor);
      pagedInRef.current = true;
    } catch {
      setPageError('The next page could not be loaded. The scans already listed are unaffected.');
    } finally {
      setLoadingMore(false);
    }
  }

  function choose(next: FilterChoice): void {
    setParams(
      (current) => {
        const updated = new URLSearchParams(current);
        if (next === 'all') updated.delete(filterParam);
        else updated.set(filterParam, next);
        return updated;
      },
      { replace: true },
    );
  }

  const columns = useMemo(() => buildColumns(scope.kind === 'project'), [scope.kind]);
  const open = (scan: Scan): void => {
    void navigate(`/scans?id=${encodeURIComponent(scan.id)}`);
  };
  const headingId = `${filterParam}-heading`;
  const Heading = headingLevel === 2 ? 'h2' : 'h3';
  const empty = !loading && rows.length === 0 && error === null;

  return (
    <section aria-labelledby={headingId} className={headingLevel === 2 ? styles.panel : undefined}>
      <div className={styles.panelHead}>
        <Heading
          id={headingId}
          className={headingLevel === 2 ? styles.panelTitle : styles.groupTitle}
        >
          {heading}
        </Heading>
      </div>

      <ChoiceGroup
        id={`${filterParam}-filter`}
        legend="Show scans"
        name={`${filterParam}-filter`}
        scale="fixed"
        options={FILTER_OPTIONS}
        value={filter}
        onChange={choose}
      />

      {error !== null && (
        <Notice tone="error" alert>
          {error}
        </Notice>
      )}

      {empty ? (
        <p className={styles.prose} data-testid="scan-history-empty">
          {filter === 'all'
            ? 'No scans yet. A scan started from a target is listed here as soon as it is queued.'
            : 'No scans match this filter.'}
        </p>
      ) : (
        <>
          {narrow ? (
            <ul className={styles.cardStack} aria-label={heading}>
              {rows.map((scan) => (
                <li key={scan.id}>
                  <ValueCard
                    id={`scan-card-${scan.id}`}
                    columns={columns}
                    row={scan}
                    onActivate={open}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <Table
              caption={heading}
              columns={columns}
              rows={rows}
              rowKey={(scan) => scan.id}
              rowData={(scan) => ({ state: scan.state })}
              loading={loading}
              loadingRows={3}
              onRowActivate={open}
            />
          )}

          <Pager
            shown={rows.length}
            noun={['scan', 'scans']}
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
 * The first page, re-read, in front of the rows paged in after it.
 *
 * A row older than the fresh page's last row was not on it and is kept; everything newer
 * is replaced by what the server just said, so a state change or a new scan shows.
 */
function mergeFirstPage(page: ScanPage, previous: Scan[]): Scan[] {
  const last = page.items.at(-1);
  if (last === undefined) return previous;
  const fresh = new Set(page.items.map((scan) => scan.id));
  const older = previous.filter((scan) => !fresh.has(scan.id) && isOlder(scan, last));
  return [...page.items, ...older];
}

/** The server's order: `created_at` descending, then `id` descending. */
function isOlder(scan: Scan, than: Scan): boolean {
  if (scan.created_at !== than.created_at) return scan.created_at < than.created_at;
  return scan.id < than.id;
}

function buildColumns(withTarget: boolean): Column<Scan>[] {
  const columns: Column<Scan>[] = [
    {
      key: 'state',
      header: 'State',
      monumental: !withTarget,
      render: (scan) => {
        const sentence = describeScanOutcome(scan.reason, scan.eligibility_reason);
        return (
          <>
            <Link
              to={`/scans?id=${encodeURIComponent(scan.id)}`}
              className={styles.rowLink}
              onClick={(event) => {
                event.stopPropagation();
              }}
            >
              <ScanState state={scan.state} compact />
            </Link>
            {sentence !== null && <p className={styles.rowNote}>{sentence}</p>}
          </>
        );
      },
    },
  ];
  if (withTarget) {
    columns.push({
      key: 'target_value',
      header: 'Target',
      monumental: true,
      technical: true,
      render: (scan) => scan.target_value,
    });
  }
  columns.push(
    {
      key: 'created_by',
      header: 'Started by',
      render: (scan) => scan.created_by.display_name,
    },
    {
      key: 'started_at',
      header: 'Started',
      technical: true,
      render: (scan) =>
        scan.started_at ? (
          <time dateTime={scan.started_at} className={styles.timestamp}>
            {formatWhen(scan.started_at)}
          </time>
        ) : (
          <span className={styles.rowNote}>Not started</span>
        ),
    },
    {
      key: 'duration',
      header: 'Duration',
      render: (scan) => {
        const duration = formatDuration(scan.started_at, scan.finished_at);
        if (duration !== null) return duration;
        return (
          <span className={styles.rowNote}>{isTerminal(scan.state) ? '—' : 'Still going'}</span>
        );
      },
    },
  );
  return columns;
}
