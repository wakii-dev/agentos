import js from "@eslint/js";
import tseslint from "@typescript-eslint/eslint-plugin";
import tsparser from "@typescript-eslint/parser";
import reactHooks from "eslint-plugin-react-hooks";
import formatjs from "eslint-plugin-formatjs";

// spec ui-i18n-en T-12: `formatjs/no-literal-string-in-jsx` báo MỌI chữ trong JSX, kể cả ký hiệu
// trình bày ("—", "·", "/", "→", "#", số, emoji). Chữ không chứa chữ cái nào không phải copy cần dịch
// ⇒ không báo. Luật là dữ liệu (một regex), không phải danh sách ngoại lệ theo chỗ.
const NOT_COPY = /^[^\p{L}]*$/u;
function literalText(node) {
  if (!node) return null;
  if (node.type === "JSXAttribute") return literalText(node.value);
  if (node.type === "JSXText") return node.value;
  if (node.type === "Literal") return typeof node.value === "string" ? node.value : null;
  if (node.type === "TemplateLiteral") return node.quasis.map((q) => q.value.cooked ?? q.value.raw).join("");
  return null;
}
const baseNoLiteral = formatjs.rules["no-literal-string-in-jsx"];
const noLiteralCopyInJsx = {
  ...baseNoLiteral,
  create(context) {
    const filtered = Object.create(context, {
      report: {
        value: (descriptor) => {
          const text = literalText(descriptor.node);
          if (text !== null && NOT_COPY.test(text)) return;
          context.report(descriptor);
        },
      },
    });
    return baseNoLiteral.create(filtered);
  },
};
// Cùng id `formatjs/...` (inline disable dùng đúng tên rule gốc); chỉ lọc báo cáo theo NOT_COPY.
const formatjsPlugin = { ...formatjs, rules: { ...formatjs.rules, "no-literal-string-in-jsx": noLiteralCopyInJsx } };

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
    plugins: { "@typescript-eslint": tseslint, "react-hooks": reactHooks, formatjs: formatjsPlugin },
    // ADR-0100: copy đi qua t()/tNode() của @/lib/i18n — khai cho plugin biết hai hàm này.
    settings: { formatjs: { additionalFunctionNames: ["t", "tNode"] } },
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
      // spec ui-i18n-en T-4: mọi message có description (ngữ cảnh cho người dịch) và đủ biến.
      "formatjs/enforce-description": ["error", "literal"],
      "formatjs/enforce-placeholders": "error",
      // T-12: không còn chữ cứng trong JSX (text, aria-*, title, placeholder, alt). Lọc NOT_COPY ở trên.
      "formatjs/no-literal-string-in-jsx": "error",
      // Rev 2 (build-time compile): bản build xoá `defaultMessage` ⇒ đọc `.defaultMessage` lúc chạy
      // ra undefined trong prod (âm thầm sai). Chỉ lib/i18n.ts được đọc; hằng tham chiếu cho test
      // phải disable từng dòng kèm lý do.
      "no-restricted-syntax": ["error", {
        selector: "MemberExpression[property.name='defaultMessage']",
        message: "Bản build xoá defaultMessage (ADR-0100) — dùng t(msg); hằng chỉ dành cho test thì disable dòng này kèm lý do.",
      }],
    },
  },
  {
    files: ["src/lib/i18n.ts", "src/i18n/**"],
    rules: { "no-restricted-syntax": "off" },
  },
  {
    // Test được viết chữ cứng (fixture, nhãn giả) — không phải UI.
    files: ["src/**/*.test.{ts,tsx}", "src/**/*.spec.{ts,tsx}", "src/test/**", "src/**/__tests__/**", "src/**/__fixtures__/**"],
    rules: { "formatjs/no-literal-string-in-jsx": "off", "no-restricted-syntax": "off" },
  },
];
