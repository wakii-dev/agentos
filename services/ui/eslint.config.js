import tsParser from '@typescript-eslint/parser';
import tsEslintPlugin from '@typescript-eslint/eslint-plugin';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import reactHooks from 'eslint-plugin-react-hooks';
import unusedImports from 'eslint-plugin-unused-imports';

export default [
  {
    files: ['src/**/*.{ts,tsx,js,jsx}'],
    ignores: ['src/components/ui/**', 'src/components/ai/ChatSidebar.tsx'],
    languageOptions: {
      parser: tsParser,
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: {
      '@typescript-eslint': tsEslintPlugin,
      'jsx-a11y': jsxA11y,
      'react-hooks': reactHooks,
      'unused-imports': unusedImports,
    },
    rules: {
      // Existing rules (preserved)
      'no-restricted-syntax': [
        'error',
        {
          selector: "Literal[value=/\\b(bg|text|border|ring|from|to|via|outline|divide|placeholder|caret|fill|stroke|shadow|decoration)-(red|green|blue|amber|yellow|orange|zinc|gray|slate|emerald|rose|sky|indigo|purple|pink|cyan|teal|violet|fuchsia|lime|stone|neutral)-\\d+\\b/]",
          message: 'Cấm raw Tailwind palette. Dùng semantic tokens (bg-status-ok-bg, text-accent...). Xem docs/conventions/frontend-architecture.md.',
        },
        {
          selector: "AssignmentExpression[left.object.property.name='location'][left.property.name='href'][right.value=/^\\/(?!api\\/auth\\/sso)/]",
          message: 'Cấm window.location.href intra-app. Dùng useNavigate() từ react-router-dom.',
        },
        // Stage 7 D4.2 — legacy CSS classes banned (Phase 4 CI enforcement).
        // The 7 broken pages from §11.1 used these undefined utility names; after the
        // 2026-05-22 cleanup they no-op. Block them at lint time so they cannot return.
        // Word-boundary match prevents collisions with valid Tailwind utilities
        // (e.g. `gap-4`, `mb-6`, `text-heading` is not a real utility).
        {
          selector: "Literal[value=/\\b(page-container|text-heading-lg|text-heading-md|input-field|wizard-header|step-list|gap-md|gap-lg|mb-md|mb-lg|p-md|p-lg)\\b/]",
          message: 'Legacy CSS class banned (Stage 7 D4.2). Dùng semantic tokens + Tailwind utilities (gap-4, mb-6, p-6, foundation/PageHeader, ui/Input). Xem docs/conventions/design-system.md §12.',
        },
        {
          selector: "TemplateElement[value.raw=/\\b(page-container|text-heading-lg|text-heading-md|input-field|wizard-header|step-list|gap-md|gap-lg|mb-md|mb-lg|p-md|p-lg)\\b/]",
          message: 'Legacy CSS class banned in template literal (Stage 7 D4.2). Dùng semantic tokens + Tailwind utilities. Xem docs/conventions/design-system.md §12.',
        },
      ],
      'no-restricted-globals': [
        'error',
        { name: '__dirname', message: 'Use import.meta.url instead.' },
      ],
      // NEW rules
      '@typescript-eslint/no-explicit-any': 'error',
      'no-unused-vars': 'off',
      'unused-imports/no-unused-imports': 'error',
      'unused-imports/no-unused-vars': ['warn', { vars: 'all', varsIgnorePattern: '^_', args: 'after-used', argsIgnorePattern: '^_' }],
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',
      'jsx-a11y/label-has-associated-control': 'error',
      'jsx-a11y/aria-props': 'error',
      'no-console': 'warn',
      'no-restricted-imports': ['error', {
        paths: [{ name: 'next-themes', message: 'Use @/lib/theme instead.' }],
      }],
    },
  },
  // Exclusion for shadcn ui components — DO NOT MODIFY these files
  {
    files: ['src/components/ui/**/*.{ts,tsx}'],
    languageOptions: {
      parser: tsParser,
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: {
      '@typescript-eslint': tsEslintPlugin,
      'jsx-a11y': jsxA11y,
      'react-hooks': reactHooks,
      'unused-imports': unusedImports,
    },
    rules: {
      '@typescript-eslint/no-explicit-any': 'off',
      'jsx-a11y/label-has-associated-control': 'off',
      'jsx-a11y/aria-props': 'off',
      'no-console': 'off',
      'unused-imports/no-unused-imports': 'off',
      'unused-imports/no-unused-vars': 'off',
    },
  },
  // Test files — relax no-explicit-any (test fixtures may use any)
  {
    files: ['src/__tests__/**/*.{ts,tsx}', 'src/**/*.test.{ts,tsx}', 'src/**/*.spec.{ts,tsx}'],
    languageOptions: {
      parser: tsParser,
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: {
      '@typescript-eslint': tsEslintPlugin,
      'unused-imports': unusedImports,
    },
    rules: {
      '@typescript-eslint/no-explicit-any': 'off',
    },
  },
];
