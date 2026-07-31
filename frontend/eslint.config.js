import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  // Replaces .eslintignore, which flat config no longer reads.
  { ignores: ['dist', 'coverage', 'node_modules', '*.min.js'] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.strictTypeChecked],
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
      parserOptions: { project: ['./tsconfig.json'], tsconfigRootDir: import.meta.dirname },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      // The access token is held in memory only (research.md R11). Persisting it to
      // web storage is exactly the XSS-theft path that decision exists to close.
      'no-restricted-globals': [
        'error',
        { name: 'localStorage', message: 'Never store tokens in localStorage — see research.md R11.' },
        { name: 'sessionStorage', message: 'Never store tokens in sessionStorage — see research.md R11.' },
      ],
    },
  },
  {
    // The test that proves nothing is written to web storage has to read it.
    // Banning the API here would make the guarantee unverifiable.
    files: ['tests/**/*.{ts,tsx}'],
    rules: { 'no-restricted-globals': 'off' },
  },
  {
    files: ['*.config.ts'],
    rules: { '@typescript-eslint/triple-slash-reference': 'off' },
  },
);
