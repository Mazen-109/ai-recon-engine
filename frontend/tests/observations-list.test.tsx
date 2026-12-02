/**
 * Spec 006 T032 — the observations panel (US1 read side).
 *
 * Presentational, so these assert what each state renders: loading, error, empty, and a row
 * that carries its provenance (the producing tool and the authorization basis).
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ObservationsList } from '../src/pages/scans/ObservationsList';
import { summarize } from '../src/services/observations';
import type { Observation } from '../src/services/observations';

const SCAN_ID = '33333333-3333-3333-3333-333333333333';

function observation(overrides: Partial<Observation> = {}): Observation {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    scan_id: SCAN_ID,
    target_id: '22222222-2222-2222-2222-222222222222',
    kind: 'open_port',
    tool: 'nmap',
    basis: 'ownership',
    basis_grant_id: null,
    evidence_blob_id: null,
    data: { port: 443, service: 'https' },
    created_at: '2026-12-01T10:00:00Z',
    ...overrides,
  };
}

describe('ObservationsList', () => {
  it('shows a loading line while the rows are null', () => {
    render(<ObservationsList observations={null} error={null} />);
    expect(screen.getByText(/loading observations/i)).toBeInTheDocument();
  });

  it('shows the error in place of the list', () => {
    render(<ObservationsList observations={null} error="The observations could not be loaded." />);
    expect(screen.getByText('The observations could not be loaded.')).toBeInTheDocument();
  });

  it('shows an empty-state line when there are none', () => {
    render(<ObservationsList observations={[]} error={null} />);
    expect(screen.getByText(/none yet/i)).toBeInTheDocument();
  });

  it('renders a row with its kind, tool, and basis', () => {
    render(<ObservationsList observations={[observation()]} error={null} />);
    expect(screen.getByText('Open port')).toBeInTheDocument();
    expect(screen.getByText(/nmap · Ownership/)).toBeInTheDocument();
    expect(screen.getByText(/port: 443/)).toBeInTheDocument();
  });

  it('labels a grant-based observation as Grant', () => {
    render(<ObservationsList observations={[observation({ basis: 'grant' })]} error={null} />);
    expect(screen.getByText(/nmap · Grant/)).toBeInTheDocument();
  });
});

describe('summarize', () => {
  it('joins the first fields of data', () => {
    expect(summarize(observation())).toBe('port: 443 · service: https');
  });

  it('falls back to the kind when data is empty', () => {
    expect(summarize(observation({ data: {} }))).toBe('Open port');
  });

  it('skips null-valued fields', () => {
    expect(summarize(observation({ data: { host: null, name: 'web' } }))).toBe('name: web');
  });

  it('caps the summary at three fields', () => {
    const summary = summarize(observation({ data: { a: 1, b: 2, c: 3, d: 4 } }));
    expect(summary).toBe('a: 1 · b: 2 · c: 3');
  });
});
