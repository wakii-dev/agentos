import js from "@eslint/js";
import tseslint from "@typescript-eslint/eslint-plugin";
import tsparser from "@typescript-eslint/parser";
import reactHooks from "eslint-plugin-react-hooks";

export default [
  { ignores: ["dist/**", "node_modules/**"] },
  js.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    languageOptions: {
      parser: tsparser,
      parserOptions: { ecmaVersion: "latest", sourceType: "module", ecmaFeatures: { jsx: true } },
      globals: { window: "readonly", document: "readonly", localStorage: "readonly", fetch: "readonly", WebSocket: "readonly", console: "readonly", setTimeout: "readonly", FormData: "readonly", URLSearchParams: "readonly", atob: "readonly", URL: "readonly", crypto: "readonly" },
    },
    plugins: { "@typescript-eslint": tseslint, "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // TypeScript compiler xử lý biến/kiểu undefined — no-undef gây false-positive
      // với DOM lib types (HTMLButtonElement, RequestInit, ...). Tắt cho TS.
      "no-undef": "off",
      "no-unused-vars": "off",
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
      // react-hooks v7 rule thử nghiệm (không phải rules-of-hooks lõi): quá nghiêm với
      // pattern hợp lệ — setState trong effect vòng đời WebSocket (useBrowserStream) +
      // Date.now() trong useMemo lọc theo thời gian (Runs). Tắt 2 rule này; GIỮ
      // rules-of-hooks + exhaustive-deps.
      "react-hooks/set-state-in-effect": "off",
      "react-hooks/purity": "off",
    },
  },
];
