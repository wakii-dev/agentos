# ui-i18n-en — Stage 1 done (foundation, T-1..T-5)

> Spec `docs/specs/ui-i18n-en.html` · orchestrator `docs/_handoff/ui-i18n-en.md` · issue #1485 · branch `feat/1485-ui-i18n-en` · 2026-10-31
> Not committed (orchestrator commits at the stage boundary).

## Exit gate (run 2026-10-31, worktree `tmp/wt-1485`)

| Check | Result |
|---|---|
| `cd services/ui-v2 && npm run check:fe` (lint + tokens + **i18n** + tsc + tsc e2e) | exit 0 |
| `npx vitest run` | **210 files / 1961 tests green** (baseline 208 / 1941; +2 files `i18n.test.tsx`, `format.test.ts`; +20 tests). One unexplained flaky red seen in 1 of 7 full runs, not reproduced in 6 reruns (name not captured) |
| `node scripts/check-fe-i18n.mjs --area shell` | exit 0 (167 ids, 167 EN) |
| `node scripts/check-fe-i18n.mjs --selftest` | 14/14 |
| Hardcoded Vietnamese literals in shell files | **0** (AppShell, ErrorBoundary, NoPermission, ui, DatePicker, SelectOverlay, datePickerModel, nav, format, i18n, authToken, Settings, Login, Overview, main, App). Exception: `lib/http.ts` = 1 (`NO_PERMISSION_MESSAGE`, see "Left for stage 2") |
| `vite build` main bundle (gzip) | before **379.19 kB** → after **397.98 kB** (+18.79 kB, R-10 ≤ 25 ✅) |
| EN chunk | `assets/enMessages-<hash>.js` 9.82 kB / **3.36 kB gzip** (shell area only); EN strings verified absent from the main chunk |

## Files changed

New: `src/lib/i18n.ts`, `src/lib/i18n.test.tsx`, `src/lib/format.test.ts`, `src/i18n/enMessages.ts`, `src/i18n/en/shell.json`, `src/i18n/vi.json` (generated), `scripts/check-fe-i18n.mjs`, `scripts/fe-i18n-rules.json`, `scripts/.fe-i18n-baseline.tsv` (generated), `docs/roadmap/decisions/0100-ui-i18n-shared-intl.md`.
Edited: `src/main.tsx`, `src/lib/{authToken,format,nav}.ts`, `src/lib/authToken.test.ts`, `src/components/{AppShell,ErrorBoundary,NoPermission,ui,DatePicker}.tsx`, `src/components/datePickerModel.ts`, `src/pages/{Settings,Login,Overview}.tsx`, `src/pages/{Settings,Login}.test.tsx`, `src/test/checkFeScripts.test.ts`, `package.json`, `package-lock.json`, `eslint.config.js`, `.githooks/pre-commit` (step B4), `docs/conventions/frontend-architecture.md` (§8 + §14 row), `.kiro/steering/rules.md` (P4 copy sentence only).
Not touched (no change needed): `App.tsx`, `lib/http.ts`, `lib/sse.ts` (both read `authToken.locale()`), `vite-env.d.ts`, `SelectOverlay.tsx` (no copy).

## Versions installed (pinned exact, `npm view` 2026-10-31)

`@formatjs/intl` 6.1.4 (dependency) · `@formatjs/cli` 6.16.36 (dev; ships native binaries, lockfile has darwin-arm64, linux-x64/arm64 (+musl), win32-x64) · `eslint-plugin-formatjs` 8.1.2 (dev, peer eslint 9). Context7 `/formatjs/formatjs`: `createIntl`/`createIntlCache`, `onError` MISSING_TRANSLATION, extract `--additional-function-names`, verify flags.
Extractor proof: `formatjs extract --additional-function-names t,tNode` picks up inline `t({...})`/`tNode({...})` and `defineMessages` imported from `@/lib/i18n` (167 ids); without the flag inline `t()` calls yield `{}`.

## API — `src/lib/i18n.ts` (exact signatures)

```ts
export { defineMessages };                      // re-export from @formatjs/intl
export type { MessageDescriptor };
export const LOCALES: readonly ["vi", "en"];   export type Locale = "vi" | "en";
export const DEFAULT_LOCALE: Locale;           // "vi"
export const LOCALE_KEY = "agentos-v3.locale"; // unchanged key (authToken re-exports it)
export const INTL_TAG: Readonly<Record<Locale, string>>; // { vi: "vi-VN", en: "en-GB" }
export type MessageValues = Record<string, string | number | boolean | null | undefined | Date>;
export type RichValues = Record<string, MessageValues[string] | ReactElement | ((chunks: ReactNode[]) => ReactNode)>;
export function t(msg: MessageDescriptor, values?: MessageValues): string;
export function tNode(msg: MessageDescriptor, values: RichValues): ReactNode;
export function useLocale(): Locale;            // useSyncExternalStore
export function currentLocale(): Locale;
export function setLocale(l: Locale): Promise<void>; // lazy EN chunk, rebuild intl, persist, <html lang>, invalidateQueries(); unsupported ⇒ throws; concurrent ⇒ last wins
export function initLocale(): Promise<void>;    // main.tsx, before first render
export function missingTranslationIds(): readonly string[];
```
`lib/format.ts` adds `intlLocale(): string` and `fmtNumber(n, options?: Intl.NumberFormatOptions): string`; `fmtDateTime` follows the locale.

### Usage for stage-2 agents

```tsx
import { defineMessages, t, tNode } from "@/lib/i18n";
import { fmtNumber } from "@/lib/format";

const MSG = defineMessages({
  title:   { id: "kb.faq.title", defaultMessage: "Câu hỏi thường gặp", description: "Tiêu đề tab FAQ" },
  publish: { id: "kb.faq.publish", defaultMessage: "Xuất bản", description: "Nút xuất bản FAQ" },
  count:   { id: "kb.faq.count", defaultMessage: "{n} FAQ", description: "Số FAQ; {n} đã định dạng" },
  help:    { id: "kb.faq.help", defaultMessage: "Xem <link>hướng dẫn</link>", description: "Liên kết trợ giúp" },
});

// constant table: hold DESCRIPTORS, translate at render
export const STATUS_LABEL = { draft: MSG.title, published: MSG.publish } as const;
<span>{t(STATUS_LABEL[row.status])}</span>
// aria-label / title / placeholder
<button aria-label={t(MSG.publish)} />
// numbers/dates — never toLocaleString("vi-VN")
<span>{t(MSG.count, { n: fmtNumber(total) })}</span>
// rich text: tags in the message, functions in values
<p>{tNode(MSG.help, { link: (chunks) => <a href="/guide">{chunks}</a> })}</p>
```
- A function that returns copy (e.g. `kbErrorMessage(err)`) calls `t()` inside the function body — never at module scope (`const X = t(...)` freezes the language).
- Exported string constants compared by tests can become descriptors; the test then compares `t(CONST)` (pattern used for `Login.tsx` `NO_TENANT_MESSAGE` etc.).
- After editing: add the EN text to `src/i18n/en/<area>.json` (flat, sorted not required), then check **read-only**: `node ../../scripts/check-fe-i18n.mjs --area <area>` (from `services/ui-v2`) or `node scripts/check-fe-i18n.mjs --area <area>` (repo root). `--area` never writes; growth of literals anywhere fails it, shrink is fine.
- Data that is not copy (regex, sample data, Vietnamese keywords) ⇒ `// i18n-ignore: <reason>` on the same line.

## Id conventions

`<area>.<screen>.<name>`, kebab-case segments, always a `description`. The first segment MUST be a prefix of an area in `scripts/fe-i18n-rules.json` → `areas`: `shell` file holds `shell.*`, `nav.*`, `settings.*`, `login.*`, `overview.*`; stage 2 uses `kb.*`, `admin.*`, `teach.*`, `work.*`, `misc.*` in `en/<area>.json`. An id in the wrong area file, a duplicate id across files, or an unknown prefix fails the gate.

## Counting rule (one place: `countLiterals` in `scripts/check-fe-i18n.mjs`)

TypeScript AST over `services/ui-v2/src/**/*.{ts,tsx}`; excluded: `*.test.*`, `*.spec.*`, `__tests__/`, `__fixtures__/`, `src/test/`. One hit per StringLiteral / NoSubstitutionTemplateLiteral / TemplateExpression (whole template) / non-blank JsxText containing a Vietnamese diacritic letter; JSX attribute strings count. **Not counted:** comments (AST), values of `defaultMessage` / `description` properties, any literal whose start line contains `i18n-ignore:`. Today: **5,689 literals in 382 files** (the spec's 4,957/390 used a different counter — this one also counts JSX attributes and whole templates). Baseline regenerated by `--update` only.

## Gate modes / important for stage 2

- `npm run check:i18n` (= tree mode, in `check:fe`) fails when `vi.json` ≠ extract **or** a baseline row shrank (STALE, like `check:tokens`). Stage-2 agents must not write `vi.json`/baseline ⇒ **during stage 2 `check:fe` will be red on (a)/(c)-STALE by design**. Stage-2 exit gate should be: `npm run lint && npm run check:tokens && npm run check:ts && npm run check:e2e`, `npx vitest run`, `--area <area>` exit 0. Orchestrator then runs `npm run i18n:extract` once and `npm run check:fe`.
- `--staged` (pre-commit B4) snapshots the index (`git checkout-index`) and judges staged files only.
- `--update` = `npm run i18n:extract` writes `src/i18n/vi.json` (extract format `{id:{defaultMessage,description}}`, whitespace preserved) + baseline.
- Glossary data: `scripts/fe-i18n-rules.json` (`glossary.banned_en`: Run/Runs as noun, bare worker(s), tenant(s); `required_extra`: Dạy việc→Teach, Lượt chạy→Shift) + read live from `contracts/naming-map.json` (`copy_jargon.banned` + `keep`; `i18n_terms` vi→en required mapping, skipping `org_unit`, `step`, `issue`). Per-id exemption: `glossary.allow {id: reason}`.
- ESLint: `formatjs/enforce-description` (literal) + `formatjs/enforce-placeholders`, settings `additionalFunctionNames: ["t","tNode"]`. Not `no-literal-string-in-jsx` (T-12). Note: `enforce-placeholders` only checks inline descriptors, not `t(MSG.x)`; `formatjs verify` catches ICU mismatches.

## Left for stage 2 — remaining `toLocale*` call sites (move onto `fmtNumber`/`intlLocale`)

| Area | Sites |
|---|---|
| kb | `components/kb/QualityMetricTiles.tsx:18,47,48,72` · `components/kb/UnansweredGroupSummary.tsx:82` · `components/kb/QualityReasonBars.tsx:20,42` · `lib/kbLearningLabels.ts:110` · `lib/kbQualityLabels.ts:93` |
| teach | `components/teach/teachPendingModel.ts:140` · `components/teach/TeachSkillTestTable.tsx:29` · `components/teach/teachLessonModel.ts:240,251` |
| work | `components/approvals/ApprovalDecisionDialog.tsx:132` · `components/runs/RunSummaryNumbers.tsx:11` |
| misc | `components/insights/format.tsx:34` · `lib/templatesApi.ts:116` |

**Cross-cutting, needs an owner:** `lib/http.ts::NO_PERMISSION_MESSAGE` (1 literal; stage-1 file) is a string constant returned by mappers in `kbDocLabels.ts`, `approvalsApi.ts`, `teachErrors.ts`, `guardApi.ts`, `recordingApi.ts` and used as `ApiError.message`; it stays Vietnamese in EN. Converting it changes the type for kb/work/teach/admin files at once — suggest the orchestrator does it after stage 2 (descriptor + `t()` at each return site), or assigns it to misc together with those call sites.

## Behaviour changes / test edits (intentional)

- `pages/Settings.test.tsx`: test "đổi ngôn ngữ lưu vào localStorage và nhắc tải lại trang" replaced by "đổi ngôn ngữ có hiệu lực ngay…" — label is now "Ngôn ngữ" (was "Ngôn ngữ nội dung"), the wrong "tải lại trang" sentence is gone (asserted absent), and it asserts EN labels appear immediately, `localStorage`, `<html lang>`, `invalidateQueries`. Added `afterEach(setLocale("vi"))`.
- `lib/authToken.test.ts`: "locale … đọc được từ localStorage" → "đi theo setLocale của lib/i18n" — the locale is now owned by `lib/i18n.ts`; writing localStorage by hand no longer changes it at runtime (one source of truth). Same strength.
- `pages/Login.test.tsx`: `LOGIN_MISCONFIGURED_MESSAGE`, `NO_TENANT_MESSAGE`, `RATE_LIMITED_MESSAGE`, `SSO_IDENTITY_MISMATCH_MESSAGE` are now `MessageDescriptor`s; assertions compare `t(CONST)` (same Vietnamese text, same strength).
- No other existing assertion changed; Vietnamese strings are byte-identical (vi.json `defaultMessage` = old literals; extract uses `--preserve-whitespace`).

## Autonomous decisions (copy to spec §Design)

1. **`NavItem` keeps `label: string` as a read-only getter** (`t(message)` on every read) and adds `message: MessageDescriptor`. Reason: `components/approvals/TaskActionCard.tsx` (`Mở ${item.label}`) and `pages/Devices.test.tsx` (`item.label`, `/cowork/i.test(n.label)`) — outside stage-1 files — read `.label` as a string; changing the type would have made TaskActionCard render `[object Object]` silently. AppShell renders `t(item.message)`; `navLabel()` returns `t(item.message)`. Stage 2 (work) may switch TaskActionCard to `navLabel()`/`t(item.message)`.
2. **`pages/Overview.tsx` does not read `NAV_ITEMS`** (the brief/spec assumed it does); it has its own INTENTS/GUIDES/FLOW tables — converted to descriptors translated at render. The nav boundary is AppShell + `navLabel` callers (NoPermission, Workforce, Workflows, WorkerPanels) + TaskActionCard.
3. **Root re-render = `main.tsx` `LocaleRoot` keys `<ErrorBoundary><App/></ErrorBoundary>` by `useLocale()`**; router + QueryClientProvider stay outside the key (URL and cache survive). `initLocale()` runs before the first render so the first screen and first request already use the stored locale.
4. EN module is `src/i18n/enMessages.ts` (not `en/index.ts`) so the chunk is named `enMessages-*.js`; it throws on a duplicate id across area files.
5. Language option names: vi "Tiếng Việt"/"English"; EN "Vietnamese"/"English" (no diacritics in EN mode, for the T-11 lane).
6. Date picker EN month header is `{month}/{year}` (keeps the vi message's variables so ICU structure stays equal); weekday names are translated messages.
7. Developer-only error/console strings in touched files were switched to English (e.g. `navLabel` throw, `datePickerModel` invalid ISO) rather than tagged `i18n-ignore`.
8. `check-fe-i18n.mjs` also fails on: missing `description`, id prefix not in any area, id in the wrong area file, unknown EN area file.
