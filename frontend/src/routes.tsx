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

import { DashboardPage } from './pages/Dashboard';
import { ConfirmEmailPage } from './pages/auth/ConfirmEmail';
import { ProjectsPage } from './pages/projects/Projects';
import { RegisterPage } from './pages/auth/Register';
import { ResetPasswordPage } from './pages/auth/ResetPassword';
import { SignInPage } from './pages/auth/SignIn';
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

export function AppRoutes({ authenticated }: { authenticated: boolean }): JSX.Element {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignInPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/confirm-email" element={<ConfirmEmailPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />

      <Route
        path="/"
        element={
          <RequireAuth authenticated={authenticated}>
            <DashboardPage />
          </RequireAuth>
        }
      />
      <Route
        path="/projects/*"
        element={
          <RequireAuth authenticated={authenticated}>
            <ProjectsPage />
          </RequireAuth>
        }
      />
      <Route
        path="/settings"
        element={
          <RequireAuth authenticated={authenticated}>
            <SettingsPage />
          </RequireAuth>
        }
      />
      <Route
        path="/settings/sessions"
        element={
          <RequireAuth authenticated={authenticated}>
            <SessionsPage />
          </RequireAuth>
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
