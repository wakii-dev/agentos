# Stage 6 Done — Page Redesign Wave 2 (Runs + AuditTimeline + Sessions + Settings + RunNew)

> Generated 2026-05-22. Consolidates `stage-6a-done.md` + `stage-6b-done.md`.
> Resume from Stage 7.

## V2 pages now present (9 of 16 target)
1. Dashboard.v2.tsx (Stage 5)
2. Login.v2.tsx (Stage 5)
3. Templates.v2.tsx (Stage 5)
4. AgentCatalog.v2.tsx (Stage 5)
5. **Runs.v2.tsx** (Stage 6, 320 LOC)
6. **AuditTimeline.v2.tsx** (Stage 6, 383 LOC)
7. **Sessions.v2.tsx** (Stage 6)
8. **Settings.v2.tsx** (Stage 6)
9. **RunNew.v2.tsx** (Stage 6)

## Files modified
- 5 wrapper files (`Runs.tsx`, `AuditTimeline.tsx`, `Sessions.tsx`, `Settings.tsx`, `RunNew.tsx`)
- `services/ui/src/components/composite/FileDrop.tsx` — hardcoded 'Drop files here or click to browse' → `filedrop.placeholder` i18n
- `services/ui/src/__tests__/FileDrop.test.tsx` — wrapped with IntlProvider
- `services/ui/src/__tests__/RunNew.next.test.tsx` — mocks VISUAL_V2=false
- `services/ui/src/i18n/vi.json` + `en.json` — +50 keys (24 from 6A: runs.v2.*, audit.v2.*; +26 from 6B: sessions.v2.*, settings.v2.*, runNew.v2.*, filedrop.*)

## Foundation components consumed (6A + 6B)

| Page | Foundation |
|---|---|
| Runs | DataTable, StatusBadge, TimestampRelative, Toolbar, EmptyIllustration, LiveDot |
| AuditTimeline | StatusBadge, TimestampRelative, Toolbar, EmptyIllustration |
| Sessions | BrandAvatar, StatusBadge, motion (stagger), composite/ConfirmDialog |
| Settings | StatusBadge (where applicable), motion presets |
| RunNew | StatusBadge, FileDrop, Wizard composite, motion |

## Visual changes summary

### Runs V2
- Toolbar foundation for filters
- Native `<select>` → shadcn `<Select>`
- DataTable with sticky header + StatusBadge + TimestampRelative
- LiveDot pulse next to header (SSE)
- "📥 Xuất CSV" → lucide `<Download size={14} />`
- EmptyIllustration variant="search"

### AuditTimeline V2
- Timeline visual preserved (dot + line + event card) with V2 styling
- Event-type icon column (CheckCircle2 / AlertCircle / XCircle / Info)
- Filter native `<select>` → shadcn `<Select>`
- TimestampRelative for event times
- StatusBadge for severity
- EmptyIllustration

### Sessions V2
- Tile grid → cleaner card layout
- Emoji icons (🏛, 📊, 🧾, 🔐) → BrandAvatar with system domain
- StatusBadge for session expiry
- BrowserView render flow PRESERVED
- `window.confirm()` revoke → ConfirmDialog (variant="destructive")
- Motion stagger on grid

### Settings V2
- Debug line "Current theme: ..." REMOVED from V1 too (M-P2-16)
- Density radio + reduce-motion checkbox → segmented buttons / styled cards
- usePrefs() context (Stage 4) used
- "📊 Telemetry" → lucide `<Activity size={18} />` icon

### RunNew V2
- Native `<select>` → shadcn `<Select>` (source system)
- "✓ Đã tải" → lucide `<Check />` icon + text
- StatusBadge for session status
- FileDrop hardcoded text → i18n
- Wizard composite for 4-step polish
- Breadcrumb (Stage 2) preserved

## Behavior parity check

- Runs: filter logic + SSE invalidation + CSV export unchanged
- AuditTimeline: pagination + filter + event drilldown unchanged
- Sessions: BrowserView WS streaming preserved verbatim; revoke flow now uses ConfirmDialog (UX upgrade, not behavior change)
- Settings: density + reduce-motion + locale + telemetry preferences unchanged
- RunNew: 4-step wizard logic + file upload + dry-run preview unchanged

## Exit gate verification

- [x] 5 V2 pages render (V2 + V1 fallback both work)
- [x] `grep '<select [a-z]' src/pages-next/{Runs,AuditTimeline,Sessions,Settings,RunNew}{,.v2}.tsx` → 0 matches
- [x] `grep window.confirm Sessions.v2.tsx` → 0
- [x] `grep 'Current theme' Settings{,.v2}.tsx` → 0 (removed from V1 too)
- [x] No emoji in 5 V2 files
- [x] `npm run lint` → 0 errors, 5 unchanged no-console warnings
- [x] `npm run test:fe` → **134/134 PASS** (test files updated for V1/V2 compatibility via VISUAL_V2 mock)
- [x] `npm run build` → PASS
- [N/A] Screenshot capture deferred — Stage 9 visual-regression rebake will handle

## Outstanding
None blocking. Stage 7 (Wave 3: RunDetail + Approvals + Builder) unblocked.
