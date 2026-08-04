/**
 * T023 — the signed-in workspace shell.
 *
 * The persistent frame around every protected route: the mark, global navigation, the
 * tenant Readout, and account access. It renders *around* unchanged routes — no path, no
 * guard and no redirect is touched, which is why it is a wrapper component rather than a
 * react-router layout route. A layout route would have restructured the table in
 * `routes.tsx` into a nested one, and "the route table looks different but behaves the
 * same" is a claim that needs proving rather than asserting.
 *
 * ## It does not render `<main>`
 *
 * Each page already renders its own, and two nested `<main>` elements is a landmark error
 * axe reports — `a11y.test.tsx` runs axe over these screens. So the shell contributes
 * `<header>` (banner), `<nav>`, and the Readout's region, and the page's `<main>` sits
 * inside the content area unchanged.
 *
 * ## Where the organization name comes from
 *
 * `GET /me` through `services/account.ts`, which every signed-in screen's data already
 * flows through — no endpoint is added. It follows the `useState` + `useEffect` +
 * service-module shape every other page here uses rather than TanStack Query: the
 * `QueryClientProvider` is mounted in `App.tsx` but **no page in this codebase calls
 * `useQuery`**, and `shell.test.tsx` renders `AppRoutes` without a client. A `useQuery`
 * here would have thrown in exactly the file that exists to catch a shell that throws.
 *
 * ## A failed `/me` shows "Unavailable", not a name
 *
 * Organizations are a hard tenant boundary and this strip is the interface's answer to the
 * CR-Tenancy obligation. The failure mode that matters is not an empty strip — it is a
 * *stale or wrong* one, because a consultant with three engagements open acts on what it
 * says. So the strip states that it does not know, and never falls back to a remembered
 * value.
 *
 * ## The project slot is empty on purpose
 *
 * There is no current-project concept in this product yet: `/projects/*` renders one list
 * page, there is no detail route, no route parameter, and nothing in `currentUserSchema`
 * carries a selection. Inventing one — defaulting to the first project, or reading the last
 * visited from storage — would put a value in the one place the design forbids ambiguity.
 * The slot is reserved and says it is unset, which is what `ReadoutItem.placeholder` is
 * for. Selection arrives with the specs that give a project something to contain.
 */

import { useCallback, useEffect, useState } from 'react';
import type { JSX, ReactNode } from 'react';
import { Link, NavLink } from 'react-router-dom';

import { Button } from './Button';
import { InstrumentPanel } from './InstrumentPanel';
import { Notice } from './Notice';
import { Readout } from './Readout';
import type { ReadoutItem } from './Readout';
import { Wordmark } from './Wordmark';
import { fetchCurrentUser } from '../services/account';
import type { CurrentUser } from '../services/account';
import { useAuth } from '../services/auth';
import { cx } from '../lib/ui';
import styles from './WorkspaceShell.module.css';

interface NavItem {
  to: string;
  label: string;
  /**
   * Exact match only.
   *
   * Stated explicitly on `/` rather than relied upon: react-router already declines to
   * mark the root active on `/settings`, because its prefix test requires the next
   * character to be a segment boundary and `s` is not one — verified by removing this
   * flag and watching the active-link tests still pass. So it is not load-bearing today.
   * It is kept because it makes the intent legible at the call site and would become
   * load-bearing the moment this entry pointed at a real prefix, which is the edit
   * someone will eventually make.
   */
  end?: boolean;
}

const NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/projects', label: 'Projects' },
  { to: '/settings', label: 'Account' },
];

export function WorkspaceShell({ children }: { children: ReactNode }): JSX.Element {
  const { signOut } = useAuth();

  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loadingUser, setLoadingUser] = useState(true);
  const [contextUnavailable, setContextUnavailable] = useState(false);

  const [signingOut, setSigningOut] = useState(false);
  const [signOutFailed, setSignOutFailed] = useState(false);

  useEffect(() => {
    // The same `cancelled` guard `AuthProvider` uses: the shell unmounts the moment a
    // session ends, and a resolve landing after that would write state into nothing.
    let cancelled = false;
    void fetchCurrentUser()
      .then((me) => {
        if (!cancelled) setUser(me);
      })
      .catch(() => {
        if (!cancelled) setContextUnavailable(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingUser(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const onSignOut = useCallback(() => {
    setSigningOut(true);
    setSignOutFailed(false);
    // `.catch` is terminal here, never `.finally`: `.finally` re-throws rather than
    // handling, which is how `ResetPassword.tsx` turned a failed request into an unhandled
    // rejection and a non-zero exit from the frontend suite.
    //
    // Nothing resets `signingOut` on the success path, and that is deliberate — a
    // successful sign-out flips `authenticated`, which redirects to `/sign-in` and unmounts
    // this component. Resetting there would be a write to an unmounted tree.
    void signOut().catch(() => {
      setSignOutFailed(true);
      setSigningOut(false);
    });
  }, [signOut]);

  const items: ReadoutItem[] = [
    {
      label: 'Organization',
      value: user?.organization.name ?? '',
      placeholder: contextUnavailable ? 'Unavailable' : 'Not set',
      // The tenant boundary. Marked even when the value is unavailable: the slot is still
      // the one that decides whose data this is, and an unmarked strip during a failed load
      // would be the moment the question matters most.
      tenant: true,
    },
    { label: 'Project', value: '', placeholder: 'None selected' },
  ];

  return (
    <div className={styles.shell}>
      <header className={styles.masthead}>
        <Link to="/" className={styles.markLink}>
          <Wordmark size="sm" />
        </Link>

        <nav aria-label="Workspace" className={styles.nav}>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end ?? false}
              // NavLink sets `aria-current="page"` on the active link itself; the stylesheet
              // marks it with the accent rule *and* weight, never colour alone.
              className={({ isActive }) => cx(styles.navLink, isActive ? styles.navLinkActive : undefined)}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        {/* The instrument panel sits before sign-out, so the destructive-adjacent control
            stays last in the cluster and last in the tab order through it. FR-007 wants
            appearance and density reachable from every signed-in screen, and the shell is
            the one component every signed-in screen already has. */}
        <div className={styles.account}>
          <InstrumentPanel />
          <Button onClick={onSignOut} loading={signingOut}>
            Sign out
          </Button>
        </div>
      </header>

      <Readout label="Current context" items={items} loading={loadingUser} />

      {signOutFailed ? (
        <Notice tone="error" alert className={cx(styles.signOutError)}>
          We could not end your session. Check your connection and try again.
        </Notice>
      ) : null}

      <div className={styles.content}>{children}</div>
    </div>
  );
}
