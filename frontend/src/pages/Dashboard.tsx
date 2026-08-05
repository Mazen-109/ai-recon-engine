/**
 * T106 — the workspace dashboard (US3, FR-022, FR-023). Restyled at T031.
 *
 * Reads through `services/dashboard.ts` and does no fetching of its own, matching
 * `ProjectsPage`, so a test can mock one module and render the real component.
 *
 * The layout is deliberately plain. This is the surface Specs 003–006 extend with target,
 * scan, asset, and finding summaries, and the two `UnavailableCapability` panels are
 * placeholders in the honest sense — they hold the space those panels will occupy and say
 * why they are empty, rather than showing a zero that would read as a measurement.
 *
 * Counts and empty states are separate concerns here. Zero projects gets a first-run
 * empty state with a call to action, because the user can act. Scans get an unavailable
 * panel with no call to action, because they cannot.
 *
 * ## The three totals are a readout line, not a stat-card row
 *
 * FR-010 forbids metric cards displacing evidence, and this is the screen where the habit
 * is strongest: three counts is exactly the shape that becomes three tiles with a large
 * numeral each. They are drawn as one ruled line in the register the tenant strip uses —
 * the same three numbers, a fraction of the height, and the vertical budget left to the
 * collections that carry the actual work. `workspace.module.css` has no `.card` rule at all,
 * which is the enforceable form of that decision.
 *
 * ## Security activity lives in Account, not here
 *
 * This page carried a "Your recent activity" table until 2026-08-05. It was removed rather
 * than relocated, because `settings/Sessions.tsx` already rendered the same thing: the same
 * `securityActivitySchema`, the same Event/Outcome/When columns, the same
 * `describeAuditAction`/`describeAuditOutcome` helpers. The two endpoints were checked
 * against each other and returned identical rows.
 *
 * So the account's security log has one home, under Account, where a user goes to answer
 * "what happened to my account" — and the dashboard answers "what is the state of the
 * workspace". Two surfaces showing one list is how they drift apart.
 *
 * `recent_activity` is still on `DashboardSummary` and still on the wire. It is left alone
 * deliberately: the schema is Spec 001's contract, dropping a field is a breaking API change,
 * and no client is obliged to render everything it receives.
 *
 * ## The no-digit rule survives a restyle because of where it is enforced
 *
 * `dashboard.test.tsx` scans the *rendered text* of each unavailable panel for `\d`, so no
 * amount of restyling can satisfy it accidentally. `UnavailableCapability` accepts no count
 * prop and the backend's `UnavailablePanel` carries no count field — the rule is upheld by
 * two layers being unable to express the number, not by this page remembering not to.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX } from 'react';
import { Link } from 'react-router-dom';

import styles from './workspace.module.css';
import { FirstRunEmptyState, UnavailableCapability } from '../components/EmptyState';
import { Notice } from '../components/Notice';
import { Skeleton } from '../components/Skeleton';
import { Table } from '../components/Table';
import type { Column } from '../components/Table';
import { formatWhen } from '../lib/format';
import { describeProblem } from '../services/auth';
import { fetchDashboardSummary } from '../services/dashboard';
import type { DashboardSummary } from '../services/dashboard';

type RecentProject = DashboardSummary['projects']['recent'][number];

const RECENT_PROJECT_COLUMNS: Column<RecentProject>[] = [
  {
    key: 'name',
    header: 'Project',
    monumental: true,
    render: (project) => (
      <>
        <Link to="/projects" className={styles.rowLink}>
          {project.name}
        </Link>
        {project.description ? <p className={styles.rowNote}>{project.description}</p> : null}
      </>
    ),
  },
  {
    key: 'updated_at',
    header: 'Updated',
    technical: true,
    render: (project) => (
      <time dateTime={project.updated_at} className={styles.timestamp}>
        {formatWhen(project.updated_at)}
      </time>
    ),
  },
];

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
      <main className={styles.page}>
        <div className={styles.pageHead}>
          <h1 className={styles.title}>Dashboard</h1>
        </div>
        {/* Reserves the height the panels will occupy rather than announcing a sentence
            that is replaced a moment later. `Skeleton` announces once for the region. */}
        <Skeleton lines={6} label="Loading your workspace" />
      </main>
    );
  }

  if (error !== null || summary === null) {
    return (
      <main className={styles.page}>
        <div className={styles.pageHead}>
          <h1 className={styles.title}>Dashboard</h1>
        </div>
        {/* No `title`: the fallback copy *is* the title sentence, and a Notice carrying
            both would say it twice whenever the server gave no detail of its own. */}
        <Notice tone="error" alert>
          {error ?? 'We could not load your workspace.'}
        </Notice>
      </main>
    );
  }

  const { projects } = summary;

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Dashboard</h1>
      </div>

      <section aria-labelledby="projects-panel-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="projects-panel-heading" className={styles.panelTitle}>
            Projects
          </h2>
        </div>

        {projects.total === 0 ? (
          <FirstRunEmptyState
            title="No projects yet"
            message="A project groups the work for one engagement. Create your first to get started."
            action={<Link to="/projects">Create a project</Link>}
          />
        ) : (
          <div className={styles.panelBody}>
            <dl className={styles.counts}>
              <div className={styles.count}>
                <dt className={styles.countLabel}>Total</dt>
                <dd className={styles.countValue} data-testid="projects-total">
                  {projects.total}
                </dd>
              </div>
              <div className={styles.count}>
                <dt className={styles.countLabel}>Active</dt>
                <dd className={styles.countValue} data-testid="projects-active">
                  {projects.active}
                </dd>
              </div>
              <div className={styles.count}>
                <dt className={styles.countLabel}>Archived</dt>
                <dd className={styles.countValue} data-testid="projects-archived">
                  {projects.archived}
                </dd>
              </div>
            </dl>

            <h3 className={styles.groupTitle}>Recently updated</h3>
            <Table
              caption="Recently updated projects"
              columns={RECENT_PROJECT_COLUMNS}
              rows={projects.recent}
              rowKey={(project) => project.id}
            />
          </div>
        )}
      </section>

      {/* Reserved for Specs 004 and 006. No zeros — see components/EmptyState.tsx. */}
      <UnavailableCapability label="Scans" />
      <UnavailableCapability label="Findings" />
    </main>
  );
}
