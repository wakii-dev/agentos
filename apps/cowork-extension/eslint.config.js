// ESLint flat config cho apps/cowork-extension (TD-0422).
//
// Khuôn: services/bff/eslint.config.js (flat config, package hợp nhất
// `typescript-eslint`, `no-undef` tắt cho TS vì tsc làm việc đó tốt hơn).
// Khác bff một điểm: không có luật `process.env` — extension MV3 không có
// process; cấu hình đến từ manifest + khung native-messaging của host.
//
// File `.mjs`/`.js` (build script, lane E2E chạy bằng node + đoạn code nó đưa
// vào trình duyệt) được lint với globals node + `document`/`chrome`; `.ts` để
// tsc lo biến toàn cục (chrome, DOM, node).

import js from '@eslint/js';
import tseslint from 'typescript-eslint';

const NODE_GLOBALS = {
  console: 'readonly',
  process: 'readonly',
  URL: 'readonly',
  Buffer: 'readonly',
  setTimeout: 'readonly',
  clearTimeout: 'readonly',
  setInterval: 'readonly',
  clearInterval: 'readonly',
  fetch: 'readonly',
  URLSearchParams: 'readonly',
};

// Code the E2E lanes hand to the browser (`page.evaluate`, `serviceWorker.evaluate`)
// and the test-only foreign extension run in the page / extension, not in node.
const BROWSER_GLOBALS = { document: 'readonly', chrome: 'readonly' };

export default tseslint.config(
  {
    ignores: ['dist/**', 'coverage/**', 'node_modules/**', 'tests/e2e/dist-harness/**'],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.ts', 'tests/**/*.ts'],
    languageOptions: {
      parserOptions: { ecmaVersion: 'latest', sourceType: 'module' },
    },
    rules: {
      'no-undef': 'off',
      'no-unused-vars': 'off',
      // ignoreRestSiblings: `{ [KEY]: _dropped, ...rest }` is how a field is
      // stripped from a copy (record.ts `withLoginPhaseMarker`).
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', ignoreRestSiblings: true },
      ],
      '@typescript-eslint/consistent-type-imports': [
        'error',
        { prefer: 'type-imports', fixStyle: 'inline-type-imports' },
      ],
      eqeqeq: ['error', 'always'],
    },
  },
  {
    files: ['**/*.mjs', '**/*.js'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...NODE_GLOBALS, ...BROWSER_GLOBALS },
    },
  },
);
