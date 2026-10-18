/**
 * Spec 004 T048 — `ScanTimeline`, per `contracts/component-states.md` §2.
 */

import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { ScanTimeline } from '../src/components/ScanTimeline';
import type { ScanTransition } from '../src/services/scans';

const LIVE: ScanTransition[] = [
  { to_state: 'queued', occurred_at: '2026-10-18T09:00:00Z' },
  { from_state: 'queued', to_state: 'running', attempt: 1, occurred_at: '2026-10-18T09:00:01Z' },
];

const RETRIED: ScanTransition[] = [
  ...LIVE,
  {
    from_state: 'running',
    to_state: 'queued',
    reason: 'retry_scheduled',
    attempt: 1,
    occurred_at: '2026-10-18T09:00:03Z',
  },
  { from_state: 'queued', to_state: 'running', attempt: 2, occurred_at: '2026-10-18T09:00:08Z' },
  { from_state: 'running', to_state: 'succeeded', attempt: 2, occurred_at: '2026-10-18T09:00:09Z' },
];

describe('ScanTimeline', () => {
  it('is an ordered list, oldest first, one item per transition', () => {
    render(<ScanTimeline transitions={RETRIED} />);
    const items = within(screen.getByRole('list')).getAllByRole('listitem');
    expect(items).toHaveLength(5);
    expect(items[0]).toHaveTextContent('Queued');
    expect(items[4]).toHaveTextContent('Succeeded');
    expect(screen.getByRole('list').tagName).toBe('OL');
  });

  it('marks the last item as the current step while the scan is live', () => {
    render(<ScanTimeline transitions={LIVE} />);
    const items = screen.getAllByRole('listitem');
    expect(items.at(-1)).toHaveAttribute('aria-current', 'step');
    expect(items[0]).not.toHaveAttribute('aria-current');
  });

  it('draws nothing as pending once the scan has ended', () => {
    const { container } = render(<ScanTimeline transitions={RETRIED} />);
    expect(container.querySelector('[aria-current]')).toBeNull();
  });

  it('names the attempt on each Running item, and the reason as a sentence', () => {
    render(<ScanTimeline transitions={RETRIED} />);
    expect(screen.getByText('Attempt 1 of 4')).toBeInTheDocument();
    expect(screen.getByText('Attempt 2 of 4')).toBeInTheDocument();
    expect(screen.getByText(/another attempt is scheduled/)).toBeInTheDocument();
  });

  it('carries each time as a machine-readable datetime', () => {
    const { container } = render(<ScanTimeline transitions={LIVE} />);
    const times = [...container.querySelectorAll('time')].map((t) => t.getAttribute('dateTime'));
    expect(times).toEqual(['2026-10-18T09:00:00Z', '2026-10-18T09:00:01Z']);
  });

  it('links a retry to the scan it retried, and back', () => {
    render(
      <MemoryRouter>
        <ScanTimeline
          transitions={RETRIED}
          retryOfScanId="11111111-1111-1111-1111-111111111111"
          retriedByScanId="22222222-2222-2222-2222-222222222222"
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: 'an earlier scan' })).toHaveAttribute(
      'href',
      '/scans?id=11111111-1111-1111-1111-111111111111',
    );
    expect(screen.getByRole('link', { name: 'a new scan' })).toHaveAttribute(
      'href',
      '/scans?id=22222222-2222-2222-2222-222222222222',
    );
  });
});
