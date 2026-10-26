/**
 * T120 — active sessions and security activity (US4, FR-027, FR-028). Restyled at T034.
 *
 * The current session is labelled and its "end" control is **absent, not disabled**. A
 * disabled button invites the user to work out why; the honest reading is that ending
 * the session you are using is called signing out, and that control already exists in
 * the shell. Offering it twice under two names would make one of them look broken.
 *
 * Device and location are rendered as "Unknown device" / "Unknown location" when the
 * server sends null, rather than being hidden. A user auditing their sessions is asking
 * "is that one mine?", and a row with a field silently missing reads as a rendering bug
 * — while "Unknown device" is a true answer they can act on.
 *
 * ## These are the two screens the restyle most changes
 *
 * Both collections were `<ul>`s of `<span>`s: four values a row with nothing saying which
 * field was which. As `Table` they gain real column headers, which is the whole point on a
 * screen whose job is "is that session mine?" — and below 640px `Table` restates its ARIA
 * roles as it collapses to cards, so the header-to-value association survives on the phone
 * where a user is most likely to be checking this in a hurry (R8).
 *
 * `data-current` and `data-outcome` were on the `<li>` and are now on the `<tr>`, through
 * the `rowData` prop `Table` grew at T032–T034 for exactly these three collections.
 *
 * ## "Failed" becomes a StatusPill, and gains its opposite
 *
 * The old markup rendered a bare "Failed" span for failures and **nothing at all** for
 * successes — so an absence carried the meaning "this worked", which is unreadable as a
 * column and invisible to anyone scanning. Every row now states its outcome in a glyph and
 * a word (R7). `settings.test.tsx` looks for `/failed/i` inside the failing row, and that
 * is still what it finds.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';

import { Button } from '../../components/Button';
import { Notice } from '../../components/Notice';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import styles from '../workspace.module.css';
import { describeAuditAction, describeAuditOutcome, formatWhen } from '../../lib/format';
import { listSecurityActivity, listSessions, revokeSession } from '../../services/account';
import type { SecurityActivityEntry, SessionSummary } from '../../services/account';
import { describeProblem } from '../../services/auth';
import { getOverview } from '../../services/factors';
import { describeAuthFactors } from './factorLabels';

const ACTIVITY_COLUMNS: Column<SecurityActivityEntry>[] = [
  {
    key: 'action',
    header: 'Event',
    monumental: true,
    render: (entry) => describeAuditAction(entry.action),
  },
  {
    key: 'outcome',
    header: 'Outcome',
    render: (entry) => {
      const { tone, label } = describeAuditOutcome(entry.outcome);
      return <StatusPill tone={tone} label={label} />;
    },
  },
  {
    key: 'occurred_at',
    header: 'When',
    technical: true,
    render: (entry) => (
      <time dateTime={entry.occurred_at} className={styles.timestamp}>
        {formatWhen(entry.occurred_at)}
      </time>
    ),
  },
];

export function SessionsPage(): JSX.Element {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activity, setActivity] = useState<SecurityActivityEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);
  // Spec 005 FR-022: whether a password-only session is worth pointing out depends on
  // whether the account has a second factor. Unknown (a failed read) marks nothing.
  const [enrolled, setEnrolled] = useState(false);

  useEffect(() => {
    let stale = false;
    getOverview()
      .then((overview) => {
        if (!stale) setEnrolled(overview.factors.length > 0);
      })
      .catch(() => undefined);
    return () => {
      stale = true;
    };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rows, page] = await Promise.all([listSessions(), listSecurityActivity()]);
      setSessions(rows);
      setActivity(page.items);
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function onRevoke(id: string): Promise<void> {
    setRevoking(id);
    setError(null);
    try {
      await revokeSession(id);
      // Reloaded rather than filtered locally: the server is the authority on what is
      // still live, and a concurrent revoke elsewhere would leave a local filter wrong.
      await load();
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setRevoking(null);
    }
  }

  const sessionColumns: Column<SessionSummary>[] = [
    {
      key: 'device',
      header: 'Device',
      monumental: true,
      render: (session) => session.device_description ?? 'Unknown device',
    },
    {
      key: 'location',
      header: 'Location',
      render: (session) => session.approximate_location ?? 'Unknown location',
    },
    {
      key: 'factors',
      header: 'Signed in with',
      render: (session) => {
        const factors = session.auth_factors ?? ['password'];
        // A password-only session on an account with a second factor was issued before the
        // factor existed, or by a path that should not exist (FR-009): either way, worth a look.
        return enrolled && factors.every((f) => f === 'password') ? (
          <StatusPill tone="warning" label="Password only" />
        ) : (
          describeAuthFactors(factors)
        );
      },
    },
    {
      key: 'last_active_at',
      header: 'Last active',
      technical: true,
      render: (session) => (
        <time dateTime={session.last_active_at} className={styles.timestamp}>
          {formatWhen(session.last_active_at)}
        </time>
      ),
    },
    {
      key: 'action',
      header: 'Action',
      render: (session) =>
        session.is_current ? (
          // Not a disabled button: ending the session you are using is called signing out,
          // and that control is in the shell. A dead "End session" here would invite the
          // user to work out why it does not do anything.
          <StatusPill tone="verified" label="This device" />
        ) : (
          <div className={styles.rowActions}>
            <Button
              variant="destructive"
              loading={revoking === session.id}
              onClick={() => void onRevoke(session.id)}
            >
              {revoking === session.id ? 'Ending…' : 'End session'}
            </Button>
          </div>
        ),
    },
  ];

  if (loading) {
    return (
      <main className={styles.page}>
        <div className={styles.pageHead}>
          <h1 className={styles.title}>Sessions and activity</h1>
        </div>
        <Skeleton lines={6} label="Loading your sessions" />
      </main>
    );
  }

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Sessions and activity</h1>
      </div>

      {error !== null ? (
        <Notice tone="error" alert>
          {error}
        </Notice>
      ) : null}

      <section aria-labelledby="sessions-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="sessions-heading" className={styles.panelTitle}>
            Active sessions
          </h2>
        </div>
        <Table
          caption="Sessions currently signed in to this account"
          columns={sessionColumns}
          rows={sessions}
          rowKey={(session) => session.id}
          rowData={(session) => ({ current: session.is_current ? 'true' : 'false' })}
          isBusy={(session) => revoking === session.id}
          empty={<p className={styles.prose}>No active sessions.</p>}
        />
      </section>

      <section aria-labelledby="activity-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="activity-heading" className={styles.panelTitle}>
            Recent security activity
          </h2>
        </div>
        <Table
          caption="Security events recorded on this account, most recent first"
          columns={ACTIVITY_COLUMNS}
          rows={activity}
          rowKey={(entry) => entry.id}
          rowData={(entry) => ({ outcome: entry.outcome })}
          empty={<p className={styles.prose}>Nothing recorded yet.</p>}
        />
      </section>
    </main>
  );
}
