/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// Single config file on purpose: vitest ships its own copy of vite, and a separate
// vitest.config.ts makes TypeScript compare two structurally-identical-but-distinct
// Vite type trees, which fails under `exactOptionalPropertyTypes`.
const here = dirname(fileURLToPath(import.meta.url));

/**
 * Where the dev proxy sends `/api`, `/health` and `/ready`.
 *
 * Read from the environment because the port is not always free: on 2026-08-11 an
 * unrelated container held 8000, and until this was a variable the API could move with
 * `scripts/dev.ps1 -BackendPort` while the UI could not follow it — so the stack ran
 * API-only on any machine where 8000 happened to be taken. Carried as an open item in
 * `PROJECT-LOG.md` since 2026-08-10; closed here because it blocked verifying US2's screens
 * in a real browser.
 *
 * `127.0.0.1` rather than `localhost` on purpose. Node resolves `localhost` to `::1`
 * first, so any other process holding IPv6 on that port — a WSL port relay is the usual
 * one — silently answers the proxy instead of uvicorn, and the auth calls fail against a
 * stranger's 404 rather than our API.
 */
const apiTarget = `http://127.0.0.1:${process.env['RECON_API_PORT'] ?? '8000'}`;

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  resolve: {
    alias: { '@': resolve(here, './src') },
  },
  server: {
    port: 5173,
    proxy: {
      // Same-origin in dev so the HttpOnly, SameSite=Strict refresh cookie is sent.
      // See `apiTarget` above for where it points and why that is a variable.
      '/api': { target: apiTarget, changeOrigin: true },
      '/health': { target: apiTarget, changeOrigin: true },
      '/ready': { target: apiTarget, changeOrigin: true },
    },
  },
  // T137 — production build.
  //
  // The bundle is served from the same origin as the API, which is not a
  // deployment convenience but a requirement: the refresh token is an HttpOnly
  // `SameSite=Strict` cookie, and a cross-origin bundle would never receive it.
  // That is why there is no `base` pointing at a CDN host here — putting the
  // assets on a separate origin silently breaks session persistence, the same
  // failure mode the Dockerfile records for a missing TLS terminator.
  build: {
    outDir: 'dist',
    // Matches the `tsconfig.json` target. Browsers older than this cannot run
    // the app anyway, and transpiling further down only grows the bundle.
    target: 'es2022',
    // `hidden` emits the maps but omits the `//# sourceMappingURL` comment, so
    // a browser never fetches them and a casual reader of the deployed bundle
    // gets minified output. Error tracking can still symbolicate by uploading
    // the maps out of band. Plain `true` in dev keeps stack traces readable.
    sourcemap: mode === 'production' ? 'hidden' : true,
    minify: 'esbuild',
    cssCodeSplit: true,
    rollupOptions: {
      output: {
        // React and the router change on their own cadence, not with app code,
        // so splitting them keeps the long-lived chunk cacheable across
        // deploys. Everything else is small enough that further splitting
        // costs more round trips than it saves bytes.
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
          query: ['@tanstack/react-query'],
          forms: ['react-hook-form', '@hookform/resolvers', 'zod'],
        },
      },
    },
  },
  // Strip `debugger` from production output. `console` is deliberately kept:
  // `frontend/src` has no `console.*` calls today, so dropping it would buy
  // nothing, and a blanket drop is the kind of setting that later hides the
  // one error report someone needed.
  esbuild: mode === 'production' ? { drop: ['debugger' as const] } : {},
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    include: ['tests/**/*.test.{ts,tsx}'],
    coverage: {
      // T049 — the frontend holds the in-memory token store and the refresh
      // interceptor. Gating only the backend would leave security-relevant code
      // unmeasured, so the constitution's 80% floor applies here too.
      provider: 'v8',
      reporter: ['text', 'lcov'],
      include: ['src/**/*.{ts,tsx}'],
      // `pages/styleguide` joins `main.tsx` here for the same reason: it is not part of
      // the shipped application. `routes.tsx` mounts it behind `import.meta.env.DEV`, so
      // Rollup drops it from a production build entirely, and measuring a review surface
      // that no user can reach would buy a number rather than a guarantee.
      exclude: [
        'src/**/*.d.ts',
        'src/main.tsx',
        'src/vite-env.d.ts',
        'src/pages/styleguide/**',
      ],
      thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
    },
  },
}));
