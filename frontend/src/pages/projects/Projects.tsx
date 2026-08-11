/**
 * T096 — project list, create, rename, archive, restore, delete (US2). Restyled at T032.
 *
 * A single page rather than a list plus a detail route: in Spec 001 a project holds
 * nothing but a name, a description, and a lifecycle state, so a detail view would be an
 * empty page with two fields on it. Targets arrive in Spec 003 and are what will justify
 * splitting this up.
 *
 * The name field shows a live character count against the 64-character limit and
 * disables submit past it, because a rejection that only arrives after a round trip for
 * a rule the client already knows is avoidable friction.
 *
 * ## The status filter stays a radio group
 *
 * `Filter` (T017) exists and is deliberately not used here. Its facets are
 * `<button aria-pressed>` toggles — right for *independent* facets, wrong for these three,
 * which are mutually exclusive: a user may show active **or** archived **or** all, never
 * two at once. A radio group says that in the platform's own vocabulary, and
 * `projects.test.tsx` finds them with `getByRole('radio', { name: 'archived' })`, which is
 * the assertion that would have caught the substitution.
 *
 * ## `data-status` survives on the row
 *
 * The collection was a `<ul>` whose `<li>` carried `data-status`. `Table` grew `rowData` at
 * T032–T034 so that hook and its two peers on the sessions screen survived the adoption
 * rather than being quietly dropped — the visible status is now a `StatusPill` whose label
 * a rewording will move, and the attribute is what stays put.
 *
 * ## Rename stays a form on the page, not a second dialog
 *
 * `ConfirmDelete` is a `role="dialog"` because deletion is unrecoverable and the user must
 * be stopped. A rename is neither, and giving it the same modal treatment would spend the
 * interface's one interruption on the one action here that does not need it.
 */

import { useCallback, useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { Button } from '../../components/Button';
import { ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { ConfirmDelete } from '../../components/ConfirmDelete';
import { Field } from '../../components/Field';
import { Notice } from '../../components/Notice';
import { StatusPill } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import { AddTarget } from '../targets/AddTarget';
import styles from '../workspace.module.css';
import { describeProblem, problemCode } from '../../services/auth';
import type { Target } from '../../services/targets';
import {
  PROJECT_NAME_MAX,
  archiveProject,
  createProject,
  deleteProject,
  listProjects,
  restoreProject,
  updateProject,
} from '../../services/projects';
import type { Project, ProjectStatusFilter } from '../../services/projects';

/**
 * Lowercase on purpose. These are lifecycle values, and `workspace.module.css` capitalizes
 * them for display — which keeps the accessible name lowercase, so
 * `getByRole('radio', { name: 'archived' })` in `projects.test.tsx` keeps matching. Writing
 * "Archived" here would have looked identical on screen and broken the assertion that exists
 * to catch this control being replaced with something that is not a radio.
 */
const STATUS_FILTERS: ChoiceOption<ProjectStatusFilter>[] = [
  { value: 'active', label: 'active' },
  { value: 'archived', label: 'archived' },
  { value: 'all', label: 'all' },
];

/**
 * The session list's columns (T042).
 *
 * **Eligibility is a column, not a detail-view field.** FR-046's whole point is that a
 * target can look complete and authorize nothing, and the spec asks the list to say so
 * without the user opening a row. `unavailable` is the wrong tone for it — that means "the
 * capability does not exist" — so a target with no basis is `warning`: something is missing
 * and the user can fix it.
 */
const targetColumns: Column<Target>[] = [
  {
    key: 'value',
    header: 'Target',
    monumental: true,
    render: (target) => (
      <>
        {target.value}
        <p className={styles.rowNote}>{target.kind}</p>
      </>
    ),
  },
  {
    key: 'scan_eligible',
    header: 'Scan eligibility',
    render: (target) =>
      target.scan_eligible ? (
        <StatusPill tone="verified" label="Scannable" />
      ) : (
        <StatusPill tone="warning" label="No authorization basis" />
      ),
  },
  {
    key: 'labels',
    header: 'Labels',
    technical: true,
    render: (target) => (target.labels.length > 0 ? target.labels.join(', ') : '—'),
  },
];

export function ProjectsPage(): JSX.Element {
  const [projects, setProjects] = useState<Project[]>([]);
  const [filter, setFilter] = useState<ProjectStatusFilter>('active');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newName, setNewName] = useState('');
  const [newDescription, setNewDescription] = useState('');
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [renaming, setRenaming] = useState<Project | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);

  const [deleting, setDeleting] = useState<Project | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const [addingTargetsTo, setAddingTargetsTo] = useState<Project | null>(null);
  const [addedTargets, setAddedTargets] = useState<Target[]>([]);

  const refresh = useCallback(async (status: ProjectStatusFilter) => {
    setLoading(true);
    setError(null);
    try {
      const page = await listProjects({ status });
      setProjects(page.items);
    } catch (err) {
      setError(describeProblem(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh(filter);
  }, [filter, refresh]);

  const trimmedNew = newName.trim();
  const canCreate = trimmedNew.length > 0 && trimmedNew.length <= PROJECT_NAME_MAX && !creating;

  async function onCreate(event: FormEvent): Promise<void> {
    event.preventDefault();
    setCreating(true);
    setCreateError(null);
    try {
      await createProject({
        name: trimmedNew,
        description: newDescription.trim() || null,
      });
      setNewName('');
      setNewDescription('');
      await refresh(filter);
    } catch (err) {
      setCreateError(
        problemCode(err) === 'conflict'
          ? 'You already have a project with that name.'
          : describeProblem(err),
      );
    } finally {
      setCreating(false);
    }
  }

  async function onRename(event: FormEvent): Promise<void> {
    event.preventDefault();
    if (!renaming) return;
    setRenameError(null);
    try {
      await updateProject(renaming.id, { name: renameValue.trim() });
      setRenaming(null);
      await refresh(filter);
    } catch (err) {
      setRenameError(
        problemCode(err) === 'conflict'
          ? 'Another project already uses that name.'
          : describeProblem(err),
      );
    }
  }

  async function onArchiveToggle(project: Project): Promise<void> {
    setError(null);
    try {
      if (project.status === 'archived') {
        await restoreProject(project.id);
      } else {
        await archiveProject(project.id);
      }
      await refresh(filter);
    } catch (err) {
      // Restoring can conflict: archiving freed the name and something else took it.
      setError(
        problemCode(err) === 'conflict'
          ? 'Another active project now uses that name. Rename it, then restore this one.'
          : describeProblem(err),
      );
    }
  }

  async function onDelete(typedName: string): Promise<void> {
    if (!deleting) return;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await deleteProject(deleting.id, typedName);
      setDeleting(null);
      await refresh(filter);
    } catch (err) {
      setDeleteError(describeProblem(err));
    } finally {
      setDeleteBusy(false);
    }
  }

  const columns: Column<Project>[] = [
    {
      key: 'name',
      header: 'Project',
      monumental: true,
      render: (project) => (
        <>
          {project.name}
          {project.description !== null && (
            <p className={styles.rowNote}>{project.description}</p>
          )}
        </>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      render: (project) =>
        project.status === 'archived' ? (
          <StatusPill tone="neutral" label="Archived" />
        ) : (
          <StatusPill tone="verified" label="Active" />
        ),
    },
    {
      key: 'updated_at',
      header: 'Updated',
      technical: true,
      render: (project) => (
        <time dateTime={project.updated_at} className={styles.timestamp}>
          {new Date(project.updated_at).toLocaleString()}
        </time>
      ),
    },
    {
      key: 'actions',
      header: 'Actions',
      render: (project) => (
        <div className={styles.rowActions}>
          <Button
            onClick={() => {
              setAddingTargetsTo(project);
              // Cleared per project: the list below is what *this* project gained in this
              // session, and carrying rows across would attribute one project's targets to
              // another.
              setAddedTargets([]);
            }}
          >
            Add target
          </Button>
          <Button
            onClick={() => {
              setRenaming(project);
              setRenameValue(project.name);
              setRenameError(null);
            }}
          >
            Rename
          </Button>
          <Button onClick={() => void onArchiveToggle(project)}>
            {project.status === 'archived' ? 'Restore' : 'Archive'}
          </Button>
          {/* Destructive, and it says so before the dialog opens. The dialog is where the
              typed-name gate lives; this is where the consequence is first named. */}
          <Button
            variant="destructive"
            onClick={() => {
              setDeleting(project);
              setDeleteError(null);
            }}
          >
            Delete
          </Button>
        </div>
      ),
    },
  ];

  return (
    <main className={styles.page}>
      <div className={styles.pageHead}>
        <h1 className={styles.title}>Projects</h1>
      </div>

      <section aria-labelledby="create-project-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="create-project-heading" className={styles.panelTitle}>
            Create a project
          </h2>
        </div>

        <form onSubmit={(e) => void onCreate(e)} className={styles.stack}>
          <div className={styles.fieldRow}>
            <Field
              id="project-name"
              label="Name"
              value={newName}
              onChange={(e) => { setNewName(e.target.value); }}
              maxLength={PROJECT_NAME_MAX + 20}
              required
              /* The count is the field's own hint, so `Field` generates the description
                 wiring that was written by hand as `aria-describedby="project-name-count"`.
                 The id is gone with the hand-written attribute; nothing else referenced it.
                 `aria-live` stays on the element that changes, so the announcement is the
                 count and not the whole hint region. */
              hint={
                <span aria-live="polite">
                  {trimmedNew.length} / {PROJECT_NAME_MAX}
                  {trimmedNew.length > PROJECT_NAME_MAX ? ' — too long' : ''}
                </span>
              }
            />

            <div className={styles.textField}>
              <label className={styles.textLabel} htmlFor="project-description">
                Description (optional)
              </label>
              <textarea
                id="project-description"
                className={styles.textarea}
                value={newDescription}
                onChange={(e) => { setNewDescription(e.target.value); }}
                maxLength={2000}
              />
            </div>
          </div>

          {createError !== null && (
            <Notice tone="error" alert>
              {createError}
            </Notice>
          )}

          <div className={styles.actions}>
            <Button type="submit" variant="primary" disabled={!canCreate}>
              {creating ? 'Creating…' : 'Create project'}
            </Button>
          </div>
        </form>
      </section>

      <section aria-labelledby="project-list-heading" className={styles.panel}>
        <div className={styles.panelHead}>
          <h2 id="project-list-heading" className={styles.panelTitle}>
            Your projects
          </h2>

          <ChoiceGroup
            id="project-filter"
            legend="Show"
            name="status"
            className={styles.filter}
            options={STATUS_FILTERS}
            value={filter}
            onChange={setFilter}
          />
        </div>

        {error !== null && (
          <Notice tone="error" alert>
            {error}
          </Notice>
        )}

        <Table
          caption="Your projects, with their status and last change"
          columns={columns}
          rows={projects}
          rowKey={(project) => project.id}
          rowData={(project) => ({ status: project.status })}
          loading={loading}
          empty={
            <p className={styles.prose}>
              {filter === 'archived'
                ? 'No archived projects.'
                : 'No projects yet. Create one above to get started.'}
            </p>
          }
        />
      </section>

      {addingTargetsTo !== null && (
        <>
          <AddTarget
            projectId={addingTargetsTo.id}
            projectName={addingTargetsTo.name}
            onCreated={(target) => {
              setAddedTargets((previous) => [target, ...previous]);
            }}
          />

          <section aria-labelledby="added-targets-heading" className={styles.panel}>
            <div className={styles.panelHead}>
              <h2 id="added-targets-heading" className={styles.panelTitle}>
                Targets added just now
              </h2>
              <Button
                onClick={() => {
                  setAddingTargetsTo(null);
                  setAddedTargets([]);
                }}
              >
                Done
              </Button>
            </div>

            {/* **This is not the project's target list, and it does not pretend to be.**
                The list endpoint arrives in US2; until then the only targets this screen
                can know about are the ones it just created. An empty state reading "no
                targets" would be a claim about the project that this page has no way to
                check — the same failure the dashboard's `unavailable` panels exist to
                avoid, where a zero reads as "nothing found" rather than "not built". */}
            <p className={styles.prose}>
              Only what you added in this session. The full list of this project&rsquo;s
              targets is not available on this screen yet.
            </p>

            <Table
              caption="Targets added during this session, with their scan eligibility"
              columns={targetColumns}
              rows={addedTargets}
              rowKey={(target) => target.id}
              rowData={(target) => ({ status: target.status })}
              empty={<p className={styles.prose}>Nothing added yet.</p>}
            />
          </section>
        </>
      )}

      {renaming !== null && (
        <section aria-labelledby="rename-heading" className={styles.panel}>
          <div className={styles.panelHead}>
            <h2 id="rename-heading" className={styles.panelTitle}>
              Rename {renaming.name}
            </h2>
          </div>

          <form onSubmit={(e) => void onRename(e)} className={styles.stack}>
            <Field
              id="rename-input"
              label="New name"
              value={renameValue}
              onChange={(e) => { setRenameValue(e.target.value); }}
              required
            />
            {renameError !== null && (
              <Notice tone="error" alert>
                {renameError}
              </Notice>
            )}
            {/* Cancel first in the DOM, matching `ConfirmDelete`: Tab from the field
                reaches the way out before the way on. */}
            <div className={styles.actions}>
              <Button onClick={() => { setRenaming(null); }}>Cancel</Button>
              <Button
                type="submit"
                variant="primary"
                disabled={
                  renameValue.trim().length === 0 || renameValue.trim().length > PROJECT_NAME_MAX
                }
              >
                Save
              </Button>
            </div>
          </form>
        </section>
      )}

      {deleting !== null && (
        <ConfirmDelete
          projectName={deleting.name}
          busy={deleteBusy}
          error={deleteError}
          onConfirm={(typed) => void onDelete(typed)}
          onCancel={() => { setDeleting(null); }}
        />
      )}
    </main>
  );
}
