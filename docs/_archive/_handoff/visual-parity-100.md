# Visual Parity 100% — Execution Prompt

> Auto-generated from plan: `docs/plans/visual-parity-100-2026-05-25.html`
> Stages: 6 | Total deliverables: 18

## TASK
Nâng visual parity từ 93.2% lên 100% so với Design System trên 27 routes × 9 axes. Siết visual-regression threshold từ 5% → 1%. Builder phải chạy mobile từ 320px (bỏ md:hidden overlay).

## WORKING DIR
`/path/to/workspace`

## CONTEXT (≤ 5 dòng)
- DS Apply vừa xong (APPROVED, 93.2% strict). Capture spec `_visual-parity-capture.spec.ts` đã tồn tại.
- 27 routes, 3 tenants (frt/fptshop/longchau), 2 themes (light/dark), 4 viewports = 648 screenshots/pass.
- Visual-regression project đang ở threshold 0.05 (5%), cần siết → 0.01 (1%).
- Builder hiện có `md:hidden` overlay chặn mobile — cần redesign thành bottom-sheet pattern.
- Design System source of truth: `docs/conventions/design-system.md` + `docs/design-system/index.html`.

## CONSTRAINTS
- Semantic tokens only — NO raw Tailwind palette (`bg-green-500`, `text-blue-700`...) → P0 violation
- Motion: mỗi page ≥1 fadeInUp/stagger preset từ `lib/motion.ts`
- Component: dùng foundation/composite/ui — no raw `<button>` without variants
- Spacing: 4px scale tokens only — no arbitrary `p-[Xpx]`, `m-[Xpx]`, `gap-[Xpx]`
- A11y: `htmlFor`/`aria-label` on icon buttons, focus trap in modals, jest-axe pass
- `npm run check:fe` must stay clean (no new violations)
- All existing tests must pass after changes
- Branch: `feature/visual-parity-100`

## EXECUTION — 6-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Capture Matrix + Gallery
**Sub-agents**: 1
- Agent 1 (kiro_default): Chạy capture spec, generate gallery.html từ screenshots

**Context7 validation** (agent tự chạy trước khi code):
- `resolve-library-id` + `query-docs` cho `@playwright/test` — verify `toHaveScreenshot`, `--update-snapshots`, animations disabled API
- Ghi kết quả vào SDD

**SDD**: Ghi design decisions vào `docs/design/visual-parity-100.html` (song song với code)

**Key files to read**:
- `services/ui/e2e/comprehensive/_visual-parity-capture.spec.ts`
- `services/ui/playwright.config.ts`
- `services/ui/e2e/global-setup.ts`
- `services/ui/src/lib/tenant.tsx`
- `services/ui/src/lib/theme.tsx`

**Deliverables**:
1. Verify/fix `_visual-parity-capture.spec.ts` covers all 27 routes × 3 tenants × 2 themes × 4 viewports
2. Run capture: `npx playwright test --project=parity-capture` → ~648 PNGs in `tmp/visual-audit-2026-05-25/captures/`
3. Generate `tmp/visual-audit-2026-05-25/gallery.html` — Apple-style grid, click-to-zoom, filter by route/tenant/theme/viewport
4. Verify tenant brand color visible diffs between screenshots (frt ≠ fptshop ≠ longchau)

**Exit gate** (verify ALL trước khi sang stage sau):
- [ ] `ls tmp/visual-audit-2026-05-25/captures/ | wc -l` ≥ 600 (some routes may have fewer combos)
- [ ] `open tmp/visual-audit-2026-05-25/gallery.html` — renders, filters work
- [ ] No navigation errors in Playwright output (grep "Error" in test log)
- [ ] Scope completeness: mọi deliverable của stage = ✅

**Handoff**: Ghi vào `docs/_handoff/stage-1-done.md`:
- Screenshot count per route
- Routes that failed capture (if any) + reason
- Gallery.html path confirmed
- Context7 versions verified

---

### Stage 2: Gap Analysis Matrix
**Reads**: `docs/_handoff/stage-1-done.md`
**Assumes done**: Stage 1 screenshots captured, gallery available

**Sub-agents**: 2 parallel
- Agent A (kiro_default — spec axis): AST + grep scan axes A1–A5, A8 (token, component, spacing, typography, motion, depth). Reads source files only.
- Agent B (kiro_default — visual axis): Reads screenshots + `docs/design-system/index.html`. Catches dark-mode artifacts, responsive breaks at 320px, missing motion, tenant brand leaks.

**Key files to read**:
- Agent A: `services/ui/src/pages-next/*.tsx`, `services/ui/src/components/builder/*.tsx`, `services/ui/src/styles.css`, `services/ui/src/lib/motion.ts`, `docs/conventions/design-system.md`
- Agent B: `tmp/visual-audit-2026-05-25/captures/` (screenshots), `docs/design-system/index.html`, `services/ui/src/lib/tenant.tsx`, `services/ui/src/lib/theme.tsx`

**Deliverables**:
1. Per-route × per-axis compliance matrix (27 routes × 9 axes = 243 cells)
2. Each ❌ cell has: file:line, DS section ref, severity P0–P3, fix description
3. Output: `docs/_review/visual-gap-matrix-2026-05-25.html` — interactive, filterable
4. Summary: total gaps by severity, top offending files, cross-cutting patterns

**Exit gate**:
- [ ] `docs/_review/visual-gap-matrix-2026-05-25.html` exists and opens in browser
- [ ] Every route has a row (27 rows minimum)
- [ ] Every gap has file:line + DS ref + severity
- [ ] Total gap count published in handoff

**Handoff**: `docs/_handoff/stage-2-done.md`:
- Gap count by severity (P0/P1/P2/P3)
- Top 10 cross-cutting patterns (e.g. "raw palette in 15 files")
- Files most affected (sorted by gap count)
- Recommended fix order

---

### Stage 3: Fix Batch — Cross-cutting + Page-specific
**Reads**: `docs/_handoff/stage-2-done.md`
**Assumes done**: Gap matrix complete, all violations identified with file:line

**Sub-agents**: 2 parallel
- Agent A (kiro_default — cross-cutting): Token/spec violations across all files. Raw hex → token, Tailwind palette → semantic, arbitrary spacing → scale, missing motion presets, inline styles → var(--token), dark-mode artifacts.
- Agent B (kiro_default — page-specific): Layout/responsive/theme fixes per page from gap matrix. Container max-width, responsive grid breakpoints, missing skeletons, dark-mode bleeds, tenant brand application, foundation component swaps.

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho `tailwindcss` v4 — verify @theme inline syntax, semantic token patterns
- `resolve-library-id` + `query-docs` cho `framer-motion` v12 — verify fadeInUp/stagger API

**Key files to read**:
- Agent A: `docs/_review/visual-gap-matrix-2026-05-25.html`, `services/ui/src/styles.css`, `services/ui/src/lib/motion.ts`, `docs/conventions/design-system.md` §2–§9
- Agent B: `docs/_review/visual-gap-matrix-2026-05-25.html`, `services/ui/src/pages-next/*.tsx` (all 27), `services/ui/src/components/foundation/index.ts`

**Deliverables**:
1. All P0 token violations fixed (raw hex, Tailwind palette → semantic tokens)
2. All P0 spacing/typography violations fixed (arbitrary → scale tokens)
3. Motion presets added to pages missing fadeInUp/stagger
4. Dark-mode artifacts fixed (border-gray-200 → border-line-soft, etc.)
5. Page-specific layout/responsive/theme fixes per gap matrix

**Exit gate**:
- [ ] `npm run check:fe` — 0 new violations
- [ ] `grep -rn "bg-\(red\|green\|blue\|yellow\|gray\|slate\|zinc\|neutral\|stone\|orange\|amber\|lime\|emerald\|teal\|cyan\|sky\|indigo\|violet\|purple\|fuchsia\|pink\|rose\)-" services/ui/src/ | grep -v node_modules | wc -l` = 0
- [ ] `cd services/ui && npx vitest run --reporter=verbose 2>&1 | tail -5` — all pass
- [ ] Scope completeness: re-check gap matrix, all P0–P1 items addressed

**Handoff**: `docs/_handoff/stage-3-done.md`:
- Files modified (list paths)
- Gap items closed (count by severity)
- Remaining gaps (should be 0 P0–P1, only Builder mobile P2+ deferred to Stage 4)
- Test results summary

---

### Stage 4: Builder Mobile Responsive
**Reads**: `docs/_handoff/stage-3-done.md`
**Assumes done**: All cross-cutting + page-specific fixes done except Builder mobile

**Sub-agents**: 1
- Agent 1 (kiro_default): Builder mobile redesign — remove md:hidden overlay, implement bottom-sheet pattern

**Context7 validation**:
- `resolve-library-id` + `query-docs` cho `@xyflow/react` v12 — verify touch: panOnDrag, pinch-zoom, mobile node sizing
- `resolve-library-id` + `query-docs` cho `@playwright/test` — verify touch/mobile viewport testing API

**Key files to read**:
- `services/ui/src/pages-next/Builder.tsx`
- `services/ui/src/pages-next/BuilderEntry.tsx`
- `services/ui/src/components/builder/BuilderCanvas.tsx`
- `services/ui/src/components/builder/BuilderToolbar.tsx`
- `services/ui/src/components/builder/AgentPicker.tsx`
- `services/ui/src/components/builder/AgentConfigPanel.tsx`
- `services/ui/src/hooks/use-mobile.tsx`
- `services/ui/src/__tests__/Builder.test.ts`

**Deliverables**:
1. Remove `md:hidden` overlay from Builder
2. Mobile (<768px): Canvas full-screen, Palette → bottom-sheet drawer, Inspector → bottom-sheet drawer
3. Tablet (768–1024px): Collapsible left panel + inspector drawer
4. ReactFlow touch: `panOnDrag={[1,2]}`, pinch-zoom, node hit areas ≥44px, MiniMap hidden on mobile
5. Toolbar collapse: overflow actions → dropdown on mobile, primary "Lưu/Publish" visible

**Exit gate**:
- [ ] Builder renders at 320×568 without overlay — canvas visible, can interact
- [ ] `cd services/ui && npx vitest run --reporter=verbose 2>&1 | tail -5` — all pass
- [ ] `npx playwright test --project=comprehensive-mobile --grep builder` — pass
- [ ] Touch drag-to-add agent works at mobile viewport (Playwright touch test)
- [ ] Scope completeness: all 5 deliverables verified

**Handoff**: `docs/_handoff/stage-4-done.md`:
- Builder files modified
- New components created (bottom-sheet, etc.)
- Test results (vitest + playwright mobile)
- i18n keys removed/added

---

### Stage 5: Rebake Baseline + Visual Regression
**Reads**: `docs/_handoff/stage-4-done.md`
**Assumes done**: All visual fixes complete (Stages 3+4), Builder mobile works

**Sub-agents**: 1
- Agent 1 (kiro_default): Siết threshold, extend visual-regression spec to full matrix, rebake, iterate until 0 diffs

**Key files to read**:
- `services/ui/playwright.config.ts`
- `services/ui/e2e/comprehensive/_visual-regression.spec.ts`
- `services/ui/e2e/comprehensive/_visual-parity-capture.spec.ts`

**Deliverables**:
1. Edit `playwright.config.ts`: `maxDiffPixelRatio` 0.05 → 0.01
2. Extend `_visual-regression.spec.ts` to cover full matrix (3 tenants × 2 themes × 4 viewports per route)
3. Run `npx playwright test --project=visual-regression --update-snapshots` — rebake baselines
4. Run `npx playwright test --project=visual-regression` (no update) — must be 0 diffs
5. If diffs found: identify cause from PNG diff, patch source, rebake, repeat until 0

**Exit gate**:
- [ ] `grep "maxDiffPixelRatio" services/ui/playwright.config.ts` shows `0.01`
- [ ] `npx playwright test --project=visual-regression` — 0 failures
- [ ] Baseline screenshots exist for full matrix in `e2e/screenshots/baseline-comprehensive/`
- [ ] `npm run check:fe` still clean
- [ ] All other test projects still pass

**Handoff**: `docs/_handoff/stage-5-done.md`:
- New baseline count
- Threshold confirmed (0.01)
- Any source patches made during iterate loop
- Full test suite results

---

### Stage 6: Senior Review + Security Scan
**Reads**: `docs/_handoff/stage-5-done.md`
**Assumes done**: All fixes applied, baselines rebaked at 1% threshold, all tests pass

**Sub-agents**: 1 senior reviewer + 1 security scanner

**Senior Review** (bắt buộc — spawn riêng 1 sub-agent):
```
TASK: Senior review + patch + scope completeness + technology freshness
ROLE: Senior architect / code reviewer
FILES TO REVIEW: [all files changed across Stages 1–5]
PLAN DOCUMENT: docs/plans/visual-parity-100-2026-05-25.html
SDD: docs/design/visual-parity-100.html
WORKING DIR: /path/to/workspace
REQUIREMENTS:
1. Read PLAN DOCUMENT — list every deliverable/exit criteria (DoD section)
2. Read all changed files across all stages (use git diff feature/visual-parity-100...HEAD)
3. For each DoD item: verify code exists, is wired, has test, user can use it
4. Identify bugs, edge cases, cross-platform issues, missing error handling
5. Fix each issue directly. Tag severity [P0]–[P3]
6. If scope gaps: implement missing pieces or report SCOPE GAP clearly
7. Context7: verify each major dependency (latest version? deprecated API?):
   - @playwright/test (1.49.x)
   - @xyflow/react (12.10.x)
   - framer-motion (12.40.x)
   - tailwindcss (4.3.x)
8. Run tests after fixes. If code changed → rerun review (loop until 0 P0–P1)
9. Report: scope checklist (✅/❌ per DoD item), tech freshness table, issues+severity, fixes, test results
DO NOT: Add features beyond plan scope, refactor beyond scope
```

**Security Scan** (bắt buộc trước commit):
- Scan toàn bộ diff (all stages combined) cho secrets/PII/credentials
- Pattern-based + semantic-based detection
- [BLOCK] → không commit, báo user. [WARN] → confirm. [INFO] → proceed

**Exit gate**:
- [ ] Senior review: 0 P0–P1 findings remaining
- [ ] Tech freshness: no deprecated APIs in new code
- [ ] Security scan: CLEAN or NEEDS_CONFIRMATION (no BLOCK)
- [ ] All tests pass after senior review patches
- [ ] SDD complete at `docs/design/visual-parity-100.html`
- [ ] Gap matrix updated: 27 routes × 9 axes = all ✅
- [ ] `npx playwright test --project=visual-regression` — 0 diffs at threshold 0.01

**Handoff**: `docs/_handoff/visual-parity-100-done.md`:
- Final DoD checklist (all items ✅)
- Senior review verdict + findings summary
- Security scan verdict
- Tech freshness table
- Files changed (full list)
- Test results (all projects)

---

## ORCHESTRATOR INSTRUCTIONS

1. **Đọc lại plan document** (`docs/plans/visual-parity-100-2026-05-25.html`) trước khi bắt đầu (W6 — stay on track)
2. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
   - Sub-agent prompt PHẢI include: "Dùng Context7 (resolve-library-id + query-docs) verify dependencies trước khi code"
3. Verify exit gate (chạy test/grep/build) + scope completeness check (W3)
4. PASS → ghi handoff file → proceed Stage 2
5. FAIL → fix trong context, re-verify, KHÔNG skip
6. Lặp cho đến hết stages
7. Stage 6: senior review sub-agent (W4) + security scan (W5) trước commit
8. Final: `git add` specific files → security scan → commit on `feature/visual-parity-100`

## ERROR RECOVERY
- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Context7 unavailable → proceed with best-known version, flag in SDD as "unverified"
- Senior review finds P0/P1 → fix immediately, rerun tests, rerun review (loop)
- Capture timeout (648 screenshots) → chunk by tenant, run 3 batches sequentially
- Builder mobile breaks existing tests → fix tests in same stage (Stage 4 includes test rewrite)

## FINAL EXIT CRITERIA
(Copy từ plan DoD — source of truth)

- [ ] 27 routes captured ở 24 combos = ~648 screenshots, all in gallery.html
- [ ] Gap matrix ở `docs/_review/visual-gap-matrix-2026-05-25.html` với mọi route × 9 axis = ✅
- [ ] 0 raw hex / palette / arbitrary spacing-typo violations (`npm run check:fe` + grep)
- [ ] Mọi page có ≥1 motion preset (fadeInUp hoặc stagger)
- [ ] Builder usable trên mobile từ 320px (no overlay), drag/drop touch works, tests pass
- [ ] Visual-regression project: maxDiffPixelRatio = 0.01, 0 diffs across full matrix
- [ ] Tenant × theme matrix: brand colors apply correctly per tenant; no light bleeding in dark
- [ ] jest-axe pass cho mọi page; focus rings visible; aria-label trên icon-only buttons
- [ ] Senior review verdict = APPROVED, 0 P0–P1 remaining, tech freshness verified
- [ ] Security scan = CLEAN, no [BLOCK] findings
- [ ] Final handoff `docs/_handoff/visual-parity-100-done.md` + SDD `docs/design/visual-parity-100.html`

**Workflow gates (bắt buộc):**
- [ ] SDD exists at `docs/design/visual-parity-100.html` — complete, not placeholder
- [ ] Context7 tech freshness verified — no deprecated APIs in new code
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%)
- [ ] Security scan: CLEAN (no [BLOCK] findings in final diff)
- [ ] All tests pass after senior review patches
