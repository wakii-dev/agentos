# Stage 6B Done — Page Redesign Wave 2 (Sessions + Settings + RunNew)

> Generated 2026-05-22. Sub-agent 6B output.

## V2 Wrapper Pattern

Same as Stage 5: original `.tsx` becomes thin wrapper delegating to V1/V2 based on `VISUAL_V2` flag. V1 logic moved into named `*V1()` function to avoid hooks-before-conditional lint errors.

## Files Created

- `services/ui/src/pages-next/Sessions.v2.tsx` (272 LOC)
- `services/ui/src/pages-next/Settings.v2.tsx` (272 LOC)
- `services/ui/src/pages-next/RunNew.v2.tsx` (305 LOC)

## Files Modified

- `services/ui/src/pages-next/Sessions.tsx` — wrapper delegates to V1/V2
- `services/ui/src/pages-next/Settings.tsx` — wrapper + **removed debug 'Current theme' line (M-P2-16)**
- `services/ui/src/pages-next/RunNew.tsx` — wrapper delegates to V1/V2
- `services/ui/src/components/composite/FileDrop.tsx` — hardcoded English → i18n (`filedrop.placeholder`)
- `services/ui/src/__tests__/FileDrop.test.tsx` — wrapped with IntlProvider
- `services/ui/src/__tests__/RunNew.next.test.tsx` — mocked `VISUAL_V2=false` for V1 test
- `services/ui/src/i18n/vi.json` — +26 keys
- `services/ui/src/i18n/en.json` — +26 keys

## Foundation Components Consumed

| Page | Foundation used |
|---|---|
| Sessions.v2 | BrandAvatar, StatusBadge, motion (fadeInUp, stagger) |
| Settings.v2 | (none — uses ShellCard + shadcn Select) |
| RunNew.v2 | StatusBadge |

## Composites Consumed

| Page | Composite used |
|---|---|
| Sessions.v2 | ConfirmDialog, EmptyState, PageHeader |
| Settings.v2 | PageHeader |
| RunNew.v2 | FileDrop, Wizard, MappingMatcher, DatePicker, PageHeader, Breadcrumb |

## i18n Keys Added (page-namespaced to avoid 6A conflicts)

### vi.json + en.json (+26 keys)
- `filedrop.placeholder` — FileDrop composite
- `sessions.v2.*` (7 keys) — Sessions V2 specific
- `settings.v2.*` (7 keys) — Settings V2 section titles (emoji-free)
- `runNew.v2.*` (8 keys) — RunNew V2 specific

## Key Changes Summary

### Sessions.v2.tsx
- Emoji icons (🏛📊🧾🔐) → `<BrandAvatar domain={sys.domain} />`
- Pastel status pills → `<StatusBadge status={...} label={...} />`
- `window.confirm()` → `<ConfirmDialog>` with `revokeTarget` state pattern
- Native `<select>` in NewSessionSheet → shadcn `<Select>`
- EmptyState icon: emoji → lucide `<ShieldCheck>`
- Motion: stagger + fadeInUp on session list

### Settings.v2.tsx
- Debug line 'Current theme: ... Locale: ...' → **DELETED from V1 too** (M-P2-16)
- Emoji section titles (🌐🎨🔔🔐👤📊) → lucide icons (Globe, Palette, Bell, Shield, User, Activity)
- Native `<select>` (local `Select` component) → shadcn `<Select>`
- Density radio → segmented button group (visual upgrade)
- Security badge emoji (✓) → plain text

### RunNew.v2.tsx
- Native `<select>` for enum inputs → shadcn `<Select>`
- `✓ Đã tải` → lucide `<Check />` + i18n text
- Hardcoded Vietnamese strings → i18n keys
- 'Phân tích lại' button → i18n key `runNew.v2.reanalyze`
- Session status text (✓/✗ emoji) → `<StatusBadge>`
- Live mode toggle text (✓ emoji) → plain i18n

### FileDrop.tsx (composite)
- Hardcoded 'Drop files here or click to browse' → `intl.formatMessage({ id: 'filedrop.placeholder' })`
- Added `useIntl()` hook
- Upload icon strokeWidth set to 1.5 per design language

## ConfirmDialog Wiring (Sessions.v2)

```tsx
const [revokeTarget, setRevokeTarget] = useState<SessionRow | null>(null);
// In tile click: setRevokeTarget(session)
<ConfirmDialog
  open={!!revokeTarget}
  onOpenChange={(o) => { if (!o) setRevokeTarget(null); }}
  title={intl.formatMessage({ id: 'sessions.v2.revokeDialog.title' })}
  description={intl.formatMessage({ id: 'sessions.revokeConfirm' })}
  variant="destructive"
  onConfirm={() => revokeMutation.mutate(revokeTarget!.session_id ?? revokeTarget!.key ?? '')}
/>
```

## Exit Gate Verification

- [x] `grep -rn 'window.confirm' Sessions.v2.tsx` → 0 matches
- [x] `grep -rn 'Current theme' Settings.v2.tsx Settings.tsx` → 0 matches
- [x] `grep -E '<select [a-z]' {Sessions,Settings,RunNew}.v2.tsx` → 0 matches
- [x] `grep -E '🏛|📊|🧾|🔐|✓' {Sessions,Settings,RunNew}.v2.tsx` → 0 matches
- [x] `npm run lint` → 0 errors (5 pre-existing no-console warnings)
- [x] `npm run test:fe` → 134/134 PASS
- [x] `npm run build` → PASS
- [x] TypeScript: 0 new errors in V2 files

## BrowserView Preservation

BrowserView component path and behavior is 100% preserved in Sessions.v2.tsx. Same Sheet + SheetContent + BrowserView render with identical props (sessionId, token, targetUrl, onCaptured).

## Deviations

- None. All deliverables implemented as specified.
