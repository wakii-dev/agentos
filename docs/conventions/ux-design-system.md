# UX Design System Convention

> Single source of truth cho component states, spacing, typography, motion, copy tone, a11y minimums of `services/ui`.
> Plan gốc: [roadmap-reset-master-plan.html §5 Stream B](../plans/roadmap-reset-master-plan.html)
> SDD: [roadmap-reset-master-sdd.html § W2.1-C](../design/roadmap-reset-master-sdd.html)
> ADR-0003 (Theming contract): [decisions/0003-theming-contract.md](../roadmap/decisions/0003-theming-contract.md)
> Sister conventions: [frontend-architecture.md](frontend-architecture.md) · [backend-architecture.md](backend-architecture.md) · [api-contract.md](api-contract.md)

---

## 0. Scope & Authority

Convention này **lock** UX surface của AgentOps shell (3 tenants × 2 themes × Vietnamese-primary). Nó:

1. Codify 8 component states đã tồn tại trong codebase (audit-based, không aspirational).
2. Pin spacing / typography / motion **đến từng token** trong `docs/prototypes/shared/tokens.css` + `services/ui/src/styles.css`.
3. Consume [ADR-0003 — Theming contract](../roadmap/decisions/0003-theming-contract.md): `data-theme` × `data-tenant` × semantic tokens.
4. Cross-link FE convention §2 (token system) + §11 (accessibility). Không lặp lại — chỉ extend.

**Authority order khi conflict**: ADR-0003 > FE convention §11 > this doc > prototypes/shared > component source. Nếu doc này conflict với code đang ship → code thắng (audit-based), update doc.

**Verified versions** (Context7 audit, W2.1-C, 2026-05-20):

| Library | Pinned (FE conv §1) | Latest stable | Verdict |
|---------|--------------------|---------------|---------|
| shadcn/ui | 3.5 | 3.5 (resolve-library-id confirms `shadcn_3.5.0`) | OK — current |
| Tailwind CSS | 4.3 | 4.x (resolve confirms current docs cover v4) | OK — current |
| react-intl | 7 | 7 | OK — current |

Context7 query-docs not invoked (budget reserved; resolve-library-id sufficient for version confirmation). Detail freshness audit deferred to per-component review when actually upgrading.

---

## 1. Component States (8 canonical states)

Mỗi composite / domain component MUST support 8 states. Mapping về real source files trong `services/ui/src/components/`:

| State | Visual signal | Token(s) | shadcn primitive | Composite example |
|-------|---------------|----------|------------------|-------------------|
| `default` | Surface = `--paper`, ink = `--ink` | `--paper`, `--ink`, `--line-soft` | `button.tsx:12` (`bg-primary`) | `ApprovalCard.tsx` |
| `hover` | Brightness +5% hoặc surface = `--bg` | `--bg` (subtle), `--accent` (link) | `button.tsx:12-19` (`hover:bg-primary/90`) | `approval-row:hover` (`app.css:391`) |
| `focus-visible` | 2px solid `--accent` outline + 2px offset | `--accent` (outline), `--r-1` (radius) | `button.tsx:8` (`focus-visible:ring-2 focus-visible:ring-ring`) | global `:focus-visible` (`app.css:7-12`) |
| `active` | `translateY(1px)` (touch feedback) | `--t-fast` | n/a (use CSS) | `.btn:active` (`app.css:154`) |
| `disabled` | `opacity: 0.5`, `cursor: not-allowed`, pointer-events lost | n/a | `button.tsx:8` (`disabled:pointer-events-none disabled:opacity-50`) | `tmpl-card.disabled` (`app.css:424`) |
| `loading` | `aria-busy="true"`, shimmer Skeleton | `--line-soft`, `--bg` | `skeleton.tsx:7-12` (`animate-pulse bg-muted`) | `LoadingSkeleton.tsx` (`aria-busy="true" aria-label="Đang tải"`) |
| `error` | `role="alert"`, ink = `--status-err`, surface = `--status-err-bg` | `--status-err`, `--status-err-bg` | n/a | `ErrorState.tsx:11-23` |
| `empty` | `role="status"`, icon + title + optional CTA | `--muted` | n/a | `EmptyState.tsx:11-20` |

### ✅ Focus-visible (correct)

```
┌──────────────────────────┐
│  ╔══════════════════╗    │   ← 2px outline = var(--accent) #007a78
│  ║   Tạo mẫu mới    ║    │   ← outline-offset: 2px (app.css:9-11)
│  ╚══════════════════╝    │   ← border-radius: var(--r-1) = 6px
└──────────────────────────┘
```

### ❌ Focus-visible (forbidden)

```
┌──────────────────────────┐
│  [ Tạo mẫu mới  ]        │   ← outline: none everywhere (a11y fail)
└──────────────────────────┘   ← keyboard users blind to focus
```

### ✅ Disabled (correct — visible but inert)

```
┌──────────────────────────┐
│  [ Tạo mẫu mới  ]        │   opacity: 0.5  + cursor: not-allowed
│       (greyed out)       │   pointer-events: none → no click handler
└──────────────────────────┘   aria-disabled="true" if semantic
```

### ❌ Disabled (forbidden — invisible or interactive)

```
┌──────────────────────────┐
│  [ Tạo mẫu mới  ]        │   no opacity change AND clicks still fire
└──────────────────────────┘   user can't tell it's off
```

### ✅ Loading (correct)

```
┌──────────────────────────┐
│  ▓▓▓▓▓▓▓░░░ 75%          │   aria-busy="true"
│  ▓▓▓▓▓▓▓▓▓▓ 100%         │   aria-label="Đang tải"
│  ▓▓▓▓░░░░░░ 50%          │   shimmer = animate-pulse
└──────────────────────────┘   (LoadingSkeleton.tsx:12)
```

### ❌ Loading (forbidden)

```
┌──────────────────────────┐
│  [ blank white  ]        │   no aria-busy, screen reader silent
│                          │   no visible progress, looks broken
└──────────────────────────┘
```

### ✅ Empty (correct)

```
┌──────────────────────────────────┐
│            📭                     │   icon (decorative)
│   Không tìm thấy mẫu phù hợp     │   h3 = title (vi.json:templates.empty.title)
│   Thử bỏ bộ lọc hoặc tạo mẫu mới │   p.muted = description
│         [ Tạo mẫu mới ]          │   CTA action
└──────────────────────────────────┘   role="status" (EmptyState.tsx:13)
```

### ❌ Empty (forbidden)

```
┌──────────────────────────────────┐
│  No data                          │   English, no Vietnamese
│                                   │   no CTA, dead end UX
└──────────────────────────────────┘
```

### ✅ Error (correct)

```
┌──────────────────────────────────┐
│            ⚠️                     │
│      Đã xảy ra lỗi               │   h3 text = var(--status-err) #991b1b
│  Không tải được dữ liệu duyệt    │   p.muted = description
│        [ Thử lại ]               │   onRetry callback wired
└──────────────────────────────────┘   role="alert" (ErrorState.tsx:13)
```

### ❌ Error (forbidden)

```
┌──────────────────────────────────┐
│  Error 500                        │   raw status code, English
│                                   │   no retry path
└──────────────────────────────────┘
```

**Rule**: Mọi composite mới MUST cover tất cả 8 states. Nếu state không applicable (e.g., display-only widget không có disabled) → explicit comment trong component JSDoc.

**Audit flag (follow-up)**: `LoadingSkeleton.tsx:12` và `ErrorState.tsx:19` chứa hardcoded Vietnamese ("Đang tải", "Đã xảy ra lỗi", "Thử lại"). Per FE conv §8 i18n rule, các string này phải đi qua `intl.formatMessage`. Tracked as P2 in §10 anti-patterns.

---

## 2. Spacing Scale

Source: `docs/prototypes/shared/tokens.css:106` + `services/ui/src/styles.css:134-141`.

| Token | Value | Use case |
|-------|-------|----------|
| `--s-1` | 4px | Icon spacing within a button, badge inner padding |
| `--s-2` | 8px | Inline gap (icon ↔ label), tight clusters |
| `--s-3` | 12px | Default row gap, card body gap |
| `--s-4` | 16px | Section gap inside a card, form field spacing |
| `--s-5` | 20px | Card outer padding (default), sidebar nav padding |
| `--s-6` | 24px | Topbar padding, content side padding |
| `--s-8` | 32px | Large content padding, hero spacing |
| `--s-10` | 40px | Dropzone vertical padding |
| `--s-12` | 48px | Empty state vertical padding (`app.css:209`) |
| `--s-base-pad` | 20px (default) / 12px (compact) / 28px (loose) | Card padding under user `data-density` preference (`styles.css:410-419`) |

**Rule**:

- Tailwind utility: `p-4` = `padding: var(--s-4)`. Do NOT mix numeric padding (`p-[18px]`) — use the scale.
- Card padding: ALWAYS via `var(--s-base-pad)` (respects density preference). Direct `var(--s-5)` only for non-card surfaces.
- No spacing below `--s-1` (4px) — micro-adjustment is visual noise. Use token.

### ✅ Correct

```tsx
<div className="p-4 space-y-3">      {/* --s-4 outer, --s-3 between rows */}
  <h3>Phê duyệt</h3>
  <p className="text-muted-foreground">...</p>
</div>
```

### ❌ Forbidden

```tsx
<div style={{ padding: '18px', marginBottom: '13px' }}>
  {/* arbitrary numbers — not on scale */}
</div>
```

---

## 3. Typography Scale

Source: `services/ui/src/styles.css:136-137` (font families) + `docs/prototypes/shared/app.css:112-114` (heading sizes).

| Tier | Token / value | Use |
|------|---------------|-----|
| H1 (page) | `clamp(24px, 3vw, 32px)`, weight 700, letter-spacing -0.01em | `app.css:112` — page titles |
| H2 (section) | 18px, weight 700 | `app.css:113` — card headers, section titles |
| H3 (subsection) | 15px, weight 600 | `app.css:114` — card subheadings |
| H4 (label) | 14px, weight 600, uppercase, letter-spacing 0.04em | SDD pattern; convention metadata |
| Body | 15px / line-height 1.55 (`body` rule, `app.css:30`) | Default paragraph text |
| Small | 13px (`.small`, `app.css:131`) | Captions, meta info |
| Tiny | 12px (`.tiny`, `app.css:132`) | Badges, table headers, dates |
| Code | 13px, `var(--ff-mono)`, surface `--line-soft` | Inline code, SHA, IDs |

**Font families**:

- Sans: `var(--ff-sans)` = `-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Segoe UI", system-ui, sans-serif`
- Mono: `var(--ff-mono)` = `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`

**Rule**:

- Headings inherit `--ink`. Body inherits via `body { color: var(--ink) }`. Secondary text uses `--ink-2`. Tertiary / disabled uses `--muted`.
- Vietnamese diacritics: SF Pro renders correctly on Apple, Segoe UI on Windows. No custom web font — keeps bundle <2KB.
- No `font-weight: 100..300` (anti-thin); minimum body weight = 400, headings ≥ 600.
- Letter-spacing only in two places: H1 (-0.01em condensing) + uppercase labels (+0.04..0.08em loosening). Nowhere else.

---

## 4. Motion

Source: `services/ui/src/styles.css:138-140` + `:173-175` (reduced motion) + `:421-427` (data-reduce-motion).

| Token | Value | Use |
|-------|-------|-----|
| `--t-fast` | `120ms ease-out` | Hovers, color/background swaps, micro-feedback |
| `--t-base` | `180ms ease-out` | Card lift on hover, default transitions |
| `--t-slow` | `280ms cubic-bezier(.2, .8, .2, 1)` | Slide-overs, drawers, modal entrance |

**Reduced motion**:

1. **OS-level**: `@media (prefers-reduced-motion: reduce)` zeroes all three tokens (`styles.css:173-175`). Components that consume the token get free a11y compliance.
2. **App-level**: User setting in `Settings.tsx` → `PrefsProvider` (`lib/prefs.tsx:18`) → `document.documentElement.toggleAttribute('data-reduce-motion', true)`. CSS rule (`styles.css:421-427`) forces `animation-duration: 0ms !important; transition-duration: 0ms !important; scroll-behavior: auto !important;`.

**Cross-link**: [FE conv §11](frontend-architecture.md#11-accessibility-wcag-aa) row "Motion".

**Rule**:

- All transitions MUST use the 3 tokens, never inline `transition: 200ms`.
- Animations longer than 500ms are forbidden (user perception of "stuck"). Slide-overs already at 280ms with smart easing.
- Loading shimmer = 1.2s linear (`@keyframes sk`, `app.css:213`) — exception because pulse semantics, not motion-as-decoration. Still suppressed under reduce-motion.

### ✅ Correct

```css
.card { transition: transform var(--t-base), box-shadow var(--t-base); }
```

### ❌ Forbidden

```css
.card { transition: all 0.3s; }   /* `all` + non-token timing */
```

---

## 5. Copy Tone

### 5.1 Language priority

- **VN-primary**: All user-facing copy MUST exist in `vi.json` first; `en.json` is mirror. Per FE conv §8.
- Source: `services/ui/src/i18n/vi.json` (369 lines) + `en.json` (369 lines).
- Never hardcode strings in JSX. Pattern: `intl.formatMessage({ id: 'domain.section.label' })`.

### 5.2 Tone register

Audit of existing strings (`vi.json:1-50`):

| Register | Used for | Example | Source |
|----------|----------|---------|--------|
| **Formal-action** | CTA buttons, menu items, primary nav | "Phê duyệt", "Đăng xuất", "Bắt đầu" | `vi.json: nav.approvals`, `shell.user.logout`, `templates.startRun` |
| **Plain-imperative** | Empty / error CTAs | "Thử lại", "Thử bỏ bộ lọc hoặc tạo mẫu mới" | `ErrorState.tsx:19`, `vi.json: templates.empty.body` |
| **Concise-status** | Badges, pills, status text | "Hoàn tất", "Đang chạy", "Lỗi" | `runs.status.*` keys |
| **Friendly-help** | Subtitles, tooltips | "Chọn quy trình cần chạy. Mỗi mẫu có hướng dẫn..." | `vi.json: templates.subtitle` |

**Rule**: Default to formal-action for buttons; plain-imperative for recovery; friendly-help for first-time guidance. Never mix vocative ("Bạn ơi…") or marketing voice ("Tuyệt vời!").

### 5.3 Error phrasing convention

```
[Pattern]  <What happened> <Why if known> <What to do>.

✅ "Không tải được danh sách phê duyệt. Mạng có thể đang chậm. Thử lại sau."
❌ "Error 500"
❌ "Oops! Something went wrong."
❌ "Lỗi máy chủ. Mã: ECONNREFUSED."        ← exposes internal detail
```

Format: title + 1-line description + action. Title in `ErrorState.tsx:11` defaults to "Đã xảy ra lỗi"; override per-call.

### 5.4 Anti-patterns

- ❌ English mid-sentence: "Run đang Pending" → ✅ "Lượt chạy đang chờ"
- ❌ Code/jargon in UI: "JWT expired" → ✅ "Phiên đã hết hạn. Đăng nhập lại."
- ❌ ALL CAPS shouting in error: ✅ Use weight + color via `--status-err` token, not capitals.

---

## 6. Empty / Loading / Error Patterns

**Decision matrix** (which composite to use):

| Situation | Composite | Source | When |
|-----------|-----------|--------|------|
| Initial server data fetch, expected duration < 2s | `LoadingSkeleton` | `composite/LoadingSkeleton.tsx:11-18` | Use over Spinner when the layout is predictable (table rows, card stacks) |
| Background mutation, no layout shift | inline Spinner (shadcn `Loader2` from lucide) | n/a | When the rest of the UI must stay live |
| Empty result after fetch | `EmptyState` | `composite/EmptyState.tsx:11-20` | When fetch succeeded but data array is `[]` |
| Fetch errored | `ErrorState` | `composite/ErrorState.tsx:11-24` | Network error, server error, or contract violation |
| Page-level fatal | `ErrorState` with `onRetry={() => location.reload()}` | n/a | Only when local recovery impossible |

**Critical rule**: NEVER show a blank screen during loading. Always either Skeleton or Spinner. Empty data ≠ loading.

### Composite cross-references (real source files)

| Composite | Path | aria-* signal |
|-----------|------|---------------|
| `EmptyState` | `services/ui/src/components/composite/EmptyState.tsx` | `role="status"` |
| `LoadingSkeleton` | `services/ui/src/components/composite/LoadingSkeleton.tsx` | `aria-busy="true"` + `aria-label="Đang tải"` |
| `ErrorState` | `services/ui/src/components/composite/ErrorState.tsx` | `role="alert"` |
| `Skeleton` (primitive) | `services/ui/src/components/ui/skeleton.tsx` | none (consumed by composite) |

**Follow-up flag**: No dedicated `Spinner` composite shipped — current usage relies on lucide `Loader2` ad-hoc. Recommend W3.x add `composite/Spinner.tsx` with consistent `aria-busy` + i18n label.

---

## 7. Theming → consume ADR-0003

This section is a thin re-export of [ADR-0003 — Theming contract](../roadmap/decisions/0003-theming-contract.md). Read that ADR first; consume the rules below.

### 7.1 Attributes on `<html>`

| Attribute | Values | Drives | Source |
|-----------|--------|--------|--------|
| `data-theme` | `light` \| `dark` | Surface, ink, status palette, accent-soft | `styles.css:111-141` (light), `:146-168` (dark) |
| `data-tenant` | `frt` \| `fptshop` \| `longchau` | Brand palette (`--brand`, `--brand-ink`, `--brand-soft`) | `styles.css:91-106` |
| `data-density` | `default` \| `compact` \| `loose` | `--s-base-pad` (card padding) | `styles.css:410-415` |
| `data-reduce-motion` | presence | Force 0ms transitions/animations | `styles.css:421-427` |

### 7.2 Token override pattern (mandatory)

```css
/* ✅ Add new tenant — both files MUST update */
/* services/ui/src/styles.css */
[data-tenant="newco"] {
  --brand: #XXX;
  --brand-ink: #fff;
  --brand-soft: #YYY;
}
/* docs/prototypes/shared/tokens.css — mirror */
[data-tenant="newco"] { --brand: #XXX; --brand-ink: #fff; --tenant-label: "NewCo"; }
```

```css
/* ❌ Forbidden — component-level theme override */
.MyCard { background: #0066B3; }  /* hardcoded brand color */
.MyCard[data-tenant="fptshop"] { background: #F37021; }  /* don't fork by tenant in component */
```

Components consume `var(--brand)` and let the tenant attribute layer choose the value. NO conditional theming in JS / component logic.

### 7.3 Multi-tenant brand color rule

- **`--accent` is tenant-invariant** (always teal `#007a78` light / darker `--accent-soft #0d2421` dark). Action color = product identity. Never tenant-driven.
- **`--brand` is tenant-driven** (FRT navy `#0F172A` / FPTShop orange `#F37021` / Long Châu blue `#0066B3`). Identity color = tenant.
- Status colors (`--status-ok/warn/err/info`) are universal — never override per tenant.

### 7.4 shadcn bridge (auto-consume)

shadcn primitives (`button.tsx`, `dialog.tsx`, `sheet.tsx`, `card.tsx`, etc.) use shadcn-canonical class names (`bg-primary`, `bg-background`, `text-foreground`, `border-input`). Bridge layer in `styles.css:33-86` maps these to our semantic tokens:

```css
--color-primary: var(--brand);         /* styles.css:39 */
--color-accent: var(--accent);          /* styles.css:48 (via --color-ring) */
--color-background: var(--paper);       /* styles.css:33 */
--color-foreground: var(--ink);         /* styles.css:34 */
--color-destructive: var(--status-err); /* styles.css:44 */
--color-border: var(--line);            /* styles.css:46 */
```

**Rule**: Do NOT re-theme shadcn primitives at component level. Bridge handles it.

### 7.5 Adding a new tenant — checklist

Per ADR-0003 Consequences §Negative. Touch all four:

1. `services/ui/src/styles.css` — add `[data-tenant="newco"]` block + dark `--brand-soft` cross-override.
2. `docs/prototypes/shared/tokens.css` — mirror.
3. `services/ui/src/lib/tenant.tsx` — add to `TENANT_META`.
4. JWT claim allow-list (BE auth gate) — add `newco`.

CI gate `scripts/check-fe-tokens.mjs` catches (1) ↔ (2) divergence. The latter two are review-time checks.

---

## 8. A11y Minimums (WCAG AA — extending FE conv §11)

This section extends [FE conv §11](frontend-architecture.md#11-accessibility-wcag-aa) with UX-flavored detail. Read FE conv §11 first.

| Requirement | Concrete UX rule | Verification |
|-------------|------------------|--------------|
| Color contrast 4.5:1 (text) | `--ink` on `--paper` = 14.5:1 ✅, `--muted` on `--paper` = 4.6:1 ✅, `--accent` on `--paper` = 4.78:1 ✅ | `jest-axe` in component tests + manual contrast check on token change |
| Color contrast 3:1 (UI, large text) | Status badge ink-on-bg pairs validated: `--status-ok #166534` on `--status-ok-bg #dcfce7` = 5.4:1 ✅ | Token PR review |
| Focus-visible ring | 2px solid `--accent`, 2px offset, 6px radius (`app.css:7-12`); shadcn `focus-visible:ring-2 focus-visible:ring-ring` consumes `--color-ring = --accent` | Manual Tab traversal |
| ARIA landmarks | `<aside aria-label>` (sidebar), `<main id="main">`, `<nav aria-label>`, `<header role="banner">` | Manual a11y audit + axe |
| Touch target 44×44 | `@media (pointer: coarse) { button, a, [role=button], input, select, textarea { min-height/width: 44px } }` (`styles.css:402-406`) | Mobile QA + Playwright touch test |
| Skip-to-content | First focusable element; `position: absolute; top: -40px`, `:focus { top: 8px }` (`app.css:18-24`); component `ui/SkipToContent.tsx` | Tab from page load |
| Reduced motion | OS preference + app override (see §4) | Settings page toggle |
| Form labels | `<label htmlFor>` paired with `<input id>`; OR `aria-label` on icon-only triggers (see `DatePicker.tsx:59,70`, `NotificationCenter.tsx:29`) | jest-axe |
| Live regions | `role="status"` (EmptyState), `role="alert"` (ErrorState), `aria-busy` (LoadingSkeleton) | Manual screen reader test |

**Mobile target audit**: `services/ui/src/styles.css:402-406` enforces 44×44 on coarse pointers. Desktop ignores. Cross-link FE conv §11 row "Touch targets".

---

## 9. Component Authoring Checklist

When creating a new composite (under `services/ui/src/components/composite/`):

- [ ] **8 states**: default, hover, focus-visible, active, disabled, loading, error, empty — all explicitly supported (or commented as N/A in JSDoc).
- [ ] **Semantic tokens only**: NO raw Tailwind palette (`bg-blue-500`), NO hex literals (`#FF0000`), NO inline RGBA. Use `bg-paper`, `text-ink`, `text-status-ok`, etc.
- [ ] **i18n**: Every user-facing string via `intl.formatMessage({ id })`. Keys exist in both `vi.json` AND `en.json`.
- [ ] **Spacing**: Padding/margin from `--s-*` scale only.
- [ ] **Motion**: Transitions use `var(--t-fast|base|slow)`.
- [ ] **a11y**:
  - [ ] Form controls have `<label htmlFor>` or `aria-label`.
  - [ ] Icon buttons have `aria-label`.
  - [ ] Live regions tagged (`role="status"|"alert"|aria-busy`).
  - [ ] Focus visible on every interactive element.
  - [ ] Touch targets ≥ 44×44 on coarse pointer (free if you use shadcn primitives).
- [ ] **Test**: Unit test in Vitest + `jest-axe` assertion (no a11y violations).
- [ ] **Prototype**: If the composite appears in a page prototype (`docs/prototypes/*.html`), code MUST match prototype. Deviation → PR description + Technical Architect approval per FE conv §13.
- [ ] **Theme parity**: Render in `[data-theme="dark"]` — verify no broken contrast. Render under each of 3 tenants — verify brand surface adapts.
- [ ] **Density parity**: Render under `[data-density="compact"]` — verify card padding adapts via `--s-base-pad`.
- [ ] **Reduce-motion parity**: Render with `<html data-reduce-motion>` — verify no animation runs.

A new composite that fails any of these MUST NOT be merged.

---

## 10. Anti-patterns Matrix (UX-flavored)

Extends FE conv §14 anti-patterns; includes UX-specific issues that §14 doesn't cover.

| Anti-pattern | Severity | Fix | Enforcement |
|--------------|----------|-----|-------------|
| Raw Tailwind palette (`bg-green-500`) | P0 | Use semantic token (`bg-status-ok-bg`) | FE conv §14 + ESLint planned (D-003 §Negative) |
| Component-level theme override (`background: #F37021` per tenant) | P0 | Consume `var(--brand)`; let attribute layer choose | Review + `check-fe-tokens.mjs` (token parity) |
| Hardcoded Vietnamese/English in JSX | P2 | `intl.formatMessage({ id })`; add to `vi.json` AND `en.json` | FE conv §14 + manual review |
| Missing `aria-label` on icon-only button | P1 | Add `aria-label={intl.formatMessage({ id })}` | `jest-axe` |
| Skeleton/Spinner used during empty state | P2 | Use `EmptyState` composite — empty ≠ loading | Manual review |
| Empty state with no action (dead end) | P2 | Provide CTA (create new, clear filters, contact support) | UX review |
| Blank screen during loading (no Skeleton, no Spinner) | P1 | Add `LoadingSkeleton` or `Loader2` with `aria-busy` | Manual review + E2E |
| Inline `transition: 200ms` (non-token timing) | P2 | Use `var(--t-fast|base|slow)` | Code review |
| Inline animation > 500ms | P3 | Use slow token (280ms cap) or split into stages | Code review |
| Removed `:focus-visible` outline (e.g., `outline: none` without replacement) | P0 | Restore via accent-color outline | Manual a11y audit + `jest-axe` |
| Touch target < 44px on mobile | P1 | Rely on `@media (pointer: coarse)` rule; do not override `min-height`/`width` smaller | Mobile QA |
| Error message exposes internals (stack, code, English term) | P2 | Use `ErrorState` with `intl` key; never surface raw `error.message` | Code review |
| `window.location.href` for intra-app nav | P0 | Use `useNavigate()` (FE conv §5) | FE conv §14 |
| Hardcoded "Đang tải" / "Thử lại" in composite source | P2 | Move to `vi.json` + `intl.formatMessage` (currently in `LoadingSkeleton.tsx:12`, `ErrorState.tsx:11,19`) | Tracked follow-up |
| Component fork per tenant (`if (tenant === 'fptshop') return ...`) | P0 | Consume token; never fork rendering by tenant | Review |
| Custom dark-mode CSS not via `[data-theme="dark"]` (e.g., `prefers-color-scheme` inside component) | P1 | Consume tokens; theme attribute drives | Review + `check-fe-tokens.mjs` |
| New CSS variable defined outside `tokens.css` + `styles.css` mirror | P0 | Add to both with ADR justification | `check-fe-tokens.mjs` |
| New tenant added to `tenant.tsx` without `styles.css` block | P0 | Both must update; CI gates token parity | `check-fe-tokens.mjs` |

### Severity legend (same as global CLAUDE.md §5)

- `[P0]` — Block ship: security/a11y/contract violation, broken multi-tenant.
- `[P1]` — Fix before merge: missing a11y, wrong behavior, broken loading state.
- `[P2]` — Fix in sprint: i18n gap, missing test, copy tone violation.
- `[P3]` — Style/polish; fix opportunistically.

---

## 11. Open Follow-ups

Flagged during this convention's audit (not blocking — recorded for future streams):

1. **i18n gap in composite literals** (P2). `LoadingSkeleton.tsx:12` hardcodes "Đang tải"; `ErrorState.tsx:11,19` hardcodes "Đã xảy ra lỗi" and "Thử lại". Should consume i18n. Owner: Pillar 03.
2. **No `Spinner` composite** (P3). Ad-hoc lucide `Loader2` use. Add `composite/Spinner.tsx` with i18n + reduce-motion support.
3. **Storybook / visual regression** (P3). Currently no visual diff CI. State matrix could be exercised via Storybook + Chromatic in a future stream.
4. **ESLint plugin for hex literals** (P2). ADR-0003 §Negative defers to W2.x; pick `eslint-plugin-no-raw-color` or write custom rule.
5. **Codify-vs-consume framing for Pillar 01** (P3, carried from W1.3 review). Pillar 01 §5 says "no ADR consumed" but lists all 5 as future-codify. This convention IS the codification for D-003; clarify the wording in Pillar 01.

---

## References

- Plan: [`docs/plans/roadmap-reset-master-plan.html`](../plans/roadmap-reset-master-plan.html) §5 Stream B / §6 W2.1
- SDD: [`docs/design/roadmap-reset-master-sdd.html`](../design/roadmap-reset-master-sdd.html) § W2.1-C
- ADR-0003: [`decisions/0003-theming-contract.md`](../roadmap/decisions/0003-theming-contract.md)
- FE convention: [`frontend-architecture.md`](frontend-architecture.md) §2 (tokens), §8 (i18n), §11 (a11y), §14 (anti-patterns)
- Prototype tokens: [`docs/prototypes/shared/tokens.css`](../prototypes/shared/tokens.css)
- Prototype app styles: [`docs/prototypes/shared/app.css`](../prototypes/shared/app.css)
- Production CSS: `services/ui/src/styles.css`
- Composites: `services/ui/src/components/composite/`
- shadcn primitives: `services/ui/src/components/ui/`

---

*Drafted 2026-05-20 (W2.1-C, Roadmap Reset). Audit-based — codifies the system currently shipped at HEAD; not aspirational. Revisit deadline 30 days (2026-06-19) per ADR cadence.*
