/**
 * T021 — the styleguide, at `/_styleguide` and **only in development**.
 *
 * `routes.tsx` mounts it behind `import.meta.env.DEV`, which Vite replaces with `false` at
 * build time, so the dynamic import is unreachable in production and the module is dropped
 * rather than merely unrouted. It changes no existing path, guard, or redirect.
 *
 * ## What it is for
 *
 * Two jobs, and the second is the reason it exists at all.
 *
 * 1. **Render every pattern in every state** `contracts/component-states.md` requires. A
 *    state that only exists behind `:hover` cannot be reviewed — you would have to hold a
 *    mouse button on each of forty controls to see them all — so each stylesheet pairs its
 *    real pseudo-class with a `[data-demo-state]` selector *in the same rule*. What is
 *    rendered below therefore cannot drift from what a user meets.
 * 2. **Decide the accent hue (R11).** The direction fixes the accent *strategy* — one
 *    saturated colour, carrying the primary action and the active state and nothing else,
 *    far enough from red that a destructive action is never mistaken for the primary one.
 *    The hue was deliberately left open, because choosing a hex in a document and then
 *    discovering it fails at 11px on the near-black ground is how the previous execution's
 *    palette was arrived at. The candidates below render as **real components on the real
 *    grounds** with their computed contrast printed beside them.
 *
 * ## Two honest limitations
 *
 * **The appearance × density matrix is rendered by switching, not side by side.** The token
 * layer is `:root`-scoped by contract, so a light panel cannot be nested inside a dark page
 * without a second copy of the palette living outside `tokens.css` — which is the one thing
 * that file exists to prevent. The controls at the top set the root attributes and the
 * whole page recomposes; reviewing all four combinations is four clicks.
 *
 * **Those controls are a stand-in.** The real instrument panel is T039, and it is a
 * different component with obligations this one does not carry (reachable from every
 * signed-in screen, focus must not move on change). This is a dev affordance, and it is
 * deliberately plain so nobody mistakes it for the shipped control.
 */

import { useEffect, useState } from 'react';
import type { CSSProperties, JSX, ReactNode } from 'react';

import { AccountMenu } from '../../components/AccountMenu';
import { Button } from '../../components/Button';
import { Choice, ChoiceGroup } from '../../components/Choice';
import type { ChoiceOption } from '../../components/Choice';
import { FirstRunEmptyState, UnavailableCapability } from '../../components/EmptyState';
import { Field } from '../../components/Field';
import { Filter } from '../../components/Filter';
import { Notice } from '../../components/Notice';
import { Pager } from '../../components/Pager';
import { Readout } from '../../components/Readout';
import { ScanState } from '../../components/ScanState';
import { ScanTimeline } from '../../components/ScanTimeline';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import type { StatusTone } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column, SortState } from '../../components/Table';
import { TabPanel, Tabs } from '../../components/Tabs';
import { ValueCard } from '../../components/ValueCard';
import { Wordmark } from '../../components/Wordmark';
import { cx } from '../../lib/ui';
import type { DemoState } from '../../lib/ui';
import styles from './Styleguide.module.css';

/* ------------------------------------------------------------------ *
 * Contrast, computed here rather than imported.
 *
 * `tests/contrast.test.ts` owns the same arithmetic and is the gate; this is a dev-only
 * page and importing from `tests/` into `src/` would put test code in the application
 * graph. Fifteen lines of WCAG 2.1 §1.4.3 is the cheaper duplication, and both would fail
 * loudly if they disagreed — the numbers printed here are checked against a token file the
 * test parses independently.
 * ------------------------------------------------------------------ */

function parseColour(value: string): [number, number, number] | null {
  const text = value.trim();

  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(text);
  if (hex !== null) {
    const digits = hex[1] ?? '';
    const full =
      digits.length === 3
        ? digits
            .split('')
            .map((d) => d + d)
            .join('')
        : digits;
    return [
      Number.parseInt(full.slice(0, 2), 16),
      Number.parseInt(full.slice(2, 4), 16),
      Number.parseInt(full.slice(4, 6), 16),
    ];
  }

  const rgb = /^rgba?\(([^)]+)\)$/i.exec(text);
  if (rgb !== null) {
    const parts = (rgb[1] ?? '').split(/[\s,/]+/).filter((p) => p !== '');
    const [r, g, b] = parts.map((p) => Number.parseFloat(p));
    if (r === undefined || g === undefined || b === undefined) return null;
    return [r, g, b];
  }

  return null;
}

function luminance(colour: string): number | null {
  const parsed = parseColour(colour);
  if (parsed === null) return null;

  const [r, g, b] = parsed.map((channel) => {
    const scaled = channel / 255;
    return scaled <= 0.03928 ? scaled / 12.92 : ((scaled + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];

  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(foreground: string, background: string): number | null {
  const a = luminance(foreground);
  const b = luminance(background);
  if (a === null || b === null) return null;
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

function hue(colour: string): number | null {
  const parsed = parseColour(colour);
  if (parsed === null) return null;

  const [r, g, b] = parsed.map((channel) => channel / 255) as [number, number, number];
  const max = Math.max(r, g, b);
  const chroma = max - Math.min(r, g, b);
  if (chroma === 0) return null; // A grey has no hue to be far from.

  const sextant =
    max === r ? (g - b) / chroma : max === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
  return (sextant * 60 + 360) % 360;
}

/**
 * The shorter way round the hue circle, in degrees. 0 is the same hue, 180 is opposite.
 *
 * **Why this is not a contrast ratio.** Until 2026-08-05 the "further from red" measure below
 * printed `ratio(accent, destructive)`, which is a *luminance* comparison — it answers "is one
 * of these lighter than the other", and two colours can sit at opposite ends of the hue circle
 * with identical luminance, or share a hue and differ wildly. Against these candidates it did
 * not merely fail to answer the question, it **inverted** it: blue is 136° from the destructive
 * red and scored lowest, violet-indigo is 105° away and scored highest. A reviewer reading that
 * row would have concluded the opposite of the truth about the one property the direction
 * actually names — that a destructive action must never be mistaken for the primary one.
 *
 * Hue distance is not the whole of that question either; it says nothing about how the pair
 * reads to a dichromat. But it measures the axis the label claims, which the ratio never did.
 */
function hueDistance(a: string, b: string): number | null {
  const ha = hue(a);
  const hb = hue(b);
  if (ha === null || hb === null) return null;
  const raw = Math.abs(ha - hb) % 360;
  return Math.min(raw, 360 - raw);
}

/**
 * Reads the named custom properties off the document.
 *
 * Called from an effect rather than during render, because the values only change once the
 * appearance and density attributes are on the root — a render-time read would print the
 * palette the page is leaving, not the one it is entering.
 */
function readTokens(names: string[]): Record<string, string> {
  const computed = getComputedStyle(document.documentElement);
  return Object.fromEntries(names.map((name) => [name, computed.getPropertyValue(name).trim()]));
}

/* ------------------------------------------------------------------ *
 * The accent candidates (R11).
 *
 * The literal values below are the **subject** of a decision, not part of the palette —
 * they are what the reviewer is choosing between, and they stop existing the moment the
 * choice is made and `tokens.css` is edited. `check-direction` scans stylesheets, not TSX,
 * so no rule is being worked around here; the rule's purpose (one home for the palette) is
 * intact, because none of these can reach a component without going through the token file.
 *
 * Each is given as a light/dark pair chosen as peers, matching how the palette is built.
 * ------------------------------------------------------------------ */

interface AccentCandidate {
  id: string;
  name: string;
  note: string;
  light: string;
  dark: string;
  /** The one that won. Kept rendered beside the rejected three — see the section lede. */
  chosen?: boolean;
}

const ACCENT_CANDIDATES: AccentCandidate[] = [
  {
    id: 'blue',
    name: 'Blue',
    note: 'Superseded deep indigo on 2026-08-04 and is what ships in tokens.css today. The only candidate that clears both floors in both appearances with room to spare, and the only one that works with a genuinely inverted --text-inverse — which is the measurement below that actually decides this.',
    light: '#1f5fd0',
    dark: '#6099ff',
    chosen: true,
  },
  {
    id: 'violet-indigo',
    name: 'Violet-indigo',
    note: 'The working direction, carried from the chosen world, and never chosen. Its note used to cite 3.38:1 and 3.16:1 — measurements taken against the specimen palette that the 2026-08-04 retune replaced. Against the grounds it now renders on it does not clear at all: 2.83 on a raised surface in dark, against a 3.0 floor. Left in place as the record of what was looked at, not as a live option.',
    light: '#4f34d6',
    dark: '#6247e8',
  },
  {
    id: 'indigo-deep',
    name: 'Deep indigo',
    note: 'Chosen on screen 2026-08-03, superseded on measurement 2026-08-04. Excellent in light — 8.71 as a rule on a raised surface. In dark it scrapes: 3.06 on a raised surface against a 3.0 floor, and its fill cannot carry the near-black --text-inverse at 3.68. It needs white text, at 5.41, which means reverting --text-inverse to white in both appearances — and "inverse" meaning "white" is exactly how the previous palette shipped 2.3–2.8:1 button labels. Read the dark column before re-choosing it.',
    light: '#3730c7',
    dark: '#5b57e0',
  },
  {
    id: 'ultraviolet',
    name: 'Ultraviolet',
    note: 'More magenta, more energetic. Check it against --action-destructive: the further it drifts toward red, the more the primary and the destructive action converge.',
    light: '#7226c4',
    dark: '#a06bf5',
  },
  {
    id: 'orchid-mauve',
    name: 'Orchid mauve',
    note: 'Desaturated. Quieter beside a dense field of technical values, but the accent has to survive being the only saturated thing on the page.',
    light: '#6d4a9e',
    dark: '#a486d4',
  },
];

/* ------------------------------------------------------------------ *
 * The token layer, listed.
 * ------------------------------------------------------------------ */

const COLOUR_TOKENS: { group: string; names: string[] }[] = [
  {
    group: 'Surfaces',
    names: [
      '--surface-base',
      '--surface-raised',
      '--surface-sunken',
      '--surface-overlay',
      '--surface-scrim',
    ],
  },
  {
    group: 'Text',
    names: [
      '--text-primary',
      '--text-secondary',
      '--text-muted',
      '--text-inverse',
      '--text-technical',
    ],
  },
  {
    group: 'Borders',
    names: ['--border-subtle', '--border-default', '--border-strong', '--border-focus'],
  },
  {
    group: 'Actions',
    names: [
      '--action-primary',
      '--action-primary-hover',
      '--action-primary-active',
      '--action-secondary',
      '--action-secondary-hover',
      '--action-secondary-active',
      '--action-destructive',
      '--action-destructive-hover',
      '--action-destructive-active',
      '--action-disabled',
    ],
  },
  {
    group: 'Status',
    names: [
      '--status-verified',
      '--status-pending',
      '--status-warning',
      '--status-danger',
      '--status-neutral',
      '--status-unavailable',
    ],
  },
];

const SCALE_TOKENS: { group: string; names: string[] }[] = [
  {
    group: 'Type',
    names: [
      '--size-xs',
      '--size-sm',
      '--size-md',
      '--size-lg',
      '--size-xl',
      '--size-2xl',
      '--size-3xl',
      '--size-display',
      '--size-display-lg',
      '--weight-regular',
      '--weight-medium',
      '--weight-semibold',
      '--weight-label',
      '--weight-display',
      '--leading-tight',
      '--leading-normal',
      '--leading-relaxed',
      '--tracking-label',
      '--tracking-display',
    ],
  },
  {
    group: 'Structure',
    names: [
      '--rule-hairline',
      '--rule-medium',
      '--rule-heavy',
      '--radius-sm',
      '--radius-md',
      '--radius-lg',
      '--radius-full',
      '--shadow-sm',
      '--shadow-md',
      '--shadow-lg',
    ],
  },
  {
    group: 'Density (re-pointed by data-density)',
    names: [
      '--density-row-height',
      '--density-pad-y',
      '--density-pad-x',
      '--density-label-size',
      '--density-gap',
    ],
  },
  { group: 'Motion', names: ['--motion-fast', '--motion-base'] },
];

/** Everything listed above, plus the four the accent measurements need. */
const ALL_TOKEN_NAMES: string[] = [
  ...COLOUR_TOKENS.flatMap((group) => group.names),
  ...SCALE_TOKENS.flatMap((group) => group.names),
];

/* ------------------------------------------------------------------ *
 * Demo data.
 *
 * Deliberately *not* scan results, findings, severities, CVEs or counts of anything this
 * product has measured — `design-brief.md` §2 forbids the interface implying a scan ran,
 * and a styleguide is still the interface. The rows below are the ranges §5 sets: a
 * 253-character FQDN, a full IPv6 address, a /16, a 64-character hash.
 * ------------------------------------------------------------------ */

interface SpecimenRow {
  id: string;
  source: string;
  target: string;
  tone: StatusTone;
  status: string;
  when: string;
  next: string;
}

/* Named separately, and then used as the collection's first row.
 *
 * The value-card specimens want *one* asset, and `SPECIMEN_ROWS[0]` is `SpecimenRow |
 * undefined` under `noUncheckedIndexedAccess` — which the lint config forbids resolving with
 * `!`. Writing a second literal for the card would give the two sections different data and
 * quietly undermine the point that section is making. */
const SPECIMEN_ROW: SpecimenRow = {
  id: 'r1',
  source: 'Manual entry',
  target: 'app.staging.internal.example.com',
  tone: 'verified',
  status: 'Ownership proven',
  when: '2026-08-01 09:14',
  next: 'Ready to scope',
};

/* The long-FQDN row, for the card specimen that has to show a value wrapping on the
 * character rather than hiding its middle. */
const SPECIMEN_ROW_LONG: SpecimenRow = {
  id: 'r4',
  source: 'Imported list',
  target: `verylongsubdomain.${'a'.repeat(63)}.${'b'.repeat(63)}.example.com`,
  tone: 'danger',
  status: 'Attestation expired',
  when: '2026-07-28 16:20',
  next: 'Re-attest authorization',
};

const SPECIMEN_ROWS: SpecimenRow[] = [
  SPECIMEN_ROW,
  {
    id: 'r2',
    source: 'Manual entry',
    target: '2001:0db8:85a3:0000:0000:8a2e:0370:7334',
    tone: 'pending',
    status: 'Awaiting verification',
    when: '2026-08-02 22:41',
    next: 'Verify ownership',
  },
  {
    id: 'r3',
    source: 'Imported list',
    target: '198.51.100.0/16',
    tone: 'warning',
    status: 'Scope too broad',
    when: '2026-08-03 07:02',
    next: 'Narrow the range',
  },
  SPECIMEN_ROW_LONG,
  {
    id: 'r5',
    source: 'Manual entry',
    target: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    tone: 'neutral',
    status: 'Archived',
    when: '2026-06-11 11:55',
    next: 'None',
  },
];

const SPECIMEN_COLUMNS: Column<SpecimenRow>[] = [
  { key: 'source', header: 'Source', render: (row) => row.source },
  {
    key: 'target',
    header: 'Asset',
    render: (row) => row.target,
    monumental: true,
    technical: true,
  },
  {
    key: 'status',
    header: 'Status',
    render: (row) => <StatusPill tone={row.tone} label={row.status} />,
  },
  /* Not `technical`. `technical` means "no word boundaries" and applies `word-break:
   * break-all`, which is right for a domain and wrong for a timestamp — it breaks
   * `2026-08-02 22:41` mid-digit into `2026-08-02 2` / `2:41`, and a broken timestamp
   * reads as a *different plausible time* rather than as damage.
   *
   * The shipping screens never had this bug: Dashboard, Sessions and Projects all render
   * timestamps through `.timestamp`, which carries `white-space: nowrap` and so suppresses
   * the break. This blueprint rendered a bare string and inherited the cell rule instead —
   * a styleguide that lied about how the real screens behave, which is the one thing a
   * styleguide must never do. */
  {
    key: 'when',
    header: 'Last change',
    render: (row) => <span className={styles.timestamp}>{row.when}</span>,
  },
  { key: 'next', header: 'Next action', render: (row) => row.next },
];

/* ------------------------------------------------------------------ *
 * T050 — the two patterns Spec 002 deferred, reviewed here before any screen consumes them.
 *
 * The sort specimens are **one sortable column each**, not the five-column register above.
 * `sort` is a single `SortState` by design, so one table can pin exactly one of the three
 * sort states — a matrix built from one wide table could show ascending or descending or
 * neither, and the review would be of whichever one was written last.
 * ------------------------------------------------------------------ */

interface SortSpecimenRow {
  id: string;
  asset: string;
}

const SORT_SPECIMEN_ROWS: SortSpecimenRow[] = [
  { id: 's1', asset: 'app.example.com' },
  { id: 's2', asset: 'api.example.com' },
];

/**
 * One sortable column and one fixed one, so every specimen also shows the contract's fourth
 * row — an unsortable column renders plain text and carries no `aria-sort`.
 */
function sortSpecimenColumns(demoState?: DemoState): Column<SortSpecimenRow>[] {
  return [
    {
      key: 'asset',
      header: 'Asset',
      render: (row) => row.asset,
      technical: true,
      sortable: true,
      ...(demoState === undefined ? {} : { demoState }),
    },
    { key: 'kind', header: 'Kind', render: () => 'Domain' },
  ];
}

const SORT_ASCENDING: SortState = { key: 'asset', direction: 'ascending' };
const SORT_DESCENDING: SortState = { key: 'asset', direction: 'descending' };

/* ------------------------------------------------------------------ *
 * Blueprint content (T041–T044).
 *
 * Every entry below names a *position*, never a value. See the `Slots` comment: a plausible
 * value on a scan screen is indistinguishable from a scan that ran.
 * ------------------------------------------------------------------ */

/** Keyed by the run-detail tab. See the T042 section. */
const RUN_DETAIL_SLOTS: Record<string, { name: string; fills: string }[]> = {
  scope: [
    { name: 'Target', fills: 'Reserved — one asset from the register, in the mono register' },
    { name: 'Boundary', fills: 'Reserved — what the operator included and what they excluded' },
    { name: 'Window', fills: 'Reserved — start and end, in the timestamp register' },
  ],
  authorization: [
    { name: 'Attested by', fills: 'Reserved — the account that made the gate-1 statement' },
    { name: 'Attested at', fills: 'Reserved — when, in the timestamp register' },
    { name: 'Ownership proof', fills: 'Reserved — the gate-2 result, carried forward as its mark' },
  ],
  log: [
    { name: 'Dispatched by', fills: 'Reserved — the account, not the process' },
    { name: 'Outcome', fills: 'One of the marks the register already uses; no new one is added' },
    { name: 'Events', fills: 'Reserved — the Table primitive, in the register order above' },
  ],
};

/**
 * Findings register columns, in FR-010 priority order.
 *
 * Only the headers are load-bearing: this register is rendered with no rows on purpose, so
 * the render functions never run. They are written out in full anyway rather than stubbed,
 * because a stub is what a later spec would inherit and then have to re-derive.
 */
const FINDING_COLUMNS: Column<SpecimenRow>[] = [
  { key: 'source', header: 'Source', render: (row) => row.source },
  { key: 'asset', header: 'Asset', render: (row) => row.target, monumental: true, technical: true },
  {
    key: 'severity',
    header: 'Severity',
    render: (row) => <StatusPill tone={row.tone} label={row.status} />,
  },
  {
    key: 'observed',
    header: 'Observed',
    render: (row) => <span className={styles.timestamp}>{row.when}</span>,
  },
  { key: 'next', header: 'Next action', render: (row) => row.next },
];

/** The marks a severity scale will map onto. Not a severity scale — see the T043 section. */
const SEVERITY_MARKS: { tone: StatusTone; label: string }[] = [
  { tone: 'danger', label: 'Danger' },
  { tone: 'warning', label: 'Warning' },
  { tone: 'pending', label: 'Pending' },
  { tone: 'neutral', label: 'Neutral' },
];

const REPORT_PRIORITY: { title: string; why: string }[] = [
  {
    title: 'Scope and authorization',
    why: 'What was permitted, who attested it, and when. A report whose first page is a score is a report the client cannot check the premises of.',
  },
  {
    title: 'Method and window',
    why: 'What ran and over what period, so a reader can tell what the absence of a finding does and does not mean.',
  },
  {
    title: 'Evidence — the findings themselves, in full',
    why: 'The reason the document exists. It gets the width, and nothing above it may grow to push it below the fold.',
  },
  {
    title: 'Export',
    why: 'Last, because it acts on the document rather than being part of it.',
  },
];

/* ------------------------------------------------------------------ *
 * Page furniture.
 * ------------------------------------------------------------------ */

function Section({
  id,
  title,
  children,
  lede,
}: {
  id: string;
  title: string;
  lede?: string;
  children: ReactNode;
}): JSX.Element {
  return (
    <section className={styles.section} aria-labelledby={`${id}-heading`}>
      <h2 className={styles.sectionTitle} id={`${id}-heading`}>
        {title}
      </h2>
      {lede !== undefined ? <p className={styles.lede}>{lede}</p> : null}
      {children}
    </section>
  );
}

function Specimen({ state, children }: { state: string; children: ReactNode }): JSX.Element {
  return (
    <div className={styles.specimen}>
      <span className={styles.specimenLabel}>{state}</span>
      <div className={styles.specimenBody}>{children}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Blueprint furniture (T041–T044).
 *
 * The four FR-009 blueprints describe screens that **do not exist**. Everything below
 * exists to keep that fact attached to the drawing, including when the drawing is cropped
 * out of this page — which is the realistic failure mode, not someone reading the section
 * lede and forgetting it four paragraphs later.
 *
 * The blueprints are assembled from the same primitives the shipping screens use, never
 * from a mockup of one. A blueprint drawn in shapes would let the future screen and the
 * present system diverge silently, and reconciling them later is precisely the work FR-009
 * exists to avoid.
 * ------------------------------------------------------------------ */

function Blueprint({
  id,
  title,
  lede,
  children,
}: {
  id: string;
  title: string;
  lede: string;
  children: ReactNode;
}): JSX.Element {
  return (
    /* Both the badge and the title are named as the label, in that order, so the section's
     * accessible name is "Design-only, not built — Targets". A visual-only badge would say
     * nothing to the screen-reader user, who has the same right to know the screen they are
     * being read does not exist. */
    <section className={styles.blueprint} aria-labelledby={`${id}-badge ${id}-heading`}>
      <header className={styles.blueprintHead}>
        <p className={styles.designOnly} id={`${id}-badge`}>
          Design-only · not built
        </p>
        <h2 className={styles.sectionTitle} id={`${id}-heading`}>
          {title}
        </h2>
        <p className={styles.lede}>{lede}</p>
      </header>
      {children}
    </section>
  );
}

/**
 * The frame of the imagined screen, so its edge is distinguishable from the commentary.
 *
 * The Readout strip is rendered by this wrapper rather than by each blueprint, and that is
 * the CR-Tenancy obligation stated as code: organization and project appear in one fixed
 * position on **every** signed-in screen, including the ones that do not exist yet. A
 * per-blueprint strip would be four opportunities to put it somewhere else, which is
 * precisely the drift a later spec is supposed to inherit its way out of.
 */
function BlueprintScreen({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}): JSX.Element {
  return (
    <div className={styles.screen}>
      <Readout
        label="Workspace context"
        items={[
          { label: 'Organization', value: 'Northwind Security Consulting', tenant: true },
          { label: 'Project', value: 'Northwind external perimeter — Q3' },
        ]}
      />
      <div className={styles.screenHead}>
        <h3 className={styles.screenTitle}>{title}</h3>
        {action}
      </div>
      {children}
    </div>
  );
}

function Region({
  label,
  note,
  children,
}: {
  label: string;
  note?: string;
  children: ReactNode;
}): JSX.Element {
  return (
    <div className={styles.region}>
      <p className={styles.regionLabel}>{label}</p>
      {children}
      {note !== undefined ? <p className={styles.note}>{note}</p> : null}
    </div>
  );
}

/**
 * A list of positions a later spec fills.
 *
 * `fills` says what will go there, never a specimen of it. The temptation in a blueprint is
 * to write a plausible value — a window, a dispatcher, a duration — and a plausible value on
 * a scan screen is indistinguishable from a scan that ran. This product has run zero scans
 * and `design-brief.md` §2 makes never implying otherwise a condition of the work.
 */
function Slots({ items }: { items: { name: string; fills: string }[] }): JSX.Element {
  return (
    <dl className={cx(styles.measures, styles.slots)}>
      {items.map((item) => (
        <div key={item.name}>
          <dt>{item.name}</dt>
          <dd>
            <span className={styles.reserved}>{item.fills}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ *
 * The page.
 * ------------------------------------------------------------------ */

type Appearance = 'system' | 'light' | 'dark';
type Density = 'comfortable' | 'compact';

/* Lowercase, matching what this preview has always shown. These label the *preview*, not the
 * user's stored preference — `InstrumentPanel` is the shipped control and titles its own. */
const PREVIEW_APPEARANCES: ChoiceOption<Appearance>[] = [
  { value: 'system', label: 'system' },
  { value: 'light', label: 'light' },
  { value: 'dark', label: 'dark' },
];

const PREVIEW_DENSITIES: ChoiceOption<Density>[] = [
  { value: 'comfortable', label: 'comfortable' },
  { value: 'compact', label: 'compact' },
];

/* Spec 003's vocabulary, drawn here before that screen exists — the same reason the
 * blueprints below are assembled from real primitives rather than from shapes. */
const CHOICE_GROUP_OPTIONS: ChoiceOption<string>[] = [
  { value: 'domain', label: 'Domain' },
  { value: 'address', label: 'IP address' },
  { value: 'range', label: 'CIDR range', disabled: true },
];

/* The specimens above are pinned states, not a working control: a change handler that did
 * anything would make the matrix drift as it is reviewed. */
function noop(): void {
  /* intentionally empty */
}

export function Styleguide(): JSX.Element {
  const [appearance, setAppearance] = useState<Appearance>('dark');
  const [density, setDensity] = useState<Density>('comfortable');
  const [tokens, setTokens] = useState<Record<string, string>>({});

  const [query, setQuery] = useState('');
  const [facets, setFacets] = useState<string[]>(['verified']);
  const [tab, setTab] = useState('states');
  const [selectedRow, setSelectedRow] = useState('r1');

  // The two deferred patterns get working specimens as well as pinned ones (T050). A pinned
  // matrix reviews the states; only an operable control reviews the *transitions* between
  // them — the sort cycle, and the moment the pager's button is removed under the pointer.
  const [sort, setSort] = useState<SortState | undefined>(undefined);
  const [pagerShown, setPagerShown] = useState(4);

  // The blueprints keep their own control state. Sharing it would make typing in the pattern
  // section silently move a control four screens down the page, which on a review page reads
  // as a bug in the component rather than as a wired-together demo.
  const [targetQuery, setTargetQuery] = useState('');
  const [runTab, setRunTab] = useState('scope');

  useEffect(() => {
    const root = document.documentElement;
    const previousAppearance = root.dataset['appearance'];
    const previousDensity = root.dataset['density'];

    root.dataset['appearance'] = appearance;
    root.dataset['density'] = density;
    setTokens(readTokens(ALL_TOKEN_NAMES));

    // Restored on unmount: this page has no business leaving a preference behind on a
    // route it does not own. T037 is what owns these attributes for real.
    return () => {
      if (previousAppearance === undefined) delete root.dataset['appearance'];
      else root.dataset['appearance'] = previousAppearance;
      if (previousDensity === undefined) delete root.dataset['density'];
      else root.dataset['density'] = previousDensity;
    };
  }, [appearance, density]);

  const token = (name: string): string => tokens[name] ?? '';
  const ground = token('--surface-base');
  const raised = token('--surface-raised');
  const inverse = token('--text-inverse');
  const isDark = appearance === 'dark';

  function formatRatio(value: number | null): string {
    return value === null ? '—' : `${value.toFixed(2)}:1`;
  }

  function formatDegrees(value: number | null): string {
    return value === null ? '—' : `${value.toFixed(0)}°`;
  }

  return (
    <main className={styles.page}>
      <header className={styles.masthead}>
        <Wordmark size="lg" />
        <div>
          <h1 className={styles.title}>Styleguide</h1>
          <p className={styles.lede}>
            Spec 002 · every pattern, every state. Development only — this route does not exist in a
            production build.
          </p>
        </div>
      </header>

      {/* ---------------------------------------------------------------- */}

      <div className={styles.instruments}>
        <ChoiceGroup
          id="styleguide-appearance"
          legend="Appearance"
          name="styleguide-appearance"
          className={styles.fieldset}
          options={PREVIEW_APPEARANCES}
          value={appearance}
          onChange={setAppearance}
        />

        <ChoiceGroup
          id="styleguide-density"
          legend="Density"
          name="styleguide-density"
          className={styles.fieldset}
          options={PREVIEW_DENSITIES}
          value={density}
          onChange={setDensity}
        />

        <p className={styles.note}>
          The four combinations are reviewed by switching, not side by side — the token layer is
          root-scoped by contract. See this file&rsquo;s header.
        </p>
      </div>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="accent"
        title="Accent candidates — the R11 decision, reopened"
        lede="Deep indigo was chosen here on 2026-08-03, from these candidates, on screen. It was
        then superseded by blue on 2026-08-04 from computed contrast alone — a weaker method than
        the one it overrode, which is why this section is reopened rather than closed. Blue is what
        ships today and is marked chosen; indigo stays beside it with the measurements that
        displaced it. Every ratio below is computed from the tokens as they render in the appearance
        you are currently viewing, so toggle appearance and read both before deciding."
      >
        <div className={styles.candidates}>
          {ACCENT_CANDIDATES.map((candidate) => {
            const value = isDark ? candidate.dark : candidate.light;
            return (
              <article
                className={styles.candidate}
                key={candidate.id}
                // Lets the live-DOM sweep tell a rejected candidate — shown failing contrast
                // on purpose, as the record of why it lost — from a real regression.
                data-candidate={candidate.id}
                data-chosen={candidate.chosen === true ? '' : undefined}
                // Re-points the accent for everything inside, so what is rendered below is
                // a real Button in a real state, not a swatch pretending to be one.
                style={{ '--action-primary': value } as CSSProperties}
              >
                <header className={styles.candidateHead}>
                  <h3 className={styles.candidateName}>
                    {candidate.name}
                    {candidate.chosen === true ? (
                      <span className={styles.chosen}> — chosen</span>
                    ) : null}
                  </h3>
                  <code className={styles.mono}>{value}</code>
                </header>

                <div className={styles.candidateRow}>
                  <Button variant="primary">Create project</Button>
                  <Button variant="primary" demoState="hover">
                    Hover
                  </Button>
                  <Button variant="destructive">Delete permanently</Button>
                </div>

                <dl className={styles.measures}>
                  <div>
                    <dt>Inverse text on the fill</dt>
                    <dd>{formatRatio(ratio(inverse, value))} · needs 4.5</dd>
                  </div>
                  <div>
                    <dt>As a rule on the page ground</dt>
                    <dd>{formatRatio(ratio(value, ground))} · needs 3.0</dd>
                  </div>
                  <div>
                    <dt>As a rule on a raised surface</dt>
                    <dd>{formatRatio(ratio(value, raised))} · needs 3.0</dd>
                  </div>
                  <div>
                    <dt>Hue distance from the destructive action</dt>
                    <dd>
                      {formatDegrees(hueDistance(value, token('--action-destructive')))} · higher is
                      further from red
                    </dd>
                  </div>
                </dl>

                <p className={styles.note}>{candidate.note}</p>
              </article>
            );
          })}
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="tokens"
        title="The token layer"
        lede="Resolved live from the document, in the appearance and density selected above — so
        this table is the shipped values, not a copy of them."
      >
        {COLOUR_TOKENS.map((group) => (
          <div key={group.group}>
            <h3 className={styles.groupTitle}>{group.group}</h3>
            <ul className={styles.tokenList}>
              {group.names.map((name) => (
                <li className={styles.token} key={name}>
                  <span
                    className={styles.swatch}
                    style={{ backgroundColor: `var(${name})` }}
                    aria-hidden="true"
                  />
                  <code className={styles.mono}>{name}</code>
                  <code className={styles.tokenValue}>{token(name)}</code>
                </li>
              ))}
            </ul>
          </div>
        ))}

        {SCALE_TOKENS.map((group) => (
          <div key={group.group}>
            <h3 className={styles.groupTitle}>{group.group}</h3>
            <ul className={styles.tokenList}>
              {group.names.map((name) => (
                <li className={styles.token} key={name}>
                  <code className={styles.mono}>{name}</code>
                  <code className={styles.tokenValue}>{token(name)}</code>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="type"
        title="Type"
        lede="One family, from the 11px tracked label to the monumental anchor. Hierarchy is scale,
        weight and tracking — never colour, never a box."
      >
        <p className={styles.display}>attack-surface</p>
        <p className={styles.h1}>Sessions and activity</p>
        <p className={styles.body}>
          Body copy sits at 15px with normal leading. A security practitioner reads this at 23:00
          across three engagements, so the measure is held short and the leading is generous.
        </p>
        <p className={styles.technical}>2001:0db8:85a3:0000:0000:8a2e:0370:7334</p>
        <p className={styles.labelType}>Tracked uppercase label</p>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="wordmark"
        title="Wordmark"
        lede="Typographic, in the product's own display face."
      >
        <Specimen state="small — workspace shell">
          <Wordmark />
        </Specimen>
        <Specimen state="large — signed-out frame">
          <Wordmark size="lg" />
        </Specimen>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="account-menu"
        title="Account menu"
        lede="The masthead disclosure: appearance, density and sign out. Open it — the panel is a
        dropdown at 768px and up and a bottom sheet below, so this is the one section to review by
        narrowing the window rather than by reading. Escape, an outside click, and Tab past the last
        control all close it; on the sheet, so does a swipe down."
      >
        {/* The real component, with a `signOut` that resolves and does nothing. It takes the
            request as a prop precisely so it can appear here — a control that is now the
            entire masthead cluster and cannot be reviewed on the review page is the gap this
            section closes. */}
        <Specimen state="closed · open">
          <AccountMenu signOut={() => Promise.resolve()} />
        </Specimen>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="button"
        title="Button"
        lede="Primary, secondary, destructive × default, hover, focus-visible, pressed, disabled,
        loading."
      >
        {(['primary', 'secondary', 'destructive'] as const).map((variant) => (
          <div className={styles.matrix} key={variant}>
            <Specimen state={`${variant} · default`}>
              <Button variant={variant}>Create project</Button>
            </Specimen>
            <Specimen state="hover">
              <Button variant={variant} demoState="hover">
                Create project
              </Button>
            </Specimen>
            <Specimen state="focus-visible">
              <Button variant={variant} demoState="focus">
                Create project
              </Button>
            </Specimen>
            <Specimen state="pressed">
              <Button variant={variant} demoState="pressed">
                Create project
              </Button>
            </Specimen>
            <Specimen state="disabled">
              <Button variant={variant} disabled>
                Create project
              </Button>
            </Specimen>
            <Specimen state="loading">
              <Button variant={variant} loading>
                Creating…
              </Button>
            </Specimen>
          </div>
        ))}
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="field"
        title="Form field"
        lede="Real label, real input. The error carries a glyph and a sentence — never a red border
        alone."
      >
        <div className={styles.matrix}>
          <Specimen state="default">
            <Field id="sg-field-default" label="Email address" type="email" defaultValue="" />
          </Specimen>
          <Specimen state="with hint">
            <Field
              id="sg-field-hint"
              label="Project name"
              hint="Groups the work for one engagement."
              defaultValue="Northwind external"
            />
          </Specimen>
          <Specimen state="focus-visible">
            <Field id="sg-field-focus" label="Email address" demoState="focus" defaultValue="" />
          </Specimen>
          <Specimen state="error">
            <Field
              id="sg-field-error"
              label="Email address"
              error="Enter an email address in the form name@example.com."
              defaultValue="not-an-address"
            />
          </Specimen>
          <Specimen state="disabled">
            <Field id="sg-field-disabled" label="Organization" disabled defaultValue="Northwind" />
          </Specimen>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="choice"
        title="Checkbox / radio"
        lede="The contract gave this pattern a full required-state row and, until now, nothing was
        built — three screens hand-rolled it instead. Selected is carried by the native control's
        own mark, which survives greyscale and a screenshot; the colour beside it is
        reinforcement."
      >
        <div className={styles.matrix}>
          <Specimen state="default">
            <Choice id="sg-choice-default" type="checkbox" label="Include subdomains" />
          </Specimen>
          <Specimen state="hover">
            <Choice
              id="sg-choice-hover"
              type="checkbox"
              label="Include subdomains"
              demoState="hover"
            />
          </Specimen>
          <Specimen state="focus-visible">
            <Choice
              id="sg-choice-focus"
              type="checkbox"
              label="Include subdomains"
              demoState="focus"
            />
          </Specimen>
          <Specimen state="selected">
            <Choice
              id="sg-choice-selected"
              type="checkbox"
              label="Include subdomains"
              defaultChecked
            />
          </Specimen>
          <Specimen state="disabled">
            <Choice id="sg-choice-disabled" type="checkbox" label="Include subdomains" disabled />
          </Specimen>
          <Specimen state="error">
            <Choice
              id="sg-choice-error"
              type="checkbox"
              label="I am authorized to scan this target"
              error="Confirm authorization before adding a target."
            />
          </Specimen>
          <Specimen state="group">
            <ChoiceGroup
              id="sg-choice-group"
              legend="Record type"
              name="sg-choice-group"
              options={CHOICE_GROUP_OPTIONS}
              value="domain"
              onChange={noop}
            />
          </Specimen>
          <Specimen state="group, invalid">
            <ChoiceGroup
              id="sg-choice-group-error"
              legend="Record type"
              name="sg-choice-group-error"
              options={CHOICE_GROUP_OPTIONS}
              value={null}
              onChange={noop}
              error="Choose a record type."
            />
          </Specimen>
          <Specimen state="group, fixed scale">
            <ChoiceGroup
              id="sg-choice-group-fixed"
              legend="Record type"
              name="sg-choice-group-fixed"
              scale="fixed"
              options={CHOICE_GROUP_OPTIONS}
              value="domain"
              onChange={noop}
            />
          </Specimen>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="status"
        title="Status"
        lede="Glyph and text label, always. Colour is reinforcement — every pill below is readable
        with the hue removed, which is what a screenshot pasted into a client ticket amounts to."
      >
        <div className={styles.matrix}>
          <Specimen state="verified">
            <StatusPill tone="verified" label="Ownership proven" />
          </Specimen>
          <Specimen state="pending">
            <StatusPill tone="pending" label="Awaiting verification" />
          </Specimen>
          <Specimen state="warning">
            <StatusPill tone="warning" label="Needs attention" />
          </Specimen>
          <Specimen state="danger">
            <StatusPill tone="danger" label="Attestation expired" />
          </Specimen>
          <Specimen state="neutral">
            <StatusPill tone="neutral" label="Archived" />
          </Specimen>
          <Specimen state="unavailable — not a severity">
            <StatusPill tone="unavailable" label="Not available yet" />
          </Specimen>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      {/* Spec 004 T047 — every state, before any screen consumes the pattern. Blocked and
          Failed sit side by side because telling them apart is the pattern's whole job. */}
      <Section
        id="scan-state"
        title="Scan status"
        lede="Seven states, each with its own word and silhouette. Blocked is policy stopped this
        (shield); Failed is it broke (cross). Live states sit in a polite live region, and a
        change to a terminal state is announced once."
      >
        <div className={styles.matrix}>
          <Specimen state="queued">
            <ScanState state="queued" />
          </Specimen>
          <Specimen state="running">
            <ScanState state="running" />
          </Specimen>
          <Specimen state="cancelling">
            <ScanState state="cancelling" reason="cancelled_by_user" />
          </Specimen>
          <Specimen state="succeeded">
            <ScanState state="succeeded" />
          </Specimen>
          <Specimen state="blocked — policy">
            <ScanState
              state="blocked"
              reason="target_no_longer_eligible"
              eligibilityReason="grant_revoked"
            />
          </Specimen>
          <Specimen state="failed — broke">
            <ScanState state="failed" reason="unresolvable" />
          </Specimen>
          <Specimen state="cancelled">
            <ScanState state="cancelled" reason="cancelled_by_user" />
          </Specimen>
        </div>
      </Section>

      {/* Spec 004 T048. */}
      <Section
        id="scan-timeline"
        title="Scan timeline"
        lede="Oldest first. While a scan is live its last item is the current step; once it ends,
        the terminal item closes the list and nothing is drawn as pending."
      >
        <div className={styles.matrix}>
          <Specimen state="live">
            <ScanTimeline
              transitions={[
                { to_state: 'queued', occurred_at: '2026-10-18T09:00:00Z' },
                {
                  from_state: 'queued',
                  to_state: 'running',
                  attempt: 1,
                  occurred_at: '2026-10-18T09:00:01Z',
                },
              ]}
            />
          </Specimen>
          <Specimen state="retried, then succeeded">
            <ScanTimeline
              transitions={[
                { to_state: 'queued', occurred_at: '2026-10-18T09:00:00Z' },
                {
                  from_state: 'queued',
                  to_state: 'running',
                  attempt: 1,
                  occurred_at: '2026-10-18T09:00:01Z',
                },
                {
                  from_state: 'running',
                  to_state: 'queued',
                  reason: 'retry_scheduled',
                  attempt: 1,
                  occurred_at: '2026-10-18T09:00:03Z',
                },
                {
                  from_state: 'queued',
                  to_state: 'running',
                  attempt: 2,
                  occurred_at: '2026-10-18T09:00:08Z',
                },
                {
                  from_state: 'running',
                  to_state: 'succeeded',
                  attempt: 2,
                  occurred_at: '2026-10-18T09:00:09Z',
                },
              ]}
            />
          </Specimen>
          <Specimen state="blocked before it ran">
            <ScanTimeline
              transitions={[
                { to_state: 'queued', occurred_at: '2026-10-18T09:00:00Z' },
                {
                  from_state: 'queued',
                  to_state: 'blocked',
                  reason: 'target_no_longer_eligible',
                  occurred_at: '2026-10-18T09:00:01Z',
                },
              ]}
            />
          </Specimen>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section id="notice" title="Notice">
        <div className={styles.stack}>
          <Notice tone="info">
            Appearance and density are stored on this device only. They are never sent to the
            server.
          </Notice>
          <Notice tone="success" title="Saved">
            Your profile has been updated.
          </Notice>
          <Notice tone="warning" title="This ends every other session">
            Anyone signed in on another device will have to sign in again.
          </Notice>
          <Notice tone="error" title="We could not load your workspace" alert>
            The request did not complete. Try again, or check your connection.
          </Notice>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="tabs"
        title="Tabs"
        lede="Roving tabindex, arrow keys wrap, Home and End jump. The active tab is marked by a
        heavy rule and a heavier weight before it is marked by the accent."
      >
        <Tabs
          id="sg-tabs"
          label="Styleguide tab example"
          value={tab}
          onChange={setTab}
          items={[
            { value: 'states', label: 'States' },
            { value: 'density', label: 'Density' },
            { value: 'hover', label: 'Hover', demoState: 'hover' },
            { value: 'disabled', label: 'Disabled', disabled: true },
          ]}
        />
        <TabPanel id="sg-tabs" value={tab}>
          <p className={styles.body}>
            Panel content for <strong>{tab}</strong>. The panel is focusable so a keyboard user can
            scroll it.
          </p>
        </TabPanel>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="filter"
        title="Filter"
        lede="The count is part of the control, and both numbers come from the caller. Nothing here
        derives, estimates, or invents one."
      >
        <Filter
          id="sg-filter"
          label="Filter assets"
          value={query}
          onChange={setQuery}
          resultCount={SPECIMEN_ROWS.length}
          totalCount={SPECIMEN_ROWS.length}
          noun={['asset', 'assets']}
          placeholder="domain, address, or range"
          facets={[
            { value: 'verified', label: 'Verified' },
            { value: 'pending', label: 'Pending' },
            { value: 'hover', label: 'Hover', demoState: 'hover' },
            { value: 'archived', label: 'Archived', disabled: true },
          ]}
          activeFacets={facets}
          onToggleFacet={(value) => {
            setFacets((current) =>
              current.includes(value) ? current.filter((v) => v !== value) : [...current, value],
            );
          }}
        />
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="readout"
        title="Readout strip"
        lede="Fixed position for tenant context on every signed-in screen. It compresses; it never
        disappears. Values clip on the character and expand on hover and on focus. The organization
        carries the accent as a heavy leading rule — the tenant boundary is the third and last thing
        the product's one saturated colour is spent on."
      >
        <Readout
          label="Workspace context"
          items={[
            {
              label: 'Organization',
              value: 'Northwind Security Consulting Partners LLP',
              tenant: true,
            },
            { label: 'Project', value: 'Northwind external perimeter — Q3' },
            { label: 'Scope', value: '', placeholder: 'None selected' },
          ]}
        />
        <p className={styles.note}>Loading — reserves the same height, and keeps the marker:</p>
        <Readout
          label="Workspace context, loading"
          loading
          items={[
            { label: 'Organization', value: '', tenant: true },
            { label: 'Project', value: '' },
            { label: 'Scope', value: '' },
          ]}
        />
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="table"
        title="Table, and the specimen card"
        lede="Narrow the window below 640px and the same markup becomes cards, with the column
        headers restated beside each value. Rows carry the FR-010 priority order: source, asset,
        status, time, next action."
      >
        <Table
          caption="Specimen assets"
          showCaption
          columns={SPECIMEN_COLUMNS}
          rows={SPECIMEN_ROWS}
          rowKey={(row) => row.id}
          isSelected={(row) => row.id === selectedRow}
          isBusy={(row) => row.id === 'r3'}
          onRowActivate={(row) => {
            setSelectedRow(row.id);
          }}
          rowDemoState={(row) => (row.id === 'r2' ? 'hover' : undefined)}
        />

        <p className={styles.note}>Loading — rows reserve their final height:</p>
        <Table
          caption="Specimen assets, loading"
          columns={SPECIMEN_COLUMNS}
          rows={[]}
          rowKey={(row) => row.id}
          loading
        />
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="table-sort"
        title="Sortable column"
        lede="The first of the two patterns Spec 002's handoff deferred, reviewed here before any
        screen consumes it — the third deferral in that table was left long enough to be
        hand-rolled three times. The control is a button inside the header cell, never a handler
        on the cell: a cell is not focusable, gets no keyboard activation, and announces nothing.
        The indicator is present in all three states rather than revealed on hover, because a
        control that appears under a pointer is undiscoverable by keyboard and by touch."
      >
        <p className={styles.note}>
          Working — the cycle is ascending → descending → ascending, and sorting a second column
          clears the first. Sort is never removed by cycling: “no sort” is the initial state only.
          Nothing reorders, which is the point — the component asks, the query answers (FR-017).
        </p>
        <Table
          caption="Specimen assets, sortable"
          showCaption
          columns={SPECIMEN_COLUMNS.map((column) =>
            column.key === 'target' || column.key === 'when'
              ? { ...column, sortable: true }
              : column,
          )}
          rows={SPECIMEN_ROWS}
          rowKey={(row) => row.id}
          {...(sort === undefined ? {} : { sort })}
          onSortChange={setSort}
        />

        <div className={styles.matrix}>
          <Specimen state="not sorted">
            <Table
              caption="Sort — not sorted"
              columns={sortSpecimenColumns()}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="ascending">
            <Table
              caption="Sort — ascending"
              columns={sortSpecimenColumns()}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              sort={SORT_ASCENDING}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="descending">
            <Table
              caption="Sort — descending"
              columns={sortSpecimenColumns()}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              sort={SORT_DESCENDING}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="hover">
            <Table
              caption="Sort — hover"
              columns={sortSpecimenColumns('hover')}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="focus-visible">
            <Table
              caption="Sort — focus"
              columns={sortSpecimenColumns('focus')}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="pressed">
            <Table
              caption="Sort — pressed"
              columns={sortSpecimenColumns('pressed')}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              sort={SORT_ASCENDING}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="disabled — table loading">
            <Table
              caption="Sort — disabled"
              columns={sortSpecimenColumns()}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
              loading
              loadingRows={2}
              onSortChange={noop}
            />
          </Specimen>
          <Specimen state="not sortable">
            {/* No `onSortChange`: a sortable column with nothing listening renders plain
             * text rather than a button whose press does nothing. */}
            <Table
              caption="Sort — unsortable column"
              columns={sortSpecimenColumns()}
              rows={SORT_SPECIMEN_ROWS}
              rowKey={(row) => row.id}
            />
          </Specimen>
        </div>

        <p className={styles.note}>
          Below 640px the header band un-hides and becomes a sort bar above the stack of cards.
          Found at T046 and not in the contract: the band is normally hidden from sight and kept for
          assistive technology, which is right for labels the card restates beside every value and
          wrong the moment the band holds the only control that reorders the collection — the
          buttons would stay focusable inside a clipped 1px box, invisible to the sighted user and
          unreachable by touch.
        </p>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="pager"
        title="Pager — the large collection"
        lede="The second deferred pattern. No page numbers and no offset, and that is not a
        simplification: the backend paginates by opaque cursor, so numbered pages cannot be built
        without giving up the no-repeat, no-skip guarantee FR-017 exists to make. The count is a
        polite live region and a real count — both numbers come from the caller. An unknown total
        renders absent, never as 0."
      >
        <p className={styles.note}>
          Working — press through to the end. The control is <em>removed</em> when the collection is
          exhausted rather than left disabled, and focus follows it to the count, which is the
          sentence explaining where it went.
        </p>
        <Pager
          shown={pagerShown}
          noun={['target', 'targets']}
          total={12}
          hasMore={pagerShown < 12}
          onLoadMore={() => {
            setPagerShown((previous) => Math.min(12, previous + 4));
          }}
        />

        <div className={styles.matrix}>
          <Specimen state="more available">
            <Pager shown={40} noun={['target', 'targets']} total={512} hasMore onLoadMore={noop} />
          </Specimen>
          <Specimen state="loading next page">
            <Pager
              shown={40}
              noun={['target', 'targets']}
              total={512}
              hasMore
              loading
              onLoadMore={noop}
            />
          </Specimen>
          <Specimen state="exhausted">
            <Pager
              shown={512}
              noun={['target', 'targets']}
              total={512}
              hasMore={false}
              onLoadMore={noop}
            />
          </Specimen>
          <Specimen state="error loading next">
            <Pager
              shown={40}
              noun={['target', 'targets']}
              total={512}
              hasMore
              error="Could not load the next page. The rows already loaded are unaffected."
              onLoadMore={noop}
            />
          </Specimen>
          <Specimen state="no total returned">
            <Pager shown={40} noun={['target', 'targets']} hasMore onLoadMore={noop} />
          </Specimen>
        </div>
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="value-card"
        title="Value card — the standalone half"
        lede="The contract calls this both the table's collapse target and the standalone unit for
        a single asset. Only the collapse target existed; this is the other half. Every card below
        is rendered from SPECIMEN_COLUMNS — the same array the table above takes — so the field set
        and the FR-010 order cannot drift between the two presentations."
      >
        <div className={styles.cardMatrix}>
          <Specimen state="default">
            <ValueCard id="sg-card-default" columns={SPECIMEN_COLUMNS} row={SPECIMEN_ROW} />
          </Specimen>
          <Specimen state="hover">
            <ValueCard
              id="sg-card-hover"
              columns={SPECIMEN_COLUMNS}
              row={SPECIMEN_ROW}
              demoState="hover"
            />
          </Specimen>
          <Specimen state="focus-visible">
            <ValueCard
              id="sg-card-focus"
              columns={SPECIMEN_COLUMNS}
              row={SPECIMEN_ROW}
              demoState="focus"
            />
          </Specimen>
          <Specimen state="selected">
            <ValueCard
              id="sg-card-selected"
              columns={SPECIMEN_COLUMNS}
              row={SPECIMEN_ROW}
              selected
            />
          </Specimen>
          <Specimen state="loading">
            <ValueCard id="sg-card-loading" columns={SPECIMEN_COLUMNS} row={SPECIMEN_ROW} loading />
          </Specimen>
          <Specimen state="action in flight">
            <ValueCard id="sg-card-busy" columns={SPECIMEN_COLUMNS} row={SPECIMEN_ROW} busy />
          </Specimen>
        </div>

        <p className={styles.note}>
          A 253-character FQDN. The subject wraps on the character and hides nothing — never a
          middle ellipsis, because a domain missing its middle is a different domain:
        </p>
        <ValueCard id="sg-card-long" columns={SPECIMEN_COLUMNS} row={SPECIMEN_ROW_LONG} />

        <p className={styles.note}>
          Activatable — the whole card is the target, on Enter and Space as well as a click,
          matching the table row it collapses from:
        </p>
        <ValueCard
          id="sg-card-activatable"
          columns={SPECIMEN_COLUMNS}
          row={SPECIMEN_ROW}
          selected={selectedRow === 'card'}
          onActivate={() => {
            setSelectedRow(selectedRow === 'card' ? 'r1' : 'card');
          }}
        />
      </Section>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="skeleton"
        title="Skeleton"
        lede="Occupies the final dimensions. Content that appears and shoves the page is how a user
        clicks the wrong row."
      >
        <Specimen state="three lines of body text">
          <Skeleton lines={3} label="Loading the example" />
        </Specimen>
        <Specimen state="a control">
          <Skeleton width="12rem" height="var(--density-row-height)" />
        </Specimen>
      </Section>

      {/* ================================================================ *
       * The FR-009 blueprints. Four screens that do not exist, drawn from
       * the primitives above so the system they inherit is the one that
       * shipped rather than a picture of it.
       * ================================================================ */}

      <Blueprint
        id="bp-targets"
        title="Targets"
        lede="The register a later spec inherits, and the two gates a scan cannot be dispatched
        without. PRODUCT.md makes authorization and ownership hard preconditions, and the brief
        requires them to have a designed place here rather than a note promising one will be found
        later. The rows are the same specimen values used above; nothing has been measured."
      >
        <BlueprintScreen title="Targets" action={<Button variant="primary">Add target</Button>}>
          <Region
            label="Register — the Table primitive, unmodified"
            note="Column order is the FR-010 priority: source, asset, status, time, next action.
            Narrow the window below 640px and it becomes the value card with headers restated beside
            each value — the same collapse the shipping screens get, because it is the same
            component rather than a drawing of one."
          >
            <Filter
              id="bp-targets-filter"
              label="Filter targets"
              value={targetQuery}
              onChange={setTargetQuery}
              resultCount={SPECIMEN_ROWS.length}
              totalCount={SPECIMEN_ROWS.length}
              noun={['target', 'targets']}
              placeholder="domain, address, or range"
            />
            <Table
              caption="Targets"
              columns={SPECIMEN_COLUMNS}
              rows={SPECIMEN_ROWS}
              rowKey={(row) => row.id}
            />
          </Region>

          <Region
            label="Gate 1 — authorization attestation"
            note="The control is the typed-confirmation gate the product already uses for project
            deletion, not a new pattern: an operator who has met it once knows what it means the
            second time. The exact wording of the statement is legal copy and is not this
            specification&rsquo;s to write — what is fixed here is that the statement is a deliberate
            act with a named consequence, and that the action stays unreachable until it is made."
          >
            <Notice tone="warning" title="This attestation is recorded against your account">
              It names you as the person who confirmed permission to test this target. It is kept
              with the engagement record.
            </Notice>
            <Field
              id="bp-targets-attest"
              label="Type the target to confirm its scope"
              hint="app.staging.internal.example.com"
              defaultValue=""
            />
            <div className={styles.candidateRow}>
              <Button variant="primary" disabled>
                Attest and continue
              </Button>
              <Button variant="secondary">Cancel</Button>
            </div>
          </Region>

          <Region
            label="Gate 2 — ownership verification"
            note="Which proofs are accepted is decided by the spec that builds this. What is decided
            here is that the result is one of the three marks the register already renders, so a
            target&rsquo;s state means the same thing in the detail view and in the list."
          >
            <Slots
              items={[
                {
                  name: 'Method',
                  fills: 'Reserved — which proofs are accepted is decided by a later spec',
                },
                {
                  name: 'Evidence',
                  fills: 'Reserved — the value the operator publishes, in the mono register',
                },
                { name: 'Last checked', fills: 'Reserved — timestamp, in the register above' },
                { name: 'Result', fills: 'One of the three marks below, and no fourth' },
              ]}
            />
            <div className={styles.matrix}>
              <Specimen state="proven">
                <StatusPill tone="verified" label="Ownership proven" />
              </Specimen>
              <Specimen state="awaiting">
                <StatusPill tone="pending" label="Awaiting verification" />
              </Specimen>
              <Specimen state="expired">
                <StatusPill tone="danger" label="Attestation expired" />
              </Specimen>
            </div>
          </Region>
        </BlueprintScreen>
      </Blueprint>

      {/* ---------------------------------------------------------------- */}

      <Blueprint
        id="bp-scans"
        title="Scan history and detail"
        lede="One region, two conditions that must never look alike, and a detail view made of
        labelled positions rather than a plausible run. FR-011 is the most consequential rule in the
        component contract because getting it wrong tells a practitioner the system checked and
        found nothing clean, when in fact it never ran."
      >
        <BlueprintScreen title="Scans">
          <Region
            label="The FR-011 pair"
            note="Left has no action and no numeral, because there is nothing to do and nothing was
            counted — a zero there would be a false all-clear. Right offers the creating action, and
            a zero would be honest on it. They are rendered side by side because &lsquo;visually
            distinct&rsquo; is only reviewable when both are in one field of view."
          >
            <div className={styles.pair}>
              <div className={styles.pairItem}>
                <p className={styles.regionLabel}>Unavailable — the capability does not exist</p>
                <UnavailableCapability label="Scans" />
              </div>
              <div className={styles.pairItem}>
                <p className={styles.regionLabel}>
                  Empty — the capability exists, this project has not used it
                </p>
                <FirstRunEmptyState
                  title="No scans yet"
                  message="Scans you run against this project will be listed here, newest first."
                  action={<Button variant="primary">Start a scan</Button>}
                />
              </div>
            </div>
          </Region>

          <Region
            label="Run detail — positions, not a run"
            note="Every value is reserved on purpose. A detail view populated with a plausible
            window and a plausible dispatcher is a screenshot of a scan this product has never
            performed, and design-brief.md §2 makes never implying one a condition of the work."
          >
            <Tabs
              id="bp-run"
              label="Run detail"
              value={runTab}
              onChange={setRunTab}
              items={[
                { value: 'scope', label: 'Scope' },
                { value: 'authorization', label: 'Authorization' },
                { value: 'log', label: 'Log' },
              ]}
            />
            <TabPanel id="bp-run" value={runTab}>
              <Slots items={RUN_DETAIL_SLOTS[runTab] ?? []} />
            </TabPanel>
          </Region>
        </BlueprintScreen>
      </Blueprint>

      {/* ---------------------------------------------------------------- */}

      <Blueprint
        id="bp-findings"
        title="Findings"
        lede="How a finding will be marked, and what the region shows until there is one. The
        severity scale itself is not chosen here — which levels exist and what they are called
        belongs to the spec that builds findings. What is fixed here is the rendering rule: a mark
        is a glyph and a word, and colour is the third thing it carries, never the first."
      >
        <BlueprintScreen title="Findings">
          <Region
            label="R7 — the rule, demonstrated rather than asserted"
            note="Right is the same markup with the hue removed, which is what a screenshot pasted
            into a client ticket, a greyscale print, and a red-green colour deficiency all amount
            to. Every mark still reads. A severity encoded as a coloured dot would not, and that is
            the failure this rule exists to prevent. These are the marks, not a severity scale — the
            later spec inherits these and adds none."
          >
            <div className={styles.pair}>
              <div className={styles.pairItem}>
                <p className={styles.regionLabel}>In colour</p>
                <div className={styles.marks}>
                  {SEVERITY_MARKS.map((mark) => (
                    <StatusPill key={mark.tone} tone={mark.tone} label={mark.label} />
                  ))}
                </div>
              </div>
              <div className={styles.pairItem}>
                <p className={styles.regionLabel}>Hue removed</p>
                <div className={cx(styles.marks, styles.greyscale)}>
                  {SEVERITY_MARKS.map((mark) => (
                    <StatusPill key={mark.tone} tone={mark.tone} label={mark.label} />
                  ))}
                </div>
              </div>
            </div>
          </Region>

          <Region
            label="Register — column order only"
            note="Headers with no rows, deliberately. A blueprint that filled this table with
            plausible findings would be indistinguishable from a product that had found them, and
            the identifiers would be invented twice over — once as findings, once as CVEs."
          >
            {/* The caption stays the table's accessible name but is not shown: the region
                label above already says "column order only", and the two stacked read as a
                heading that lost its content. */}
            <Table
              caption="Findings — column order"
              columns={FINDING_COLUMNS}
              rows={[]}
              rowKey={(row) => row.id}
            />
          </Region>

          <Region label="What the region renders today">
            <UnavailableCapability label="Findings" />
          </Region>

          <Region
            label="Finding detail — evidence before verdict"
            note="The order is the argument. A detail screen that leads with a severity badge
            invites the reader to accept the verdict and skip the evidence, which is the opposite of
            what a practitioner hands a client."
          >
            <Slots
              items={[
                { name: 'What was observed', fills: 'Reserved — first, and given the width' },
                { name: 'Where', fills: 'Reserved — the asset, carried from the register' },
                { name: 'When', fills: 'Reserved — timestamp, in the register above' },
                {
                  name: 'How to reproduce',
                  fills: 'Reserved — the mono register, wrapping visibly',
                },
                {
                  name: 'Severity',
                  fills: 'One of the marks above — after the evidence, not before',
                },
              ]}
            />
          </Region>
        </BlueprintScreen>
      </Blueprint>

      {/* ---------------------------------------------------------------- */}

      <Blueprint
        id="bp-reports"
        title="Reports"
        lede="The FR-010 content priority drawn as an order rather than described as one. This is
        the screen where the category default is most tempting and most costly: a report that opens
        with a severity donut and a risk score has put two summaries in front of the evidence a
        client is paying to read."
      >
        <BlueprintScreen title="Reports" action={<Button variant="secondary">Export</Button>}>
          <Region label="Content priority — top of the page downward">
            <ol className={styles.priority}>
              {REPORT_PRIORITY.map((item) => (
                <li className={styles.priorityItem} key={item.title}>
                  <div className={styles.priorityBody}>
                    <p className={styles.priorityTitle}>{item.title}</p>
                    <p className={styles.note}>{item.why}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Region>

          <Region
            label="What this blueprint refuses"
            note="Stated here rather than left as an absence, because the next person to design this
            screen will be asked for a chart by someone, and an anti-goal that was only ever implied
            is one nobody can point at."
          >
            <Notice tone="info" title="No chart, no score, no stat-card row">
              A chart summarises what the reader should be reading directly, and a score invites
              them to stop there. Both displace evidence, which FR-010 forbids on exactly the screen
              where displacing it matters most.
            </Notice>
          </Region>

          <Region
            label="Evidence region — what it renders until findings exist"
            note="The same unavailable panel the dashboard uses. A report page that rendered an
            empty findings list instead would be claiming a clean result."
          >
            <UnavailableCapability label="Reports" />
          </Region>
        </BlueprintScreen>
      </Blueprint>
    </main>
  );
}

export default Styleguide;
