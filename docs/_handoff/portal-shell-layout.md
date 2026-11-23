# portal-shell-layout — Execution Prompt
> Plan: docs/specs/portal-shell-layout.html (approved 2026-11-20) · Stages: 4 · Deliverables: T-1…T-14

## TASK
Portal v3 shell: Light/Dark/System theme switch in Settings, collapsible icon sidebar, 48px top bar with avatar menu, hide/show KB chat history. Spec R-1…R-4.

## WORKING DIR
`d:\Work\agentos\tmp\wt-2308`, branch `feat/2308-portal-shell-layout` (rebased on `origin/ci` `06190db8`). FE root: `services/ui-v2`.

## CONTEXT
- Machine: Windows, Node 20.20.2, npm 10.8.2; `npm ci` done in `services/ui-v2`. Working tree is CRLF (`core.autocrlf=true`).
- Bash scripts of the repo do not run here (CRLF in working tree, WSL bash): `deploy-fast.sh`, `e2e-local.sh`, `test-eks.sh`, `lint-guardrails.sh`, `claim.sh`, git hooks. Stage 4 needs a machine where they run.
- Baseline red (before any change): `src/styles.contrast.test.ts` fails "không tìm thấy khối dark :root" because the test cuts at `"\n  }\n}"` and the file is CRLF here. On CI (LF) it passes.
- `fmtConversationTime` is being added by #2310 (`tmp/wt-2310`, not merged). Spec AD: do NOT add a second copy here; date line of R-4(c) waits for #2310.
- ADR-0110 already at `docs/roadmap/decisions/0110-v3-browser-storage-namespace-and-theme.md`, Status Proposed (T-14 done except B signing + ADR-0003 header line after signing).

## OWNER DECISIONS
OQ-1…OQ-9 resolved in the spec (Open Questions). Key: CSS option D (one `:root[data-theme="dark"]` block, "system" resolved in JS); keys `agentos-v3.theme`, `agentos-v3.sidebar-collapsed`, `agentos-v3.kb-history-hidden`; `SelectInput` for theme; native `title` tooltip for conversation titles; ToastStack / pb-24 / light-dark() / living-enterprise untouched.

## CONSTRAINTS
Rules G4 (read module + callers + one example first; no symbol not confirmed to exist; no gold-plating), P4 (semantic tokens, router, typed client, a11y, i18n via `defineMessages`/`t()`), G5 size budgets (`*.tsx` ≤ 300, other ≤ 500). No new dependency. No commit inside a stage. Do not touch files outside the task's list.

## STAGES (DAG)
### Stage 1: foundations — Reads: this file
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A | T-1 theme core | `src/lib/theme.ts`, `public/theme-init.js`, `index.html`, `src/main.tsx`, `src/lib/theme.test.ts`, `src/lib/themeInit.test.ts` | `lib/i18n.ts` (`LOCALE_KEY`, `readStored/writeStored`, `initLocale`), `components/notifications/useDesktopLayout.ts` |
| B | T-2 CSS tokens | `src/styles.css`, `src/styles.contrast.test.ts` | existing contrast test |
| C | T-3 shared utils (no `fmtConversationTime`) | `src/lib/useStoredFlag.ts`, `src/lib/shellLayout.ts`, `src/lib/useStoredFlag.test.ts` | `lib/roleLabels.ts` (`SHOW_CODES_KEY`, `useShowRoleCodes`), `lib/pageWidth.ts` |
| — | T-14 ADR-0110 | done (verify only) | — |
- Exit gate: `npx vitest run src/lib/theme.test.ts src/lib/themeInit.test.ts src/styles.contrast.test.ts src/lib/useStoredFlag.test.ts && npm run check:ts` exit 0; ADR Status line present.
- Handoff: `docs/_handoff/portal-shell-layout-stage-1-done.md`

### Stage 2: features — Reads: stage-1-done
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| D | T-4 shell | `src/components/AppShell.tsx`, `src/components/shell/{SidebarNav,ShellTopbar,UserMenu}.tsx`, `src/components/shell/useDropdownDismiss.ts`, `src/components/AppShell.logout.test.tsx`, `src/components/AppShell.sidebar.test.tsx`, `src/components/AppShell.topbar.test.tsx` |
| E | T-5 Settings theme | `src/components/settings/ThemeSetting.tsx`, `src/components/settings/ThemeSetting.test.tsx`, `src/pages/Settings.tsx`, `src/pages/Settings.test.tsx` |
| F | T-6 page height | `src/pages/TeachWorkflow.tsx`, `src/pages/TeamCreate.tsx`, `src/lib/shellLayout.test.ts` |
| G | T-7 KB chat (without the new date format) | `src/pages/KbChat.tsx`, `src/components/kb/ConversationList.tsx`, `src/components/kb/HistoryToggleBar.tsx`, `src/components/SearchBox.tsx`, `src/components/kb/ConversationList.test.tsx`, `src/pages/KbChat.layout.test.tsx`, `src/pages/KbChat.history.test.tsx` |
- Exit gate: `npm run lint && npm run check:tokens && npm run check:ts && npx vitest run src/components src/pages src/lib` exit 0 (reds equal to baseline only).
- Handoff: `docs/_handoff/portal-shell-layout-stage-2-done.md`

### Stage 3: copy, docs, e2e — Reads: stage-2-done
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| H | T-8 i18n | `src/i18n/en/shell.json`, `src/i18n/en/kb.json`, `src/i18n/en/*.json` holding `settings.locale.theme-note`, `src/i18n/vi.json` (generated) |
| I | T-9 user guides | `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
| J | T-10 e2e | `e2e/shell-layout.spec.ts`, `e2e/helpers/shell.ts`, `e2e/sso.spec.ts`, `playwright.config.ts` |
| K | T-13 conventions | `docs/conventions/design-system.md`, `docs/conventions/frontend-architecture.md` |
- Exit gate: `npm run check:fe && npm run test && npm run build` exit 0; `git diff --stat` matches spec Design 5.
- Handoff: `docs/_handoff/portal-shell-layout-stage-3-done.md`

### Final stage: T-11 deploy + E2E on EKS → T-12 senior review (G8) → security scan (G9) → commit
Needs a machine where the repo's bash scripts run (see CONTEXT).

## ORCHESTRATOR
Re-read spec each stage · run stages via sub-agents · verify exit gates by command · FAIL ⇒ G4.3 in that stage · write handoff · launch next.

## ERROR RECOVERY
Agent returns short ⇒ rerun the missing slice · infra unavailable ⇒ record, do not mock · freshness tool unavailable ⇒ record `unverified`.

## FINAL EXIT
R/T 100% ✅ · E2E meets spec · review 0 P0–P1 · scan CLEAN · commit (on approval of the user).
