# Design System Apply — Execution Prompt

> Auto-generated from plan: `docs/plans/design-system-apply-plan.md`
> Stages: 8 | Total deliverables: 41 | Estimated: 20-25 ngày (1 dev) / 10-13 ngày (2 dev parallel)

## TASK

Apply design system (đã document tại `docs/conventions/design-system.md`) vào TOÀN BỘ UI sản phẩm `frt-aix-bo` — 100% page + component compliance, 0 v1 duplicate, 0 broken page, 0 raw palette/hardcoded values.

## WORKING DIR

`<repo-root>` (resolved at runtime — current: `frt-aix-bo` workspace)

## CONTEXT (≤ 5 dòng)

- UI tại `services/ui/src/`: 43 pages trong `pages-next/` (gồm 16 cặp v1↔v2 duplicate + 7 broken pages); foundation 16 components; shadcn 27 components; 5 domain folders.
- Design tokens canonical tại `docs/prototypes/shared/tokens.css`, runtime mirror tại `services/ui/src/styles.css` (`@theme inline` Tailwind bridge).
- Convention doc `docs/conventions/design-system.md` §11.1 list 7 broken pages, §12 chứa Rewrite Checklist.
- Lint: `npm run check:fe` = `lint + check:tokens + check:proto`. Allowlist tại `scripts/.fe-checks-allowlist.json`.
- Per-tenant theming: `[data-tenant]` (FRT/FPT Shop/Long Châu) + `[data-theme]` (light/dark).

## CONSTRAINTS

- PHẢI dùng semantic tokens — banned: `bg-{color}-{n}`, raw hex outside tokens.css/styles.css, `\d+px` outside spacing utilities, raw `rgba(...)` outside design system files.
- PHẢI dùng foundation components khi có sẵn (DataTable, Toolbar, MetricCard, StatusBadge, EmptyState, ErrorState, Skeleton, etc.).
- PHẢI responsive ở 320px / 768px / 1280px; mobile-first.
- PHẢI có i18n qua `intl.formatMessage()` — KHÔNG hardcode text tiếng Việt/Anh trong JSX.
- PHẢI có loading + empty + error states cho mọi data-driven page.
- PHẢI giữ business logic/test green: `npm run lint`, `npx vitest run`, `npm run check:fe` đều pass.
- Branch: `feature/design-system-apply` (tạo từ `fix/ai-team-cluster-deploy`); commits dùng conventional `feat(ui):`, `refactor(ui):`, `test(ui):`, `docs(ui):`.
- KHÔNG đụng business logic của domain components nếu chưa có snapshot test trước khi remediate (Risk #7).

## EXECUTION — 8-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Audit & baseline (Phase 0)

**Sub-agents**: 2 parallel

- Agent 1 (FE auditor): D0.1 + D0.2 + D0.3 + D0.4 — basic audit
  - D0.1: Verify `App.tsx` đang import v1 hay v2 cho từng cặp trong 16 pair → bảng quyết định direction migration
  - D0.2: Run `npm run check:fe` → snapshot baseline (errors/warnings count)
  - D0.3: Grep CSS class legacy (`page-container`, `text-heading-lg`, `gap-md`, `mb-lg`, `wizard-header`, `step-list`, `input-field`, etc.) trong toàn bộ `services/ui/src/` → list file + line + count
  - D0.4: Test 3 tenant (FRT/FPT Shop/Long Châu) × 2 theme — verify `--brand`, `--brand-ink`, `--brand-soft`

- Agent 2 (FE auditor): D0.5 + D0.6 + D0.7 + D0.8 — deep audit
  - D0.5: Compliance matrix cho 27 pages còn lại theo §12 Rewrite Checklist (foundation usage / responsive / loading-empty-error / i18n / motion) — pass/fail cho mỗi cell
  - D0.6: Audit 5 domain component folders (`RunDetail/`, `schedule/`, `agents/`, `ai/`, `approvals/`, `builder/`) — list violations
  - D0.7: Token depth audit — grep hardcoded hex/px/rgba/raw shadow outside design system files
  - D0.8: Đọc `scripts/.fe-checks-allowlist.json` → list expired entries

**Key files to read**:
- `docs/conventions/design-system.md` (toàn bộ, §12 special)
- `services/ui/src/App.tsx`
- `services/ui/package.json`
- `scripts/check-fe-tokens.mjs`
- `scripts/.fe-checks-allowlist.json`

**Exit gate**:
- [ ] Audit report tồn tại tại `docs/_review/design-system-apply-baseline-2026-05-25.md` chứa: (a) bảng compliance matrix 43 pages × 8 checklist items, (b) bảng compliance 5 domain folders, (c) token gap report, (d) hardcoded values count theo file (top 10), (e) bảng quyết định direction cho 16 v1↔v2 pair
- [ ] Phase 1.5 scope (số pages/components cần remediate) xác định cụ thể trong report
- [ ] `npm run check:fe` chạy thành công (kể cả khi fail) — output capture đầy đủ

**Handoff**: Ghi vào `docs/_handoff/design-system-stage-1-done.md`:
- Audit report path
- v1↔v2 direction map (16 entries)
- Phase 1.5 estimated scope (số pages, số components, số violations)
- Top 10 files có nhiều violations nhất
- check:fe baseline (errors, warnings count)

---

### Stage 2: Kill v1 duplicates (Phase 1)

**Reads**: `docs/_handoff/design-system-stage-1-done.md`
**Assumes done**: v1↔v2 direction map có sẵn, baseline check:fe đã capture

**Sub-agents**: 2 parallel

- Agent 1 (FE refactor): D1.1 — 12 main page pairs
  - Theo direction map từ Stage 1: nếu v2 đã route → xoá v1 + rename v2 → tên gốc; nếu v1 còn route → migrate v1 lên chất lượng v2 rồi xoá v2
  - 12 pages: Dashboard, Templates, AgentCatalog, Runs, RunDetail, RunNew, Approvals, Sessions, Settings, Builder, Login, AuditTimeline

- Agent 2 (FE refactor): D1.2 + D1.3 + D1.4 — admin + App.tsx + tests
  - D1.2: 4 admin page pairs (Users, Runners, Policies, Departments)
  - D1.3: Update `App.tsx` lazy imports — cleanup ai-client + dynamic imports
  - D1.4: Update test imports — grep `pages-next/.*\.v2` trong `__tests__/` và sửa hết

**Key files to read**:
- `services/ui/src/App.tsx`
- `services/ui/src/__tests__/*.test.tsx`
- 16 cặp file `pages-next/{Name}.tsx` ↔ `pages-next/{Name}.v2.tsx`

**Exit gate**:
- [ ] 0 file `.v2.tsx` trong `services/ui/src/pages-next/` (verify: `find services/ui/src/pages-next -name "*.v2.tsx" | wc -l` returns 0)
- [ ] File count `pages-next/` ≤ 27 (giảm từ 43)
- [ ] `npm run lint` exit 0
- [ ] `npx vitest run --reporter=basic` exit 0
- [ ] `npm run check:fe` exit 0

**Handoff**: `docs/_handoff/design-system-stage-2-done.md`:
- Files deleted (list paths)
- Files renamed (list old→new)
- App.tsx imports updated (diff summary)
- Test count after stage

---

### Stage 3: Rewrite 7 broken pages (Phase 2)

**Reads**: `docs/_handoff/design-system-stage-2-done.md`
**Assumes done**: 0 v1↔v2 duplicate, App.tsx clean, tests green

**Sub-agents**: 2 parallel

- Agent 1 (FE rewrite): D2.1 + D2.2 + D2.3 + D2.4 — marketplace cluster
  - D2.1: `pages-next/marketplace/Marketplace.tsx`
  - D2.2: `pages-next/marketplace/ListingDetail.tsx`
  - D2.3: `pages-next/marketplace/PublisherPortal.tsx`
  - D2.4: `pages-next/marketplace/MyInstalls.tsx`

- Agent 2 (FE rewrite): D2.5 + D2.6 + D2.7 — onboarding + admin
  - D2.5: `pages-next/onboarding/OnboardingWizard.tsx`
  - D2.6: `pages-next/onboarding/OnboardingReviewQueue.tsx`
  - D2.7: `pages-next/admin/DomainPacks.tsx`

Mỗi page làm theo §12 Rewrite Checklist của convention doc:
- Replace legacy CSS classes → semantic tokens + Tailwind utilities
- Use foundation components (PageHeader, Toolbar, DataTable, Skeleton, EmptyState, ErrorState, etc.)
- Responsive grid: `grid gap-4 sm:grid-cols-2 lg:grid-cols-3`
- Add loading / empty / error states
- i18n via `intl.formatMessage()`
- Motion via `fadeInUp` + `stagger` từ `lib/motion.ts`
- Verify ở 320 / 768 / 1280px

**Key files to read**:
- `docs/conventions/design-system.md` §12
- `services/ui/src/pages-next/Dashboard.tsx` (hoặc Templates.tsx) — reference pattern
- `services/ui/src/components/foundation/index.ts`
- `services/ui/src/lib/motion.ts`
- 7 broken pages

**Exit gate**:
- [ ] 7 pages render đúng ở 320 / 768 / 1280px (verify: Playwright visual snapshot mới chụp tại `services/ui/e2e/screenshots/baseline-comprehensive/`)
- [ ] `npm run check:fe` exit 0
- [ ] Convention doc §11.1 cập nhật: 7 pages mark ✅ thay vì ❌
- [ ] `grep -rn "page-container\|text-heading-lg\|input-field\|wizard-header\|step-list\|gap-md\|mb-lg" services/ui/src/pages-next/marketplace services/ui/src/pages-next/onboarding services/ui/src/pages-next/admin/DomainPacks.tsx` returns 0 hits

**Handoff**: `docs/_handoff/design-system-stage-3-done.md`:
- 7 pages rewrite summary (before/after LOC)
- Foundation components used per page
- Visual snapshots paths

---

### Stage 4: Full compliance remediation Part A (Phase 1.5 — pages)

**Reads**: `docs/_handoff/design-system-stage-3-done.md`
**Assumes done**: 0 v1↔v2 duplicate + 0 broken page

**Sub-agents**: 2 parallel

- Agent 1 (FE compliance): D1.5.1 + D1.5.2 + D1.5.3 — structure layer
  - D1.5.1: Bổ sung foundation components cho pages thiếu — theo compliance matrix Stage 1
  - D1.5.2: Add responsive breakpoints (320/768/1280) cho pages chưa responsive
  - D1.5.3: Add loading state (`<Skeleton>`), empty state (`<EmptyState>`), error state (`<ErrorState>`)

- Agent 2 (FE compliance): D1.5.4 + D1.5.5 — content layer
  - D1.5.4: i18n coverage 100% — replace hardcoded text bằng `intl.formatMessage()`; thêm key vào `services/ui/src/i18n/messages/{vi,en}.json`
  - D1.5.5: Add motion presets (`fadeInUp` + `stagger` từ `lib/motion.ts`) cho lists/grids chưa có

**Scope**: ~27 pages còn lại (sau dedupe + sau rewrite 7 broken). Chính xác list từ Stage 1 compliance matrix.

**Key files to read**:
- `docs/_handoff/design-system-stage-1-done.md` (compliance matrix)
- `services/ui/src/components/foundation/index.ts`
- `services/ui/src/lib/motion.ts`
- `services/ui/src/i18n/messages/vi.json`, `en.json`
- `services/ui/src/components/composite/{EmptyState,ErrorState}.tsx` (nếu có)

**Exit gate**:
- [ ] Compliance matrix updated: ≥ 95% pass cho mọi page × {foundation, responsive, loading-empty-error, i18n, motion}
- [ ] `npm run check:fe` exit 0
- [ ] `grep -rn 'placeholder.*"[A-Z]\|>\s*[A-Z][a-zà-ỹ]\{3,}\s*<' services/ui/src/pages-next | grep -v "intl\|formatMessage\|t(" | wc -l` ≤ 10 (manual review acceptable)
- [ ] `npx vitest run` exit 0

**Handoff**: `docs/_handoff/design-system-stage-4-done.md`:
- Pages remediated (count + list)
- New i18n keys added (count)
- Motion preset usages added (list)

---

### Stage 5: Full compliance remediation Part B (Phase 1.5 — components + tokens)

**Reads**: `docs/_handoff/design-system-stage-4-done.md`
**Assumes done**: 27 pages compliance ≥ 95%

**Sub-agents**: 1

- Agent 1 (FE compliance + token expert): D1.5.6 + D1.5.7 + D1.5.8 — depth layer
  - D1.5.6: Domain components audit + remediate (`components/{RunDetail,schedule,agents,ai,approvals,builder}/`) — tokens compliance, foundation usage, responsive variants. Snapshot test trước khi remediate (Risk #7).
  - D1.5.7: Hardcoded values cleanup — replace `#fff`, `12px`, `rgba(...)` literal → tokens (theo D0.7 grep từ Stage 1)
  - D1.5.8: Verify 13 token categories đều dùng đúng vai trò (status badges → `--status-*`, risk → `--risk-*`, depth → `--depth-*`, motion → `--t-*`, gradients → `--gradient-*`)

**Key files to read**:
- `docs/_handoff/design-system-stage-1-done.md` (token gap report, hardcoded values list)
- `services/ui/src/components/{RunDetail,schedule,agents,ai,approvals,builder}/`
- `services/ui/src/styles.css` (token definitions)

**Exit gate**:
- [ ] 0 hardcoded hex outside `styles.css` + `tokens.css` (verify: `grep -rEn "#[0-9a-fA-F]{3,8}" services/ui/src --include="*.tsx" --include="*.ts" | grep -v "node_modules\|\.test\." | wc -l` = 0)
- [ ] 0 raw `rgba(`/`rgb(` outside design system files
- [ ] `npm run check:fe` exit 0 (extended rule với hardcoded value detection)
- [ ] All 13 token categories verified used trong codebase (grep present)
- [ ] Snapshot tests cho domain components pass (`npx vitest run components/`)

**Handoff**: `docs/_handoff/design-system-stage-5-done.md`:
- Components remediated (folder count + violation count before/after)
- Hardcoded values replaced (count)
- Token category usage map (13 entries)

---

### Stage 6: PWA + per-tenant polish (Phase 3)

**Reads**: `docs/_handoff/design-system-stage-5-done.md`
**Assumes done**: 100% compliance pages + components

**Sub-agents**: 2 parallel

- Agent 1 (FE PWA): D3.1 + D3.2 + D3.3 — PWA assets + install
  - D3.1: Tạo dedicated maskable icon `services/ui/public/icons/icon-512-maskable.png` với 10% safe-zone padding (generate qua https://maskable.app/editor nếu không có designer)
  - D3.2: Update `services/ui/public/manifest.webmanifest` — icons array với 2 entry riêng cho `purpose: "any"` + `purpose: "maskable"`
  - D3.3: Test PWA install flow — iOS Safari Add to Home Screen + Android Chrome Install. Lighthouse PWA audit.

- Agent 2 (FE polish): D3.4 + D3.5 + D3.6 — theme + UX polish
  - D3.4: Test 3 tenant theme switch (FRT/FPT Shop/Long Châu) ở light + dark — 6 combos. Document via screenshots.
  - D3.5: Verify safe-area insets trên iPhone notch device (Safari responsive simulator)
  - D3.6: Add "Desktop required" overlay cho `Builder.v3.tsx` ở viewport `< md`

**Key files to read**:
- `services/ui/public/manifest.webmanifest`
- `services/ui/index.html`
- `services/ui/src/styles.css` (safe-area block)
- `services/ui/src/lib/tenant.ts`
- `services/ui/src/lib/theme.ts`

**Exit gate**:
- [ ] Lighthouse PWA score ≥ 90 (verify: chạy `lighthouse https://agentops.test --view --preset=desktop` hoặc Chrome DevTools)
- [ ] PWA install thành công trên ≥ 2 platform (iOS + Android, document screenshots)
- [ ] 3 tenant × 2 theme = 6 combos render đúng (visual proof)
- [ ] Maskable icon kiểm tra qua https://maskable.app/ (visual)
- [ ] Builder.v3.tsx hiển thị "Desktop required" ở viewport `< 768px`

**Handoff**: `docs/_handoff/design-system-stage-6-done.md`:
- Lighthouse PWA score
- PWA install screenshots paths
- 6 tenant×theme screenshots paths
- Maskable icon path

---

### Stage 7: CI enforcement + governance (Phase 4)

**Reads**: `docs/_handoff/design-system-stage-6-done.md`
**Assumes done**: PWA polish hoàn tất

**Sub-agents**: 1

- Agent 1 (DevOps + FE): D4.1 + D4.2 + D4.3 + D4.4 + D4.5 — CI + governance
  - D4.1: Add `npm --prefix services/ui run check:fe` vào `.gitlab-ci.yml` stage `test` (verify chưa có)
  - D4.2: Add eslint rule custom ban legacy CSS class trong `services/ui/.eslintrc.cjs`:
    ```js
    'no-restricted-syntax': ['error', {
      selector: 'Literal[value=/\\b(page-container|text-heading-lg|text-heading-md|input-field|wizard-header|step-list|gap-md|gap-lg|mb-md|mb-lg|p-md|p-lg)\\b/]',
      message: 'Legacy CSS class banned. Use semantic tokens + Tailwind utilities.'
    }]
    ```
  - D4.3: Auto Playwright visual regression diff trên MR — comment screenshots vào MR khi có diff (GitLab CI rule với `artifacts:reports`)
  - D4.4: Pre-commit hook chạy `check:tokens` cho file UI thay đổi (`scripts/hooks/pre-commit`)
  - D4.5: Update `docs/conventions/design-system.md` §11 — mark 7 pages thành ✅, refresh "Last updated"

**Key files to read**:
- `.gitlab-ci.yml`
- `services/ui/.eslintrc.cjs` (hoặc `eslint.config.js`)
- `scripts/hooks/pre-commit` (nếu có)
- `docs/conventions/design-system.md`

**Exit gate**:
- [ ] `.gitlab-ci.yml` có job chạy `check:fe` trong stage `test`
- [ ] Test eslint rule bằng MR cố tình vi phạm — fail
- [ ] Pre-commit hook block commit có CSS legacy class (test bằng dummy commit)
- [ ] Convention doc §11 updated, "Last updated" = ngày hiện tại
- [ ] Visual regression diff comment posted lên test MR (verify bằng dry run)

**Handoff**: `docs/_handoff/design-system-stage-7-done.md`:
- CI config diff
- ESLint rule snippet
- Pre-commit hook diff
- Test MR results (intentional violation → fail)

---

### Stage 8: Senior review + sign-off (Phase 5)

**Reads**: `docs/_handoff/design-system-stage-7-done.md`
**Assumes done**: All 7 stages complete + CI enforced

**Sub-agents**: 1 (senior reviewer role)

- Agent 1 (senior reviewer): D5.1 + D5.2 + D5.3
  - D5.1: Compile cumulative report tại `docs/_review/design-system-apply-final-2026-XX-XX.md` gồm:
    - Pages migrated count (43 → final count)
    - Tokens added/changed count
    - Violations closed count (banned palette + hardcoded values + legacy CSS)
    - Before/after screenshots cho 7 broken pages rewrite
    - Lighthouse PWA score before/after
    - Compliance matrix final state
  - D5.2: Senior review checklist:
    - 0 P0/P1 finding
    - ≤ 2 P2 finding (acceptable)
    - All exit gates passed
    - DoD từ plan §4 satisfied
  - D5.3: Update CASAN scorecard nếu áp dụng

**Key files to read**:
- `docs/plans/design-system-apply-plan.md` (DoD §4)
- All 7 handoff files: `docs/_handoff/design-system-stage-{1..7}-done.md`
- `docs/architecture/agentops-casan-readiness-scorecard.html` (nếu áp dụng)

**Exit gate**:
- [ ] Senior review verdict APPROVED (0 P0/P1)
- [ ] Final report published tại `docs/_review/design-system-apply-final-*.md`
- [ ] Risk Register updated: tất cả 8 risks đóng hoặc downgrade đến P3
- [ ] Toàn bộ DoD §4 từ plan đều `[x]`

**Handoff**: `docs/_handoff/design-system-stage-8-done.md`:
- Final report path
- Senior verdict (APPROVED / REJECTED + reasons)
- DoD checklist final state
- CASAN scorecard delta (nếu áp dụng)

---

## ORCHESTRATOR INSTRUCTIONS

> Variant A: Kiro CLI (có sub-agent tool)

1. Chạy Stage 1 bằng `use_subagent` tool (`InvokeSubagents`, role: `kiro_default`, blocking)
2. Sau khi sub-agents return → verify exit gate (chạy test/grep/build trực tiếp)
3. PASS → ghi handoff file → proceed Stage 2
4. FAIL → fix ngay trong context hiện tại, re-verify, KHÔNG skip
5. Lặp tuần tự cho đến Stage 8
6. Stage 8 sub-agent prompt PHẢI bao gồm senior review checklist (workflow §5)
7. Final verify: check ALL exit criteria từ plan `docs/plans/design-system-apply-plan.md` §4 (DoD)

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc handoff, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point ("Resume bằng cách paste Stage X prompt trong session mới")
- Test fail sau stage → fix trong stage đó trước khi proceed
- Phase 0 (Stage 1) cho thấy pass rate ≥ 80% → có thể downgrade Stage 4-5 thành cleanup nhỏ (ghi rõ trong handoff)
- Phase 0 cho thấy pass rate < 50% → tách Stage 4-5 thành sprint riêng, báo user trước khi tiếp

## FINAL EXIT CRITERIA (từ plan §4)

- [ ] 0 v1↔v2 duplicate pair
- [ ] 0 broken page (7 pages từ convention §11.1 đã rewrite)
- [ ] 100% pages + components dùng semantic tokens (0 banned palette, 0 hardcoded hex/rgba/raw px outside tokens.css)
- [ ] 100% pages satisfy §12 Rewrite Checklist (foundation components, responsive 320/768/1280, loading/empty/error, i18n, motion)
- [ ] 5 domain component folders audited + remediated
- [ ] 13 token categories đều được sử dụng đúng vai trò
- [ ] `npm run check:fe` green trong CI (với extended rule cho hardcoded values)
- [ ] PWA installable trên iOS + Android, Lighthouse ≥ 90
- [ ] 3 tenant × 2 theme = 6 combos render đúng
- [ ] CI block code vi phạm convention
- [ ] Convention doc updated, senior review APPROVED
