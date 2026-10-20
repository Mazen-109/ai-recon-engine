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
import { ScanHistory } from '../scans/ScanHistory';
import { AddTarget } from '../targets/AddTarget';
import { TargetDetailPanel } from '../targets/TargetDetail';
import { VerifyTargetPanel } from '../targets/VerifyTarget';
import { TargetList } from '../targets/TargetList';
import styles from '../workspace.module.css';
import { describeProblem, problemCode } from '../../services/auth';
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
  // Bumped on every create so `TargetList` re-reads its first page. US1 kept the created
  // rows in state instead, because there was no endpoint to ask; there is now, and holding
  // a second copy of rows the server can answer for is how the two get to disagree.
  const [targetsChanged, setTargetsChanged] = useState(0);
  const [openTargetId, setOpenTargetId] = useState<string | null>(null);
  // Value as well as id: the verification panel names the domain being proven in its
  // heading, and re-fetching the target to learn a string the caller already had would
  // leave the heading empty for a round trip.
  const [verifyingTarget, setVerifyingTarget] = useState<{ id: string; value: string } | null>(
    null,
  );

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
              // Cleared per project: an open detail panel belongs to the project it was
              // opened from, and carrying it across would show one project's target under
              // another's heading.
              setOpenTargetId(null);
              setVerifyingTarget(null);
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
            onCreated={() => {
              setTargetsChanged((count) => count + 1);
            }}
          />

          {verifyingTarget !== null ? (
            <VerifyTargetPanel
              projectId={addingTargetsTo.id}
              targetId={verifyingTarget.id}
              targetValue={verifyingTarget.value}
              onClose={() => {
                setVerifyingTarget(null);
              }}
              onVerified={() => {
                // The detail panel and the list both read a status this just changed, and
                // neither polls. Bumping the same token an added target bumps re-reads
                // both, rather than leaving a verified target rendered as unverified until
                // something else happens to refresh.
                setTargetsChanged((count) => count + 1);
              }}
            />
          ) : null}

          {openTargetId !== null ? (
            <TargetDetailPanel
              key={`${openTargetId}:${String(targetsChanged)}`}
              projectId={addingTargetsTo.id}
              targetId={openTargetId}
              onClose={() => {
                setOpenTargetId(null);
              }}
              onVerify={(target) => {
                setVerifyingTarget({ id: target.id, value: target.value });
              }}
              onBasisChanged={() => {
                // Attaching or detaching a grant changes the status, the basis and the
                // eligibility the list is rendering, and the list does not poll. The panel
                // has already re-read itself from the server, so this only refreshes the
                // rows behind it.
                setTargetsChanged((count) => count + 1);
              }}
            />
          ) : null}

          <TargetList
            projectId={addingTargetsTo.id}
            projectName={addingTargetsTo.name}
            refreshToken={targetsChanged}
            onOpen={(target) => {
              setOpenTargetId(target.id);
            }}
          />

          {/* Spec 004 T078, US5 AS2 — every target's scans, including retired targets'. */}
          <ScanHistory
            scope={{ kind: 'project', projectId: addingTargetsTo.id }}
            heading={`Scans in ${addingTargetsTo.name}`}
            filterParam="project_scans"
            refreshToken={targetsChanged}
          />

          <div className={styles.actions}>
            <Button
              onClick={() => {
                setAddingTargetsTo(null);
                setOpenTargetId(null);
              }}
            >
              Done with targets
            </Button>
          </div>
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
          subject={deleting.name}
          noun="project"
          reversibleAlternative="archive"
          busy={deleteBusy}
          error={deleteError}
          onConfirm={(typed) => void onDelete(typed)}
          onCancel={() => { setDeleting(null); }}
        />
      )}
    </main>
  );
}
