/**
 * T016 — the Tabs primitive.
 *
 * Implements the ARIA tabs pattern properly, which is mostly about the keyboard:
 *
 * - **Roving tabindex.** Exactly one tab is in the page's tab order at a time, so Tab
 *   moves *past* the tablist rather than through every tab in it. A tablist of eight that
 *   costs eight Tab presses to skip is the usual failure.
 * - **Arrow keys move and select**, wrapping at both ends; Home and End jump to the first
 *   and last enabled tab. Disabled tabs are skipped rather than being focus traps.
 * - Automatic activation (selection follows focus) because these panels are already
 *   rendered — the pattern ARIA reserves manual activation for is the expensive one.
 *
 * Panels are rendered by the caller through `TabPanel`, which shares this component's id
 * convention. Two components rather than one because the panel's content is the page's, and
 * a Tabs that took `ReactNode` per item would make every screen build its panels eagerly.
 */

import { useRef } from 'react';
import type { JSX, KeyboardEvent, ReactNode } from 'react';

import { cx } from '../lib/ui';
import type { DemoState } from '../lib/ui';
import styles from './Tabs.module.css';

export interface TabItem {
  value: string;
  label: string;
  disabled?: boolean;
  /** Styleguide only — pins a pseudo-class state. See `lib/ui.ts`. */
  demoState?: DemoState;
}

export interface TabsProps {
  /** Namespaces the generated tab and panel ids. Must be unique on the page. */
  id: string;
  /** Names the tablist for assistive technology — "Project views", not "Tabs". */
  label: string;
  items: TabItem[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
}

/* The id convention `Tabs` and `TabPanel` share. Not exported: a caller that needed to
 * build one of these ids by hand would be a sign the two components should have been given
 * the relationship instead. */
const tabId = (id: string, value: string): string => `${id}-tab-${value}`;
const tabPanelId = (id: string, value: string): string => `${id}-panel-${value}`;

export function Tabs({ id, label, items, value, onChange, className }: TabsProps): JSX.Element {
  const refs = useRef(new Map<string, HTMLButtonElement>());

  const enabled = items.filter((item) => item.disabled !== true);

  function moveTo(target: TabItem | undefined): void {
    if (target === undefined) return;
    onChange(target.value);
    // Focus follows selection, so the arrow keys move the user rather than only the
    // highlight. Without this the roving tabindex updates and the focus stays behind.
    refs.current.get(target.value)?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>): void {
    const here = enabled.findIndex((item) => item.value === value);
    if (here === -1) return;

    switch (event.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        event.preventDefault();
        moveTo(enabled[(here + 1) % enabled.length]);
        break;
      case 'ArrowLeft':
      case 'ArrowUp':
        event.preventDefault();
        moveTo(enabled[(here - 1 + enabled.length) % enabled.length]);
        break;
      case 'Home':
        event.preventDefault();
        moveTo(enabled[0]);
        break;
      case 'End':
        event.preventDefault();
        moveTo(enabled[enabled.length - 1]);
        break;
      default:
        break;
    }
  }

  return (
    <div role="tablist" aria-label={label} className={cx(styles.tablist, className)}>
      {items.map((item) => {
        const selected = item.value === value;
        const disabled = item.disabled === true;

        return (
          <button
            key={item.value}
            type="button"
            role="tab"
            id={tabId(id, item.value)}
            aria-controls={tabPanelId(id, item.value)}
            aria-selected={selected}
            disabled={disabled}
            // The roving part: only the selected tab is reachable by Tab.
            tabIndex={selected ? 0 : -1}
            ref={(node) => {
              if (node === null) refs.current.delete(item.value);
              else refs.current.set(item.value, node);
            }}
            className={styles.tab}
            data-demo-state={item.demoState}
            onClick={() => { onChange(item.value); }}
            onKeyDown={onKeyDown}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}

export interface TabPanelProps {
  /** The same `id` passed to `Tabs`. */
  id: string;
  value: string;
  children: ReactNode;
  className?: string;
}

export function TabPanel({ id, value, children, className }: TabPanelProps): JSX.Element {
  return (
    <div
      role="tabpanel"
      id={tabPanelId(id, value)}
      aria-labelledby={tabId(id, value)}
      // Focusable so a keyboard user landing on the panel can scroll it, per the ARIA
      // authoring practices. Harmless when the panel contains its own controls.
      tabIndex={0}
      className={cx(styles.panel, className)}
    >
      {children}
    </div>
  );
}
