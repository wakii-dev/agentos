# ui-i18n-en — Senior review Pass 1 (G8) · 2026-10-31

> Spec `docs/specs/ui-i18n-en.html` · branch `feat/1485-ui-i18n-en` · diff `git diff $(git merge-base origin/ci HEAD)..HEAD`
> (483 files, merge-base `f236e9c3`). Reviewer edits are uncommitted in the worktree (no commit/push/stash).

**Verdict: INCOMPLETE.** No P0. One P1 is open and needs B: R-10 (bundle size). T-13 (the EKS lanes) has not run yet.
Everything else is ✅, and every P2/P3 finding below is patched.

## Scope (R / T)

| ID | Status | Evidence |
|----|--------|----------|
| R-1 instant EN, kept after reload | ✅ code + vitest (`i18n.test.tsx`, `Settings.test.tsx`) · EKS lane ⬜ (T-13) | `setLocale` → keyed root `main.tsx`; lane `i18n-en` checks there is no reload |
| R-2 server copy follows (invalidate + Accept-Language) | ✅ | `invalidateQueries` spy; **new** `i18n.boundary.test.ts`: `http.call` + `streamSse` send `vi` and then `en` |
| R-3 dates/numbers by locale | ✅ | `format.test.ts` (vi-VN / en-GB) |
| R-4 every string from catalogs, check:i18n | ✅ | `check:i18n`: 5,529 ids, en = vi, 0 literals, baseline empty |
| R-5 glossary | ✅ | `fe-i18n-rules.json` + naming-map `copy_jargon`/`i18n_terms`; selftest 14/14 |
| R-6 EN lane, 0 Vietnamese outside user-content | ✅ lane + scanner selftest 5/5 · ⬜ the run on EKS is T-13 | `e2e/i18n-en.spec.ts`, `helpers/i18nScan.ts` |
| R-7 vi unchanged, tests not loosened | ✅ | script (c) below; 9 test files changed mechanically + Settings changed on purpose |
| R-8 `<html lang>` | ✅ | `applyHtmlLang`; tests |
| R-9 docs (ADR, §8, guides) | ✅ | ADR-0100, `frontend-architecture.md` §8/§14, both user guides, rules P4 only (G-sections untouched: `git diff origin/ci -- .kiro/steering/rules.md` = one P4 line) |
| **R-10 EN lazy, main +≤25 kB gzip** | ❌ **P1** | EN chunk is separate (92.4 kB gzip) ✅, **but the main bundle grows +163.5 kB gzip** (379.19 → 542.69) |
| T-1 … T-12 | ✅ | code + tests present; T-11 lane exists; T-12 `no-literal-string-in-jsx` = error |
| T-13 merge → EKS lanes → MR | ⬜ | not run (no deploy in review) |

## Scripted checks (all files)

Scripts live in the session scratchpad (`toplevel.cjs`, `eager.cjs`, `vipreserve.cjs`; TypeScript AST).

- **(a) Module-level translation:** 0 hits. This counts direct `t`/`tNode` calls, 639 helper functions that reach them transitively, and eager callbacks (`.map`/`.forEach`/IIFE). All label tables use getters (`translatedTable`, `copyTable`, `liveLabels`, `kbLabel`, `navItem`, `adminSection`, `logTab`, `statusLabel`) or hold descriptors. There are 3 hits named `statusLabel` in `mcpCredentialsApi.ts`. They are false positives: the name collides with `adminApi.statusLabel`, and that function is a lazy getter.
- **(b) Descriptor completeness:** 5,529 ids in `vi.json`, 0 without `description`. EN has 5,529 ids, with no missing or extra ids. 37 EN strings are identical to vi by design (`FAQ`, `Email`, `{n}%`, `v{n}`…).
- **(c) Vietnamese preserved:** 6,007 Vietnamese literals in 399 modified files at `origin/ci`. 5,978 are still found verbatim in `vi.json`. The other 29 are all explained:
  - intentional rewrites: "Trợ lý" → "Nhân viên số" ×2 (R-1 jargon rule in DescribeColumnsTable and Step3BuildTrial); the `sample-title` button name fix in UnderstandingTable; Settings "Ngôn ngữ nội dung" / hint / "tải lại trang" ×3 (spec R-1/R-9);
  - ICU plural wrappers ×5 (RecordingEditor, TeachFileDrop, Approvals, CardReviewPanel ×2), with the same text in vi;
  - one JSX `&amp;` entity; one ICU-quoted `'<hãng>'` (VendorProfileForm), formatted and checked to render byte-identical;
  - engine input kept in Vietnamese with `i18n-ignore` ×8 (schedule NL + kbCellCoords regex);
  - programmer `throw new Error` messages moved to English ×8 (datePickerModel ×3, nav, teachApi ×2, teachLessonApi ×2). Users never see these: `formatApiError`/`teachErrorMessage` return the fallback for a non-`ApiError`.
- **(d)** `check-fe-i18n.mjs` OK; `--selftest` 14/14; the ESLint `no-literal-string-in-jsx` wrapper was probed on stdin and works as intended (Vietnamese `title` and English text are reported; `→` and `·` are not).
- **(e)** `data-i18n="user-content"` appears in 122 files: KB answers (ChatBubble), doc rows, worker/workflow headers (`titleIsUserContent`), devices, approvals. 5 data regions were missing it → patched (below).

## Findings

| Sev | file:line | Finding | Action |
|-----|-----------|---------|--------|
| **P1** | build / R-10 | Main bundle +163.5 kB gzip vs ≤25. Each descriptor ships id + `description` (≈45 kB gzip) + object shape. With `description` stripped at build time (`@formatjs/unplugin` 1.2.15, trial build only, not added) it is 490.03 kB: −52.7 kB, still **+110.8 kB**. ADR-0100 still showed the stage-1 number (+18.8). | **Open, needs B decision**: (1) relax R-10 to the measured cost, or (2) open an optimisation issue (build-time `description` strip via the FormatJS transform, shorter ids, precompiled AST). ADR-0100 Consequences corrected with the measured numbers. |
| P2 | `src/lib/i18n.ts` / `http.ts` / `sse.ts` | No test that `Accept-Language` follows the switch on both transports, and none for the EN chunk load-failure path | **Patched:** new `src/lib/i18n.boundary.test.ts` (2 tests) |
| P3 | `components/kb/QualityDocumentList.tsx:77` | Document titles not tagged user-content | **Patched** |
| P3 | `components/admin/{Departments,Domains,TenantDomains}Panel.tsx` | Department / domain names not tagged | **Patched** |
| P3 | `components/kb/FaqHistoryDialog.tsx:186` | FAQ question/answer (document content) not tagged | **Patched** (wrapper div) |
| P3 | `src/i18n/en/work.json` (`work.workforce.create.name-*`) | EN copy had the Vietnamese example name "An Kế" (would break R-6) | **Patched** → "Minh Anh" (vi unchanged) |
| P3 | `main.tsx` | Locale switch remounts the whole `App` (key), so unsaved state on the open screen is lost | Accepted: switching is only possible from Settings; documented |
| P3 | ICU `#` | Plural `#` formats numbers by locale (1.234 in vi) | Accepted: counts are small, display unchanged |
| info | backend copy | `message_vi` and other server Vietnamese without EN may make the EKS lane red | Out of scope by spec; the T-9 issue covers it. Watch at T-13 |
| info | `pages/WorkforceWorker.tsx:80` | `desc` interpolates the job-role name (data) into translated copy | Not on a nav page the lane visits; leave |

Edge cases checked: switching locale while queries are in flight (`invalidateQueries` cancels and refetches active ones; open SSE streams keep the old header, acceptable). Missing EN id → Vietnamese fallback, counted. No localStorage / SSR → guarded. EN chunk load failure → `initLocale` stays vi and the app renders; Settings shows `settings.locale.load-error`. Overlapping `setLocale` calls → the last one wins (ticket). No module-level translated caches (`api.ts cachedUser` only). `index.html lang="vi"` and `initLocale` sets it again.

## Tech freshness (`npm view`, 2026-10-31)

| Package | Pinned | Latest | Note |
|---------|--------|--------|------|
| `@formatjs/intl` | 6.1.4 | 6.1.4 | `createIntl` + `createIntlCache`, current API |
| `@formatjs/cli` | 6.16.36 | 6.16.36 | extract / verify `--structural-equality` |
| `eslint-plugin-formatjs` | 8.1.2 | 8.1.2 | peer `eslint: 9 \|\| 10` (repo ^9.27) |
| `react-intl` | — | 12.1.6 | not used (ADR-0100) |

## Boundaries

| Contract | Side A | Side B | Result |
|----------|--------|--------|--------|
| Accept-Language | `authToken.locale()` = `currentLocale()` → `http.call`, `sse.streamSse` (`vi`/`en`) | BFF `proxy.ts` forwards it (not in `STRIPPED_REQUEST_HEADERS`) → `error_handlers._language` (`startswith("en")`) | ✅ traced in the new test |
| localStorage key | `i18n.LOCALE_KEY = "agentos-v3.locale"` (re-exported from `authToken`) | origin/ci `authToken.LOCALE_KEY` same value | ✅ unchanged |
| `NavItem.label` | getter `t(message)` + `message` | AppShell (`t(message)`), Overview, `TaskActionCard` (`t(item.message)`), `navLabel`, `ROUTE_GATES` (to/capability only) | ✅ |
| `lib/labels.ts` | exports keep their signatures (`runStatusLabel`, `workflowStatusLabel`, `inputTypeLabel`…) | consumers in all groups | ✅ tsc |

## Tests (re-run after patches)

- `npm run i18n:extract` → vi.json 5,529 ids, baseline 0 (no diff)
- `npm run check:fe` → exit 0 (lint, tokens, check:i18n OK, tsc, tsc e2e)
- `npx vitest run` → **211 files / 1,963 tests passed** (was 210 / 1,961; +2 new)
- `node ../../scripts/check-fe-i18n.mjs --selftest` → 14/14
- `npx playwright test --project=i18n-en-selftest` → 5/5
- `bash scripts/lint-guardrails.sh` → File Size PASS (exit 0)
- `vite build`: base (merge-base) index 379.19 kB gzip · branch 542.69 kB gzip · EN chunk `enMessages-*.js` 92.44 kB gzip

## Files changed by the reviewer (uncommitted)

`services/ui-v2/src/lib/i18n.boundary.test.ts` (new) · `src/components/kb/QualityDocumentList.tsx` ·
`src/components/kb/FaqHistoryDialog.tsx` · `src/components/admin/DepartmentsPanel.tsx` ·
`src/components/admin/DomainsPanel.tsx` · `src/components/admin/TenantDomainsPanel.tsx` ·
`src/i18n/en/work.json` · `docs/roadmap/decisions/0100-ui-i18n-shared-intl.md` (R-10 numbers) ·
`docs/specs/ui-i18n-en.html` (Reviewer Log Pass 1 only).
