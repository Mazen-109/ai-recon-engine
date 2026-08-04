/**
 * T021 — a smoke test for the dev-only styleguide.
 *
 * The page is excluded from coverage on purpose: `routes.tsx` mounts it behind
 * `import.meta.env.DEV`, Rollup drops it from a production build, and measuring a review
 * surface no user can reach would buy a number rather than a guarantee.
 *
 * "Excluded from coverage" is not the same as "unverified", though, and the difference
 * matters here more than usual: this page is the **Phase C gate**. It is where every
 * pattern's state matrix is reviewed and where the accent hue is chosen from rendered
 * evidence (R11). A styleguide that throws on mount does not fail loudly — it fails at
 * exactly the moment someone sits down to make a decision with it, and the decision gets
 * made from a document instead, which is the failure the gate exists to prevent.
 *
 * So this asserts the one thing that would silently disable the gate: it mounts, it renders
 * every section, and it leaves the document's appearance and density attributes as it found
 * them. Nothing here checks appearance — jsdom implements no layout or paint, and a test
 * that read a computed colour would be measuring nothing.
 */

import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { Styleguide } from '../src/pages/styleguide/Styleguide';

afterEach(() => {
  delete document.documentElement.dataset['appearance'];
  delete document.documentElement.dataset['density'];
});

describe('the styleguide', () => {
  it('mounts and renders every section the Phase C review walks through', () => {
    render(<Styleguide />);

    for (const heading of [
      'Accent candidates — the R11 decision, closed',
      'The token layer',
      'Type',
      'Wordmark',
      'Button',
      'Form field',
      'Status',
      'Notice',
      'Tabs',
      'Filter',
      'Readout strip',
      'Table, and the specimen card',
      'Skeleton',
    ]) {
      expect(screen.getByRole('heading', { name: heading, level: 2 })).toBeInTheDocument();
    }
  });

  it('labels every FR-009 blueprint as design-only in its accessible name', () => {
    // The badge is the load-bearing part of these four sections. Each describes a screen that
    // does not exist, on a product that has run zero scans — a targets or findings drawing
    // that lost its label reads as a capability the product has, which is the specific claim
    // `design/design-brief.md` §2 forbids the interface from making.
    //
    // The *accessible name* is asserted rather than the badge element, because that is the
    // form of the label that reaches a screen-reader user. A visual-only badge would leave
    // them being read a screen with no indication it is imaginary.
    render(<Styleguide />);

    for (const title of ['Targets', 'Scan history and detail', 'Findings', 'Reports']) {
      expect(
        screen.getByRole('region', { name: `Design-only · not built ${title}` }),
      ).toBeInTheDocument();
    }
  });

  it('renders each accent candidate as a real primary action, not a swatch', () => {
    // The R11 decision was made from components on the real grounds at the real scales. The
    // rejected candidates stay rendered so the choice keeps its alternatives; if these ever
    // became inert colour chips the record would still look complete and would no longer be
    // evidence.
    render(<Styleguide />);

    expect(screen.getAllByRole('button', { name: 'Create project' }).length).toBeGreaterThanOrEqual(
      4,
    );
  });

  it('restores the root attributes it borrowed when it unmounts', () => {
    // The page drives `data-appearance` and `data-density` directly so a reviewer can switch
    // between the four combinations. Leaving either behind would hand the next route a
    // preference nobody chose — T037 is what owns these for real.
    document.documentElement.dataset['appearance'] = 'light';
    document.documentElement.dataset['density'] = 'compact';

    const { unmount } = render(<Styleguide />);
    expect(document.documentElement.dataset['appearance']).toBe('dark');

    unmount();

    expect(document.documentElement.dataset['appearance']).toBe('light');
    expect(document.documentElement.dataset['density']).toBe('compact');
  });

  it('removes the attributes entirely when there were none to restore', () => {
    const { unmount } = render(<Styleguide />);
    unmount();

    expect(document.documentElement.dataset['appearance']).toBeUndefined();
    expect(document.documentElement.dataset['density']).toBeUndefined();
  });
});
