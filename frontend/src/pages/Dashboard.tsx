/**
 * T106 — the workspace dashboard (US3, FR-022, FR-023).
 *
 * Reads through `services/dashboard.ts` and does no fetching of its own, matching
 * `ProjectsPage`, so a test can mock one module and render the real component.
 *
 * The layout is deliberately plain. This is the surface Specs 002–005 extend with target,
 * scan, asset, and finding summaries, and the two `UnavailableCapability` panels are
 * placeholders in the honest sense — they hold the space those panels will occupy and say
 * why they are empty, rather than showing a zero that would read as a measurement.
 *
 * Counts and empty states are separate concerns here. Zero projects gets a first-run
 * empty state with a call to action, because the user can act. Scans get an unavailable
 * panel with no call to action, because they cannot.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import { FirstRunEmptyState, UnavailableCapability } from '../components/EmptyState';
import { describeProblem } from '../services/auth';
import { fetchDashboardSummary } from '../services/dashboard';
import type { DashboardSummary } from '../services/dashboard';

function formatWhen(iso: string): string {
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? iso : parsed.toLocaleString();
}

/** `auth.login_succeeded` → `Login succeeded`. The audit action names are machine
 *  identifiers; showing them raw makes a security log look like a stack trace. */
function describeAction(action: string): string {
  const withoutPrefix = action.includes('.') ? action.slice(action.indexOf('.') + 1) : action;
  const spaced = withoutPrefix.replace(/_/g, ' ');
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function DashboardPage(): JSX.Element {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSummary(await fetchDashboardSummary());
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <main>
        <h1>Dashboard</h1>
        <p>Loading your workspace…</p>
      </main>
    );
  }

  if (error !== null || summary === null) {
    return (
      <main>
        <h1>Dashboard</h1>
        <p role="alert">{error ?? 'We could not load your workspace.'}</p>
      </main>
    );
  }

  const { projects, recent_activity: activity } = summary;

  return (
    <main>
      <h1>Dashboard</h1>

      <section aria-labelledby="projects-panel-heading">
        <h2 id="projects-panel-heading">Projects</h2>

        {projects.total === 0 ? (
          <FirstRunEmptyState
            title="No projects yet"
            message="A project groups the work for one engagement. Create your first to get started."
            action={<Link to="/projects">Create a project</Link>}
          />
        ) : (
          <>
            <dl>
              <dt>Total</dt>
              <dd data-testid="projects-total">{projects.total}</dd>
              <dt>Active</dt>
              <dd data-testid="projects-active">{projects.active}</dd>
              <dt>Archived</dt>
              <dd data-testid="projects-archived">{projects.archived}</dd>
            </dl>

            <h3>Recently updated</h3>
            <ul>
              {projects.recent.map((project) => (
                <li key={project.id}>
                  <Link to="/projects">{project.name}</Link>
                  {project.description ? <p>{project.description}</p> : null}
                  <time dateTime={project.updated_at}>{formatWhen(project.updated_at)}</time>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section aria-labelledby="activity-panel-heading">
        <h2 id="activity-panel-heading">Your recent activity</h2>
        {activity.length === 0 ? (
          <p>Nothing recorded yet.</p>
        ) : (
          <ul>
            {activity.map((entry) => (
              <li key={entry.id}>
                <span>{describeAction(entry.action)}</span>
                <time dateTime={entry.occurred_at}>{formatWhen(entry.occurred_at)}</time>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Reserved for Specs 003 and 005. No zeros — see components/EmptyState.tsx. */}
      <UnavailableCapability label="Scans" />
      <UnavailableCapability label="Findings" />
    </main>
  );
}
