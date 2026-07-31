/**
 * T120 — active sessions and security activity (US4, FR-027, FR-028).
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
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';

import {
  listSecurityActivity,
  listSessions,
  revokeSession,
} from '../../services/account';
import type { SecurityActivityEntry, SessionSummary } from '../../services/account';
import { describeProblem } from '../../services/auth';

function formatWhen(iso: string): string {
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? iso : parsed.toLocaleString();
}

/** `auth.login_succeeded` → `Login succeeded`. Raw action names read like a stack trace. */
function describeAction(action: string): string {
  const withoutPrefix = action.includes('.') ? action.slice(action.indexOf('.') + 1) : action;
  const spaced = withoutPrefix.replace(/_/g, ' ');
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function SessionsPage(): JSX.Element {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activity, setActivity] = useState<SecurityActivityEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);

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

  if (loading) {
    return (
      <main>
        <h1>Sessions and activity</h1>
        <p>Loading…</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Sessions and activity</h1>
      {error !== null ? <p role="alert">{error}</p> : null}

      <section aria-labelledby="sessions-heading">
        <h2 id="sessions-heading">Active sessions</h2>
        {sessions.length === 0 ? (
          <p>No active sessions.</p>
        ) : (
          <ul>
            {sessions.map((session) => (
              <li key={session.id} data-current={session.is_current ? 'true' : 'false'}>
                <span>{session.device_description ?? 'Unknown device'}</span>
                <span>{session.approximate_location ?? 'Unknown location'}</span>
                <time dateTime={session.last_active_at}>
                  {formatWhen(session.last_active_at)}
                </time>
                {session.is_current ? (
                  <span>This device</span>
                ) : (
                  <button
                    type="button"
                    disabled={revoking === session.id}
                    onClick={() => void onRevoke(session.id)}
                  >
                    {revoking === session.id ? 'Ending…' : 'End session'}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="activity-heading">
        <h2 id="activity-heading">Recent security activity</h2>
        {activity.length === 0 ? (
          <p>Nothing recorded yet.</p>
        ) : (
          <ul>
            {activity.map((entry) => (
              <li key={entry.id} data-outcome={entry.outcome}>
                <span>{describeAction(entry.action)}</span>
                {/* A failed attempt is the row a user is scanning for. Marked in text
                    rather than only by colour, so it survives a screen reader. */}
                {entry.outcome === 'failure' ? <span>Failed</span> : null}
                <time dateTime={entry.occurred_at}>{formatWhen(entry.occurred_at)}</time>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
