/**
 * T050 — application shell.
 *
 * The access token is held in memory only (research.md R11), so a page reload always
 * starts unauthenticated. Exchanging the HttpOnly refresh cookie for a new token is what
 * makes that invisible to the user rather than an unexpected sign-out on every refresh.
 *
 * **Corrected during the Phase 2–4 audit.** This file previously tracked auth state
 * itself — its own `useState`, its own `bootstrap()` call, its own `onAuthChange`
 * subscription — while `AuthProvider` in `services/auth.tsx` did all three as well, and
 * was never rendered. `SignIn.tsx` calls `useAuth()`, so navigating to `/sign-in` threw
 * "useAuth must be used inside an AuthProvider" in the real application. Every frontend
 * test mocked `useAuth`, and nothing rendered the real router, so nothing caught it.
 *
 * There is now one owner of auth state. Two places tracking the same thing is what
 * produced the bug, not an unlucky omission.
 */

import type { JSX } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter } from 'react-router-dom';

import { AppRoutes } from '@/routes';
import { AuthProvider, useAuth } from '@/services/auth';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (failureCount, error) => {
        // A 401 is handled by the refresh interceptor; retrying it here would just
        // hammer an endpoint that has already told us the session is gone.
        if (error instanceof Error && error.name === 'ApiError') return false;
        return failureCount < 2;
      },
    },
  },
});

/**
 * Inside the provider so it can read the restore state.
 *
 * The routes are held back until the restore settles. Rendering them early would flash
 * the sign-in page at a user who *is* signed in, every time they reload.
 */
function Shell(): JSX.Element {
  const { authenticated, ready } = useAuth();

  if (!ready) {
    return (
      <div role="status" aria-live="polite" className="app-loading">
        Restoring your session…
      </div>
    );
  }

  return <AppRoutes authenticated={authenticated} />;
}

export function App(): JSX.Element {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Shell />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
