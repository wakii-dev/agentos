# ui-i18n-en — Stage 3 build: build-time compilation (Rev 2 / R-10) · 2026-10-31

> Spec `docs/specs/ui-i18n-en.html` (Changelog Rev 2, R-10) · branch `feat/1485-ui-i18n-en` ·
> uncommitted (no commit/push/stash). ADR: `docs/roadmap/decisions/0100-ui-i18n-shared-intl.md`
> § "Build-time compilation" (design, verified versions, numbers, residual, next options).

**Verdict: built + guarded, R-10 NOT met — residual +66.4 kB gzip (target ≤ 25). Not relaxed.**

## Design (one paragraph)

The source is unchanged. Only `vite build` (`command === "build"`) runs `@formatjs/unplugin` 1.2.15. It
drops `defaultMessage`/`description` and rewrites each id to a **build id** (its index in the sorted
`vi.json` id list). Its `overrideIdFn` fails the build when an id is missing from `vi.json` or the
text in `vi.json` is stale. `scripts/build-fe-i18n.mjs` compiles vi + en into **AST arrays**. They
are identical to `formatjs compile --ast` (all 5,529 × 2 messages checked). A `load` hook then
swaps them into `src/i18n/viMessages.ts` and `src/i18n/enMessages.ts`. The vi catalog is imported
statically and gets its own chunk `i18n-vi-*.js`, modulepreloaded by `index.html`. The en catalog
loads lazily. The ICU parser is aliased to `no-parser.js`. Dev and vitest run the readable source.
`npm run build` ends with `scripts/check-fe-bundle-i18n.mjs`.

**Why build ids, not sha512.** sha512 ids were built first and measured: 507.51 kB main + vi. They
do not compress, and the keys alone cost about 37 kB in each catalog. Build ids give 445.60.

**Why vitest is untransformed.** The source path keeps `defaultMessage`, so tests run on it
unchanged: 211 files, zero assertion changes. The build proves that source and bundle match:
`overrideIdFn` compares against `vi.json`, and the bundle guard runs after it.

## Files (mine only)

| File | Change |
|---|---|
| `services/ui-v2/vite.config.ts` | config fn; build-only `i18nBuildPlugins(formatjs)`, no-parser alias, `i18n-vi` manualChunk |
| `services/ui-v2/package.json` + `package-lock.json` | `@formatjs/unplugin` 1.2.15, `@formatjs/icu-messageformat-parser` 3.5.22 (devDeps, exact); scripts `build` (+ `check:bundle-i18n`), `i18n:compile`, `check:bundle-i18n` |
| `services/ui-v2/src/lib/i18n.ts` | static vi catalog, `has()`/`pick()` missing-key path (dev: error + id; prod: vi + count + warn once), `missingTranslationCount()`, `Messages` type = string or AST |
| `services/ui-v2/src/lib/i18n.test.tsx` | dev missing-key test now expects the id + one `console.error`; new prod test (`vi.stubEnv("DEV", false)`) |
| `services/ui-v2/src/i18n/viMessages.ts` (new) · `enMessages.ts` | source-mode catalogs; build replaces their content |
| `scripts/build-fe-i18n.mjs` (new) · `scripts/check-fe-bundle-i18n.mjs` (new) | compile step + plugins · bundle guard (a)–(e) |
| `services/ui-v2/src/test/checkFeScripts.test.ts` | +5 tests (scripts wiring, AST = CLI, fail-loud catalog, `overrideIdFn`, guard red per check) |
| `infra/docker/ui-v2.Dockerfile` | repo layout `/repo/services/ui-v2` + `COPY scripts/{build-fe-i18n,check-fe-bundle-i18n}.mjs` (the config imports `../../scripts`) |
| `services/ui-v2/.gitignore` | `.i18n-compiled/` (output of `i18n:compile`, inspection only) |
| ADR-0100, `docs/conventions/frontend-architecture.md` §8 | Build-time compilation section and one paragraph |
| `main.tsx` | unchanged: the vi catalog is a static import, so it is present before the first render, and `initLocale()` still restores en |

## Numbers (`vite build`, gzip as Vite reports it)

| Build | main | vi catalog | main + vi | Δ vs 379.19 | en (lazy) |
|---|---|---|---|---|---|
| pre-i18n `f236e9c3` (rebuilt: 379.19 ✓) | 379.19 | — | 379.19 | 0 | — |
| HEAD `2f39af7f` before (rebuilt: 542.71 ✓) | 542.71 | inline | 542.71 | +163.52 | 92.44 |
| Rev 2 with sha512 ids (rejected) | 399.57 | 107.94 | 507.51 | +128.32 | 107.65 |
| **Rev 2 final** | **377.92** | **67.68** | **445.60** | **+66.41** | **67.92** |

**Residual breakdown** (gzip -9 estimates on the built files; the parts are not strictly additive):

- vi catalog, 67.7 kB:
  - the Vietnamese text itself ≈ 58.7 kB;
  - AST and array framing ≈ 9 kB.
- main is −1.3 kB against pre-i18n even though it has no Vietnamese text left. These additions
  offset the removed text:
  - build ids ≈ 16.8 kB;
  - `defineMessages` table property names ≈ 21.8 kB;
  - `@formatjs/intl` runtime 5.8 kB (it was 13.0 kB with the parser);
  - call-site wrappers.
- Inferred: inline in pre-i18n, the same text cost ≈ 40–45 kB.

**Next options** (details in the ADR):

1. Per-route code splitting, the planned follow-up MR (not measured).
2. A build plugin that collapses the `defineMessages` tables, ≈ −22 kB.
3. Inline the vi AST at each descriptor, est. −20 kB. This contradicts R-10's "no defaultMessage" wording, so it needs B.
4. Literal-only messages stored as plain strings, ≈ −2.4 kB per catalog.

## Tests / exit gate

The tree was being edited at the same time: `src/i18n/vi.json` is stale for
`kb.scopes-tab.bu-hint` and `kb.scopes-tab.whole-tenant` in the other agent's edit. That makes
`check:i18n` red, and the build **fails loud by design** (`overrideIdFn`: "vi.json is stale").

So the gate was run on a **scratch worktree at HEAD `2f39af7f` with my files copied in**:
`<scratchpad>/wt-head`, removed afterwards.

- `npm run check:fe` exit 0
- `npx vitest run` → **211 files / 1,969 tests passed**. HEAD had 1,963; the +6 are 5 checkFeScripts tests and 1 prod missing-key test.
- `npm run check:e2e` exit 0
- `npm run build` exit 0, and the bundle guard OK. It names 3 vi texts that are only in the vi catalog:
  - "Dữ liệu đã tồn tại hoặc vừa được người khác thay đổi — tải lại rồi thử lại."
  - "Câu hỏi và câu trả lời đều bắt buộc."
  - "Đang chạy thử trên máy…"
- Guard on the pre-Rev-2 bundle → exit 1. It reports 5,504 readable ids in main and 4,012 descriptions.
- `npx playwright test --project=i18n-en-selftest` → 5 passed.

In the real tree, `tsc --noEmit` passes, and `i18n.test.tsx`, `i18n.boundary.test.ts` and `checkFeScripts.test.ts` pass 28/28.

**Smoke (not E2E).** I ran `vite preview` on the built `dist/` with Playwright. `/bff/**` was mocked to return 401, so this is the login screen only.

- vi: `lang="vi"`, Vietnamese copy. Chunks loaded: index, react-vendor, query, `i18n-vi`; no en chunk.
- Stored `en`: `lang="en"`, English copy, and `enMessages` loaded.
- The console showed only the mocked 401. There were no `[i18n]` errors.
- The live switch on `/settings` was not exercised: it needs login, so it waits for the EKS lane.

## For the other agent / B

- **P3, the other agent's files.** Seven test-only exports read `MSG.x.defaultMessage` at runtime, and in the build that is `undefined`. No production code imports them, and the bundle has no readable text. Do not use them in UI code.
  - `NO_PERMISSION_MESSAGE` in `lib/http.ts`
  - `CLARIFY_ESCAPE_LABEL` in `lib/kbLabels.ts`
  - `NO_DEPARTMENT_LABEL` and `CONFIG_READ_ONLY_TEXT` in `lib/kbQualityLabels.ts`
  - `OCR_REDACTED_TEXT`, `DERIVED_NOTE` and `DUP_REVIEW_LABEL` in `components/kb`
- **Info.** The transform rewrites 5,511 of 5,529 ids. The other 18 live in modules that Rollup never loads, so they are not in the bundle. The transform sees all 5,529 when run over `src`.
- **Before merging, run `npm run i18n:extract`.** Otherwise `npm run build` fails on purpose.
