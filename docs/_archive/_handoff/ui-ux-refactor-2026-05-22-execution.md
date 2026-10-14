# UI/UX Refactor v2 — Execution Prompt

> Auto-generated from plan: `docs/_review/ui-ux-refactor-2026-05-22/00-master-refactor-plan.md`
> Stages: **8** (Stage 2-9, Stage 1 + Phase A đã DONE) | Total deliverables: **~50**
> Status: Day 1 done (Phase A design language + Stage 1: api.ts migration + Foundation Phase B). Resume từ Stage 2.

---

## TASK

Hoàn tất Track C (Compliance refactor: 8 P0 + 21 P1 + ~40 P2) + Track V (Visual Refresh: 16 page redesign theo Modern AI 2026 vibe) trên codebase FE `services/ui/`. Lock convention bằng ESLint + CI. Ship visual V2 behind feature flag `VISUAL_V2`.

## WORKING DIR

`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤ 5 dòng)

- Day 1 done: `api.ts` typed (0 `as any`), foundation 16 components built tại `components/foundation/`, design language doc canonical tại `docs/conventions/ui-design-language.md`, deps Geist+framer-motion+recharts installed, feature flag `VISUAL_V2` ready, `check-fe-tokens.mjs` extended với 4 pattern mới (76 violation expected sẽ fix dần).
- Master plan ID convention: M-P0-XX, M-P1-XX, M-P2-XX (xem `00-master-refactor-plan.md` § Appendix).
- 6 quyết định LOCKED: GO Track V, AI agent execute, ditch HTML prototype, ban emoji, Geist Sans, bỏ greeting.
- 5 open decisions vẫn pending Tech Lead lock (xem § DECISIONS PENDING dưới) — không block Stage 2-3, block từ Stage 4.
- Sub-agent platform: Kiro CLI có `subagent` tool, Variant A.

## CONSTRAINTS

- TypeScript strict (`tsconfig allowJs: false` sau Stage 2).
- ESLint `no-explicit-any` error sau Stage 3 — KHÔNG được introduce `as any` mới.
- Mọi page redesign Phase C ship behind `VISUAL_V2` flag (conditional render): code v1 vẫn chạy nếu flag off.
- KHÔNG touch shadcn `components/ui/*` (DO NOT MODIFY rule).
- KHÔNG hardcode emoji trong JSX (CI catch).
- KHÔNG dùng native `<select>` HTML tag (CI catch — dùng shadcn `<Select>`).
- KHÔNG hardcode color hex trong component (dùng `var(--*)` token).
- Mọi user-facing text qua `intl.formatMessage()` — i18n keys cả `vi.json` + `en.json`.
- Preserve hành vi runtime — visual change OK, behavior change KHÔNG.
- Test phải pass mỗi stage: `npm run lint` + `npm run test:fe` + `npm run check:fe`.

## DECISIONS LOCKED (2026-05-22 21:53)

5 quyết định đã LOCKED — file rationale: `docs/_review/ui-ux-refactor-2026-05-22/decisions.md`.

| # | Decision | Outcome | Affects stage |
|---|---|---|---|
| D1 | State management lib | **DROP Zustand** requirement, convention update | Stage 9B |
| D2 | Form lib | **DROP react-hook-form** requirement, convention update | Stage 9B |
| D3 | Offline UX | **DEFER + DELETE** hook + offline-inbox.ts + tests | Stage 4B (skip wire), Stage 9B (delete) |
| D4 | Builder "Submit for Approval" CTA | **RENAME "Xuất bản"** + ConfirmDialog | Stage 7B |
| D5 | Tenant switcher scope | **VERIFY BE first** pre-Stage 8; fallback A (cosmetic + banner + ConfirmDialog) | Stage 8 |

**Voided tasks** (do D3): `M-P1-02` (offline-inbox raw fetch — sẽ delete cùng file), `M-P1-15` (offline UX wire).

Stage 2-7 unblocked. Stage 8 D5 best-effort verify pre-stage.

---

## EXECUTION — 8-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1-2 sub-agent DAG blocking.

---

### Stage 2: Compliance P0 — Auth + Navigation/IA

**Sub-agents**: 2 parallel

- Agent 2A (Type-safety / Auth Engineer): `M-P0-02` (Sonner next-themes → `@/lib/theme`), `M-P0-03` (AdminGuard component + wrap admin routes), `M-P1-05` (BrowserView.jsx → BrowserView.tsx)
- Agent 2B (Navigation/IA Engineer): `M-P0-04` (Sidebar Admin section conditional), `M-P0-05` (Builder ADVANCED nav `/templates` → `/builder`), `M-P0-06` (`/builder` standalone route + BuilderEntry page), `M-P1-16` (Breadcrumb composite + wire RunNew/Builder/Admin/AuditTimeline)

**Key files to read**:
- `services/ui/src/components/ui/sonner.tsx` (next-themes import)
- `services/ui/src/lib/theme.tsx` (existing ThemeProvider)
- `services/ui/src/App.tsx` (admin routes line 63-66)
- `services/ui/src/lib/api.ts` + `src/types/api.ts` (User type, roles field)
- `services/ui/src/components/AppShell.tsx` (PRIMARY/ADVANCED nav arrays line 39-52)
- `services/ui/src/pages-next/admin/*` (4 admin pages — bị unreachable)
- `services/ui/src/components/BrowserView.jsx` (file `.jsx` cuối cùng)
- `docs/conventions/ui-design-language.md` § 6 iconography + § 12.5 sidebar pattern
- `services/ui/src/components/composite/PageHeader.tsx` (existing pattern reference cho Breadcrumb)

**Exit gate**:
- [ ] `grep -r "from 'next-themes'" services/ui/src` → 0 matches
- [ ] `npm ls next-themes` trong `services/ui/` → empty hoặc removed
- [ ] `find services/ui/src -name "*.jsx"` → 0 matches (BrowserView migrated)
- [ ] `services/ui/tsconfig.json` `allowJs` set `false` (vì BrowserView đã migrate)
- [ ] Manual: login as Operator role → gõ `/admin/users` → bị redirect `/dashboard` + toast (verify AdminGuard)
- [ ] Click sidebar "Builder" link → mở `/builder` (BuilderEntry draft list), KHÔNG còn trỏ `/templates`
- [ ] Manual: navigate `/builder` (no templateId) → page render, KHÔNG 404
- [ ] Admin user thấy Admin section trong sidebar; non-admin KHÔNG thấy
- [ ] RunNew/Builder/Admin/AuditTimeline page render với Breadcrumb back-link
- [ ] `npm run lint` pass
- [ ] `npm run test:fe` pass (≥128 tests)
- [ ] `npm run build` pass

**Handoff**: Ghi vào `docs/_handoff/stage-2-done.md`:
- Files created/modified (list paths)
- Admin role check logic confirmed (which `api.user()` field)
- BrowserView WebSocket message types confirmed
- Test count after stage

---

### Stage 3: Verify + Motion cleanup + ESLint hardening

**Reads**: `docs/_handoff/stage-2-done.md`
**Assumes done**: AdminGuard, Sonner fix, BrowserView migrated, sidebar Admin nav, /builder route, Breadcrumb wired.

**Sub-agents**: 2 parallel

- Agent 3A (QA / Motion): `M-P0-07` (E2E Playwright test mobile sidebar focus trap — viewport 375×667, mở sidebar, Tab 20 lần assert active element luôn nằm trong `<aside>`), `M-P1-11` (replace `transition-colors duration-300` trong AppShell + ChatSidebar bằng `var(--t-base)` style; SKIP shadcn primitives), verify `M-P0-08` (spacing tokens `--s-1…--s-12` declared trong `styles.css` — Day 1 Phase B đã làm, confirm)
- Agent 3B (ESLint Engineer): `M-P1-04` (install `@typescript-eslint/eslint-plugin`, `eslint-plugin-jsx-a11y`, `eslint-plugin-react-hooks`, `eslint-plugin-unused-imports`; enable `no-explicit-any` error, `no-unused-vars`, `unused-imports/no-unused-imports`, `react-hooks/rules-of-hooks` + `exhaustive-deps`, `jsx-a11y/label-has-associated-control` + `aria-props`, `no-console` warn, `no-restricted-imports` cấm `next-themes`); fix mọi lint error xuất hiện; cập nhật `eslint.config.js` không break existing rules

**Key files to read**:
- `services/ui/eslint.config.js` (existing 2 rules)
- `services/ui/playwright.config.ts`
- `services/ui/e2e/auth.setup.ts` + `e2e/parity-pass-1.spec.ts` (existing E2E pattern)
- `services/ui/src/components/AppShell.tsx` (line 78-96 focus trap code, line 153/215/224/233 transition-colors)
- `services/ui/src/components/ai/ChatSidebar.tsx` (line 72 duration-300)
- `services/ui/src/styles.css` (verify --s-* declared)
- `docs/conventions/ui-design-language.md` § 5 motion

**Exit gate**:
- [ ] `e2e/mobile-sidebar-focustrap.spec.ts` exists và pass: `npx playwright test mobile-sidebar-focustrap`
- [ ] `grep -r "transition-colors\|duration-300\|duration-200" services/ui/src/components/AppShell.tsx services/ui/src/components/ai/ChatSidebar.tsx` → 0 matches (SKIP shadcn)
- [ ] `grep -r "var(--s-" services/ui/src/styles.css` → ≥12 matches
- [ ] `npm run lint --max-warnings=0` pass với rules mới enabled
- [ ] `grep -E "no-explicit-any|jsx-a11y|react-hooks" services/ui/eslint.config.js` → present
- [ ] `npm run test:fe` pass
- [ ] `npm run check:fe` pass

**Handoff**: Ghi vào `docs/_handoff/stage-3-done.md`:
- ESLint rules enabled (full list)
- E2E focus trap result (pass/fail with screenshot link)
- Lint fixes applied (count + locations summary)

---

### Stage 4: Compliance Phase 2 cleanup (parallel batch A + B)

**Reads**: `docs/_handoff/stage-3-done.md`, `docs/_review/ui-ux-refactor-2026-05-22/decisions.md` (5 open decisions locked)
**Assumes done**: Stage 2 + Stage 3 completed, ESLint strict.

**Sub-agents**: 2 parallel

- Agent 4A (Composite & State): 5 deliverables
  - `M-P1-09` Replace inline error div trong `Templates.tsx:171-173`, `AuditTimeline.tsx:244-249`, `RunDetail.tsx:113-116` bằng `<ErrorState onRetry={refetch} />`
  - `M-P1-10` Replace `<a href={'/runs/${id}/audit'}>` trong `RunDetail.tsx:195` bằng `<Link to={...}>`
  - `M-P1-12` Fix inline `transition: 0.2s` trong `composite/SwipeableApprovalCard.tsx:89` → `var(--t-base)`
  - `M-P1-06` PrefsProvider reactive: `lib/prefs.tsx` expose `setDensity`/`setReduceMotion` callback; restore pref trên mount; `Settings.tsx` dùng context thay vì `setAttribute` direct
  - `M-P1-14` `App.tsx` Suspense fallback "Loading..." → "Đang tải…" (i18n key `common.loading` nếu Provider trên Suspense, nếu không tĩnh VN)

- Agent 4B (i18n & a11y): 5 deliverables
  - `M-P1-13` ChatSidebar 8 string + 3 aria-label → `vi.json`/`en.json` namespace `chat.*`. `AppShell.tsx` "AI Assistant" aria-label → `intl.formatMessage`
  - `M-P2-02` English trong `ScheduleSection` (Cron, Timezone), `RetryPolicyFields` (Max Attempts, Backoff Coefficient, Initial Interval, Max Interval), `ApprovalCard` (Approve, Reject) → vi.json + en.json
  - `M-P1-07` Form a11y: 12 control thiếu `htmlFor`/`aria-label` (Runs.tsx:163/175/186, AuditTimeline.tsx:189/201, AgentCatalog.tsx:121, admin/Users.tsx:77, Settings.tsx:271, Sessions.tsx:393, RunNew.tsx:325) — add `id` + `<Label htmlFor>` hoặc `aria-label`
  - `M-P1-08` Templates clone button thiếu `aria-label` (chỉ có `title`) — `Templates.tsx:253`
  - `M-P1-03` `useSSE` invalidation: thêm `refetchType: 'active'`. + `M-P2-22` Bell `aria-live="polite"` + count cho screen reader (`AppShell.tsx:247-250`)

  > **VOID per D3**: M-P1-02 (offline-inbox raw fetch) + M-P1-15 (wire useOfflineApprovals) — file sẽ bị xoá Stage 9B, không touch ở đây.

**Key files to read**:
- `services/ui/src/components/composite/ErrorState.tsx` (existing pattern)
- `services/ui/src/components/composite/EmptyState.tsx`
- `services/ui/src/i18n/vi.json` + `en.json`
- `services/ui/src/lib/prefs.tsx` (line 12-18 effect)
- `services/ui/src/lib/api.ts` (decide method signature)
- `services/ui/src/lib/offline-inbox.ts:156`
- `services/ui/src/hooks/useSSE.ts` (line 23-25 invalidation)
- `services/ui/src/components/ai/ChatSidebar.tsx` (8 hardcoded strings)
- `services/ui/src/components/AppShell.tsx` (Suspense fallback context, bell area)
- `docs/conventions/ui-design-language.md` § 11 empty/loading/error pattern

**Exit gate**:
- [ ] `grep -E "<div className=\"rounded-md bg-status-err-bg" services/ui/src/pages-next` → 0 matches (ErrorState replaced)
- [ ] `grep -E "<a href=" services/ui/src/pages-next` → 0 hoặc all SSO Login (acceptable)
- [ ] `grep -E "transition: ['\"]?[0-9]+\\.?[0-9]*s" services/ui/src` → 0 matches
- [ ] `grep -r "loading\\.\\.\\." services/ui/src/App.tsx` → 0 matches
- [ ] PrefsProvider: open Settings → toggle density compact → refresh page → density persists
- [ ] `grep -E ">Approve<|>Reject<|>Cron<|>Timezone<|Max Attempts" services/ui/src` → 0 matches
- [ ] `grep -E "<select " services/ui/src/pages-next` → 0 matches (đã thay shadcn Select Phase B foundation, hoặc thay khi touch trong Phase C)
- [ ] Mọi form control có `<Label htmlFor>` hoặc `aria-label` (jest-axe pass)
- [ ] `grep -r "await fetch" services/ui/src/lib/offline-inbox.ts` → 0 matches
- [ ] `grep -r "as any" services/ui/src --include="*.tsx" --include="*.ts"` → 0 matches (trừ test fixtures explicit allowed)
- [ ] `npm run check:fe` violation count giảm vs Day 1 baseline (76)
- [ ] `npm run lint` + `test:fe` pass

**Handoff**: Ghi vào `docs/_handoff/stage-4-done.md`:
- i18n keys added (count + sample paths)
- Compliance Phase 2 progress: P1 closed count
- check-fe-tokens violation: before → after
- Open decisions resolved (D1-D5 outcome)

---

### Stage 5: Page Redesign Wave 1 (Dashboard + Login + Templates + AgentCatalog)

**Reads**: `docs/_handoff/stage-4-done.md`
**Assumes done**: Foundation 16 components ready, ESLint strict, compliance P0+P1 cleanup done.

**Sub-agents**: 2 parallel

- Agent 5A (Dashboard + Login redesign):
  - **Dashboard.tsx**: Bỏ greeting "Chào buổi sáng…" hoàn toàn. Hero card subtle gradient (`<HeroGradient variant="subtle">`). 3 KPI dùng `<MetricCard>` với `<Sparkline>` thay text-only "Tuần này". Inbox card: lucide `Inbox` 18px thay 🐌; "Bắt đầu nhanh" → `Zap` thay ⚡; "Tuần này" → `TrendingUp` thay 📈. CTA buttons: `Play`/`ListChecks`/`History`/`Workflow` thay 🚀📺🕓🌿. Bảng "Lượt chạy gần đây" → `<DataTable>`. Status pill → `<StatusBadge>`. Timestamp → `<TimestampRelative>`. Page transition framer-motion `<motion.div variants={fadeInUp}>`. Behind `VISUAL_V2` flag.
  - **Login.tsx**: Hero illustration (1 trong 5 EmptyIllustration variant hoặc custom mới). Brand wordmark designed (text "AgentOps" với Geist 700 + accent dot). Background `<HeroGradient variant="full">`. SSO button polish. Behind `VISUAL_V2`.

- Agent 5B (Templates + AgentCatalog redesign):
  - **Templates.tsx**: Card grid 9 ô — replace 💰💊 bằng `<BrandAvatar domain={domain} size={40} />`. Card hover lift framer-motion `whileHover={{y:-2}}`. Featured badge cho template phổ biến (logic: dựa run count nếu có, hoặc tag từ BE). "▶ Bắt đầu" → button với lucide `Play` icon. Meta "🚪 4 đầu vào · 8 bước" → `<ArrowRightFromLine size=12 />` + "4 đầu vào" hoặc bỏ icon, chỉ text với separator dot. EmptyState dùng `<EmptyIllustration variant="grid" />`. Filter row dùng `<Toolbar>`. Behind `VISUAL_V2`.
  - **AgentCatalog.tsx**: Free design (no prototype). Card grid với `<BrandAvatar>` cho agent type. Search + filter row `<Toolbar>`. Create modal dùng shadcn `Dialog` + `Form` + `Select`. Loading skeleton thay jump-from-empty. Default name "An " trailing space → fix. Behind `VISUAL_V2`.

**Key files to read**:
- `docs/conventions/ui-design-language.md` (CANONICAL — đọc kỹ)
- `services/ui/src/components/foundation/index.ts` (16 components available)
- `services/ui/src/lib/motion.ts` (presets)
- `services/ui/src/lib/featureFlags.ts` (VISUAL_V2)
- `services/ui/src/pages-next/Dashboard.tsx`, `Login.tsx`, `Templates.tsx`, `AgentCatalog.tsx`
- `services/ui/e2e/screenshots/baseline-post-pass-1/{dashboard,login,templates}.png` (current visual reference)
- `services/ui/src/i18n/vi.json` + `en.json`

**Exit gate**:
- [ ] 4 page render trong dev với `VITE_VISUAL_V2=true` không break
- [ ] 4 page render trong dev với `VITE_VISUAL_V2=false` (hoặc flag off) — v1 vẫn chạy
- [ ] `npm run check:fe`: emoji-in-jsx finding cho 4 page = 0
- [ ] `grep -E "🌞|🐌|⚡|📈|🚀|📺|🕓|🌿|💰|💊|🚪|📥|🔍" services/ui/src/pages-next/{Dashboard,Login,Templates,AgentCatalog}.tsx` → 0
- [ ] `grep -E "<select " services/ui/src/pages-next/{Dashboard,Login,Templates,AgentCatalog}.tsx` → 0
- [ ] Manual: capture screenshot 4 page V2 (dev mode, light theme + dark theme + 3 tenants × hover state) → 8 PNG vào `e2e/screenshots/v2-wave-1/`
- [ ] Lint + test pass
- [ ] No regression trong page chưa redesign (smoke check)

**Handoff**: Ghi vào `docs/_handoff/stage-5-done.md`:
- 4 page V2 components: file paths
- Foundation components consumed: list
- Screenshot V2: file paths
- Behavior parity check: pass/fail per page

---

### Stage 6: Page Redesign Wave 2 (Runs + AuditTimeline + Sessions + Settings + RunNew)

**Reads**: `docs/_handoff/stage-5-done.md`
**Assumes done**: Wave 1 4 page V2 ready, foundation pattern proven.

**Sub-agents**: 2 parallel

- Agent 6A (DataTable-heavy: Runs + AuditTimeline):
  - **Runs.tsx**: Toàn bộ table → `<DataTable>` (sticky header, sort, zebra optional, hover lift NO). Native `<select>` filter row → shadcn `<Select>` (Workflow filter, Date range). Status pill → `<StatusBadge status pulse?={isRunning} />`. Timestamp → `<TimestampRelative>`. EmptyState `<EmptyIllustration variant="search" />`. SSE Live indicator `<LiveDot pulse />` ở header. Filter row → `<Toolbar>`. "📥 Xuất CSV" → button với lucide `Download size=14`. Behind flag.
  - **AuditTimeline.tsx**: Timeline pattern — dùng `<DataTable>` cho table view OR keep timeline visual với redesign (dot + line + event card). Event-type icon column added (`<CheckCircle2 />`/`<AlertCircle />`/`<XCircle />`). Filter native select → shadcn Select. EmptyState illustration. Behind flag.

- Agent 6B (Mid-tier: Sessions + Settings + RunNew):
  - **Sessions.tsx**: Tile grid → cleaner card layout. `<StatusBadge>` cho session expiry. Touch BrowserView render flow (preserve behavior). `window.confirm()` revoke → `<ConfirmDialog>` (M-P2-15 done parallel). Native select → shadcn. Behind flag.
  - **Settings.tsx**: Density radio + reduce-motion checkbox redesign visually (group cards). Preferences restored on mount (already fixed Stage 4). Remove debug line "Current theme: ..." (M-P2-16). Native select → shadcn. Behind flag.
  - **RunNew.tsx**: Wizard 4-step polish — step indicator dùng `<ProgressTimeline>` foundation hoặc redesign inline. FileDrop redesign (illustration thay emoji, English label → i18n). Source system select → shadcn. Behind flag.

**Key files to read**:
- Same foundation + design language doc
- `services/ui/src/pages-next/{Runs,AuditTimeline,Sessions,Settings,RunNew}.tsx`
- `services/ui/src/components/composite/ConfirmDialog.tsx`
- `services/ui/src/components/composite/{Wizard,FileDrop,DatePicker}.tsx`
- `services/ui/src/components/BrowserView.tsx` (đã migrate Stage 2)

**Exit gate**:
- [ ] 5 page render V2 không break
- [ ] `grep -E "<select " services/ui/src/pages-next/{Runs,AuditTimeline,Sessions,Settings,RunNew}.tsx` → 0
- [ ] `grep -r "window.confirm" services/ui/src/pages-next/Sessions.tsx` → 0
- [ ] `grep -r "Current theme" services/ui/src/pages-next/Settings.tsx` → 0
- [ ] `npm run check:fe` violation cho 5 page → 0
- [ ] Capture screenshot V2 → 10 PNG vào `e2e/screenshots/v2-wave-2/`
- [ ] Lint + test pass

**Handoff**: `docs/_handoff/stage-6-done.md`

---

### Stage 7: Page Redesign Wave 3 (RunDetail + Approvals + Builder)

**Reads**: `docs/_handoff/stage-6-done.md`
**Assumes done**: Wave 1+2 pattern proven, DataTable + StatusBadge + foundation stable.

**Sub-agents**: 2 parallel

- Agent 7A (RunDetail + Approvals — high complexity, merge compliance Phase 3.2 split):
  - **RunDetail.tsx**: Hero header với `<RunHeaderCard>` redesign (gradient subtle hoặc clean). Multi-card stack collapse: gộp "Tệp đính kèm" + "File gốc" thành 1 component `<ArtifactList>` consistent button text. AgentWorkDAG canvas polish (xyflow). Approval section dùng `<DiffViewer>` + brand-correct Approve (accent gradient `<AskAI>`-style WITHOUT sparkles)/Reject (outlined ghost). Audit "Xem thêm" → `<Link>` (đã fix Stage 4 nếu needed). `<TimestampRelative>` mọi nơi. Behind flag.
  - **Approvals.tsx**: Tách `ApprovalDetailSheet.tsx` (slide-over content ~200 LOC — compliance Phase 3.2 merged). List → stagger animation (framer-motion). Risk badge → `<StatusBadge>`. DiffViewer foundation. Inline validation marker (M-P2-19) thay toast-only. Link tới RunDetail từ slide-over (M-P2-21 — kết thúc dead-end). Behind flag.

- Agent 7B (Builder — heaviest, merge compliance Phase 3.1 split + decomp):
  - **Builder.tsx**: Decompose 720 LOC thành:
    - `pages-next/Builder.tsx` (~150 LOC orchestration)
    - `components/builder/BuilderCanvas.tsx` (ReactFlow + dagre layout)
    - `components/builder/StepNode.tsx` (custom node)
    - `components/builder/AgentPicker.tsx` (sidebar drag source)
    - `components/builder/ValidationPanel.tsx` (cycle/orphan UI)
    - `components/builder/BuilderToolbar.tsx` (save/preview/publish)
    - `hooks/useBuilderGraph.ts` (graph state hook)
  - Visual redesign: 3-panel layout polish, palette card với BrandAvatar cho agent type, canvas chrome, inspector panel. Unsaved-changes guard `useBlocker` (M-P2-18). **D4 LOCKED**: rename "Submit for Approval" → "Xuất bản" + `<ConfirmDialog>` "Xuất bản template? Hành động này áp dụng ngay." (i18n keys `builder.publish.confirm.{title,body,confirm,cancel}`). Read-only indicator cho Viewer role. Inline validation marker on nodes (M-P2-19). Behind flag.

**Key files to read**:
- `services/ui/src/pages-next/{RunDetail,Approvals,Builder}.tsx`
- `services/ui/src/components/RunDetail/{AgentWorkDAG,AgentDetailPanel,RunHeaderCard,etc}.tsx`
- `services/ui/src/components/builder/{AgentConfigPanel,FilterRulesTable}.tsx` (existing partial)
- `services/ui/src/components/composite/DiffView.tsx` (will replace with DiffViewer foundation)
- `docs/conventions/ui-design-language.md` § 12 component patterns + § 10 AI presence

**Exit gate**:
- [ ] `Builder.tsx` LOC ≤ 200, decomposed components exist
- [ ] `Approvals.tsx` ≤ 400 LOC, ApprovalDetailSheet exists
- [ ] `RunDetail.tsx` artifact list unified
- [ ] 3 page render V2, V1 fallback works
- [ ] Builder navigate-away với unsaved changes → confirm dialog
- [ ] No emoji, no native select trong 3 page
- [ ] Capture screenshot V2 → 6 PNG vào `e2e/screenshots/v2-wave-3/`
- [ ] Lint + test pass (Builder unit tests phải update — hooks/useBuilderGraph có test)

**Handoff**: `docs/_handoff/stage-7-done.md`

---

### Stage 8: Page Redesign Wave 4 (Admin × 4) + AppShell polish

**Reads**: `docs/_handoff/stage-7-done.md`
**Assumes done**: 11 page V2 ready, foundation pattern fully validated.

**Sub-agents**: 1 sub-agent (5 deliverables)

- Agent 8 (Admin batch + AppShell visual):
  - **admin/Users.tsx**, **admin/Runners.tsx**, **admin/Policies.tsx**, **admin/Departments.tsx**: Batch redesign — mọi page dùng `<DataTable>` pattern thống nhất, `<Toolbar>` filter, `<StatusBadge>`, `<TimestampRelative>`, EmptyState `<EmptyIllustration variant="list" />`. Native select → shadcn. Form modals dùng shadcn `Form`. Behind flag.
  - **AppShell.tsx**: Topbar visual polish — search button gradient subtle on hover, theme toggle smoother, tenant switcher dropdown polish, bell pulse on new notification (`<LiveDot>` integration), AI assistant button → `<AskAI>` style với Sparkles + glow. Sidebar nav: active link upgrade với `--glow-accent` subtle. Behind flag.
  - **D5 LOCKED (fallback A)**: Tenant switcher click → `<ConfirmDialog>` "Đổi tenant branding? Dữ liệu vẫn theo tài khoản đăng nhập." Add subtle banner topbar `text-tiny text-muted` "Branding: [tenant]". Pre-stage tôi (main agent) verify BE `services/api/auth.py` + `app.py` xem tenant scoping → nếu confirm option B (data-scoped) thì sub-agent gọi `queryClient.invalidateQueries()` + add header `X-Tenant: <id>` vào `lib/api.ts` thay vì confirm dialog.

**Key files to read**:
- `services/ui/src/pages-next/admin/*.tsx`
- `services/ui/src/components/AppShell.tsx`
- `docs/conventions/ui-design-language.md` § 12.5 sidebar + § 12.6 topbar + § 10 AI presence

**Exit gate**:
- [ ] 4 admin page V2 render
- [ ] AppShell V2 — toggle flag → v2 visible
- [ ] No emoji, no native select trong 4 admin page
- [ ] Capture screenshot V2 → 5 PNG (4 admin + AppShell topbar/sidebar) vào `e2e/screenshots/v2-wave-4/`
- [ ] **Total V2 pages = 16/16** (Dashboard + Login + Templates + AgentCatalog + Runs + AuditTimeline + Sessions + Settings + RunNew + RunDetail + Approvals + Builder + 4 admin)
- [ ] Lint + test pass
- [ ] Run full test suite + check:fe — bundle size visualizer report (`npx vite-bundle-visualizer`)

**Handoff**: `docs/_handoff/stage-8-done.md`:
- All 16 page V2 status
- Bundle size: baseline → after V2 (gzipped)
- AppShell V2 deliverables
- Outstanding visual issues (nếu có) cho Stage 9 iterate

---

### Stage 9: Iterate + Test backfill + CI lock + Cleanup + Senior Review

**Reads**: `docs/_handoff/stage-8-done.md`
**Assumes done**: All 16 page V2 + AppShell V2 ready, bundle measured.

**Sub-agents**: 2 parallel

- Agent 9A (Test + CI lock — Phase E):
  - **Test backfill**: Component test cho 7 page chưa có test (Dashboard, Runs, Sessions, Settings, Templates, AuditTimeline, Approvals). Mỗi test: `render()` + axe assertion + ≥1 user interaction.
  - **E2E flow tests**: `e2e/critical-flows.spec.ts` — login → dashboard → templates → run → approve → audit. ≥3 assertion per flow.
  - **Visual regression rebake**: `npx playwright test --update-snapshots` cho 16 page V2. Archive old `e2e/screenshots/baseline-post-pass-1/` → `baseline-pre-v2/`.
  - **CI gate strict**: Update `.gitlab-ci.yml` (or `.github/workflows/ci.yml`) thêm coverage threshold ≥70% lines, visual regression strict mode, `check-fe-tokens` mandatory pass.

- Agent 9B (Cleanup + Senior Review — Phase F):
  - **Dead code sweep** (M-P2-04, M-P2-05 + D3, M-P2-12, M-P2-14):
    - Delete 8 dead composite (ArtifactCard, Combobox, LoadingSkeleton, NotificationCenter, NotificationPreferences, ProgressTimeline, SessionTile, SwipeableApprovalCard) — confirm với current consumer first.
    - **D3 LOCKED**: Delete `useOfflineApprovals` hook + `lib/offline-inbox.ts` + `__tests__/offline-inbox.test.ts` + i18n keys offline trong vi.json/en.json. Tag git `pre-deadcode-sweep` để restore dễ nếu Q3 cần.
    - Delete unused `components/ui/sidebar.tsx` (23KB shadcn).
    - Clean legacy CSS classes `styles.css:206-400` không có consumer.
    - Audit + remove 113 unused i18n keys (M-P2-03).
  - **Convention update** (D1 + D2 LOCKED):
    - Update `docs/conventions/frontend-architecture.md` §7 state table: bỏ Zustand row hoặc đổi "required" → "optional, when complex". Comment: "Locked 2026-05-22 per decisions.md D1 — useState + custom event acceptable cho UI state đơn giản."
    - Update §7 same approach: drop react-hook-form requirement (D2). useState + shadcn Form acceptable.
  - **Prototype cleanup** (Phase F):
    - Delete `docs/prototypes/*.html`
    - Update `docs/conventions/frontend-architecture.md` §13 → "Code as visual source of truth. Visual reference: `docs/conventions/ui-design-language.md`. HTML prototype deprecated 2026-05-22."
    - Deprecate `scripts/check-prototype-coverage.mjs` (warn-only → archive).
    - Update `scripts/.fe-checks-allowlist.json` — remove allowlisted entries giờ đã fix.
  - **Flag flip prep**: Set `VISUAL_V2` default `true` trong `lib/featureFlags.ts`. Add to `.env.example`. **Flip prod chỉ sau UAT pass 1 tuần** — không flip ngay.
  - **Other compliance polish** (M-P1-21, M-P2-11, M-P2-13):
    - `muted-foreground` → `text-muted` migration: gradual sweep (chỉ touch khi có file đang touch).
    - OTel dynamic import: wrap `lib/telemetry.ts` trong dynamic `import()` block. Verify bundle reduce ~80KB gzipped.
    - `dagre` → `@dagrejs/dagre` upgrade: test layout output unchanged.
  - **Senior Review**: tự audit toàn bộ 16 page V2 + foundation + convention. Output review document tại `docs/_review/ui-ux-refactor-2026-05-22/senior-signoff.md`. Block ship nếu có P0/P1 finding.

**Key files to read**:
- All page V2 + foundation
- `docs/_review/ui-ux-refactor-2026-05-22/00-master-refactor-plan.md` § Success Metrics
- `services/ui/playwright.config.ts`
- `.gitlab-ci.yml` hoặc `.github/workflows/ci.yml`
- `scripts/.fe-checks-allowlist.json`
- `docs/conventions/frontend-architecture.md` §13

**Exit gate** (cuối cùng):
- [ ] Component test coverage ≥70% lines (verify với `npm run test:fe -- --coverage`)
- [ ] 7 page có dedicated test + axe pass
- [ ] E2E flow test: ≥3 critical flow pass
- [ ] Visual regression: 16 page V2 baseline updated, strict diff CI enforced
- [ ] Old prototype HTML deleted
- [ ] FE convention §13 updated
- [ ] Dead code sweep: 8 composite + 1 hook (decision D3) + sidebar.tsx + legacy CSS removed
- [ ] 113 unused i18n keys removed
- [ ] OTel bundle reduce verified (`vite-bundle-visualizer` before/after)
- [ ] `VISUAL_V2` default `true` trong dev, env-driven prod
- [ ] `npm run lint` strict pass + `npm run check:fe` pass + `npm run test:fe` pass + `npm run e2e` pass
- [ ] **Final metrics check vs § 6 Success Metrics master plan** (xem bảng quantitative):
  - `tsc --noEmit` errors = 0
  - `as any` casts = 0
  - Hardcoded English JSX = 0
  - Hardcoded VN allowlist = 0 (hoặc <10 với justification)
  - Unused i18n keys = 0
  - `.js`/`.jsx` files in src = 0
  - Pages without test = 0
  - Components without aria = 0
  - ESLint errors = 0
  - Largest page LOC < 200
  - Dead components = 0
  - Emoji JSX = 0
  - Native `<select>` = 0
  - V2 pages = 16
  - E2E flow tests ≥ 3
- [ ] Senior review: 0 P0–P1 findings
- [ ] User UAT 1 tuần — flag flip prod sau

**Handoff**: `docs/_handoff/stage-9-done.md` (final report):
- All metrics achieved (table)
- Bundle size delta (baseline → after)
- Senior review outcome
- Outstanding follow-ups (P3, defer items)
- UAT plan cho week sau

---

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)

1. **Pre-Stage 4**: ✅ DONE — 5 decisions locked tại `docs/_review/ui-ux-refactor-2026-05-22/decisions.md` (2026-05-22 21:53). Stage 2-7 unblocked, Stage 8 best-effort BE verify pre-stage cho D5.
2. Chạy Stage 2 bằng `subagent` tool (blocking mode, 2 sub-agent parallel, role: kiro_default).
3. Sau khi sub-agents return → verify exit gate (chạy test/grep/build trực tiếp bằng tool).
4. Nếu exit gate PASS → ghi handoff file → proceed Stage tiếp theo.
5. Nếu exit gate FAIL → fix ngay trong context hiện tại, re-verify, KHÔNG skip.
6. Lặp Stage 3 → 9.
7. **Pre-Stage 8**: main agent check BE tenant scoping (`services/api/auth.py` + `app.py`) → output `docs/_review/ui-ux-refactor-2026-05-22/d5-tenant-scope-investigation.md`. Nếu inconclusive trong 2 ngày → fallback option A per decisions.md D5.
8. Stage 9 include senior review trong sub-agent prompt.
9. Final verify: check ALL exit criteria từ master plan § 6 Success Metrics.

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp.
- Context approaching limit → ghi progress vào handoff file, báo user resume point ("Stage [N] partial. Resume với prompt Stage [N+] trong session mới.").
- Test fail sau stage → fix trong stage đó trước khi proceed.
- ESLint rule mới catch error masive → enable rule từng cái một, fix incrementally, không bật all cùng lúc.
- Bundle size tăng quá target (>+200KB gzipped) sau Wave nào đó → revisit dynamic import strategy, có thể defer feature đến Phase 4 polish.
- Sub-agent overlap file conflict (vd Stage 5 + Stage 4 cleanup chạy parallel touch cùng file) → sequential rerun, không parallel.

## FINAL EXIT CRITERIA (copy từ master plan § 6.1)

| Metric | Target Phase 3 exit |
|---|---|
| `tsc --noEmit` errors | 0 |
| Raw Tailwind palette hits | 0 |
| `as any` casts | 0 |
| Hardcoded English JSX | 0 |
| Hardcoded VN (allowlist) | 0 |
| Unused i18n keys | 0 |
| `.js`/`.jsx` files in src | 0 |
| Pages without test | 0 |
| Components without aria | 0 |
| ESLint errors | 0 |
| Largest page LOC | <200 |
| Dead components | 0 |
| Emoji trong JSX | 0 |
| Native `<select>` tag | 0 |
| Pages V2 designed | 16 |
| Bundle gzipped delta | net ~+60KB sau OTel cleanup |
| E2E flow tests | ≥3 |
| `npm run check:fe` exit | 0 violations |

Senior review pass + 0 P0/P1 = ship-ready. UAT 1 tuần → flip flag prod → remove flag.

---

*Generated 2026-05-22 21:45 từ `docs/_review/ui-ux-refactor-2026-05-22/00-master-refactor-plan.md`. Day 1 (Phase A + Stage 1) completed. Resume từ Stage 2.*
