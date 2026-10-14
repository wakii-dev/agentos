# Design System Apply Plan — FRT AIX AgentOps

> **Mục tiêu**: Apply design system (đã document tại `docs/conventions/design-system.md`) vào **TOÀN BỘ** UI sản phẩm — 100% page + component compliance, 0 v1 duplicate, 0 broken page, 0 raw palette/hardcoded values trong runtime code.
>
> **Last updated**: 2026-05-25 (v2 — full scope)
> **Owner**: Frontend team
> **Estimated**: 20-25 ngày (1 dev) / 10-13 ngày (2 dev parallel)
> **Scope**: 43 pages + 5 domain component folders + foundation/composite + design system docs/CI

---

## 1. Bối cảnh & Tài sản hiện có

| Hạng mục | Trạng thái | Nguồn |
|---|---|---|
| Convention doc | ✅ Đã viết (411 dòng) | `docs/conventions/design-system.md` |
| Interactive showcase | ✅ Đã có | `docs/design-system/index.html` (86KB) |
| Token system | ✅ 170 references trong UI | `docs/prototypes/shared/tokens.css` (canonical), `services/ui/src/styles.css` (runtime mirror) |
| shadcn/ui primitives | ✅ 27 components | `services/ui/src/components/ui/` |
| Foundation components | ✅ 16 components | `services/ui/src/components/foundation/` |
| Composite + Domain components | ✅ 5 domain folders | `services/ui/src/components/{RunDetail,schedule,agents,ai,approvals,builder,composite}/` |
| Lint enforcement | ✅ `check:fe` script | `services/ui/package.json` → `check:fe` = `lint + check:tokens + check:proto` |
| Banned palette violations | ✅ 0 trong `pages-next/` | Kết quả grep |
| Per-tenant branding | ✅ 3 tenants (FRT/FPT Shop/Long Châu) | `[data-tenant]` attribute |
| Theme switching | ✅ Light/Dark | `[data-theme]` attribute |
| PWA setup | ✅ Manifest + SW + iOS meta | `services/ui/public/manifest.webmanifest`, `index.html` |
| Safe-area insets | ✅ Đã thêm | `services/ui/src/styles.css` |

## 2. Gap Analysis

### 2.1 Tech debt — v1↔v2 duplicate pages (16 cặp)

Mỗi cặp gồm 1 file legacy + 1 file `.v2.tsx` đã rewrite. Cần quyết định: xoá v1 hay migrate v1 lên chất lượng v2.

**Main pages (12 cặp)**:
- Dashboard, Templates, AgentCatalog, Runs, RunDetail, RunNew, Approvals, Sessions, Settings, Builder, Login, AuditTimeline

**Admin pages (4 cặp)**:
- admin/Users, admin/Runners, admin/Policies, admin/Departments

### 2.2 Broken pages (theo convention §11.1)

7 pages đang dùng CSS class legacy đã bị xoá → render không styling:

| Page | File | Priority |
|---|---|---|
| Marketplace | `pages-next/marketplace/Marketplace.tsx` | P2 |
| Listing Detail | `pages-next/marketplace/ListingDetail.tsx` | P2 |
| Publisher Portal | `pages-next/marketplace/PublisherPortal.tsx` | P2 |
| My Installs | `pages-next/marketplace/MyInstalls.tsx` | P2 |
| Onboarding Wizard | `pages-next/onboarding/OnboardingWizard.tsx` | P2 |
| Onboarding Review Queue | `pages-next/onboarding/OnboardingReviewQueue.tsx` | P2 |
| Domain Packs (admin) | `pages-next/admin/DomainPacks.tsx` | P3 |

### 2.3 Asset gaps

- Missing dedicated maskable icon 512×512 với 10% safe-zone padding (convention §11.3)
- Builder V3 desktop-only — acceptable nhưng nên show "Desktop required" message ở `< md` screen

### 2.4 CI gaps

- `npm run check:fe` chưa chắc đã wire vào `.gitlab-ci.yml` (cần verify Phase 4)
- Không có eslint rule custom ban legacy CSS class names
- Không có auto Playwright visual regression diff trên MR

### 2.5 Compliance gaps — full scope (mới thêm v2)

Ngoài 16 v1↔v2 pair + 7 broken page đã biết chắc đang sai, các vùng sau **chưa được audit compliance**:

**(a) 27 pages còn lại sau dedupe** — assumed đúng nhưng chưa verify:
- 16 file v2 sau khi rename (Dashboard, Templates, AgentCatalog, Runs, RunDetail, RunNew, Approvals, Sessions, Settings, Builder, Login, AuditTimeline + 4 admin)
- Pages không pair: `TeamCreation.tsx`, `BuilderEntry.tsx`, `diagnostic/Diagnostic.tsx`, `Builder.v3.tsx`
- Có thể đã token-compliant (0 banned palette) nhưng có thể thiếu: foundation components, responsive breakpoints (320/768/1280), motion presets, loading/empty/error states, i18n coverage

**(b) 5 domain component folders** — chưa audit:
- `components/RunDetail/`, `components/schedule/`, `components/agents/`, `components/ai/`, `components/approvals/`, `components/builder/`
- Có thể vẫn dùng raw className thay vì foundation; có thể thiếu responsive variants; có thể có hardcoded values

**(c) Token usage depth** — chưa kiểm tra:
- 13 token categories: accent, surfaces, text, borders, status, risk, brand, spacing, radius, typography, motion, depth, gradients
- Có dùng đủ category không? Hay chỉ tập trung accent/surfaces/text?
- Hardcoded values (`#fff`, `12px`, raw `rgba(...)`) trong components chưa grep

**(d) §12 Rewrite Checklist** chỉ áp 7 broken page — 36 pages còn lại + tất cả components không có quá trình verify checklist

---

## 3. 6-Phase Plan (full scope — v2)

### Phase 0 — Audit & baseline (2-3 ngày, mở rộng)

**Mục tiêu**: Snapshot toàn bộ UI compliance, không chỉ 16 pair + 7 broken.

**Deliverables**:
- D0.1: Verify `App.tsx` đang import v1 hay v2 cho từng cặp trong 16 pair → quyết định direction migration
- D0.2: Run `npm run check:fe` → ghi snapshot baseline (errors, warnings)
- D0.3: Grep CSS class legacy còn dùng (`page-container`, `text-heading-lg`, `gap-md`, `mb-lg`, `wizard-header`, `step-list`, `input-field`, etc.) trong **toàn bộ** `services/ui/src/` → list file + line + count
- D0.4: Test load mỗi tenant (FRT/FPT Shop/Long Châu) ở light + dark — verify `--brand`, `--brand-ink`, `--brand-soft`
- **D0.5 (mới)**: Compliance audit cho 27 pages còn lại (sau dedupe) theo §12 Rewrite Checklist — tạo bảng pass/fail cho mỗi item:
  - Foundation components usage (DataTable, Toolbar, MetricCard, StatusBadge, PageHeader, etc.)
  - Responsive breakpoints (320 / 768 / 1280)
  - Loading state (`<Skeleton>`), empty state, error state
  - i18n coverage (% text qua `intl.formatMessage`)
  - Motion presets (`fadeInUp`, `stagger`)
- **D0.6 (mới)**: Compliance audit cho 5 domain component folders (`RunDetail/`, `schedule/`, `agents/`, `ai/`, `approvals/`, `builder/`) — list file + violations
- **D0.7 (mới)**: Token usage depth audit — grep từng category trong `services/ui/src/`:
  - Hardcoded hex (`#[0-9a-fA-F]{3,8}`) outside tokens.css/styles.css
  - Hardcoded px values (`\d+px`) outside spacing utilities
  - Raw `rgba\(`, `rgb\(`, `hsl\(` outside design system files
  - Raw shadow values (`box-shadow:.*rgba`) outside `--depth-*` tokens
- **D0.8 (mới)**: Allowlist current state — đọc `scripts/.fe-checks-allowlist.json`, list expired entries

**Exit gate**:
- [ ] Audit report tại `docs/_review/design-system-apply-baseline-2026-05-XX.md` với:
  - Bảng compliance matrix cho 43 pages (rows) × 8 checklist items (cols) — pass/fail cell
  - Bảng compliance cho 5 domain folders × foundation/responsive/tokens
  - Token gap report: 4 token category sử dụng <50% so với expected
  - Hardcoded values count theo file (top 10)
- [ ] Quyết định migration direction cho 16 v1↔v2 pair được document
- [ ] Phase 1.5 scope (số pages/components cần remediate) xác định cụ thể

### Phase 1 — Kill v1 duplicates (3-4 ngày)

**Mục tiêu**: 1 page = 1 file duy nhất, không còn `.v2.tsx` ambiguity.

**Strategy**:
- Nếu v2 đã được route trong `App.tsx` → xoá file v1, rename v2 → tên gốc
- Nếu v1 còn route → migrate v1 lên chất lượng v2 (dùng tokens + foundation components), rồi xoá v2
- Update lazy imports trong `App.tsx`
- Update test imports

**Deliverables**:
- D1.1: 12 main page pairs (Dashboard, Templates, AgentCatalog, Runs, RunDetail, RunNew, Approvals, Sessions, Settings, Builder, Login, AuditTimeline)
- D1.2: 4 admin page pairs (Users, Runners, Policies, Departments)
- D1.3: Update `App.tsx` imports — cleanup ai-client + dynamic imports
- D1.4: Update tests — `__tests__/a11y-admin.test.tsx` đã sửa import path; check còn chỗ nào khác dùng path cũ

**Exit gate**:
- [ ] 0 file `.v2.tsx` trong `pages-next/` (rename hoặc xoá hết)
- [ ] File count `pages-next/` giảm từ 43 → ~27
- [ ] `npm run lint` pass
- [ ] `npm run vitest` pass (hoặc `npx vitest run`)
- [ ] `npm run check:fe` pass

### Phase 1.5 — Full compliance remediation (5-7 ngày, MỚI)

**Mục tiêu**: 27 pages + 5 domain folder + components compliance 100% theo §12 Rewrite Checklist.

**Scope** (chốt sau Phase 0):
- ~27 pages còn lại (sau dedupe), **không bao gồm** 7 broken pages của Phase 2
- ~6 domain component folders (`RunDetail/`, `schedule/`, `agents/`, `ai/`, `approvals/`, `builder/`)
- `composite/` folder
- Hardcoded values cleanup trong components (không nằm trong scope page rewrite)

**Deliverables**:
- D1.5.1: Bổ sung foundation components cho pages thiếu (`<DataTable>`, `<Toolbar>`, `<MetricCard>`, `<StatusBadge>`, etc.)
- D1.5.2: Add responsive breakpoints (320/768/1280) cho pages chưa responsive
- D1.5.3: Add loading/empty/error states cho pages thiếu (`<Skeleton>`, `<EmptyState>`, `<ErrorState>`)
- D1.5.4: i18n coverage tăng lên 100% — replace hardcoded text bằng `intl.formatMessage()`
- D1.5.5: Add motion presets (`fadeInUp`, `stagger`) cho lists/grids chưa có
- D1.5.6: Domain components audit + remediate — tokens compliance, foundation usage, responsive variants
- D1.5.7: Hardcoded values cleanup — replace `#fff`, `12px`, `rgba(...)` literal bằng tokens
- D1.5.8: Token usage depth — đảm bảo tất cả 13 categories được dùng đúng chỗ (status badges → `--status-*`, risk indicators → `--risk-*`, depth → `--depth-*`)

**Strategy**:
- Per-page remediate: 1 dev cầm 5-7 pages/ngày (tốc độ cao vì chỉ tweak, không rewrite)
- Domain components: làm theo folder, audit + fix cùng lúc

**Exit gate**:
- [ ] Compliance matrix cập nhật: 100% pass cho mọi page × checklist
- [ ] `npm run check:fe` pass với 0 banned palette + 0 hardcoded value violation (extended rule)
- [ ] All 27 non-broken + 7 broken (sau Phase 2) đều satisfy §12 checklist
- [ ] Visual regression baseline mới chụp cho mọi pages

### Phase 2 — Rewrite 7 broken pages (5-7 ngày)

**Mục tiêu**: 0 broken page, tất cả pages render đúng theo convention.

**Mỗi page làm theo §12 Rewrite Checklist**:
- [ ] Replace `page-container` → `<div className="space-y-6">`
- [ ] Replace `text-heading-lg` → `<PageHeader>` hoặc `text-[32px] font-bold`
- [ ] Replace `text-heading-md` → `text-[20px] font-semibold`
- [ ] Replace `input-field` → `<Input>` từ `@/components/ui/input`
- [ ] Replace `gap-md` / `mb-lg` → Tailwind spacing (`gap-4`, `mb-6`)
- [ ] Replace `flex gap-md` → `<Toolbar>` cho filter rows
- [ ] Add responsive grid: `grid gap-4 sm:grid-cols-2 lg:grid-cols-3`
- [ ] Add `<Skeleton>` loading state
- [ ] Add `<EmptyState>` empty state
- [ ] Add `<ErrorState>` error state
- [ ] Add i18n: tất cả text qua `intl.formatMessage()`
- [ ] Add motion: `fadeInUp` + `stagger` cho lists
- [ ] Verify ở 320px, 768px, 1280px

**Deliverables**:
- D2.1: `marketplace/Marketplace.tsx`
- D2.2: `marketplace/ListingDetail.tsx`
- D2.3: `marketplace/PublisherPortal.tsx`
- D2.4: `marketplace/MyInstalls.tsx`
- D2.5: `onboarding/OnboardingWizard.tsx`
- D2.6: `onboarding/OnboardingReviewQueue.tsx`
- D2.7: `admin/DomainPacks.tsx`

**Exit gate**:
- [ ] 7 pages render đẹp ở 320 / 768 / 1280px
- [ ] `npm run check:fe` pass
- [ ] Visual regression baseline mới chụp tại `services/ui/e2e/screenshots/baseline-comprehensive/`
- [ ] Convention §11.1 update: mark 7 pages thành ✅

### Phase 3 — PWA + per-tenant polish (2 ngày)

**Deliverables**:
- D3.1: Tạo dedicated maskable icon `services/ui/public/icons/icon-512-maskable.png` với 10% safe-zone padding (asset task — nhờ designer hoặc tự generate qua Figma)
- D3.2: Update `services/ui/public/manifest.webmanifest` — icons array với 2 entry riêng cho `purpose: "any"` và `purpose: "maskable"`
- D3.3: Test PWA install flow:
  - iOS Safari → Add to Home Screen → check splash + icon hiển thị đúng
  - Android Chrome → Install → check maskable icon trong launcher
  - Lighthouse PWA audit ≥ 90
- D3.4: Test 3 tenant theme switch:
  - FRT (`#0F172A` light / `#e2e8f0` dark)
  - FPT Shop (`#F37021` / `#fb923c`)
  - Long Châu (`#0066B3` / `#60a5fa`)
  - Verify `--brand`, `--brand-ink`, `--brand-soft` ở mỗi combo light/dark
- D3.5: Test safe-area insets trên iPhone notch/Dynamic Island device (real device hoặc Safari responsive simulator)
- D3.6: Add "Desktop required" overlay cho Builder V3 ở viewport `< md`

**Exit gate**:
- [ ] Lighthouse PWA score ≥ 90
- [ ] PWA install thành công trên ≥ 2 platform (iOS + Android)
- [ ] 3 tenant × 2 theme = 6 combos đều render đúng
- [ ] Maskable icon kiểm tra qua https://maskable.app/

### Phase 4 — CI enforcement + governance (1 ngày)

**Mục tiêu**: Make it stick — code vi phạm convention không thể merge.

**Deliverables**:
- D4.1: Add `npm run check:fe` vào `.gitlab-ci.yml` stage `test` (nếu chưa có)
- D4.2: Add eslint rule custom ban legacy CSS class names trong `services/ui/.eslintrc.cjs`:
  ```js
  rules: {
    'no-restricted-syntax': ['error', {
      selector: 'Literal[value=/\\b(page-container|text-heading-lg|text-heading-md|input-field|wizard-header|step-list|gap-md|gap-lg|mb-md|mb-lg|p-md|p-lg)\\b/]',
      message: 'Legacy CSS class banned. Use semantic tokens + Tailwind utilities.'
    }]
  }
  ```
- D4.3: Auto Playwright visual regression diff trên MR — comment screenshots vào MR nếu có diff
- D4.4: Pre-commit hook chạy `check:tokens` cho file UI thay đổi (`scripts/hooks/pre-commit`)
- D4.5: Update `docs/conventions/design-system.md` §11 — mark 7 pages thành ✅, refresh "Last updated"

**Exit gate**:
- [ ] CI pipeline fail nếu có violation (test bằng MR cố tình vi phạm)
- [ ] Pre-commit hook block commit có CSS legacy class
- [ ] Convention doc reflect trạng thái mới

### Phase 5 — Senior review + sign-off (0.5 ngày)

**Deliverables**:
- D5.1: Compile cumulative report tại `docs/_review/design-system-apply-final-2026-XX-XX.md` gồm:
  - Pages migrated count
  - Tokens added/changed count
  - Violations closed count
  - Before/after screenshots cho mỗi page rewrite
  - Lighthouse PWA score before/after
- D5.2: Senior review checklist:
  - [ ] 0 P0/P1 finding
  - [ ] ≤ 2 P2 finding (acceptable)
  - [ ] All exit gates passed
- D5.3: Update CASAN scorecard nếu áp dụng

**Exit gate**:
- [ ] Senior review APPROVED
- [ ] Final report published

---

## 4. Definition of Done (toàn plan — full scope)

- [ ] 0 v1↔v2 duplicate pair
- [ ] 0 broken page (7 pages từ convention §11.1 đã rewrite)
- [ ] **100% pages + components dùng semantic tokens** (0 banned palette, 0 hardcoded hex/rgba/raw px outside tokens.css)
- [ ] **100% pages satisfy §12 Rewrite Checklist** (foundation components, responsive 320/768/1280, loading/empty/error, i18n, motion)
- [ ] **5 domain component folders audited + remediated**
- [ ] **13 token categories** đều được sử dụng đúng vai trò
- [ ] `npm run check:fe` green trong CI (với extended rule cho hardcoded values)
- [ ] PWA installable trên iOS + Android, Lighthouse ≥ 90
- [ ] 3 tenant × 2 theme = 6 combos render đúng
- [ ] CI block code vi phạm convention
- [ ] Convention doc updated, senior review APPROVED

## 5. Risk Register

| # | Risk | Sev | Mitigation |
|---|---|---|---|
| 1 | v1 page có logic không có trong v2 | P2 | Phase 0 audit detect; Phase 1 manual diff trước khi xoá |
| 2 | Rewrite 7 broken pages thay đổi UX | P2 | Demo với product owner sau mỗi page; visual regression baseline |
| 3 | Maskable icon design task block Phase 3 | P3 | Generate placeholder qua https://maskable.app/editor cho dev, replace bằng final asset sau |
| 4 | Per-tenant theme bug khó debug ở dark mode | P3 | Test matrix 3×2 explicitly trong Phase 3 |
| 5 | CI eslint rule false positive | P3 | Allowlist file `scripts/.fe-checks-allowlist.json` đã có cơ chế support |
| 6 | Phase 1.5 scope phình lớn sau khi Phase 0 audit (mới) | P2 | Phase 0 output bảng compliance matrix trước; nếu pass rate ≥ 80%, downgrade Phase 1.5 thành cleanup nhỏ; nếu < 50%, cân nhắc tách Phase 1.5 thành sprint riêng |
| 7 | Domain components có business logic nhạy cảm khi remediate (mới) | P2 | Component-level snapshot test trước remediate; PR per-folder để diff dễ review |
| 8 | Hardcoded values cleanup phá compatibility với 3rd party theme integration (mới) | P3 | Audit từng hardcoded chỗ — nếu là token equivalent thì replace, nếu là intentional thì allowlist với reason |

## 6. Parallel Execution

Phase 1, Phase 1.5 và Phase 2 có thể chạy song song với 2 dev:
- **Dev A**: Phase 1 (kill v1 duplicates) → sau đó Phase 1.5 cho admin pages + half domain components
- **Dev B**: Phase 2 (rewrite 7 broken pages) → sau đó Phase 1.5 cho main pages + half domain components

Phase 3, 4, 5 sequential sau khi Phase 1 + 1.5 + 2 done.

**Estimated với 2 dev parallel**: 10-13 ngày
- Phase 0: 2-3 ngày (1 dev đủ, dev còn lại có thể start Phase 1 prep)
- Phase 1 + Phase 2 song song: 5-7 ngày
- Phase 1.5 song song: 3-4 ngày
- Phase 3 + 4: 3 ngày
- Phase 5: 0.5 ngày

---

## 7. References

- Convention: `docs/conventions/design-system.md`
- Frontend architecture: `docs/conventions/frontend-architecture.md`
- Token canonical: `docs/prototypes/shared/tokens.css`
- Token runtime: `services/ui/src/styles.css`
- Showcase: `docs/design-system/index.html`
- Lint script: `scripts/check-fe-tokens.mjs`
- Allowlist: `scripts/.fe-checks-allowlist.json`
