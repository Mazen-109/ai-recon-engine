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

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { Styleguide } from '../src/pages/styleguide/Styleguide';

afterEach(() => {
  delete document.documentElement.dataset['appearance'];
  delete document.documentElement.dataset['density'];
});

describe('the styleguide', () => {
  it('mounts and renders every section the Phase C review walks through', () => {
    render(<Styleguide />);

    // D5, ruled 2026-10-22: the page is named for what it is, not for the reversed direction.
    expect(screen.getByRole('heading', { level: 1, name: 'Styleguide' })).toBeInTheDocument();

    for (const heading of [
      'Accent candidates — the R11 decision, reopened',
      'The token layer',
      'Type',
      'Wordmark',
      'Account menu',
      'Button',
      'Form field',
      'Status',
      'Notice',
      'Tabs',
      'Filter',
      'Readout strip',
      'Table, and the specimen card',
      // T050 — the two patterns Spec 002's handoff deferred. They are on this page *before*
      // any screen consumes them, which is the ordering the Spec 003 contract requires and
      // the reason `Choice` had to be extracted after three hand-rolled copies.
      'Sortable column',
      'Pager — the large collection',
      'Skeleton',
      // Spec 004 T047, T048 — on this page before the scan screens consume them.
      'Scan status',
      'Scan timeline',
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

  it('renders the accent that actually ships, marked as the chosen one', () => {
    // The gap this closes: between 2026-08-04 and 2026-08-05 this section marked deep indigo
    // as chosen while `tokens.css` shipped blue, and every test above stayed green. A
    // candidate list that omits the shipped value is worse than no candidate list — it is a
    // record that reads as complete and disagrees with the product.
    //
    // Asserted against `tokens.css` rather than against a literal, so the day the accent
    // changes again this fails until the section is updated to match.
    // `resolve(dirname(fileURLToPath(...)))`, not `new URL(...)` — jsdom's `URL` resolves a
    // relative reference against the *document* base and yields an http: URL. Same reason
    // `contrast.test.ts` reads the file this way.
    const tokens = readFileSync(
      resolve(dirname(fileURLToPath(import.meta.url)), '../src/styles/tokens.css'),
      'utf8',
    );
    const shipped =
      /:root\[data-appearance='dark'\][^}]*?--action-primary:\s*(#[0-9a-f]{6})/is.exec(tokens);
    expect(shipped).not.toBeNull();

    render(<Styleguide />);

    const chosen = screen.getByRole('heading', { name: /— chosen$/, level: 3 });
    const candidate = chosen.closest('article');
    expect(candidate).not.toBeNull();
    expect(
      within(candidate as HTMLElement).getByText((shipped as RegExpExecArray)[1] as string),
    ).toBeInTheDocument();

    // Exactly one. Two chosen accents is the same defect wearing a different shape.
    expect(screen.getAllByRole('heading', { name: /— chosen$/, level: 3 })).toHaveLength(1);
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
