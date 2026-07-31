/**
 * Project API layer coverage (US2).
 *
 * These functions are thin, but they are where the response is *validated*. A schema that
 * silently accepts a malformed payload would let a backend change surface as a blank field
 * three components deeper, so the parse failures matter as much as the happy paths.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';

import * as apiModule from '../src/services/api';
import {
  PROJECT_NAME_MAX,
  archiveProject,
  createProject,
  deleteProject,
  listProjects,
  projectNameSchema,
  restoreProject,
  updateProject,
} from '../src/services/projects';

vi.mock('../src/services/api', async () => {
  const actual = await vi.importActual<typeof apiModule>('../src/services/api');
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
  };
});

type MockedApi = {
  get: ReturnType<typeof vi.fn>;
  post: ReturnType<typeof vi.fn>;
  patch: ReturnType<typeof vi.fn>;
  delete: ReturnType<typeof vi.fn>;
};

const api = (apiModule as unknown as { api: MockedApi }).api;

const PROJECT = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Acme Corp',
  description: null,
  status: 'active' as const,
  archived_at: null,
  created_at: '2026-07-30T10:00:00Z',
  updated_at: '2026-07-30T10:00:00Z',
};

beforeEach(() => vi.clearAllMocks());

describe('name validation mirrors the server', () => {
  it('trims before measuring', () => {
    const padded = `  ${'a'.repeat(PROJECT_NAME_MAX)}  `;
    expect(projectNameSchema.parse(padded)).toHaveLength(PROJECT_NAME_MAX);
  });

  it('rejects an over-long name', () => {
    expect(() => projectNameSchema.parse('a'.repeat(PROJECT_NAME_MAX + 1))).toThrow();
  });

  it('rejects a blank name', () => {
    expect(() => projectNameSchema.parse('   ')).toThrow();
  });

  it('accepts exactly the maximum', () => {
    expect(() => projectNameSchema.parse('a'.repeat(PROJECT_NAME_MAX))).not.toThrow();
  });
});

describe('listing', () => {
  it('requests active projects with no query string by default', async () => {
    api.get.mockResolvedValue({ items: [PROJECT], next_cursor: null });
    const page = await listProjects();
    expect(api.get).toHaveBeenCalledWith('/projects');
    expect(page.items).toHaveLength(1);
  });

  it('builds the query string from the options given', async () => {
    api.get.mockResolvedValue({ items: [], next_cursor: null });
    await listProjects({ status: 'archived', q: 'acme', cursor: 'abc' });
    expect(api.get).toHaveBeenCalledWith('/projects?status=archived&q=acme&cursor=abc');
  });

  it('carries the next cursor through', async () => {
    api.get.mockResolvedValue({ items: [PROJECT], next_cursor: 'next-page' });
    const page = await listProjects();
    expect(page.next_cursor).toBe('next-page');
  });

  it('rejects a malformed payload rather than passing it on', async () => {
    api.get.mockResolvedValue({ items: [{ id: 'not-a-uuid' }], next_cursor: null });
    await expect(listProjects()).rejects.toThrow();
  });

  it('rejects an unknown status value', async () => {
    api.get.mockResolvedValue({
      items: [{ ...PROJECT, status: 'deleted' }],
      next_cursor: null,
    });
    await expect(listProjects()).rejects.toThrow();
  });
});

describe('mutations', () => {
  it('creates', async () => {
    api.post.mockResolvedValue(PROJECT);
    const created = await createProject({ name: 'Acme Corp' });
    expect(api.post).toHaveBeenCalledWith('/projects', { name: 'Acme Corp' });
    expect(created.id).toBe(PROJECT.id);
  });

  it('updates', async () => {
    api.patch.mockResolvedValue({ ...PROJECT, name: 'Renamed' });
    const updated = await updateProject(PROJECT.id, { name: 'Renamed' });
    expect(api.patch).toHaveBeenCalledWith(`/projects/${PROJECT.id}`, { name: 'Renamed' });
    expect(updated.name).toBe('Renamed');
  });

  it('archives', async () => {
    api.post.mockResolvedValue({
      ...PROJECT,
      status: 'archived',
      archived_at: '2026-07-30T11:00:00Z',
    });
    const archived = await archiveProject(PROJECT.id);
    expect(api.post).toHaveBeenCalledWith(`/projects/${PROJECT.id}/archive`);
    expect(archived.status).toBe('archived');
  });

  it('restores', async () => {
    api.post.mockResolvedValue(PROJECT);
    const restored = await restoreProject(PROJECT.id);
    expect(api.post).toHaveBeenCalledWith(`/projects/${PROJECT.id}/restore`);
    expect(restored.status).toBe('active');
  });

  it('sends the confirmation name in the delete body, not the URL', async () => {
    api.delete.mockResolvedValue(undefined);
    await deleteProject(PROJECT.id, 'Acme Corp');
    expect(api.delete).toHaveBeenCalledWith(`/projects/${PROJECT.id}`, {
      confirm_name: 'Acme Corp',
    });
    // A name in the query string would land in access logs and browser history.
    const [path] = api.delete.mock.calls[0] as [string, unknown];
    expect(path).not.toContain('Acme');
  });

  it('propagates a conflict rather than swallowing it', async () => {
    api.post.mockRejectedValue({ error_code: 'conflict' });
    await expect(createProject({ name: 'Duplicate' })).rejects.toMatchObject({
      error_code: 'conflict',
    });
  });
});
