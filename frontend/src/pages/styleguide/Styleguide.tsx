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

import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Filter } from '../../components/Filter';
import { Notice } from '../../components/Notice';
import { Readout } from '../../components/Readout';
import { Skeleton } from '../../components/Skeleton';
import { StatusPill } from '../../components/StatusPill';
import type { StatusTone } from '../../components/StatusPill';
import { Table } from '../../components/Table';
import type { Column } from '../../components/Table';
import { TabPanel, Tabs } from '../../components/Tabs';
import { Wordmark } from '../../components/Wordmark';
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
    id: 'violet-indigo',
    name: 'Violet-indigo',
    note: 'The working direction, carried from the chosen world. Not chosen — it cleared the 3:1 non-text floor on the dark grounds with the least room of the two serious candidates (3.38:1 and 3.16:1).',
    light: '#4f34d6',
    dark: '#6247e8',
  },
  {
    id: 'indigo-deep',
    name: 'Deep indigo',
    note: 'Chosen 2026-08-03. Cooler and bluer, and stronger as a rule on the dark grounds where the accent has least room. It sits nearer --status-pending, which is why that was checked: the accent is only ever a fill or a rule and a status colour is only ever text, so the two never carry the same kind of mark.',
    light: '#3730c7',
    dark: '#5b57e0',
    chosen: true,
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

const SPECIMEN_ROWS: SpecimenRow[] = [
  {
    id: 'r1',
    source: 'Manual entry',
    target: 'app.staging.internal.example.com',
    tone: 'verified',
    status: 'Ownership proven',
    when: '2026-08-01 09:14',
    next: 'Ready to scope',
  },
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
  {
    id: 'r4',
    source: 'Imported list',
    target: `verylongsubdomain.${'a'.repeat(63)}.${'b'.repeat(63)}.example.com`,
    tone: 'danger',
    status: 'Attestation expired',
    when: '2026-07-28 16:20',
    next: 'Re-attest authorization',
  },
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
  { key: 'target', header: 'Asset', render: (row) => row.target, monumental: true, technical: true },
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
  { key: 'when', header: 'Last change', render: (row) => <span className={styles.timestamp}>{row.when}</span> },
  { key: 'next', header: 'Next action', render: (row) => row.next },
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
 * The page.
 * ------------------------------------------------------------------ */

type Appearance = 'system' | 'light' | 'dark';
type Density = 'comfortable' | 'compact';

export function Styleguide(): JSX.Element {
  const [appearance, setAppearance] = useState<Appearance>('dark');
  const [density, setDensity] = useState<Density>('comfortable');
  const [tokens, setTokens] = useState<Record<string, string>>({});

  const [query, setQuery] = useState('');
  const [facets, setFacets] = useState<string[]>(['verified']);
  const [tab, setTab] = useState('states');
  const [selectedRow, setSelectedRow] = useState('r1');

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

  return (
    <main className={styles.page}>
      <header className={styles.masthead}>
        <Wordmark size="lg" />
        <div>
          <h1 className={styles.title}>Specimen</h1>
          <p className={styles.lede}>
            Spec 002 · every pattern, every state. Development only — this route does not exist in a
            production build.
          </p>
        </div>
      </header>

      {/* ---------------------------------------------------------------- */}

      <div className={styles.instruments}>
        <fieldset className={styles.fieldset}>
          <legend className={styles.legend}>Appearance</legend>
          {(['system', 'light', 'dark'] as const).map((option) => (
            <label className={styles.choice} key={option}>
              <input
                type="radio"
                name="styleguide-appearance"
                value={option}
                checked={appearance === option}
                onChange={() => { setAppearance(option); }}
              />
              {option}
            </label>
          ))}
        </fieldset>

        <fieldset className={styles.fieldset}>
          <legend className={styles.legend}>Density</legend>
          {(['comfortable', 'compact'] as const).map((option) => (
            <label className={styles.choice} key={option}>
              <input
                type="radio"
                name="styleguide-density"
                value={option}
                checked={density === option}
                onChange={() => { setDensity(option); }}
              />
              {option}
            </label>
          ))}
        </fieldset>

        <p className={styles.note}>
          The four combinations are reviewed by switching, not side by side — the token layer is
          root-scoped by contract. See this file&rsquo;s header.
        </p>
      </div>

      {/* ---------------------------------------------------------------- */}

      <Section
        id="accent"
        title="Accent candidates — the R11 decision, closed"
        lede="Deep indigo was chosen here on 2026-08-03 and now ships in tokens.css. The three
        rejected candidates stay rendered beside it on purpose: a decision with its alternatives
        deleted is indistinguishable from a default nobody examined, and the next person to want the
        accent changed deserves to see what was already looked at."
      >
        <div className={styles.candidates}>
          {ACCENT_CANDIDATES.map((candidate) => {
            const value = isDark ? candidate.dark : candidate.light;
            return (
              <article
                className={styles.candidate}
                key={candidate.id}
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
                    <dt>Against the destructive action</dt>
                    <dd>
                      {formatRatio(ratio(value, token('--action-destructive')))} · higher is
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

      <Section id="wordmark" title="Wordmark" lede="Typographic, in the product's own display face.">
        <Specimen state="small — workspace shell">
          <Wordmark />
        </Specimen>
        <Specimen state="large — signed-out frame">
          <Wordmark size="lg" />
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
          noun="assets"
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
          onRowActivate={(row) => { setSelectedRow(row.id); }}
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
    </main>
  );
}

export default Styleguide;
