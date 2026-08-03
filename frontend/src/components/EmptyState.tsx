/**
 * T107 — first-run empty state and unavailable panels (FR-023, US3 scenarios 1 and 4).
 *
 * Two components that look similar and mean opposite things, which is the whole reason
 * they live in one file where the difference is visible:
 *
 * - `FirstRunEmptyState` says **"there is nothing here yet, and here is what to do"**.
 *   The capability exists; the user has not used it. It gets a call to action.
 * - `UnavailableCapability` says **"this cannot be measured yet"**. The capability does
 *   not exist. It gets no call to action, because there is no action.
 *
 * `UnavailableCapability` renders no numeral, and that is a hard rule rather than a
 * stylistic one. `0 findings` does not read as "not built yet" — it reads as *"we looked
 * and found no vulnerabilities"*, which on an attack-surface product is a false safety
 * claim. The component therefore accepts no count prop, and the backend's
 * `UnavailablePanel` carries no count field, so neither layer can express the number even
 * by mistake. `frontend/tests/dashboard.test.tsx` asserts no digit reaches the DOM.
 */

import type { JSX, ReactNode } from 'react';

import styles from './EmptyState.module.css';

interface FirstRunEmptyStateProps {
  title: string;
  message: string;
  action?: ReactNode;
}

export function FirstRunEmptyState({
  title,
  message,
  action,
}: FirstRunEmptyStateProps): JSX.Element {
  return (
    <div data-testid="first-run-empty-state" className={styles.firstRun}>
      <h3 className={styles.firstRunTitle}>{title}</h3>
      <p className={styles.firstRunMessage}>{message}</p>
      {/* Wrapped rather than styled in place: the action is a `<Link>` supplied by the
          caller, and the wrapper is what lets this file give it the primary affordance
          without taking a class name on a node it does not own.

          Rendered unconditionally, with `:empty` in the stylesheet collapsing it when the
          optional action is absent. The conditional spelling would put a branch here that
          no caller exercises — every call site passes an action — and an untested branch
          in a component is how this codebase has repeatedly grown paths nobody runs. */}
      <div className={styles.firstRunAction}>{action}</div>
    </div>
  );
}

interface UnavailableCapabilityProps {
  /** Panel heading, e.g. "Scans". */
  label: string;
}

export function UnavailableCapability({ label }: UnavailableCapabilityProps): JSX.Element {
  const slug = label.toLowerCase();
  return (
    <section
      aria-labelledby={`${slug}-panel-heading`}
      data-unavailable-panel={label}
      className={styles.unavailable}
    >
      <h3 id={`${slug}-panel-heading`} className={styles.unavailableTitle}>
        {label}
      </h3>
      {/*
        No count, no placeholder dash, no skeleton bar shaped like a number — and no
        version reference either. The server sends `available_in` ("spec-004"), but
        rendering it as "Arrives in Spec 3" would put a digit in this panel, and
        "Scans · 3" is one careless glance from "Scans · arrives in Spec 3". The copy
        below states a reason and a rough when, in words.
      */}
      <p className={styles.unavailableState}>Not available yet.</p>
      <p className={styles.unavailableReason}>
        Arrives with a later release. Nothing has been measured, so there is nothing to report.
      </p>
    </section>
  );
}
