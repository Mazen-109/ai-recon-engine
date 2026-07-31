/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// Single config file on purpose: vitest ships its own copy of vite, and a separate
// vitest.config.ts makes TypeScript compare two structurally-identical-but-distinct
// Vite type trees, which fails under `exactOptionalPropertyTypes`.
const here = dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': resolve(here, './src') },
  },
  server: {
    port: 5173,
    proxy: {
      // Same-origin in dev so the HttpOnly, SameSite=Strict refresh cookie is sent.
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
      '/health': { target: 'http://localhost:8000', changeOrigin: true },
      '/ready': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
  },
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
      exclude: ['src/**/*.d.ts', 'src/main.tsx', 'src/vite-env.d.ts'],
      thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
    },
  },
});
