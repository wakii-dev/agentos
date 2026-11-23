# portal-shell-layout — Stage 3 done (2026-11-20)

Reads: `portal-shell-layout-stage-2-done.md`. Details: `-stage-3-T8.md`, `-T9.md`, `-T10.md`, `-T13.md`.

## Branch base
Working tree moved onto `origin/ci` `c20f65ff` (stash → fast-forward → pop, no conflict). Files also changed on `ci` since the last base: `docs/guide/*.html`, `src/i18n/en/kb.json`, `src/i18n/vi.json` (merged cleanly; `vi.json` regenerated with `npm run i18n:extract`, 6639 ids). #2310 is MR !707 (open, not merged); `fmtConversationTime` is not on `ci` yet.

## Exit gate (orchestrator, `services/ui-v2`)
- `npm run check:i18n`: exit 0 (part of T-8 run; `i18n:extract` re-run after the rebase).
- `npm run check:fe`: exit 2 on base `c20f65ff`, only error `src/lib/auditEventCatalogExtra.ts(84,3) TS1360`. Proven pre-existing: same error with all branch changes stashed (clean `c20f65ff`). File not touched by this spec. Before the rebase (base `06190db8`) `check:fe` was exit 0.
- `npm run build`: exit 1 at `[fe-bundle-i18n] FAILED` (catalog chunk check). Same failure on the clean main checkout (`85118346`), i.e. pre-existing on this Windows/Node 20 machine; `dist/theme-init.js` is produced.
- `npm run test` (full, `--testTimeout=20000`): 3069 tests, 9–12 red under full-suite load. In isolation:
  - pre-existing on clean `ci`: `auditEventCatalog.test.ts`, `kbDocLabels.test.ts`, `roleLabels.test.ts`, `src/test/checkFeScripts.test.ts` (i18n build).
  - flaky under load, green alone (run twice): `AppShell.notifications.test.tsx`, `Settings.test.tsx`, `Devices.test.tsx`, `WorkflowRun.sample.test.tsx`, `Workflows.filters.test.tsx`, `WriteConfirmationsSection.test.tsx`, `RecordingStudioPages.test.tsx`, `capabilities.test.tsx`.
  - Verdict: branch adds no net-new failure.
- After the rebase, the spec's own tests: 19 files, 177 tests passed (theme, themeInit, styles.contrast, useStoredFlag, shellLayout, AppShell*, settings, Settings, ConversationList, KbChat*).
- `git diff` file list (45 files excluding handoffs) matches spec Design §5; no file outside it.

## Small fixes by the orchestrator
- `styles.css` scrollbar comment: "token đổi theo prefers-color-scheme" → "theo data-theme".
- `scripts/.fe-i18n-baseline.tsv`: line-ending-only change from `i18n:extract` reverted (content unchanged).

## Open for Stage 4
- T-11 (deploy + in-cluster e2e) and T-12 (review, scan, commit) need the repo's bash scripts (`deploy-fast.sh`, `e2e-local.sh`, `secret-scan.sh`, git hooks); they fail on this machine (CRLF working tree under WSL bash).
- R-4(c) date line waits for #2310 (MR !707).
- Pre-existing `auditEventCatalogExtra.ts` TS1360 on `ci` needs an issue (G10), not fixed here.
