/**
 * Spec 004 T047 — `ScanState`, per `contracts/component-states.md` §1.
 *
 * Status is never told by colour alone, so each assertion here is about the word, the glyph's
 * silhouette, or the live region — never about a colour.
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ScanState } from '../src/components/ScanState';
import { scanStates } from '../src/lib/scanReasons';

const WORDS = {
  queued: 'Queued',
  running: 'Running',
  cancelling: 'Cancelling',
  succeeded: 'Succeeded',
  failed: 'Failed',
  blocked: 'Blocked',
  cancelled: 'Cancelled',
} as const;

function glyphOf(container: HTMLElement): string {
  return container.querySelector('svg')?.innerHTML ?? '';
}

describe('ScanState', () => {
  it.each(scanStates)('renders %s with its word', (state) => {
    const { container } = render(<ScanState state={state} />);
    expect(screen.getByText(WORDS[state])).toBeInTheDocument();
    expect(container.querySelector(`[data-scan-state="${state}"]`)).not.toBeNull();
    expect(glyphOf(container)).not.toBe('');
  });

  it('draws Blocked and Failed with different silhouettes, not only different colours', () => {
    const blocked = render(<ScanState state="blocked" />).container;
    const failed = render(<ScanState state="failed" />).container;
    expect(glyphOf(blocked)).not.toBe(glyphOf(failed));
  });

  it('gives every terminal state a distinct glyph', () => {
    const glyphs = (['succeeded', 'failed', 'blocked', 'cancelled'] as const).map((state) =>
      glyphOf(render(<ScanState state={state} />).container),
    );
    expect(new Set(glyphs).size).toBe(4);
  });

  it('says the reason in a sentence, never as a code', () => {
    render(
      <ScanState
        state="blocked"
        reason="target_no_longer_eligible"
        eligibilityReason="grant_revoked"
      />,
    );
    expect(screen.getByText(/no longer authorized/)).toBeInTheDocument();
    expect(screen.getByText(/grant was revoked/)).toBeInTheDocument();
    expect(screen.queryByText(/target_no_longer_eligible|grant_revoked/)).toBeNull();
  });

  it('puts a live state in a polite region and turns it off once terminal', () => {
    const { container, rerender } = render(<ScanState state="running" />);
    expect(container.querySelector('[aria-live="polite"]')).not.toBeNull();
    rerender(<ScanState state="succeeded" />);
    expect(container.querySelector('[aria-live="polite"]')).toBeNull();
    expect(container.querySelector('[aria-live="off"]')).not.toBeNull();
  });

  it('announces a terminal change once, and only when it watched it happen', () => {
    const { rerender } = render(<ScanState state="queued" />);
    expect(screen.getByRole('status')).toHaveTextContent('');
    rerender(<ScanState state="running" />);
    expect(screen.getByRole('status')).toHaveTextContent('');
    rerender(<ScanState state="succeeded" />);
    expect(screen.getByRole('status')).toHaveTextContent('Scan succeeded');
    // A poll re-rendering the same terminal state changes nothing.
    rerender(<ScanState state="succeeded" />);
    expect(screen.getByRole('status')).toHaveTextContent('Scan succeeded');
  });

  it('announces nothing for a scan that was already finished when the page opened', () => {
    render(<ScanState state="failed" reason="unresolvable" />);
    expect(screen.getByRole('status')).toHaveTextContent('');
  });

  it('has a compact form for the timeline, with no region and no sentence', () => {
    const { container } = render(<ScanState state="blocked" reason="denied_by_denylist" compact />);
    expect(screen.getByText('Blocked')).toBeInTheDocument();
    expect(container.querySelector('[aria-live]')).toBeNull();
    expect(screen.queryByText(/reserved address space/)).toBeNull();
  });
});
