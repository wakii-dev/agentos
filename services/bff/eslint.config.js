// ESLint flat config cho services/bff.
//
// Giữ nguyên tinh thần của services/ui-v2/eslint.config.js (flat config,
// `no-undef` tắt cho TS vì tsc đã làm việc đó tốt hơn), khác hai điểm:
//   • dùng package hợp nhất `typescript-eslint` (cách cài hiện hành của v8)
//     thay cho cặp plugin+parser rời;
//   • thêm một guardrail của riêng tầng này: chỉ `src/config.ts` được đọc
//     `process.env` (rules §6.3). `scripts/lint-guardrails.sh` chỉ soi
//     `os.getenv` của Python, nên nếu không chặn ở đây thì luật "config tập
//     trung" sẽ không có ai giữ trong cây TypeScript.

import js from '@eslint/js';
import tseslint from 'typescript-eslint';

const PROCESS_ENV_RULE = [
  'error',
  {
    selector: "MemberExpression[object.name='process'][property.name='env']",
    message:
      'Chỉ src/config.ts được đọc process.env (rules §6.3 config tập trung). ' +
      'Khai biến mới trong src/config.ts rồi nhận qua BffConfig.',
  },
];

export default tseslint.config(
  { ignores: ['dist/**', 'coverage/**', 'node_modules/**'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.ts', 'test/**/*.ts', '*.config.ts'],
    languageOptions: {
      parserOptions: { ecmaVersion: 'latest', sourceType: 'module' },
    },
    rules: {
      // tsc + @types/node xử lý biến toàn cục (process, console, URL…);
      // no-undef của eslint chỉ sinh false-positive trên TS.
      'no-undef': 'off',
      'no-unused-vars': 'off',
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      '@typescript-eslint/consistent-type-imports': [
        'error',
        { prefer: 'type-imports', fixStyle: 'inline-type-imports' },
      ],
      'no-restricted-syntax': PROCESS_ENV_RULE,
      eqeqeq: ['error', 'always'],
      'no-console': ['error', { allow: ['error'] }],
    },
  },
  {
    // Ngoại lệ DUY NHẤT của luật trên — và lý do nó tồn tại nằm ngay trong file.
    files: ['src/config.ts'],
    rules: { 'no-restricted-syntax': 'off' },
  },
);
