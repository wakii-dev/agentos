# UI Design Language — AgentOps v2

> **CANONICAL** từ 2026-05-22. Single source of truth cho visual design (Modern AI 2026 vibe).
> **Authority order**: ADR-0003 theming > FE convention §11 a11y > **THIS DOC** > `ux-design-system.md` (states/baseline) > component source.
> **Sister docs**:
> - [`frontend-architecture.md`](./frontend-architecture.md) — code structure
> - [`ux-design-system.md`](./ux-design-system.md) — component states, spacing baseline, motion baseline (still canonical for §1 8-state matrix)
> - ADR-0003 [`0003-theming-contract.md`](../roadmap/decisions/0003-theming-contract.md) — theming
>
> **Relationship**: Doc này extends `ux-design-system.md` cho visual identity 2026. Khi conflict, doc này thắng cho visual; `ux-design-system.md` thắng cho 8 component states + a11y.

---

## 0. Mục đích & Scope

AgentOps là **AI agentic platform** cho enterprise workflow approval + audit. Visual identity phải:

- **Sophisticated** (không playful, không marketing voice)
- **Power-user dense** (Linear-like, không generous như consumer app)
- **Trust signals visible** (high-stake approvals + audit)
- **AI presence tasteful** (không cliche robot, không gimmicky)

Doc này lock visual rules + adoption path để codebase converge vào "Modern AI 2026" thay vì stuck ở 2018-2020 enterprise dashboard look.

---

## 1. Vibe Statement & Reference Benchmarks

### 1.1 Vibe statement (memorize)

> **AgentOps là Linear cho AI workflow approval. Density của Linear, data viz của Vercel, trust+restraint của Anthropic Console, AI presence của Cursor, command-first của Raycast.**

### 1.2 6 reference benchmark (mỗi cái lấy 1 đặc trưng)

| Reference | Đặc trưng học | Áp dụng vào AgentOps |
|---|---|---|
| Linear | Density + keyboard-first + typography rhythm | Sidebar nav, command palette, page header pattern, kbd visible |
| Vercel dashboard | Sparkline + delta % + monochromatic + accent | MetricCard, KPI dashboard, status by typography weight |
| Anthropic Console | Trust + clarity + restrained color | Approve/Reject decision pair, audit timeline, minimal palette |
| Cursor / v0 | AI presence tasteful (Sparkles + ambient suggestion) | AskAI inline button, "Suggest" hint, không robot |
| Raycast | Command palette as first-class surface | ⌘K visible, kbd hint, palette polish |
| Stripe | Data viz beautiful + status by typography weight | Sparkline, donut, animated draw, no pastel block pill |

### 1.3 Anti-patterns CẤM

| Anti-pattern | Why CẤM |
|---|---|
| Glassmorphism overdose / aurora background | 2022 trend, look outdated 2026, performance cost trên mobile |
| Rainbow gradient / neon | Marketing voice, không enterprise trust |
| Skeuomorphism | 2010 era |
| Generic robot 3D illustration cho AI | Cliche, không serious |
| Emoji trong UI (heading, button, label) | **HARD BAN** — childish, cross-platform render khác nhau, cluttered |
| Pastel block status pill (current) | Old school, low contrast, không scalable cho 6+ status |
| Bright/saturated brand color block fills | Visual noise, không premium |
| Multiple icon library mixed | Stick lucide. Không trộn iconoir/tabler/phosphor |
| Animation > 500ms | User perception "stuck" |

---

## 2. Typography Scale 2.0

### 2.1 Font family

```css
--ff-sans: "Geist Variable", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", system-ui, sans-serif;
--ff-mono: "Geist Mono Variable", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
```

**Install**: `npm install @fontsource-variable/geist @fontsource-variable/geist-mono`. Subset Vietnamese + Latin only (~20KB combined). Self-host via `@fontsource-variable/geist/400.css` import.

**Fallback**: nếu Geist subset miss VI diacritic → `-apple-system` cover.

### 2.2 Scale (8 size, không tự ý ngoài scale)

| Token | Size | Weight | Line-height | Letter-spacing | Use |
|---|---|---|---|---|---|
| `text-display` | 40px | 700 | 1.1 | -0.025em | Hero / Login title (rare) |
| `text-h1` | 32px | 700 | 1.15 | -0.02em | Page title |
| `text-h2` | 20px | 600 | 1.3 | -0.01em | Section heading |
| `text-h3` | 16px | 600 | 1.4 | -0.005em | Sub-section heading |
| `text-body` | 14px | 400 | 1.55 | 0 | Default body (giảm từ 15px) |
| `text-small` | 13px | 400 | 1.5 | 0 | Caption, meta |
| `text-tiny` | 11px | 500 | 1.4 | 0.04em | Badge, table header (uppercase OK) |
| `text-mono` | 13px | 400 | 1.4 | 0 | Code, ID, timestamp (`ff-mono`) |

### 2.3 Weight

- **400**: body default
- **500**: medium emphasis (button, label)
- **600**: heading h2/h3, badge
- **700**: heading h1/display, KPI value
- **NO 100-300**: anti-thin

### 2.4 Tailwind config addition

```ts
// tailwind.config or @theme inline in styles.css
fontSize: {
  display: ['40px', { lineHeight: '1.1', letterSpacing: '-0.025em', fontWeight: '700' }],
  h1: ['32px', { lineHeight: '1.15', letterSpacing: '-0.02em', fontWeight: '700' }],
  h2: ['20px', { lineHeight: '1.3', letterSpacing: '-0.01em', fontWeight: '600' }],
  h3: ['16px', { lineHeight: '1.4', letterSpacing: '-0.005em', fontWeight: '600' }],
  body: ['14px', { lineHeight: '1.55' }],
  small: ['13px', { lineHeight: '1.5' }],
  tiny: ['11px', { lineHeight: '1.4', letterSpacing: '0.04em', fontWeight: '500' }],
}
```

### 2.5 Hierarchy rules

- Page header: `text-h1` ink + `text-small` `text-muted` subtitle 1 dòng. Không emoji.
- Card heading: `text-h3` ink. Icon lucide 18px cạnh trái khi cần.
- KPI value: `text-display` mono OR `text-h1` mono cho large number; `text-h2` mono cho normal.
- Timestamp/ID: `text-mono` `text-muted`.
- Status text: `text-tiny` uppercase với `<StatusBadge>`.

### 2.6 Don't

- Không trộn `text-base text-lg text-xl` Tailwind defaults với scale tokens. Convert hết về tokens.
- Không dùng inline `font-size: 18px` ngoài scale.

---

## 3. Color Additions (extends ADR-0003)

### 3.1 Existing tokens (ADR-0003) — KEEP

`--accent`, `--accent-soft`, `--accent-ink`, `--brand`, `--brand-soft`, `--brand-ink`, `--bg`, `--paper`, `--paper-2`, `--ink`, `--ink-2`, `--muted`, `--line`, `--line-soft`, `--status-{ok,warn,err,info,neutral}{,-bg}`, `--risk-{low,med,high}{,-bg}`.

### 3.2 NEW depth scale

```css
:root, [data-theme="light"] {
  --depth-1: 0 1px 2px rgba(15, 23, 42, .04), 0 1px 3px rgba(15, 23, 42, .03);
  --depth-2: 0 4px 8px rgba(15, 23, 42, .04), 0 2px 4px rgba(15, 23, 42, .03);
  --depth-3: 0 12px 24px rgba(15, 23, 42, .06), 0 4px 8px rgba(15, 23, 42, .04);
  --depth-4: 0 24px 48px rgba(15, 23, 42, .08), 0 8px 16px rgba(15, 23, 42, .04);
}
[data-theme="dark"] {
  --depth-1: 0 1px 2px rgba(0, 0, 0, .25), inset 0 1px 0 rgba(255, 255, 255, .04);
  --depth-2: 0 4px 8px rgba(0, 0, 0, .3), inset 0 1px 0 rgba(255, 255, 255, .04);
  --depth-3: 0 12px 24px rgba(0, 0, 0, .35), inset 0 1px 0 rgba(255, 255, 255, .04);
  --depth-4: 0 24px 48px rgba(0, 0, 0, .4), inset 0 1px 0 rgba(255, 255, 255, .04);
}
```

**Use**:
- `--depth-1`: Card resting state
- `--depth-2`: Card hover
- `--depth-3`: Modal/Sheet/Popover
- `--depth-4`: Command Palette (top layer)

Tailwind alias: `shadow-1`, `shadow-2`, `shadow-3`, `shadow-4`. Replace `shadow-card`, `shadow-overlay` (alias chúng đến new scale).

### 3.3 NEW gradient recipe

```css
:root, [data-theme="light"] {
  --gradient-hero: linear-gradient(135deg, var(--paper) 0%, var(--accent-soft) 100%);
  --gradient-hero-subtle: linear-gradient(180deg, var(--paper) 0%, color-mix(in srgb, var(--accent-soft) 40%, var(--paper)) 100%);
  --gradient-glow: radial-gradient(circle at 50% 0%, var(--accent-soft) 0%, transparent 70%);
  --gradient-data: linear-gradient(180deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 0%, transparent) 100%); /* sparkline fill */
}
[data-theme="dark"] {
  --gradient-hero: linear-gradient(135deg, var(--paper) 0%, color-mix(in srgb, var(--accent-soft) 50%, var(--paper)) 100%);
  --gradient-hero-subtle: linear-gradient(180deg, var(--paper) 0%, color-mix(in srgb, var(--accent-soft) 30%, var(--paper)) 100%);
  --gradient-glow: radial-gradient(circle at 50% 0%, color-mix(in srgb, var(--accent) 30%, transparent) 0%, transparent 70%);
  --gradient-data: linear-gradient(180deg, var(--accent) 0%, transparent 100%);
}
```

**Use rule**: Gradient **chỉ** trên 1-2 surface mỗi page. Anti-pattern: gradient mọi card.

- `--gradient-hero`: Login background, Dashboard greeting card (nhưng greeting đã bỏ — dùng cho hero on Landing nếu có sau).
- `--gradient-hero-subtle`: First card on Dashboard hoặc featured Template.
- `--gradient-glow`: Behind modal/popover trên focused state.
- `--gradient-data`: Sparkline fill, donut fill.

### 3.4 NEW glow recipe

```css
:root, [data-theme="light"] {
  --glow-accent: 0 0 0 4px color-mix(in srgb, var(--accent) 12%, transparent);
  --glow-focus: 0 0 0 3px color-mix(in srgb, var(--accent) 25%, transparent), 0 0 0 1px var(--accent);
  --glow-ai: 0 0 24px color-mix(in srgb, var(--accent) 40%, transparent);
}
[data-theme="dark"] {
  --glow-accent: 0 0 0 4px color-mix(in srgb, var(--accent) 18%, transparent);
  --glow-focus: 0 0 0 3px color-mix(in srgb, var(--accent) 35%, transparent), 0 0 0 1px var(--accent);
  --glow-ai: 0 0 32px color-mix(in srgb, var(--accent) 50%, transparent);
}
```

**Use**:
- `--glow-focus`: replacement cho default focus-visible ring (đã có 2px outline + offset → upgrade)
- `--glow-accent`: button/card active state, kbd press
- `--glow-ai`: chỉ trên `<AskAI>` button + AI panel — signal AI presence

### 3.5 Status by weight (replaces pastel pill)

NEW pattern: `<StatusBadge>` dùng dot 6px + text weight 500-600 + ink color. KHÔNG block bg.

```tsx
// New visual: ● Hoàn tất    ● Lỗi    ● Chờ duyệt
// Old visual: [Hoàn tất]    [Lỗi]    [Chờ duyệt]  (pastel block)
```

Chỉ dùng pastel bg cho:
- Banner/alert toàn page (`<ErrorState>`, page-level notification)
- Chip có dismiss action (rare)

Cụ thể trong § 9.

### 3.6 Don't

- Không thêm token `--<color>-N` ngoài scale này.
- Không hardcode `#FF0000` hoặc `rgba(...)` trong component (trừ shadcn primitives `ui/`).
- Không dùng gradient trên >2 surface mỗi page.

---

## 4. Spacing & Density

### 4.1 Existing scale (KEEP) — `--s-1` … `--s-12`

```css
--s-1: 4px;   --s-2: 8px;   --s-3: 12px;  --s-4: 16px;
--s-5: 20px;  --s-6: 24px;  --s-8: 32px;  --s-10: 40px;
--s-12: 48px; --s-16: 64px; --s-20: 80px; --s-24: 96px;
```

(Compliance Phase 1 Day 4 sẽ declare các token này trong `styles.css`. Hiện chỉ ở prototype tokens.css.)

### 4.2 Density rules theo context

**Page-level (generous)**:
- Page padding: `--s-8` (32px)
- Section gap: `--s-12` (48px) giữa H2 sections
- Card outer padding: `--s-base-pad` (var đã có, density-aware: 12/20/28px)
- Card inner gap: `--s-4` (16px)

**Data table (dense)**:
- Cell padding: `--s-2 --s-3` (8px 12px)
- Row height: 40px (compact mode 36px)
- Header row: `--s-3` padding, sticky
- KHÔNG generous trong table — ưu tiên density

**Sidebar (medium)**:
- Nav item padding: `--s-2 --s-3`
- Item height: 36px
- Section gap: `--s-4`

**Topbar (compact)**:
- Topbar height: 56px
- Item gap: `--s-2`

### 4.3 Whitespace philosophy

- Linear-style: **breathing room ở page header + section transition**, **dense trong data**.
- Anti-pattern: đều đều `p-5` mọi card → look generic, không hierarchy.

---

## 5. Motion

### 5.1 Tokens (KEEP existing + add curves)

```css
--t-fast: 120ms cubic-bezier(0.16, 1, 0.3, 1);   /* hover, color swap */
--t-base: 180ms cubic-bezier(0.16, 1, 0.3, 1);   /* default */
--t-slow: 280ms cubic-bezier(0.22, 1, 0.36, 1);  /* slide-over, modal entrance */
--t-spring: 320ms cubic-bezier(0.34, 1.56, 0.64, 1);  /* NEW: bounce-ish, sparkly */
```

Curve `cubic-bezier(0.16, 1, 0.3, 1)` (named "easeOutExpo") là chuẩn modern (Vercel/Linear dùng). Thay `ease-out` đơn giản.

### 5.2 Framer Motion presets

Tạo `lib/motion.ts`:

```ts
import type { Variants, Transition } from 'framer-motion';

export const transitions = {
  fast: { duration: 0.12, ease: [0.16, 1, 0.3, 1] } as Transition,
  base: { duration: 0.18, ease: [0.16, 1, 0.3, 1] } as Transition,
  slow: { duration: 0.28, ease: [0.22, 1, 0.36, 1] } as Transition,
  spring: { type: 'spring', stiffness: 380, damping: 30 } as Transition,
};

export const fadeInUp: Variants = {
  hidden: { opacity: 0, y: 8 },
  visible: { opacity: 1, y: 0, transition: transitions.base },
};

export const stagger = (delay = 0.04): Variants => ({
  hidden: {},
  visible: { transition: { staggerChildren: delay } },
});

export const pageTransition: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: transitions.fast },
  exit: { opacity: 0, transition: transitions.fast },
};

export const hoverLift = {
  whileHover: { y: -2, transition: transitions.fast },
  whileTap: { y: 0, transition: transitions.fast },
};
```

### 5.3 When to use motion

| Use case | Preset | Notes |
|---|---|---|
| Page route change | `pageTransition` wrap `<AnimatePresence>` trong `App.tsx` | Subtle fade, không slide |
| List render (>3 items) | `stagger(0.04)` + `fadeInUp` items | Approvals list, Runs list, Templates grid |
| Card hover | `hoverLift` | Templates, MetricCard |
| Modal/Sheet entrance | shadcn primitives đã có | Không override |
| Sparkline draw | recharts animation 800ms ease-out | Built-in |
| Number count-up | `<AnimatedNumber>` framer-motion `useMotionValue` | KPI |
| Toast | sonner default | Không override |

### 5.4 Don't

- `transition: all` — too broad, performance cost. Specify properties.
- Animation > 500ms (trừ sparkline draw 800ms acceptable).
- Bounce/elastic curve cho enterprise UI — chỉ `--t-spring` cho 1-2 chỗ AI feature.
- Motion mọi surface — chỉ list, hero, AI feature.

### 5.5 Reduced motion

Tự động: `data-reduce-motion` attribute (đã có) zero out tokens. Framer Motion respects `prefers-reduced-motion` natively + custom hook:

```ts
import { useReducedMotion } from 'framer-motion';
const reduce = useReducedMotion();
```

Khi `reduce=true`, dùng `transitions: { duration: 0 }`.

---

## 6. Iconography (Lucide policy)

### 6.1 Library: `lucide-react` ONLY

Đã có deps. **Không trộn** Tabler/Iconoir/Phosphor/HeroIcons. Không emoji.

### 6.2 Stroke width

```tsx
import { Inbox } from 'lucide-react';
<Inbox strokeWidth={1.5} className="h-4 w-4" />
```

**Chuẩn `strokeWidth={1.5}`** (lucide default 2 quá đậm cho UI 14px body). Ngoại lệ: marketing/large hero icon dùng default 2.

### 6.3 Size scale (pin)

| Token | Size | Use |
|---|---|---|
| `icon-xs` | 12px (`h-3 w-3`) | Inline meta, table action |
| `icon-sm` | 14px (`h-3.5 w-3.5`) | Button compact, inline icon trong text body |
| `icon-md` | 16px (`h-4 w-4`) | **Default** — sidebar, button, card icon |
| `icon-lg` | 18px (`h-[18px] w-[18px]`) | Card heading icon, prominent action |
| `icon-xl` | 20px (`h-5 w-5`) | Topbar, NotificationCenter bell |
| `icon-2xl` | 24px (`h-6 w-6`) | Page hero icon (rare) |
| `icon-3xl` | 32px (`h-8 w-8`) | EmptyState/FileDrop hero |

### 6.4 Icon pairing rules

- Button có icon: `<Icon size=16 /> + text` với `gap-2` (8px).
- Card heading có icon: `<Icon size=18 /> + h3` với `gap-2` (8px), icon align center vertical.
- Sidebar nav: `<Icon size=16 /> + label`, gap-3 (12px).
- Tab: NO icon (chỉ text).

### 6.5 AI presence icons

| Use | Icon | Notes |
|---|---|---|
| AI feature trigger | `Sparkles` | luôn dùng cho AI |
| AI suggestion inline | `Wand2` | "Suggest" hint |
| AI generated content marker | `Sparkle` (singular) | nhỏ hơn, decoration |
| Chat / conversation | `MessageSquare` hoặc `Bot` | Bot OK cho ChatSidebar toggle |

NEVER use generic robot 3D, generic AI brain emoji, generic chip icon.

### 6.6 Don't

- Emoji trong UI text/heading/button (đã ban).
- Mix icon library.
- Stroke width inconsistent giữa file (always 1.5).
- Icon-only button không có `aria-label`.

---

## 7. Brand Monogram System (replaces emoji avatar)

### 7.1 Spec

Domain (finance/longchau/bank/...) = SVG monogram 2-letter, KHÔNG emoji.

**Visual**:
- Shape: Rounded square 8px radius
- Size: 40×40 default, 32×32 compact, 56×56 hero
- BG: `var(--brand-soft)` light / dark variants
- Ink: `var(--brand)` 
- Font: Geist Sans 700, letter-spacing -0.04em
- Letters: 2 ký tự uppercase, font-size = 50% of avatar size (40 → 20px)

### 7.2 Domain → letters mapping

| Domain | Letters | Example template |
|---|---|---|
| finance | "FT" | Finance Tax Reconciliation |
| longchau_cash | "LC" | Long Châu — Đối soát tiền mặt |
| longchau_revenue_cogs | "LC" | Long Châu — Doanh thu / Giá vốn |
| longchau_tax | "LC" | Long Châu — Thuế |
| longchau_ewallet | "LC" | Long Châu — Ví điện tử |
| longchau_cod_gsm | "LC" | Long Châu — COD / GSM |
| bank_reconciliation | "BR" | Bank reconciliation |
| tax_reconciliation | "TX" | Tax reconciliation |
| (default) | first 2 letters of domain id uppercase | fallback |

### 7.3 Component

```tsx
// components/foundation/BrandAvatar.tsx
interface BrandAvatarProps {
  domain: string;
  size?: 32 | 40 | 56;
  className?: string;
}
export function BrandAvatar({ domain, size = 40, className }: BrandAvatarProps) {
  const letters = DOMAIN_LETTERS[domain] ?? domain.slice(0, 2).toUpperCase();
  const fontSize = size * 0.5;
  return (
    <span
      className={cn('inline-flex items-center justify-center rounded-md font-bold', className)}
      style={{
        width: size,
        height: size,
        background: 'var(--brand-soft)',
        color: 'var(--brand)',
        fontSize,
        letterSpacing: '-0.04em',
      }}
      aria-label={domain}
    >
      {letters}
    </span>
  );
}
```

### 7.4 Don't

- Không dùng emoji (💰💊💼) cho domain avatar.
- Không generate random color cho từng domain — luôn `--brand-soft`/`--brand` (tenant-aware).

---

## 8. Illustration System

### 8.1 Philosophy

Custom abstract SVG, **monochrome qua `currentColor`**, không multi-color clip-art. Adapt theme tự động.

5 variant cho `<EmptyIllustration>`:

| Variant | Visual concept | Use case |
|---|---|---|
| `search` | Magnifying glass + dotted line + frame, abstract | "Không tìm thấy" trên list/grid |
| `error` | Triangle alert + radial waves | Error page |
| `success` | Checkmark trong circle + radiating dots | Submitted, completed |
| `list` | Stacked horizontal bars (tilted), abstract | Empty inbox/queue |
| `grid` | 9-dot grid + 1 highlighted, abstract | Empty templates/agents |

### 8.2 SVG spec

- ViewBox `0 0 160 160`
- Stroke `currentColor`, stroke-width 1.5
- Fill: `none` hoặc `color-mix(in srgb, currentColor 8%, transparent)` cho subtle fill
- Default size 120×120, prop overridable
- Use case ink: `text-muted` (subtle, không attention-grabbing)

### 8.3 Component shape

```tsx
// components/foundation/EmptyIllustration.tsx
import { SearchIllustration, ErrorIllustration, SuccessIllustration, ListIllustration, GridIllustration } from './illustrations';

interface EmptyIllustrationProps {
  variant: 'search' | 'error' | 'success' | 'list' | 'grid';
  size?: number;
  className?: string;
}
export function EmptyIllustration({ variant, size = 120, className }: EmptyIllustrationProps) {
  const Variant = MAP[variant];
  return <Variant width={size} height={size} className={cn('text-muted', className)} aria-hidden />;
}
```

Mỗi `<XxxIllustration>` là functional component return SVG. Không CDN, không Lottie. Inline SVG để tree-shake + theme adapt.

### 8.4 Empty state pattern (canonical)

```tsx
<EmptyState
  illustration={<EmptyIllustration variant="search" />}
  title={intl.formatMessage({ id: 'runs.empty.title' })}
  body={intl.formatMessage({ id: 'runs.empty.body' })}
  action={<Button onClick={...}>{intl.formatMessage({ id: 'runs.empty.action' })}</Button>}
/>
```

**Always có CTA recovery action**. No dead-end empty state.

### 8.5 Don't

- Không dùng emoji 🔍 thay illustration.
- Không Lottie animation (bundle cost + complexity).
- Không multi-color clip-art (Undraw style OK nhưng anti-pattern doc này).
- Không hero illustration > 200×200 (dominate page).

---

## 9. Status & Feedback (canonical replacement cho pastel pill)

### 9.1 `<StatusBadge>` spec

Replaces `bg-status-{x}-bg text-status-{x}` pill pattern.

```tsx
// New visual:
//  ● Hoàn tất       ← dot 6px green + text-tiny weight 500
//  ● Lỗi
//  ● Chờ duyệt
//  ● Đang chạy      ← dot pulse animation cho live status
```

**Implementation**:

```tsx
interface StatusBadgeProps {
  status: 'ok' | 'warn' | 'err' | 'info' | 'neutral';
  label: string;
  pulse?: boolean;  // for live/running
  size?: 'sm' | 'md';
}
export function StatusBadge({ status, label, pulse, size = 'md' }: StatusBadgeProps) {
  return (
    <span className={cn('inline-flex items-center gap-1.5', size === 'sm' ? 'text-tiny' : 'text-small', 'font-medium')}>
      <span
        className={cn(
          'inline-block rounded-full',
          size === 'sm' ? 'h-1.5 w-1.5' : 'h-2 w-2',
          pulse && 'animate-pulse-dot',
        )}
        style={{ background: `var(--status-${status})` }}
        aria-hidden
      />
      <span style={{ color: `var(--status-${status})` }}>{label}</span>
    </span>
  );
}
```

`@keyframes pulse-dot` — radial expanding ring với accent color.

### 9.2 Khi nào dùng pastel block (rare)

- Page-level alert banner: `bg-status-{x}-bg p-4` toàn width
- Toast (sonner) — tự handle
- Risk row highlight (high-risk approval row) — subtle bg `--status-err-bg`

KHÔNG dùng cho: status pill cell trong table, badge inline, header label.

### 9.3 Risk badge

Same pattern, dùng `<StatusBadge status={riskToStatus(risk)} label={riskLabel(risk)} />`.

`riskToStatus`: `low → ok`, `med → warn`, `high → err`.

---

## 10. AI Presence (tasteful pattern)

### 10.1 4 location AI có thể xuất hiện

1. **Sidebar topbar Bot icon** → toggle ChatSidebar (đã có)
2. **Inline AskAI button** trên page có thể assist (Builder, Approvals, Runs)
3. **Suggestion hint** trong form/Builder ("AI suggests: ...")
4. **Generated content marker** trên artifact AI tạo

### 10.2 Visual treatment

```tsx
// <AskAI> button — accent gradient + glow
<button className="
  inline-flex items-center gap-2 px-3 py-1.5 rounded-md
  text-small font-medium
  text-accent-ink
  transition-all
" style={{
  background: 'linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent) 80%, var(--brand)) 100%)',
  boxShadow: 'var(--depth-1), var(--glow-ai)',
}}>
  <Sparkles size={14} strokeWidth={1.5} />
  Hỏi AI
</button>
```

- Glow `--glow-ai` chỉ dùng cho AI button — signal khác biệt.
- Icon `Sparkles` lucide.
- Gradient `accent → accent+brand mix` 135deg cho dynamic feel.

### 10.3 Suggestion hint pattern

```tsx
// Inline trong form
<div className="flex items-start gap-2 p-2 rounded-md bg-accent-soft/50 text-small">
  <Wand2 size={14} className="text-accent shrink-0 mt-0.5" />
  <div>
    <span className="text-muted">AI gợi ý:</span> Thêm bước "Gửi báo cáo"?
    <button className="ml-2 text-accent font-medium">Áp dụng</button>
  </div>
</div>
```

### 10.4 Generated content marker

Subtle badge top-right corner artifact:
```tsx
<span className="absolute top-2 right-2 inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-tiny font-medium text-accent">
  <Sparkles size={10} />
  AI
</span>
```

### 10.5 Don't

- Không full-page AI takeover modal.
- Không robot mascot.
- Không `<AskAI>` trên mọi page — chỉ where assist makes sense (Builder, Approvals).

---

## 11. Empty / Loading / Error / Success State Design

### 11.1 Empty (canonical)

```tsx
<EmptyState
  illustration={<EmptyIllustration variant="search" />}
  title="Không tìm thấy mẫu phù hợp"
  body="Thử bỏ bộ lọc hoặc tạo mẫu mới."
  action={<Button onClick={createNew}>Tạo mẫu mới</Button>}
/>
```

- Illustration `text-muted`, size 120
- Title `text-h3` ink
- Body `text-small` muted, max 1-2 line
- Action: optional but recommended (no dead end)
- Padding: `--s-12` vertical centered
- `role="status"` (existing)

### 11.2 Loading (canonical)

**Skeleton-first** cho list/table layout:

```tsx
<LoadingSkeleton lines={5} />
// Renders 5 placeholder rows matching table/list structure
```

**Spinner** cho mutation/inline:

```tsx
<Spinner size="sm" /> Đang xử lý…
```

`<Spinner>` foundation component:
- 3 size: sm 14px, md 18px, lg 24px
- SVG circular loader, stroke `currentColor`, animate spin
- Default ink `text-accent` cho positive action, `text-muted` cho neutral

`aria-busy="true"` luôn có. Label i18n: "Đang tải", "Đang xử lý", etc.

### 11.3 Error (canonical)

```tsx
<ErrorState
  illustration={<EmptyIllustration variant="error" />}
  title="Không tải được dữ liệu"
  body="Mạng có thể đang chậm. Thử lại sau ít phút."
  onRetry={refetch}
/>
```

- Illustration `text-status-err`
- Title `text-h3` `text-status-err`
- Body `text-small` `text-muted`
- Retry button primary
- `role="alert"`

### 11.4 Success (toast hoặc inline)

Toast (sonner) cho mutation success:
```tsx
toast.success('Đã phê duyệt', {
  description: 'Lượt chạy run_xyz đã được phê duyệt.',
});
```

Inline cho confirmation page (rare):
```tsx
<EmptyState
  illustration={<EmptyIllustration variant="success" />}
  title="Đã gửi"
  body="Yêu cầu của bạn đã được gửi để phê duyệt."
/>
```

---

## 12. Component Patterns

### 12.1 Card

**Standard card**:
```tsx
<div className="rounded-lg border border-line-soft bg-paper p-5 shadow-1">
  <h3 className="text-h3 mb-3 flex items-center gap-2">
    <Inbox size={18} strokeWidth={1.5} />
    Việc chờ xử lý
  </h3>
  ...
</div>
```

**Featured / hero card**:
```tsx
<div className="
  rounded-lg border border-line-soft p-5 shadow-1
  bg-gradient-to-br from-paper to-accent-soft/40
">
  ...
</div>
```

(Tailwind v4 `bg-gradient-to-br` + custom stops, hoặc inline `style={{ background: 'var(--gradient-hero-subtle)' }}`)

**Don't**: Card với `shadow-3` cho resting state. Chỉ `shadow-1`.

### 12.2 Table (`<DataTable>`)

```tsx
<DataTable
  columns={[...]}
  data={runs}
  sortable
  stickyHeader
/>
```

**Visual rules**:
- Header: `bg-paper-2`, `text-tiny` uppercase muted, sticky `top-0`
- Row: `text-body`, hover `bg-bg/50`, hover lift NO (table = dense, không lift)
- Zebra: optional, light `bg-paper-2/50` even rows
- Cell padding: `--s-2 --s-3`
- Row height: 40px default, 36px compact
- Border-bottom row: `--line-soft`
- Action cell (download, etc): `--s-1 --s-2` padding, ghost button

Replace native `<select>` filter row → shadcn `<Select>`.

### 12.3 Form

shadcn `<Form>` primitive (cần install Phase B). Pattern:

```tsx
<Form>
  <FormField name="reason_category" ...>
    <FormItem>
      <FormLabel>Lý do</FormLabel>
      <FormControl>
        <Select>...</Select>
      </FormControl>
      <FormDescription>Chọn lý do phê duyệt phù hợp.</FormDescription>
      <FormMessage />
    </FormItem>
  </FormField>
</Form>
```

Validation: react-hook-form (cần adopt — open decision D2). Tạm thời useState OK.

**Inline validation marker** (replaces toast-only):
- Field error: red border + `text-status-err` `text-small` below
- `<FormMessage>` shadcn handle.

### 12.4 Modal / Sheet / Popover

shadcn primitives. Visual:
- Modal: `shadow-3`, max-width 480px default
- Sheet: `shadow-3`, w-[420px] default for slide-over
- Popover: `shadow-2`, smaller

**KHÔNG override shadcn**. Nếu cần custom = wrap trong composite.

### 12.5 Sidebar (AppShell)

- Width: 260px desktop, 280px mobile overlay
- Section header `text-tiny` uppercase muted
- Nav item: 36px height, gap-3 icon-text, padding `--s-3`
- Active: `bg-brand-soft` + `text-brand` ink
- Hover: `bg-accent-soft` + `text-accent` ink (current pattern OK)

### 12.6 Topbar

- Height: 56px
- Search button (đã chuyển from input — OK)
- Action icons: 32×32 button với icon-md, hover `bg-bg`
- Tenant chip: pill border, expand dropdown popover
- User chip: pill, expand dropdown

---

## 13. Anti-patterns Matrix (canonical CẤM list)

| Anti-pattern | Severity | Auto-detect |
|---|---|---|
| Emoji trong JSX text/attribute | **P0** | `check-fe-tokens.mjs` Unicode range |
| Native `<select>` HTML tag | **P0** | `check-fe-tokens.mjs` JSXOpeningElement |
| Raw Tailwind palette `bg-{color}-N` | **P0** | ESLint (đã có) |
| `window.location.href` intra-app | **P0** | ESLint (đã có) |
| Hardcoded English JSX text | **P1** | `check-fe-tokens.mjs` heuristic |
| Inline `transition: <ms>ms` non-token | **P1** | `check-fe-tokens.mjs` |
| `as any` type cast | **P1** | ESLint `no-explicit-any` (Phase 1 add) |
| Multi-color icon library mixed | **P2** | manual review |
| Hex `#` literal trong component | **P2** | `check-fe-tokens.mjs` (đã có 1 phần) |
| Lottie / GIF illustration | **P3** | manual review |
| Glassmorphism (`backdrop-filter: blur` overdose) | **P2** | manual review |
| Pastel block status pill mới | **P2** | manual review (deprecate gradually) |
| Heading có emoji | **P0** (subset của ban emoji) | `check-fe-tokens.mjs` |
| Card có shadow > `--depth-2` cho resting | **P3** | manual review |
| Animation > 500ms | **P2** | `check-fe-tokens.mjs` regex |

---

## 14. Adoption Guide (migration v1 → v2)

### 14.1 Cho code mới

Mọi PR mới (post-Phase A) PHẢI tuân thủ:
- Geist Sans + scale tokens
- StatusBadge thay pastel pill
- DataTable cho table
- shadcn Select thay native
- Lucide-only iconography
- BrandAvatar cho domain
- EmptyIllustration cho empty state
- Foundation components từ `components/foundation/`

PR review checklist (gắn vào PR template):
- [ ] No emoji trong UI
- [ ] No native `<select>`
- [ ] No `as any`
- [ ] All form controls có `<Label htmlFor>` hoặc `aria-label`
- [ ] Empty/loading/error states dùng composite (EmptyState/LoadingSkeleton/ErrorState)
- [ ] Status dùng `<StatusBadge>` (không pastel pill mới)
- [ ] Animation/motion dùng token preset (không inline `transition: 300ms`)
- [ ] Icon size từ scale (icon-xs/sm/md/lg/xl/2xl/3xl)

### 14.2 Cho code cũ (gradual)

- Khi touch file → migrate emoji + native select + status badge của file đó luôn.
- Không bulk migrate riêng — đi cùng feature/bug fix.
- Track V Phase C ship 16 page V2 behind flag → dần dần default v2.

### 14.3 ESLint enforcement (Phase 1 Day 5 + Phase B)

- `no-explicit-any` error
- `no-restricted-syntax` thêm rule emoji + `<select>` tag + inline transition timing
- `jsx-a11y/label-has-associated-control` error
- `jsx-a11y/aria-props` error

### 14.4 check-fe-tokens.mjs extensions

```js
// Phase B add patterns:
// 1. Emoji JSXText: /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}]/gu
// 2. Native select: <select... not from shadcn
// 3. Hardcoded English: /[A-Z][a-z]+\s+[a-z]+/ in JSXText (heuristic, allowlist)
// 4. Inline transition: /transition[: ][^v]*\d+ms/ not using var(--t-*)
```

### 14.5 CI gate (Phase 3)

- `npm run check:fe` strict pass = mandatory PR merge requirement
- Visual regression strict snapshot diff ≤2% (Playwright)
- Bundle size baseline + alert nếu tăng >50KB gzipped không justify

### 14.6 Convention §13 update (Phase F)

`docs/conventions/frontend-architecture.md` §13 đổi từ:
> "Code phải match prototype HTML"

thành:
> "Code as visual source of truth. Visual reference tại `ui-design-language.md` + foundation components storybook (nếu setup) + Playwright visual baseline. HTML prototype deprecated 2026-05-22."

---

## 15. References

- ADR-0003: `docs/roadmap/decisions/0003-theming-contract.md`
- FE convention: `docs/conventions/frontend-architecture.md`
- UX system (component states): `docs/conventions/ux-design-system.md`
- Master plan: `docs/_review/ui-ux-refactor-2026-05-22/00-master-refactor-plan.md`
- Foundation source (Phase B output): `services/ui/src/components/foundation/`
- Token source: `services/ui/src/styles.css` + (deprecated) `docs/prototypes/shared/tokens.css`

---

*Drafted 2026-05-22 (Phase A, Track V Visual Refresh). Canonical từ ngày này. Audit-based reference: Linear, Vercel dashboard, Anthropic Console, Cursor, Raycast, Stripe (visual benchmark Q4-2025/Q1-2026). Revisit deadline 90 days (2026-08-22).*
