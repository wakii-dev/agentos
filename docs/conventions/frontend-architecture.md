<!--
  CANONICAL SOURCE — see top-of-file note below before editing.
  Last reconciled with .kiro/steering/frontend.md on 2026-05-20 (W2.1-D).
-->

> **CANONICAL SOURCE.** This file is the single source of truth for FE rules.
> Do NOT edit copies. Other locations that reference FE rules:
> - `.kiro/steering/rules.md` §3.7 — FE rules nay nằm trong file rule hợp nhất (trỏ về canonical này)
> - `~/.claude/CLAUDE.md` (global) — references this file
> Deviation process: see §14 (ADR-required).

# Frontend Architecture Convention

> Single source of truth cho mọi công việc FE trong `services/ui`.
> Plan gốc: [fe-architecture-alignment-and-conventions-plan.html](../plans/_archive/hot-work/fe-architecture-alignment-and-conventions-plan.html) (archived W3.1; folded into this convention per W3.2 disposition)
> SDD: [fe-architecture-alignment-and-conventions-sdd.html](../design/fe-architecture-alignment-and-conventions-sdd.html)

---

## 1. Stack & Versions (pinned)

| Library | Version | Purpose |
|---------|---------|---------|
| React | 19.2 | UI runtime |
| Tailwind CSS | 4.3 | Utility-first styling via semantic tokens |
| shadcn/ui | 3.5 | Primitive components (do not modify) |
| TanStack Query | 5.60 | Server state management |
| react-intl | 7 | Internationalization |
| react-router-dom | 6.22 | Client-side routing |
| Zustand | (latest) | UI-only client state (optional — adopt when needed) |
| react-hook-form | 7.76 | Form state (optional — useState acceptable) |
| Vitest | 2.1 | Unit + component testing |
| Playwright | 1.49 | E2E testing |

**Rule**: Không upgrade major version mà không có ADR. Patch/minor OK.

---

## 2. Token System

Mọi màu sắc trong UI **phải** dùng semantic token. Token được định nghĩa tại:
- Source of truth: `docs/prototypes/shared/tokens.css`
- Runtime: `services/ui/src/styles.css` (mirrors tokens.css)
- Tailwind aliases: `@theme inline` block trong styles.css

### Token table (core)

| Token | Light | Dark | Usage |
|-------|-------|------|-------|
| `--accent` | `#007a78` | `#00b3b0` | Primary action, links, focus ring |
| `--accent-soft` | `#eaf6f5` | `#0d2e2d` | Accent background surfaces |
| `--accent-ink` | `#ffffff` | `#ffffff` | Text on accent background |
| `--bg` | `#f5f5f7` | `#111113` | Page background |
| `--paper` | `#ffffff` | `#1c1c1e` | Card/surface background |
| `--paper-2` | `#fafafb` | `#2c2c2e` | Secondary surface |
| `--ink` | `#1d1d1f` | `#f5f5f7` | Primary text |
| `--ink-2` | `#2c2c2e` | `#e5e5e7` | Secondary text |
| `--muted` | `#6e6e73` | `#98989d` | Tertiary/disabled text |
| `--line` | `#d2d2d7` | `#3a3a3c` | Borders |
| `--line-soft` | `#e5e5ea` | `#2c2c2e` | Subtle borders |
| `--status-ok` | `#166534` | `#4ade80` | Success text/icon |
| `--status-ok-bg` | `#dcfce7` | `#052e16` | Success surface |
| `--status-ok-ink` | `#ffffff` | `#0a1f0d` | Text on status-ok |
| `--status-warn` | `#92400e` | `#fbbf24` | Warning text/icon |
| `--status-warn-bg` | `#fef3c7` | `#451a03` | Warning surface |
| `--status-err` | `#991b1b` | `#f87171` | Error text/icon |
| `--status-err-bg` | `#fee2e2` | `#450a0a` | Error surface |
| `--status-info` | `#1e40af` | `#60a5fa` | Info text/icon |
| `--status-info-bg` | `#dbeafe` | `#172554` | Info surface |
| `--brand` | per tenant | per tenant | Tenant brand color |
| `--brand-soft` | per tenant | per tenant | Brand tinted surface |

### Tailwind usage

```tsx
// ✅ Correct — semantic token
<div className="bg-paper text-ink border-line-soft" />
<span className="text-status-ok" />
<button className="bg-accent text-accent-ink" />

// ❌ FORBIDDEN — raw palette
<div className="bg-green-100 text-blue-700 border-gray-200" />
```

**CẤM TUYỆT ĐỐI**: `bg-{color}-{n}`, `text-{color}-{n}`, `border-{color}-{n}`, `ring-{color}-{n}`, `from-{color}-{n}`, `to-{color}-{n}`, `via-{color}-{n}` với bất kỳ Tailwind palette color nào (red, green, blue, amber, yellow, orange, zinc, gray, slate, emerald, rose, sky, indigo, purple, pink, cyan, teal, violet, fuchsia, lime, stone, neutral).

Nếu cần màu mới → thêm token vào `styles.css` + `tokens.css`, tạo ADR.

---

## 3. Theming

### Theme switching
- Attribute: `[data-theme="light"|"dark"]` trên `<html>` — luôn là giá trị đã giải (`light`/`dark`), không bao giờ `system`
- Stored: `localStorage.getItem('agentos-v3.theme')` ∈ {`light`, `dark`}; vắng = theo hệ thống
- Fallback: OS preference via `prefers-color-scheme`, JS giải bằng `matchMedia` (và nghe thay đổi) nên CSS chỉ có MỘT khối `:root[data-theme="dark"]`
- `public/theme-init.js` đặt thuộc tính trong `<head>` trước bundle; `src/lib/theme.ts` đồng bộ lại — xem ADR-0110 (`docs/roadmap/decisions/0110-v3-browser-storage-namespace-and-theme.md`)

### Multi-tenant
- Attribute: `[data-tenant="frt"|"fptshop"|"longchau"]` trên `<html>`
- Drives: `--brand`, `--brand-ink`, `--brand-soft`
- `--accent` stable across all tenants

### Implementation
```css
/* tokens.css pattern */
:root, [data-tenant="frt"] { --brand: #0F172A; }
[data-tenant="fptshop"]    { --brand: #F37021; }
[data-tenant="longchau"]   { --brand: #0066B3; }
```

---

## 4. App Shell & Layout

| Element | Spec |
|---------|------|
| Sidebar | Width `260px`, collapsible on mobile, `<aside aria-label>` |
| Topbar | `position: sticky; top: 0`, contains breadcrumb + search trigger + user menu |
| Content | `max-width: 1280px`, centered, padding responsive |
| Skip-to-content | First focusable element, accent background |

Shell component: `src/components/AppShell.tsx`. Không sửa layout structure mà không có ADR.

---

## 5. Routing

- Library: `react-router-dom` v6
- Pattern: `<Routes>` trong `App.tsx`, lazy-loaded pages via `React.lazy`

### Rules
```tsx
// ✅ Correct — SPA navigation
import { useNavigate } from 'react-router-dom';
const navigate = useNavigate();
navigate('/runs/run_123');

// ❌ FORBIDDEN — full page reload, loses cache + state
window.location.href = '/runs/run_123';
```

**Exception**: SSO redirect to external IdP — phải có comment `// SSO external redirect` + feature flag check.

---

## 6. Data Fetching

### Architecture
```
Page/Component → useQuery/useMutation (TanStack Query) → lib/api.js → fetch()
```

- `lib/api.js`: single wrapper, handles auth headers, base URL, error normalization
- `lib/sse.ts` + `hooks/useSSE.ts`: server-sent events (exception to raw fetch rule)

### Rules
```tsx
// ✅ Correct
import { api } from '@/lib/api';
const { data } = useQuery({ queryKey: ['runs'], queryFn: () => api.listRuns() });

// ❌ FORBIDDEN in page/component
fetch('/api/runs');
(api as any).listRuns();
```

Nếu cần endpoint mới → thêm method có JSDoc vào `lib/api.js` trước.

---

## 7. State Management

| Category | Tool | Example |
|----------|------|---------|
| Server state | TanStack Query | API data, cache, optimistic updates |
| UI state (local) | useState + CustomEvent | sidebar open, command palette, preferences |
| UI state (global) | Zustand (optional) | Adopt only when cross-component state >3 components needed (revisit 2026-08-22) |
| Form state | useState / useActionState (React 19) / react-hook-form | Pick per form complexity |
| URL state | react-router searchParams | Filters, pagination |

**Rule**: Không dùng React Context cho data fetching. Không dùng Redux.

---

## 8. Internationalization (i18n)

> ADR-0100 (`docs/roadmap/decisions/0100-ui-i18n-shared-intl.md`) — một instance `@formatjs/intl`
> dùng chung + `t()`, **không** `<IntlProvider>` / `useIntl()`. Spec `docs/specs/ui-i18n-en.html`.

- Library: `@formatjs/intl` 6.1.4 (lõi `createIntl`, ICU MessageFormat) · `@formatjs/cli` 6.16.36
  (extract / verify) · `eslint-plugin-formatjs` 8.1.2. Không cài `react-intl`.
- Files:
  - `src/lib/i18n.ts` — `t(msg, values?) → string`, `tNode(msg, values) → ReactNode`,
    `useLocale()`, `setLocale(l)`, `currentLocale()`, `initLocale()`, re-export `defineMessages`.
  - `src/i18n/en/<area>.json` — bản dịch EN theo nhóm, phẳng `{ "id": "English" }`.
    Nhóm ↔ tiền tố id: `scripts/fe-i18n-rules.json` (`areas`).
  - `src/i18n/enMessages.ts` — gộp mọi `en/*.json` thành MỘT chunk tải lười.
  - `src/i18n/vi.json` — **file sinh** (`npm run i18n:extract`), không sửa tay.
- Tiếng Việt là bản gốc: `defaultMessage` = chuỗi tiếng Việt (giữ đúng từng ký tự). Mặc định `vi`.
- Đổi ngôn ngữ chỉ ở `/settings` (`setLocale`): có hiệu lực ngay (root key theo `useLocale()`),
  lưu `agentos-v3.locale`, đổi `<html lang>`, làm mới mọi query (`Accept-Language` mới).
- Ngày/số: `lib/format.ts` (`intlLocale()` → `vi-VN` / `en-GB`, `fmtNumber`, `fmtDateTime`);
  không gọi `toLocaleString("vi-VN")` trực tiếp.

### Rules
```tsx
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.runs.title", defaultMessage: "Ca làm", description: "Tiêu đề trang danh sách ca làm" },
  count: { id: "work.runs.count", defaultMessage: "{n, plural, other {# ca làm}}", description: "Số ca làm" },
  help:  { id: "work.runs.help", defaultMessage: "Xem <link>hướng dẫn</link>", description: "Liên kết trợ giúp" },
});

// ✅ Correct
<h1>{t(MSG.title)}</h1>
<button aria-label={t(MSG.title)} />
<p>{tNode(MSG.help, { link: (chunks) => <a href="/guide">{chunks}</a> })}</p>
const STATUS = { done: MSG.title } as const;        // bảng hằng số giữ DESCRIPTOR
<span>{t(STATUS[row.status])}</span>                 // …dịch lúc render

// ❌ FORBIDDEN
<span>Hoàn tất</span>                                // chữ cứng (ratchet check:i18n)
const LABEL = t(MSG.title);                          // dịch ở module scope ⇒ kẹt ngôn ngữ cũ
intl.formatMessage({ id: "x" })  /  useIntl()        // không dùng provider (ADR-0100)
```

- Id đặt tay `<area>.<screen>.<name>` (kebab-case từng đoạn; `<area>` là tiền tố khai trong `scripts/fe-i18n-rules.json` — `shell`/`nav`/`settings`/`login`/`overview`, `kb`, `admin`, `teach`, `work`, `misc`), luôn có `description`.
- Thêm/sửa message ⇒ thêm bản EN vào `src/i18n/en/<area>.json` cùng lúc, rồi `npm run i18n:extract`
  (ghi `vi.json` + baseline). Bản EN theo `docs/conventions/digital-workforce-glossary.md` §2.
- Chuỗi tiếng Việt không phải copy (dữ liệu mẫu, regex nhận diện) ⇒ comment `i18n-ignore: <lý do>`
  trên cùng dòng.
- Gate: `npm run check:i18n` (trong `check:fe`, pre-commit B4) — (a) `vi.json` == extract;
  (b) EN đủ khoá, không thừa, cùng cấu trúc ICU; (c) ratchet chuỗi cứng tiếng Việt mỗi file
  hold-or-shrink (`scripts/.fe-i18n-baseline.tsv`, file mới = 0); (d) thuật ngữ glossary.
  Theo nhóm (chỉ đọc): `node scripts/check-fe-i18n.mjs --area <area>`.
- **Biên dịch lúc build (ADR-0100 "Build-time compilation", spec R-10):** nguồn giữ nguyên id đọc
  được + `defaultMessage` + `description`; CHỈ `vite build` chạy `@formatjs/unplugin` (bỏ
  `defaultMessage`/`description`, id → build id = vị trí trong danh sách id đã sắp của `vi.json`)
  và `scripts/build-fe-i18n.mjs` (catalog vi + en → mảng AST, thay nội dung `src/i18n/viMessages.ts`
  / `enMessages.ts`; bỏ parser ICU khỏi runtime). Dev server + vitest chạy nguồn đọc được. Build
  fail-loud khi `vi.json` cũ hoặc thiếu id; `npm run build` kết thúc bằng
  `scripts/check-fe-bundle-i18n.mjs` (bundle không còn id đọc được / `description` / chữ vi ngoài
  catalog). Vì bundle không còn `defaultMessage`, code KHÔNG được đọc `MSG.x.defaultMessage` lúc
  chạy (ở bản build nó là `undefined`) — luôn qua `t()`.

---

## 9. Component Hierarchy

```
src/
├── components/
│   ├── ui/              ← shadcn primitives (DO NOT MODIFY)
│   ├── composite/       ← domain-agnostic reusable (EmptyState, Wizard, ShellCard...)
│   ├── AgentWorkGraph.tsx  ← domain-specific components
│   ├── ContributionTimeline.tsx
│   └── AppShell.tsx
├── pages-next/          ← page composition (1 file = 1 route)
│   ├── Dashboard.tsx
│   ├── admin/
│   └── ...
├── hooks/               ← custom hooks (useXxx)
├── lib/                 ← utilities, api, providers
└── i18n/                ← locale files
```

### Rules
- `ui/`: generated by shadcn CLI, never hand-edit
- `composite/`: no domain logic, reusable across pages
- Domain components: can import from `ui/` and `composite/`, can use `api`
- Pages: compose domain components + composite, handle routing params

---

## 10. Naming Conventions

| Entity | Convention | Example |
|--------|-----------|---------|
| Component file | PascalCase, matches default export | `RunDetail.tsx` |
| Hook file | camelCase with `use` prefix | `useOfflineApprovals.ts` |
| Utility file | camelCase | `format.ts`, `api.js` |
| Component | PascalCase | `export default function RunDetail()` |
| Hook | `useXxx` | `export function useOfflineApprovals()` |
| Type/Interface | PascalCase | `interface RunStatus {}` |
| Constant | UPPER_SNAKE (module-level) | `const STATUS_META = ...` |

**Rule**: TypeScript only cho file mới. Existing `.js` files (e.g., `api.js`) migrate khi touch.

---

## 11. Accessibility (WCAG AA)

| Requirement | Implementation |
|-------------|---------------|
| Labels | `<label htmlFor={id}>` paired with `<input id={id}>` |
| Aria | `aria-label` on icon buttons, `<aside>`, nav landmarks |
| Focus trap | Modals/drawers trap focus (Tab/Shift+Tab cycle) |
| Touch targets | Minimum `44px × 44px` on mobile |
| Skip navigation | Skip-to-content link as first focusable |
| Color contrast | 4.5:1 text, 3:1 large text / UI components |
| Motion | Respect `data-reduce-motion="1"` — disable animations |

---

## 12. Testing

### Unit / Component (Vitest)
- Location: `src/__tests__/` or co-located `*.test.tsx`
- Run: `npm run test:fe` (alias for `vitest run`)
- Coverage: mọi shared lib function, mọi composite component

### E2E (Playwright)
- Location: `e2e/` (khi setup)
- Run: `npx playwright test`
- Coverage: critical user flows (login → dashboard → run → approve)

### Rules
- Mọi bug fix phải có regression test
- Mọi shared lib function phải có unit test
- Test dùng `@testing-library/react` + `jest-axe` cho a11y assertions

<!-- merged from .kiro/steering/frontend.md 2026-05-20 -->
### Pre-done gate
- Trước khi tuyên bố một FE task done, chạy `npm run check:fe` trong `services/ui/`. Lệnh này aggregate: `check:tokens`, `check:proto`, `lint`, `test:fe`. Không được skip — nếu lệnh fail, task chưa done.

---

## 13. Visual Reference

- Code is the visual source of truth.
- Visual reference: `docs/conventions/ui-design-language.md`
- HTML prototypes deprecated 2026-05-22 (removed from `docs/prototypes/`; historical reference in git history).
- Deviation from design language must:
  1. Document trong PR description
  2. Get approval từ Technical Architect
  3. Update design language doc nếu deviation becomes permanent

### Verification
```bash
# Prototype coverage check deprecated — prototypes removed 2026-05-22.
# npm run check:proto  # (archived, always exits 0)
```

---

## 14. Anti-patterns & Fix Matrix

| Anti-pattern | Severity | Fix | Enforcement |
|-------------|----------|-----|-------------|
| Raw Tailwind palette (`bg-green-500`) | P0 | Use semantic token (`bg-status-ok-bg`) | ESLint `no-restricted-syntax` + `check:tokens` |
| `window.location.href` intra-app | P0 | `useNavigate()` from react-router | ESLint + `check:tokens` |
| Raw `fetch()` in page/component | P1 | Add method to `lib/api.js`, use via Query | `check:tokens` script |
| `(api as any).method()` | P1 | Add typed signature to `lib/api.js` | ESLint `no-explicit-any` |
| Hardcoded Vietnamese/English in JSX | P2 | `t(MSG.x)` / `tNode` from `@/lib/i18n` (ADR-0100) | `check:i18n` ratchet (`scripts/check-fe-i18n.mjs`, hold-or-shrink → 0) + ESLint `formatjs/enforce-description`, `enforce-placeholders` |
| Duplicated utility (formatTime etc.) | P2 | Import from `lib/format.ts` | Manual review |
| Modifying `components/ui/*.tsx` | P2 | Create wrapper in `composite/` | Manual review |
| Missing `htmlFor`/`aria-label` | P1 | Add proper label association | `jest-axe` in tests |
| No focus trap in modal | P1 | Add Tab/Shift+Tab cycling | Manual + E2E test |

### Deviation process
Nếu cần deviate từ convention:
1. Tạo ADR tại `docs/roadmap/decisions/NNNN-title.md` (canonical ADR home post-W1.2; legacy `docs/adr/` deprecated)
2. Tag `[fe-architecture]` <!-- merged from .kiro/steering/frontend.md 2026-05-20 -->
3. Get approval từ Technical Architect (notify via sub-agent role per `~/.claude/CLAUDE.md` §5) <!-- merged from .kiro/steering/frontend.md 2026-05-20 -->
4. Update convention doc nếu permanent change
5. Link ADR trong PR description

---

## References

- [Plan document](../plans/_archive/hot-work/fe-architecture-alignment-and-conventions-plan.html) (archived W3.1)
- [SDD](../design/fe-architecture-alignment-and-conventions-sdd.html)
- [Prototype tokens](../prototypes/shared/tokens.css)
- [Prototype app styles](../prototypes/shared/app.css)
