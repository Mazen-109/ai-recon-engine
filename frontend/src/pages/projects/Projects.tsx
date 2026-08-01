/**
 * T096 — project list, create, rename, archive, restore, delete (US2).
 *
 * A single page rather than a list plus a detail route: in Spec 001 a project holds
 * nothing but a name, a description, and a lifecycle state, so a detail view would be an
 * empty page with two fields on it. Targets arrive in Spec 003 and are what will justify
 * splitting this up.
 *
 * The name field shows a live character count against the 64-character limit and
 * disables submit past it, because a rejection that only arrives after a round trip for
 * a rule the client already knows is avoidable friction.
 */

import { useCallback, useEffect, useState } from 'react';
import type { FormEvent, JSX } from 'react';

import { ConfirmDelete } from '../../components/ConfirmDelete';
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

  return (
    <main>
      <h1>Projects</h1>

      <form onSubmit={(e) => void onCreate(e)}>
        <h2>Create a project</h2>
        <label htmlFor="project-name">Name</label>
        <input
          id="project-name"
          value={newName}
          onChange={(e) => { setNewName(e.target.value); }}
          maxLength={PROJECT_NAME_MAX + 20}
          aria-describedby="project-name-count"
          required
        />
        <p id="project-name-count" aria-live="polite">
          {trimmedNew.length} / {PROJECT_NAME_MAX}
          {trimmedNew.length > PROJECT_NAME_MAX ? ' — too long' : ''}
        </p>

        <label htmlFor="project-description">Description (optional)</label>
        <textarea
          id="project-description"
          value={newDescription}
          onChange={(e) => { setNewDescription(e.target.value); }}
          maxLength={2000}
        />

        {createError !== null && <p role="alert">{createError}</p>}

        <button type="submit" disabled={!canCreate}>
          {creating ? 'Creating…' : 'Create project'}
        </button>
      </form>

      <fieldset>
        <legend>Show</legend>
        {(['active', 'archived', 'all'] as const).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="status"
              value={value}
              checked={filter === value}
              onChange={() => { setFilter(value); }}
            />
            {value}
          </label>
        ))}
      </fieldset>

      {error !== null && <p role="alert">{error}</p>}

      {loading ? (
        <p>Loading projects…</p>
      ) : projects.length === 0 ? (
        <p>
          {filter === 'archived'
            ? 'No archived projects.'
            : 'No projects yet. Create one above to get started.'}
        </p>
      ) : (
        <ul>
          {projects.map((project) => (
            <li key={project.id} data-status={project.status}>
              <h3>{project.name}</h3>
              {project.description !== null && <p>{project.description}</p>}
              <p>
                <span>{project.status}</span> · updated{' '}
                {new Date(project.updated_at).toLocaleString()}
              </p>

              <button
                type="button"
                onClick={() => {
                  setRenaming(project);
                  setRenameValue(project.name);
                  setRenameError(null);
                }}
              >
                Rename
              </button>
              <button type="button" onClick={() => void onArchiveToggle(project)}>
                {project.status === 'archived' ? 'Restore' : 'Archive'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setDeleting(project);
                  setDeleteError(null);
                }}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}

      {renaming !== null && (
        <form onSubmit={(e) => void onRename(e)}>
          <h2>Rename {renaming.name}</h2>
          <label htmlFor="rename-input">New name</label>
          <input
            id="rename-input"
            value={renameValue}
            onChange={(e) => { setRenameValue(e.target.value); }}
            required
          />
          {renameError !== null && <p role="alert">{renameError}</p>}
          <button type="button" onClick={() => { setRenaming(null); }}>
            Cancel
          </button>
          <button
            type="submit"
            disabled={
              renameValue.trim().length === 0 || renameValue.trim().length > PROJECT_NAME_MAX
            }
          >
            Save
          </button>
        </form>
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
