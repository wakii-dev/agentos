# UI/UX Master Refactor Plan — 2026-05-22 (UNIFIED v2)

> **Status**: Active. Supersedes plan v1 (2026-05-22 morning).
> **Scope**: Toàn bộ FE `services/ui/` + design language convention.
> **Strategy**: 2 track song song — Compliance refactor + Visual refresh — không chọn 1.
> **Owner**: AI agent execute, no external designer/template hire.
> **Wall-clock**: 3 tuần (15 working days).

---

## 0. Executive Summary

### 0.1 Tại sao "1 plan chung"

Plan này gộp 2 track refactor lại vì làm riêng từng track không đủ:

- **Track C (Compliance)** ALONE → xử lý technical debt nhưng UI vẫn xấu/lạc hậu sau 5 sprint.
- **Track V (Visual)** ALONE → rebuild visual nhưng `lib/api.js` vẫn untyped, admin vẫn unreachable, ESLint vẫn lỏng.

Phải làm cả 2, **đồng bộ trên cùng timeline** với conflict resolution rõ ràng (compliance Phase 3.1+3.2 split Builder/Approvals merge vào Track V Phase C — redesign tự nhiên decompose component).

### 0.2 Hiện trạng

**Technical compliance (4 audit đo)**: ~80/100. 14/15 issue P0/P1 từ review 2026-05-19 đã fix. Raw Tailwind palette 0 violations, `window.location.href` intra-app 0, token system mature, density/reduce-motion functional, mobile sidebar focus trap có code, prototype parity TB ~84%. Còn 8 P0, 21 P1, ~40 P2.

**Visual quality (screenshot Dashboard/Templates/Runs/RunDetail)**: lạc hậu, look enterprise dashboard 2018-2020. Vấn đề:
- Emoji as visual language (🌞🐌⚡📈🚀💰💊…) trộn lucide icons
- Native HTML `<select>` lệch toàn bộ rest of UI
- Card đều y hệt, không hierarchy, không sparkline/chart
- Pastel block status pill kiểu cũ
- Bảng cực basic — không zebra, không sticky header, không hover lift
- Empty state emoji bự, không illustration, no CTA recovery
- Inconsistency cùng 1 page (RunDetail có 2 list file giống nhau, button khác chữ)
- Raw ISO timestamp `2026-05-20T06:56:55.013244+00:00`

**Root cause**: prototype HTML (`docs/prototypes/*.html`) chính nó lạc hậu → convention §13 lock "code phải match prototype" = lock UI vào aesthetic 2018. Càng compliant càng cũ.

### 0.3 Quyết định đã LOCK (6 cái)

| # | Quyết định | Giá trị |
|---|---|---|
| 1 | Track V có go không | ✅ GO |
| 2 | Hire designer / license template | ❌ Không. AI agent làm hết |
| 3 | Prototype source-of-truth | ❌ Dẹp HTML prototype, không cần Figma. Code-as-source |
| 4 | Emoji policy | ❌ Ban hoàn toàn trong UI (CI catch) |
| 5 | Font | ✅ Geist Sans (subset VI+Latin) |
| 6 | Dashboard greeting "Chào buổi sáng…" | ❌ Bỏ (Linear-style đi thẳng content) |

### 0.4 Output cuối plan này

- **8 P0** + **21 P1** + **~40 P2** compliance đóng
- **16 page** redesign visual hiện đại theo "Modern AI vibe"
- **16 foundation component** mới
- **Convention sustainability**: ESLint hardening + `check-fe-tokens.mjs` extension + `tsconfig allowJs:false` + visual regression CI
- **Bundle add ~140KB gzipped** (Geist subset + dynamic-imported framer-motion + recharts)
- **Feature flag `VISUAL_V2`** rollback escape

---

## 1. Two-Track Strategy

### 1.1 Track C — Compliance Refactor

Đóng technical debt + lock convention để không regress.

**Bằng chứng audit** ở `01-architecture-review.md`, `02-design-system-review.md`, `03-conventions-and-debt-audit.md`, `04-ux-ia-and-flows-review.md` (sister docs).

**8 P0** consolidated:

| ID | Title | Evidence | Effort |
|---|---|---|---|
| M-P0-01 | `lib/api.js` chưa migrate `.ts` — root cause cho 17 `as any` rải khắp | `services/ui/src/lib/api.js` | M (1-2d) |
| M-P0-02 | `next-themes` ghost dependency — Sonner import từ package không init | `components/ui/sonner.tsx:10`, `package.json` | S |
| M-P0-03 | Admin routes thiếu role guard client-side | `App.tsx:63-66` | S |
| M-P0-04 | Admin pages không có sidebar entry — unreachable | `AppShell.tsx:39-52` | S |
| M-P0-05 | Sidebar "Builder" link trỏ `/templates` (collision) | `AppShell.tsx:51` | S |
| M-P0-06 | Không có route `/builder` standalone | `App.tsx:67` | S |
| M-P0-07 | Mobile sidebar focus trap — verify runtime (code có ở `AppShell.tsx:78-96`) | E2E test required | S |
| M-P0-08 | Spacing tokens `--s-1…--s-12` không declare trong `services/ui/src/styles.css` | `styles.css` (gap) | S |

**21 P1** (xem § Appendix A): 17 `as any` cleanup, ESLint hardening, Templates/AuditTimeline/RunDetail dùng `ErrorState` composite, `<a href>` → `<Link>`, ChatSidebar i18n, breadcrumb pattern, useSSE invalidation tinh chỉnh, PrefsProvider reactive, BrowserView.jsx → .tsx, useOfflineApprovals wire-or-delete, AgentCatalog spec, form a11y htmlFor pairing, etc.

**~40 P2**: i18n top-up (35 VN allowlisted + 10 EN không catch + 113 unused keys + ChatSidebar 8 string), dead code (8 composite + 1 hook + unused shadcn `sidebar.tsx` 23KB + legacy CSS 100+ LOC), OTel static import bloat, Sessions `window.confirm`, Settings debug line, etc.

### 1.2 Track V — Visual Refresh

Rebuild visual layer thành "Modern AI 2026" vibe. Code-in-place.

#### 1.2.1 Định nghĩa "Modern AI vibe"

**6 reference benchmark** (mỗi cái lấy 1 đặc trưng):
- **Linear** → density + keyboard-first + perfect typography rhythm
- **Vercel dashboard** → sparkline + delta % + monochromatic + accent
- **Anthropic Console** → trust + clarity + restrained color
- **Cursor / v0** → AI presence tasteful (sparkle icon, ambient suggestion)
- **Raycast** → command palette as first-class surface
- **Stripe** → data viz beautiful + status by typography weight

**7 anchor characteristics PHẢI có**:
1. Monochromatic + 1 accent + status only (no multi-hue palette ngoài semantic tokens)
2. Typography hierarchy mạnh — H1 32-40px tight, H2 20px, body 14px (giảm từ 15), monospace cho ID/timestamp
3. Generous whitespace page-level, dense data trong table (không đều đều)
4. Subtle gradient + glow trên hero card / focused surface (1-2 chỗ, không lạm dụng)
5. Motion micro-interaction qua Framer Motion (list stagger, hover lift, page transition)
6. Data viz first-class (sparkline, donut, animated draw)
7. AI presence: `Sparkles` lucide cho AI feature, "Ask AI" inline button — không cliche robot

**Anti-patterns CẤM**:
- Glassmorphism overdose / aurora background
- Rainbow gradient / neon
- Skeuomorphism
- Generic robot 3D illustration cho AI
- Emoji
- Pastel block status pill (đang có) → thay weight + dot indicator

#### 1.2.2 Emoji → Modern alternative (mapping cụ thể)

| Emoji hiện tại | Vị trí | Thay bằng |
|---|---|---|
| 🌞 "Chào buổi sáng, lead 🌞" | Dashboard | Bỏ greeting hoàn toàn (đã LOCK) |
| 🐌 "Việc chờ xử lý" | Card heading | lucide `Inbox` 18px |
| ⚡ "Bắt đầu nhanh" | Card heading | lucide `Zap` 18px |
| 📈 "Tuần này" | Card heading | lucide `TrendingUp` + sparkline thật |
| 🚀 "Chạy mẫu quy trình" | CTA | lucide `Play` 16px cạnh text |
| 📺 "Xem lượt chạy" | CTA | lucide `ListChecks` |
| 🕓 "Tra cứu nhật ký" | CTA | lucide `History` |
| 🌿 "Thiết kế mẫu mới" | CTA | lucide `Workflow` |
| 💰 finance template | Card avatar | `<BrandAvatar>` SVG monogram "FT", `--accent-soft` bg + `--accent` ink, 40×40, radius 8px |
| 💊 longchau template | Card avatar | `<BrandAvatar>` SVG monogram "LC", `--brand-soft` bg + `--brand` ink |
| 🚪 "đầu vào" meta | Card meta | bỏ, chỉ text. Hoặc lucide `ArrowRightFromLine` 12px |
| 📥 "Xuất CSV" | Button | lucide `Download` 14px |
| 🔍 empty state | Page empty | `<EmptyIllustration>` custom abstract SVG (không emoji) |

**Brand avatar policy**: domain (finance/longchau/bank/...) có monogram 2-letter SVG generated. Style: rounded square 8px, `--brand-soft` bg, `--brand` ink, font-weight 700, letter-spacing -0.04em. Không emoji.

#### 1.2.3 Foundation components (16 mới)

| # | Component | Purpose |
|---|---|---|
| 1 | `<Sparkline>` | Trend chart inline (KPI card) |
| 2 | `<AnimatedNumber>` | KPI count-up animation |
| 3 | `<BrandAvatar>` | SVG monogram cho domain (thay 💰💊) |
| 4 | `<EmptyIllustration>` | 5 variants: search, error, success, list, grid (SVG `currentColor`) |
| 5 | `<MetricCard>` | KPI card: label + value + delta + sparkline + icon |
| 6 | `<Kbd>` | Styled keyboard shortcut hint với glow on press |
| 7 | `<DataTable>` | Sticky header + sort + zebra + row hover lift |
| 8 | `<StatusBadge>` | Dot + weight typography (thay pastel pill) |
| 9 | `<TimestampRelative>` | "2 phút trước" thay raw ISO |
| 10 | `<Toolbar>` | Pattern chung filter row (Runs/Approvals/AuditTimeline) |
| 11 | `<LiveDot>` | SSE live indicator |
| 12 | `<Spinner>` | Loading spinner (UX system §6 đã flag thiếu) |
| 13 | `<DiffViewer>` | Approvals diff (hiện basic) |
| 14 | `<AskAI>` | Inline AI assist button |
| 15 | `<HeroGradient>` | Utility cho hero card subtle gradient |
| 16 | `<Glow>` | Utility cho focused surface glow effect |

Đặt tại `services/ui/src/components/foundation/`.

#### 1.2.4 16 pages redesign scope

| # | Page | Difficulty | Sub-agent |
|---|---|---|---|
| 1 | Dashboard | Hard (sparkline, KPI redesign) | A1 |
| 2 | Login | Easy (hero illustration) | A1 |
| 3 | Templates | Med (card grid + brand avatar) | A2 |
| 4 | AgentCatalog | Free design (no prototype) | A2 |
| 5 | Runs | Med (DataTable redesign) | A3 |
| 6 | AuditTimeline | Med (timeline polish) | A3 |
| 7 | RunDetail | Hard (DAG canvas, multi-card) | A4 |
| 8 | Approvals | Hard (slide-over, diff) — merge compliance split | A4 |
| 9 | Sessions | Med | A5 |
| 10 | Settings | Med | A5 |
| 11 | RunNew | Med (Wizard) | A5 |
| 12 | admin/Users | Batch pattern | A6 |
| 13 | admin/Runners | Batch pattern | A6 |
| 14 | admin/Policies | Batch pattern | A6 |
| 15 | admin/Departments | Batch pattern | A6 |

(Page 16 = Builder, do A4 thực hiện như part of compliance Phase 3.1 merge — counted trong A4 workload).

### 1.3 Sequencing — 2 track align

```
Day  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15
─────────────────────────────────────────────────
Track C: [Phase 1 ──────][Phase 2 ──────][Phase 3.* polish ──]
Track V: [A][B Foundation ──][C Page redesign ──][D iter][E test rebake][F cleanup]
                                            ▲
                                       VISUAL_V2 flag default true here
─────────────────────────────────────────────────
```

**Conflict resolution**:
- Compliance Phase 3.1 (Builder split 720 LOC) + 3.2 (Approvals split 593 LOC) **MERGED** vào Track V Phase C (sub-agent A4) — redesign tự nhiên decompose. Tiết kiệm 5 ngày.
- Compliance Phase 1 touch `AppShell.tsx`, `App.tsx`, `eslint.config.js`, `tsconfig.json`. Track V Phase B touch `AppShell.tsx`, `styles.css`, `package.json`, `eslint.config.js`. Sequencing: **Compliance Phase 1 finish trước Track V Phase B start cuối ngày** để tránh merge conflict.
- `package.json` install: framer-motion + recharts + @fontsource-variable/geist-sans cùng commit với compliance ESLint plugin install (Day 5 morning).

---

## 2. Phase Detail

### Phase 0 — Decision Gate (½ ngày, BLOCKING) — DONE

6 quyết định locked tại § 0.3. Còn **5 quyết định mở** (xem § 12 Open Decisions) — không block start nhưng cần Tech Lead lock trước Phase 2.

### Phase 1 — Compliance P0 + Track V Design Language (Day 1-5)

**Compliance Phase 1** (1 senior FE):

#### Day 1 — Type safety foundation (M-P0-01, M-P1-18, partial M-P1-01)
1. Tạo `services/ui/src/types/api.ts` interfaces (Run, Approval, Template, Agent, Session, Audit) reference từ `services/api/app.py` + actual consumers
2. Rename `lib/api.js` → `lib/api.ts`. Add return types cho từng method
3. Set `tsconfig.json: allowJs: false`. Build sẽ fail ở `BrowserView.jsx` — fix ngày 2
4. `tsc --noEmit` pass → fix mọi error xuất hiện. Hầu hết `as any` consumer giờ có type → remove cast
5. Commit: `feat(ui): migrate api.js → api.ts with full response types`

**Exit**: `grep "as any" services/ui/src/pages-next services/ui/src/components` → giảm từ 17 xuống <5.

#### Day 2 — Sonner + Admin guard + BrowserView typing (M-P0-02, M-P0-03, M-P1-05)
1. Replace `next-themes` import trong `components/ui/sonner.tsx` bằng `@/lib/theme`. Remove `next-themes` từ `package.json`
2. Tạo `components/AdminGuard.tsx`: check `api.user()?.roles?.includes('Admin')`. Wrap admin routes. Non-admin → redirect `/dashboard` + toast
3. Migrate `BrowserView.jsx` → `BrowserView.tsx`. Define `BrowserViewProps`, type WebSocket frames

**Exit**: Login as Operator → gõ `/admin/users` → bị redirect. `npm ls next-themes` → not found.

#### Day 3 — Navigation IA fix (M-P0-04, M-P0-05, M-P0-06, M-P1-16)
1. Sidebar Admin section trong `AppShell.tsx`: conditional `{user?.roles?.includes('Admin') && <AdminNav />}` với 4 link + i18n keys `shell.nav.admin.*`
2. Builder route fix: add `<Route path="/builder">` → `pages-next/BuilderEntry.tsx` (draft list + "Tạo draft mới"). Đổi ADVANCED nav `to="/builder"`
3. Breadcrumb composite: tạo `components/composite/Breadcrumb.tsx`. Wire vào RunNew, Builder, Admin, AuditTimeline

**Exit**: Click sidebar "Builder" → `/builder` (draft list). Admin user thấy Admin section.

#### Day 4 — Design tokens + Mobile sidebar verify (M-P0-07, M-P0-08, M-P1-11)
1. Spacing tokens: thêm `--s-1` … `--s-12` vào `:root` trong `styles.css`. Update convention §2 nói "Tailwind utility là chính, `--s-*` cho inline/CSS-in-JS"
2. Verify mobile focus trap: `e2e/mobile-sidebar-focustrap.spec.ts` — viewport 375×667, mở sidebar, Tab 20 lần, assert active element luôn nằm trong `<aside>`. Pass → đóng M-P0-07. Fail → wrap `<main>` trong `inert`
3. Replace `transition-colors duration-300` trong AppShell + ChatSidebar bằng `style={{ transitionDuration: 'var(--t-base)' }}`. Skip shadcn primitives (DO NOT MODIFY)

**Exit**: Grep `var(--s-` trong `styles.css` → 12 matches. Mobile focus trap E2E pass.

#### Day 5 — ESLint hardening (M-P1-04)
1. `npm install -D @typescript-eslint/eslint-plugin eslint-plugin-jsx-a11y eslint-plugin-react-hooks eslint-plugin-unused-imports`
2. Update `eslint.config.js`: enable `no-explicit-any` (error), `no-unused-vars`, `unused-imports/no-unused-imports`, `react-hooks/rules-of-hooks` + `exhaustive-deps`, `jsx-a11y/label-has-associated-control` + `aria-props`, `no-console` warn, `no-restricted-imports` cấm `next-themes`. Add custom rule heuristic catch English JSX text
3. Update `scripts/check-fe-tokens.mjs`: thêm pattern catch hardcoded English

**Exit**: `npm run lint --max-warnings=0` pass. `npm run check:fe` pass.

**Track V Phase A** (cùng Day 1, tôi main agent execute):
- Output: `docs/conventions/ui-design-language.md` (12-15 trang, **NEW canonical**)
- 14 section: Vibe + Reference benchmarks · Typography 2.0 (Geist) · Color (gradient/glow/depth) · Spacing & density · Motion (curves+presets) · Iconography (Lucide policy + size scale) · Brand monogram system · Illustration system · Status & feedback · AI presence · Empty/Loading/Error/Success · Component patterns · Anti-patterns · Adoption guide

**Track V Phase B** — Foundation Build (Day 3-5, 1 sub-agent):
- Day 3 chiều: install Geist Sans subset (`@fontsource-variable/geist-sans`), framer-motion, recharts; tailwind config update; styles.css add gradient/glow/depth tokens + motion presets
- Day 4: shadcn primitives missing — `npx shadcn add select dropdown-menu form avatar radio-group checkbox hover-card toggle`
- Day 5: build 16 foundation composites tại `components/foundation/`. Feature flag `lib/featureFlags.ts: VISUAL_V2`. Update `check-fe-tokens.mjs` ban emoji JSX + native `<select>` + inline `transition: <ms>` non-token

**Phase 1 Exit**: `npm run lint` pass, `npm run test:fe` pass, `npm run e2e -- mobile-sidebar-focustrap` pass, manual smoke 30 user actions, design language doc ✅, foundation 16 components ready (storybook nếu setup, hoặc test render harness).

---

### Phase 2 — Compliance P1 + Track V Page Redesign (Day 6-10)

**Compliance Phase 2** (1 FE + 0.5 UX consulting):

#### Day 6 — Error/loading composite consistency (M-P1-09, M-P1-10, M-P1-12)
- Replace inline error div trong Templates/AuditTimeline/RunDetail bằng `<ErrorState>`
- Replace `<a href>` audit link RunDetail bằng `<Link>`
- Fix inline `transition: 0.2s` trong SwipeableApprovalCard

#### Day 7 — i18n top-up (M-P1-13, M-P1-14, M-P2-02)
- ChatSidebar: 8 string + 3 aria-label → vi.json/en.json under `chat.*`
- App.tsx Suspense fallback → "Đang tải…"
- ScheduleSection (Cron, Timezone) + RetryPolicyFields + ApprovalCard (Approve/Reject) → vi.json + en.json
- AppShell `aria-label="AI Assistant"` → intl

**Exit**: grep `>Approve<|>Reject<|"Cron"` trong source → 0 matches.

#### Day 8 — `as any` cleanup remainder + PrefsProvider reactive (M-P1-01 phần còn lại, M-P1-06)
- Builder.tsx 6 chỗ: define `WorkflowDraft`, `StepNode`, `AgentInstance` trong `types/builder.ts`
- AgentCatalog: `AgentInstance.retry_policy` shape
- RunNew, Login, Policies, ChatSidebar: type proper
- PrefsProvider reactive: expose `setDensity`, `setReduceMotion`. Settings call qua context. Restore pref on mount

**Exit**: `grep -r "as any" services/ui/src --include="*.tsx" --include="*.ts"` → 0 (trừ test fixtures).

#### Day 9 — Offline UX wired (M-P1-15) + Bell aria (M-P2-22)
- Decision-gated (open decision §12.1): ship offline UX hay defer?
  - **Ship**: wire `useOfflineApprovals` vào Approvals.tsx, tạo `<OfflineBanner>` listen `navigator.onLine`, mount AppShell. Bell `aria-live="polite"` + count
  - **Defer**: xoá hook + test, log decision

#### Day 10 — Form a11y + Misc (M-P1-07, M-P1-08, M-P1-02, M-P1-03)
- 12 form control unlabeled: add `id` + `<Label htmlFor>`. Reference list § Appendix B
- Templates clone button aria-label
- `offline-inbox.ts:156` raw fetch → `api.decide()`
- `useSSE` invalidation: `refetchType: 'active'`

**Exit**: jest-axe trên mọi page test → 0 violation. `await fetch(` ngoài `lib/api.ts` → 0.

**Track V Phase C — Page Redesign** (Day 6-10, **6 sub-agent parallel**):

Pre-condition: Foundation Phase B done + flag `VISUAL_V2=true` trong dev.

| Agent | Pages | Difficulty |
|---|---|---|
| A1 | Dashboard + Login | Hard + Easy |
| A2 | Templates + AgentCatalog | Med + Free design |
| A3 | Runs + AuditTimeline | Med + Med (DataTable redesign) |
| A4 | RunDetail + Approvals + Builder | Hard×3 (merge compliance Phase 3.1+3.2 split) |
| A5 | Sessions + Settings + RunNew | Med×3 |
| A6 | Admin × 4 | Batch 1 pattern |

**Mỗi agent ship behind `VISUAL_V2` flag** — code v1 vẫn chạy nếu flag off. Conditional render:

```tsx
import { VISUAL_V2 } from '@/lib/featureFlags';
export default function Dashboard() {
  return VISUAL_V2 ? <DashboardV2 /> : <DashboardV1 />;
}
```

**Page redesign deliverables (per page minimum)**:
- Replace tất cả emoji bằng lucide / `<BrandAvatar>` / `<EmptyIllustration>`
- Replace native `<select>` bằng shadcn `<Select>`
- Hero card subtle gradient nếu page có hero (Dashboard, Login)
- Status pill → `<StatusBadge>` (dot + weight)
- Table → `<DataTable>` (sticky header + zebra + hover lift) cho Runs, AuditTimeline, admin pages
- Raw timestamp → `<TimestampRelative>` 
- Empty state → `<EmptyIllustration>` (không emoji)
- Page transition: framer-motion `<AnimatePresence>` wrapping route element trong App.tsx
- KPI Dashboard: `<MetricCard>` với `<Sparkline>` thay text-only

**Phase 2 Exit**: Compliance — `npm run check:fe` strict pass, `npm run test:fe` pass, manual smoke 3 critical flow. Visual — 16 page redesign land với flag, screenshot chụp đủ 16 page cho Phase D.

---

### Phase 3 — Iterate + Test Rebake + Cleanup (Day 11-15)

#### Day 11-12 — Track V Phase D: Iterate (variable)
- Tôi capture screenshot 16 page với flag on
- User review từng page (hoặc batch theo agent group)
- Sub-agent revise based on feedback. Lặp lại đến approved
- Compliance Phase 3.3-onwards: dead-code sweep (M-P2-04, M-P2-05, M-P2-12, M-P2-14): xoá 8 dead composite, useOfflineApprovals nếu defer, unused `sidebar.tsx` 23KB, legacy CSS, 113 unused i18n keys

#### Day 13 — Track V Phase E: CI Lock + Test Rebake (1 ngày, sub-agent)
- Update `check-fe-tokens.mjs` enforcement (đã làm Phase B nhưng confirm)
- `npx playwright test --update-snapshots` — refresh 12 PNG baseline với V2 design
- Archive old: `e2e/screenshots/baseline-pre-v2/`
- Visual regression strict mode CI

#### Day 14 — Compliance Phase 3 polish
- Test coverage backfill: 7 page lớn không có dedicated test (Dashboard, Runs, Sessions, Settings, Templates, AuditTimeline, Approvals). Mỗi test: `render()` + `axe()` + 1 user interaction
- E2E flow: `e2e/critical-flows.spec.ts` login → dashboard → templates → run → approve → audit
- CI coverage threshold ≥70%

#### Day 15 — Track V Phase F: Cleanup (½ ngày) + Track V flip (½ ngày)
- Xoá `docs/prototypes/*.html`
- Update convention §13 → "Code as visual source of truth (was HTML prototype). UI design language doc + Storybook là reference."
- Deprecate `scripts/check-prototype-coverage.mjs` (warn-only → remove)
- Flip `VISUAL_V2` default → `true` cho prod build
- Compliance polish: muted-foreground gradual → text-muted (M-P1-21), OTel dynamic import (M-P2-11), dagre upgrade (M-P2-13) — defer ongoing

**Phase 3 Exit (FINAL)**:
- Compliance: 8 P0 closed, 21 P1 closed, ~40 P2 mostly closed
- Visual: 16 page V2 design shipped behind flag, ready prod flip
- CI: ESLint strict, check-fe-tokens extended, visual regression strict, coverage ≥70%
- Bundle: report from `vite-bundle-visualizer`, target <2MB total gzipped (current ~?, +140KB from V add)

---

## 3. Convention & Guard Hardening (đi cùng Phase 1-2)

### 3.1 ESLint config target

```js
// services/ui/eslint.config.js
{
  rules: {
    '@typescript-eslint/no-explicit-any': 'error',
    '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    'unused-imports/no-unused-imports': 'error',
    'react-hooks/rules-of-hooks': 'error',
    'react-hooks/exhaustive-deps': 'warn',
    'jsx-a11y/label-has-associated-control': 'error',
    'jsx-a11y/aria-props': 'error',
    'jsx-a11y/role-has-required-aria-props': 'error',
    'no-console': ['warn', { allow: ['warn', 'error'] }],
    'no-restricted-syntax': [
      'error',
      // raw Tailwind palette (existing)
      // window.location.href intra-app (existing)
      // hardcoded English heuristic (NEW)
      // emoji in JSXText (NEW Track V)
      // <select> tag native (NEW Track V)
    ],
    'no-restricted-imports': [
      'error',
      { paths: [{ name: 'next-themes', message: 'Use @/lib/theme.' }] },
    ],
  },
}
```

### 3.2 `tsconfig.json` target

```jsonc
{
  "compilerOptions": {
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noImplicitReturns": true,
    "allowJs": false,         // ← CHANGE
    "noFallthroughCasesInSwitch": true
  }
}
```

### 3.3 `check-fe-tokens.mjs` extensions (Track V)

- Pattern detect emoji trong JSXText/attributes (heuristic Unicode range)
- Pattern detect `<select>` HTML tag (vs shadcn `<Select>`)
- Pattern detect inline `transition: <ms>ms` non-token
- Pattern detect hardcoded English (heuristic 2+ Latin words không trong `import`)
- Pattern detect `<a href={` cho intra-app link

### 3.4 CI gate target

```yaml
fe-quality:
  script:
    - cd services/ui
    - npm ci
    - npm run lint  # max-warnings=0
    - npm run check:tokens
    - npm run test:fe -- --coverage
    - npx playwright test  # snapshot strict
  coverage: '/All files\s*\|\s*([\d.]+)/'
```

Coverage threshold **≥70% lines** sau Phase 3 Day 14.

### 3.5 Convention update §13 (Track V Phase F)

`docs/conventions/frontend-architecture.md` §13 đổi từ:
> "Code phải match prototype HTML"

thành:
> "Code as visual source of truth. Prototype HTML deprecated 2026-05-22 (xem `docs/conventions/ui-design-language.md`). Storybook (nếu setup) hoặc Playwright visual regression là reference."

---

## 4. Decisions Locked (2026-05-22 21:53)

5 quyết định đã LOCKED (đã ghi `docs/_review/ui-ux-refactor-2026-05-22/decisions.md`):

| # | Decision | Outcome | Affects |
|---|---|---|---|
| D1 | Zustand requirement | **DROP** — convention update only | Stage 9B (cleanup) |
| D2 | react-hook-form requirement | **DROP** — convention update only | Stage 9B (cleanup) |
| D3 | Offline UX (`useOfflineApprovals`) | **DEFER + DELETE** hook + tests + offline-inbox.ts | Stage 4B skip wire, Stage 9B delete |
| D4 | Builder "Submit for Approval" CTA | **RENAME "Xuất bản"** + ConfirmDialog | Stage 7B |
| D5 | Tenant switcher scope | **VERIFY BE first**, fallback A (cosmetic + warning banner + ConfirmDialog) | Stage 8 |

**LOC delta**: -150 (offline UX delete) + ~50 (D4+D5 add) = **-100 net**.

**M-P1-02 status**: VOID (offline-inbox.ts:156 raw fetch sẽ bị xoá Stage 9B per D3, không cần fix).
**M-P1-15 status**: VOID per D3.

Stage 2-7 unblocked. Stage 8 best-effort BE verify cho D5; fallback ready.

---

## 5. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `api.js → .ts` migration lộ ra hàng loạt type error → block PR khác | Medium | High | Chia nhỏ commit per-method group. Land Day 1 sớm. Rollback: revert `tsconfig allowJs:true` |
| Bundle add 140KB → first-paint chậm | Medium | Med | Dynamic import framer-motion + recharts cho non-critical. Geist Sans subset. Measure baseline + after với `vite-bundle-visualizer`. Target <2MB total |
| Track V redesign break E2E baseline | High | Low | Phase E.1 explicit `--update-snapshots`, archive old |
| Track V conflict với compliance branch refactor | High | Med | Sequencing rõ: Phase 1 finish trước Phase B/C bắt đầu cuối ngày |
| Mobile sidebar focus trap fail runtime | Medium | High | E2E test Phase 1 Day 4 — verify trước khi đóng M-P0-07 |
| Big-bang 16 page risky | Medium | High | Feature flag `VISUAL_V2`. Rollback bằng flip flag. UAT 1 tuần trước remove flag |
| ESLint hardening fail toàn bộ codebase | High | Med | Lock-step: enable từng rule, fix, commit. Không bật all cùng lúc |
| Sub-agent design output không nhất quán giữa pages | High | Med | Design language doc Phase A là contract. Pre-flight test: A1 ship Dashboard trước, review pattern, rồi A2-A6 follow |
| Geist Sans VI diacritics không render đúng | Low | High | Test trước khi adopt. Fallback `system-ui` if subset miss VI |
| Sub-agent xoá nhầm component cần lại trong dead-code sweep | Low | High | Confirm với Product trước. Tag git `pre-deadcode-sweep` |

---

## 6. Success Metrics

### 6.1 Quantitative (đo bằng script, không cảm tính)

| Metric | Baseline (05-22) | Phase 1 exit | Phase 2 exit | Phase 3 exit |
|---|---|---|---|---|
| `tsc --noEmit` errors | ? | 0 | 0 | 0 |
| Raw Tailwind palette hits | 0 | 0 | 0 | 0 |
| `as any` casts | 17 | <5 | 0 | 0 |
| Hardcoded English JSX | 10 | 0 | 0 | 0 |
| Hardcoded VN allowlist | 35 | 35 | <20 | 0 |
| Unused i18n keys | 113 | 113 | 113 | 0 |
| `.js`/`.jsx` files in src | 2 | 0 | 0 | 0 |
| Pages without test | 7 | 7 | 7 | 0 |
| Components without aria | ~12 | 0 | 0 | 0 |
| ESLint errors | many | 0 | 0 | 0 |
| Largest page LOC | 720 | 720 | 720 | <200 |
| Dead components | 8 | 8 | 8 | 0 |
| **Emoji trong JSX** | many | many | <20 | **0** (banned) |
| **Native `<select>` tag** | ~10 | ~10 | <5 | **0** |
| **Pages V2 designed** | 0 | 0 | 16 | 16 (flag default true) |
| Bundle gzipped | ~? | ~? | +~140KB | -80KB OTel = net ~+60KB |
| E2E flow tests | 0 | 0 | 0 | 3+ |
| `npm run check:fe` exit | 4 violations | 0 | 0 | 0 |

### 6.2 Qualitative checkpoints

- **End of Phase 1**: Tech Lead manual smoke test 30 user actions, design language doc reviewed
- **End of Phase 2**: User review 16 page screenshot, approve hoặc revise list
- **End of Phase 3**: Bundle analyzer report, axe full scan, UAT pass → flip flag prod
- **+1 tuần after Phase 3**: monitor production telemetry → confirm no regression → remove flag

---

## 7. Effort Summary

| Phase | Working days | Resource | Calendar |
|---|---|---|---|
| 0. Decision gate | 0.5 | Tech Lead | 1 day |
| 1. Compliance P0 + Track V A+B | 5 | 1 senior FE + tôi (main) + 1 sub-agent foundation | 1 sprint |
| 2. Compliance P1 + Track V C | 5 | 1 FE + 6 sub-agent parallel | 1 sprint |
| 3. Iterate + test + cleanup | 5 | 1 FE + 1-2 sub-agent | 1 sprint |
| **Total** | **15.5 working days** | **~30 dev-days (parallel)** | **3 tuần** |

So với plan v1 (compliance only ~25 days, separate Track V ~6 weeks):
- v1 separated: ~9 tuần total
- v2 unified: **3 tuần** (parallel + merged Builder/Approvals split)
- Tiết kiệm: **6 tuần wall-clock**

---

## 8. Out-of-scope (NOT trong refactor này)

- Backend changes (trừ khi FE cần thêm field response)
- New features (chỉ refactor + redesign)
- Major lib upgrade (Tailwind 4→5, React 19→?, TanStack Query 5→6)
- Storybook setup (defer Phase 4+ nếu budget)
- Mobile native app
- Multi-tenant data scope clarification (D5 — flag riêng)
- Builder mobile layout (desktop-only acceptable)
- Internationalization scope expansion (chỉ giữ VI + EN)

---

## 9. Appendix

### A. 17 `as any` locations (M-P1-01)

| File | Lines |
|---|---|
| `pages-next/Builder.tsx` | 284, 287, 289, 345, 564, 572 |
| `pages-next/RunNew.tsx` | 163, 409 |
| `pages-next/Login.tsx` | 52 |
| `pages-next/admin/Policies.tsx` | 28 |
| `pages-next/AgentCatalog.tsx` | 50, 201, 204 |
| `components/ai/ChatSidebar.tsx` | 54 |
| `__tests__/a11y-admin.test.tsx` | 46, 61, 75, 89 (test fixtures) |
| `__tests__/offline-inbox.test.ts` | 7 (test fixture) |

### B. Form controls thiếu label (M-P1-07)

| File | Line | Element |
|---|---|---|
| `pages-next/Runs.tsx` | 163, 175, 186 | workflow filter, date range, search |
| `pages-next/AuditTimeline.tsx` | 189, 201 | event type, actor |
| `pages-next/AgentCatalog.tsx` | 121 | type filter |
| `pages-next/admin/Users.tsx` | 77 | role |
| `pages-next/Settings.tsx` | 271 | dev tools |
| `pages-next/Sessions.tsx` | 393 | (verify) |
| `pages-next/RunNew.tsx` | 325 | source system |
| `pages-next/Templates.tsx` | 253 | clone button (aria-label) |

### C. 8 dead composite components (M-P2-04)

- `composite/ArtifactCard.tsx`
- `composite/Combobox.tsx`
- `composite/LoadingSkeleton.tsx`
- `composite/NotificationCenter.tsx`
- `composite/NotificationPreferences.tsx`
- `composite/ProgressTimeline.tsx` (có test, không có consumer)
- `composite/SessionTile.tsx`
- `composite/SwipeableApprovalCard.tsx`

### D. 16 pages × difficulty allocation (Track V Phase C)

| # | Page | Effort | Sub-agent |
|---|---|---|---|
| 1 | Dashboard | Hard (sparkline+KPI redesign+hero) | A1 |
| 2 | Login | Easy (hero illustration) | A1 |
| 3 | Templates | Med (card grid + brand avatar) | A2 |
| 4 | AgentCatalog | Free design (no prototype) | A2 |
| 5 | Runs | Med (DataTable) | A3 |
| 6 | AuditTimeline | Med (timeline polish + DataTable) | A3 |
| 7 | RunDetail | Hard (DAG canvas + multi-card) | A4 |
| 8 | Approvals | Hard (slide-over + DiffViewer) — merge split | A4 |
| 9 | Builder | Hard — merge compliance Phase 3.1 split | A4 |
| 10 | Sessions | Med | A5 |
| 11 | Settings | Med | A5 |
| 12 | RunNew | Med (Wizard) | A5 |
| 13 | admin/Users | Easy (DataTable pattern) | A6 |
| 14 | admin/Runners | Easy (DataTable pattern) | A6 |
| 15 | admin/Policies | Easy (DataTable pattern) | A6 |
| 16 | admin/Departments | Easy (DataTable pattern) | A6 |

### E. 16 foundation components inventory

`services/ui/src/components/foundation/`:
1. `Sparkline.tsx`
2. `AnimatedNumber.tsx`
3. `BrandAvatar.tsx`
4. `EmptyIllustration.tsx` (variants: search/error/success/list/grid)
5. `MetricCard.tsx`
6. `Kbd.tsx`
7. `DataTable.tsx`
8. `StatusBadge.tsx`
9. `TimestampRelative.tsx`
10. `Toolbar.tsx`
11. `LiveDot.tsx`
12. `Spinner.tsx`
13. `DiffViewer.tsx`
14. `AskAI.tsx`
15. `HeroGradient.tsx`
16. `Glow.tsx`

### F. Reference docs

- Sister review docs (input vào plan này):
  - `01-architecture-review.md` — Architecture audit
  - `02-design-system-review.md` — Design System audit
  - `03-conventions-and-debt-audit.md` — Convention/Debt audit
  - `04-ux-ia-and-flows-review.md` — UX/IA audit
- Canonical conventions:
  - `docs/conventions/frontend-architecture.md`
  - `docs/conventions/ux-design-system.md`
  - `docs/conventions/ui-design-language.md` (NEW, Phase A output)
- Decision logs:
  - `docs/roadmap/decisions/0003-theming-contract.md`
  - `docs/_review/ui-ux-refactor-2026-05-22/decisions.md` (Tech Lead lock 5 open decisions)
- Previous review:
  - `docs/_review/ui-review-2026-05-19.md`
- Visual baseline:
  - `services/ui/e2e/screenshots/baseline-post-pass-1/` (12 PNG, sẽ archive sang `baseline-pre-v2/` Phase E)
- CI gates:
  - `services/ui/eslint.config.js`
  - `services/ui/tsconfig.json`
  - `scripts/check-fe-tokens.mjs`

---

## 10. Next Steps (immediate)

**Khi user "OK go"**:

1. **Tôi (main agent) Day 1 morning**: viết `docs/conventions/ui-design-language.md` (Phase A) — 12-15 trang, 14 section
2. **Day 1 afternoon**: spawn **2 sub-agent parallel**:
   - Compliance Phase 1 Day 1 — `lib/api.js → .ts` migration
   - Track V Phase B start — install Geist Sans + framer-motion + recharts, scaffold foundation folder
3. **Day 2-5**: tiếp tục compliance + foundation. Daily standup mention.
4. **Day 5 evening**: Phase 1 wrap-up demo. Confirm gate pass → kick Phase 2.
5. **Day 6 morning**: spawn **6 sub-agent parallel** Phase C page redesign + 1 sub-agent compliance Phase 2.
6. **Day 11+**: iterate + test rebake + cleanup → Phase 3 finish Day 15.

**Tech Lead trách nhiệm**:
- Day 1: review design language doc Phase A trước Day 2 start
- Day 6 (trước Phase 2 Day 9): lock 5 open decisions (§ 4) → write `decisions.md`
- End each phase: 30-min retrospective

---

*Drafted unified plan 2026-05-22 by FE/UX Refactor Team. Audit-based (4 sub-agent reviewer + screenshot inspection). 6 quyết định locked. Revisit deadline 30 days (2026-06-21).*
