/**
 * T050 — routing and the authenticated-route guard.
 *
 * The guard is a usability control, not a security one: it decides what to render,
 * while the server decides what the caller may actually read. Every protected route
 * still authorizes on (actor, organization, resource) server-side, so a user who
 * defeats this guard in devtools gains nothing.
 *
 * **Every route now renders a real page.** The `Placeholder` component that held the
 * shell together from Phase 2 is gone, along with the last route using it — US4 was the
 * final story to replace one.
 *
 * Worth a note because the placeholders were a failure mode as well as a scaffold: a page
 * can be written, tested in isolation, and never reached, and this file plus `App.tsx`
 * are exactly where that hid once before — the `AuthProvider` that was never mounted
 * while `SignIn` called `useAuth`, which made `/sign-in` throw in the real application
 * while every page test passed. A placeholder shares its heading with the page it stands
 * in for, so asserting the heading does not distinguish them; `shell.test.tsx` asserts
 * the placeholder's *body text* is absent instead.
 */

import { Suspense, lazy } from 'react';
import type { JSX } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { WorkspaceShell } from './components/WorkspaceShell';
import { DashboardPage } from './pages/Dashboard';
import { CancelRecoveryPage } from './pages/auth/CancelRecovery';
import { ConfirmEmailPage } from './pages/auth/ConfirmEmail';
import { GrantsPage } from './pages/grants/Grants';
import { ProjectsPage } from './pages/projects/Projects';
import { RegisterPage } from './pages/auth/Register';
import { ResetPasswordPage } from './pages/auth/ResetPassword';
import { ScanDetailPage } from './pages/scans/ScanDetail';
import { SecondFactorPage } from './pages/auth/SecondFactor';
import { StartRecoveryPage } from './pages/auth/StartRecovery';
import { SignInPage } from './pages/auth/SignIn';
import { EnrollFactorPage } from './pages/settings/EnrollFactor';
import { SecurityPage } from './pages/settings/Security';
import { SessionsPage } from './pages/settings/Sessions';
import { SettingsPage } from './pages/settings/Settings';

/**
 * T021 — the styleguide, mounted in development only.
 *
 * The ternary is what makes "dev-only" true of the *bundle* and not merely of the routing
 * table. Vite replaces `import.meta.env.DEV` with the literal `false` in a production
 * build, so this collapses to `null`, the dynamic `import()` becomes unreachable, and
 * Rollup drops the module and its stylesheet rather than emitting a chunk nothing loads.
 * Written as a static import guarded at the JSX below, the page would ship to every user.
 *
 * It adds a path. It changes none: no existing route, guard, or redirect is touched, and
 * `/_styleguide` cannot collide with a real one — the leading underscore is reserved for
 * exactly this, and the catch-all below still swallows everything else.
 */
const StyleguidePage = import.meta.env.DEV
  ? lazy(() => import('./pages/styleguide/Styleguide'))
  : null;

interface GuardProps {
  authenticated: boolean;
  children: JSX.Element;
}

function RequireAuth({ authenticated, children }: GuardProps): JSX.Element {
  const location = useLocation();
  if (!authenticated) {
    // Preserve where they were headed so sign-in can return them there.
    return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />;
  }
  return children;
}

/**
 * T023 — the guard, then the frame.
 *
 * `RequireAuth` is untouched and still decides everything; this only says what a permitted
 * route renders *inside*. The order matters and is the whole reason this is a component
 * rather than a react-router layout route: the shell fetches `/me`, so mounting it outside
 * the guard would fire an authenticated request for a visitor who is about to be redirected
 * to sign-in.
 *
 * A layout route would have been the idiomatic v6 spelling and was rejected: it turns four
 * sibling routes into a nested tree, and "the table is shaped differently but every path,
 * guard and redirect still behaves identically" is a claim that needs proving. This
 * composes at the element, so each `path` below is character-for-character what it was.
 */
function Protected({ authenticated, children }: GuardProps): JSX.Element {
  return (
    <RequireAuth authenticated={authenticated}>
      <WorkspaceShell>{children}</WorkspaceShell>
    </RequireAuth>
  );
}

export function AppRoutes({ authenticated }: { authenticated: boolean }): JSX.Element {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignInPage />} />
      <Route path="/sign-in/second-factor" element={<SecondFactorPage />} />
      <Route path="/sign-in/recover" element={<StartRecoveryPage />} />
      <Route path="/recovery/cancel" element={<CancelRecoveryPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/confirm-email" element={<ConfirmEmailPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />

      <Route
        path="/"
        element={
          <Protected authenticated={authenticated}>
            <DashboardPage />
          </Protected>
        }
      />
      <Route
        path="/projects/*"
        element={
          <Protected authenticated={authenticated}>
            <ProjectsPage />
          </Protected>
        }
      />
      {/* Top-level rather than nested under a project: a grant is organization-scoped,
          because one program's scope routinely covers targets in several projects. */}
      <Route
        path="/grants"
        element={
          <Protected authenticated={authenticated}>
            <GrantsPage />
          </Protected>
        }
      />
      {/* Spec 004. One path, the scan named by `?id=` — see `ScanDetail.tsx` for why. */}
      <Route
        path="/scans"
        element={
          <Protected authenticated={authenticated}>
            <ScanDetailPage />
          </Protected>
        }
      />
      <Route
        path="/settings"
        element={
          <Protected authenticated={authenticated}>
            <SettingsPage />
          </Protected>
        }
      />
      <Route
        path="/settings/sessions"
        element={
          <Protected authenticated={authenticated}>
            <SessionsPage />
          </Protected>
        }
      />
      {/* Spec 005. The kind being enrolled is `?kind=`, so one path serves every kind. */}
      <Route
        path="/settings/security"
        element={
          <Protected authenticated={authenticated}>
            <SecurityPage />
          </Protected>
        }
      />
      <Route
        path="/settings/security/enroll"
        element={
          <Protected authenticated={authenticated}>
            <EnrollFactorPage />
          </Protected>
        }
      />

      {StyleguidePage !== null ? (
        <Route
          path="/_styleguide"
          element={
            <Suspense fallback={<div className="app-loading">Loading the styleguide…</div>}>
              <StyleguidePage />
            </Suspense>
          }
        />
      ) : null}

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
