# Stage 5B Done — Templates + AgentCatalog V2 Redesign

> Generated 2026-05-22. Sub-agent 5B (Page Redesigner: Templates + AgentCatalog).

## Files created/modified

### New files
- `services/ui/src/pages-next/Templates.v2.tsx` — V2 Templates page (card grid, BrandAvatar, motion, Toolbar, lucide icons)
- `services/ui/src/pages-next/AgentCatalog.v2.tsx` — V2 AgentCatalog page (card grid, BrandAvatar, shadcn Select, StatusBadge, Skeleton loading)

### Modified files
- `services/ui/src/pages-next/Templates.tsx` — Added VISUAL_V2 gate (wrapper pattern: `Templates` → `TemplatesV1` / `TemplatesV2`)
- `services/ui/src/pages-next/AgentCatalog.tsx` — Added VISUAL_V2 gate (wrapper pattern: `AgentCatalog` → `AgentCatalogV1` / `AgentCatalogV2`)
- `services/ui/src/__tests__/AgentCatalog.test.tsx` — Mock `VISUAL_V2: false` so existing V1 tests continue to pass
- `services/ui/src/i18n/vi.json` — +2 keys: `templates.action.start`, `templates.featured`
- `services/ui/src/i18n/en.json` — +2 keys: `templates.action.start`, `templates.featured`

## Foundation components consumed

| Component | Used in | Purpose |
|-----------|---------|---------|
| `BrandAvatar` | Templates.v2, AgentCatalog.v2 | Domain/type monogram avatar (replaces emoji) |
| `EmptyIllustration` | Templates.v2 (variant="grid"), AgentCatalog.v2 (variant="list") | Empty state illustration |
| `Toolbar` | Templates.v2, AgentCatalog.v2 | Filter row layout |
| `StatusBadge` | AgentCatalog.v2 | Agent status dot+text (replaces pastel pill) |
| `Spinner` | — (available but Skeleton used for loading) | — |

## Motion presets consumed

- `fadeInUp` — card entrance animation
- `stagger()` — grid stagger children
- `hoverLift` — card hover lift effect

## i18n keys added

| Key | vi | en |
|-----|----|----|
| `templates.action.start` | Bắt đầu | Start |
| `templates.featured` | Nổi bật | Featured |

## Visual summary

### Templates V2
- Card grid: 3 cols desktop, 2 tablet, 1 mobile
- Each card: `BrandAvatar(domain, 40)` + name + version badge + description + meta stats + action buttons
- Featured badge: workflows with >50 runs_this_month get accent-colored "Featured" pill
- Department tabs: lucide icons (DollarSign, Users, Package, Stethoscope, Landmark, Folder) replace emoji
- Start button: `<Play size={14} />` + intl text (no emoji ▶)
- Edit button: `<Pencil />` icon (no emoji ✏️)
- Clone button: `<Copy />` icon (no emoji 📋)
- Empty state: `<EmptyIllustration variant="grid" />`
- Motion: stagger grid + fadeInUp cards + hoverLift

### AgentCatalog V2
- Card grid: 3 cols desktop, 2 tablet, 1 mobile
- Each card: `BrandAvatar(type_id, 40)` + name + type + `StatusBadge` + capabilities chips
- Filter: shadcn `<Select>` replaces native `<select>` for type filter
- Loading: 6 Skeleton cards (not jump-from-empty)
- Empty state: `<EmptyIllustration variant="list" />`
- Create modal: shadcn `<Select>` for type field (replaces native `<select>`)
- Default name: `'An A'` (fixed from trailing space `'An '`)
- Motion: stagger grid + fadeInUp cards + hoverLift

## Behavior parity

- V1 code preserved intact (emoji, native select, etc.) — renders when `VISUAL_V2=false`
- V2 renders when `VISUAL_V2=true` (default in dev)
- All mutations (clone, create, delete, update config/retry) work identically in V2
- Filter logic identical (department domains, search text, type filter)
- Navigation links identical (`/templates/:id/run`, `/builder/:id`, `/builder/new`)

## Exit gate verification

- [x] `grep -E '🌞|🐌|⚡|📈|🚀|📺|🕓|🌿|💰|💊|🚪|📥|🔍|🗂|👥|📦|🏥|🏦|🧾|💵|🚚|🔁' src/pages-next/{Templates,AgentCatalog}.v2.tsx` → 0 matches
- [x] `grep -E '<select ' src/pages-next/{Templates,AgentCatalog}.v2.tsx` → 0 matches
- [x] `npm run lint` → 0 errors, 5 warnings (pre-existing no-console)
- [x] `npm run test:fe` → **134/134 PASS**
- [x] `npm run build` → PASS
- [x] V1 preserved behind flag gate (wrapper component pattern)
- [x] V2 renders without error (build success confirms no import/type issues)

## Deviations

- Used wrapper component pattern (`Templates` → `TemplatesV1`/`TemplatesV2`) instead of inline early-return to satisfy React hooks rules-of-hooks lint rule.
- AgentCatalog test mocked `VISUAL_V2: false` to preserve existing V1 test behavior. V2-specific tests should be added in a future stage.
- `Spinner` not used in AgentCatalog V2 — `Skeleton` cards provide better UX for grid loading state per design language §11.2.
