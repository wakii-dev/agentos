# Stage 4A Done — Composite & State Engineer

## Files Modified

| File | Changes |
|------|---------|
| `services/ui/src/components/composite/ErrorState.tsx` | Replaced `⚠️` emoji with `<AlertCircle>` from lucide-react |
| `services/ui/src/pages-next/Templates.tsx` | Added `refetch` to useQuery destructuring, imported `ErrorState`, replaced inline error div |
| `services/ui/src/pages-next/AuditTimeline.tsx` | Added `refetch` to useQuery destructuring, imported `ErrorState`, replaced inline error div |
| `services/ui/src/pages-next/RunDetail.tsx` | Imported `ErrorState` + `Link`, replaced inline error div with `<ErrorState>`, replaced `<a href>` with `<Link to>` for audit link |
| `services/ui/src/components/composite/SwipeableApprovalCard.tsx` | Fixed `transition: 'transform 0.2s'` → `'transform var(--t-base)'`; replaced `✓`/`✗` emojis with lucide `<Check>`/`<X>` icons |
| `services/ui/src/lib/prefs.tsx` | Full rewrite: reactive context with `density`, `reduceMotion`, `setDensity`, `setReduceMotion`; persists to localStorage + syncs DOM attributes via useEffect |
| `services/ui/src/pages-next/Settings.tsx` | Imported `usePrefs`, replaced local density/reduceMotion state + direct DOM manipulation with context-based `setDensity`/`setReduceMotion` |
| `services/ui/src/App.tsx` | Imported `useIntl`, extracted `SuspenseFallback` component using `intl.formatMessage({ id: 'common.loading' })` instead of hardcoded "Loading..." |

## New i18n Keys Added

None — all keys already existed:
- `common.loading` (vi: "Đang tải...", en: "Loading...")
- `common.error.title` (already in both locales)
- `common.retry` (already in both locales)

## PrefsProvider Context Shape

```typescript
type Density = 'compact' | 'normal' | 'loose';

interface PrefsCtx {
  density: Density;
  reduceMotion: boolean;
  setDensity: (d: Density) => void;
  setReduceMotion: (b: boolean) => void;
}
```

Exported: `PrefsProvider` (component) + `usePrefs()` (hook).

## Exit Gate Confirmation

- ✅ `grep -rE 'rounded-md bg-status-err-bg' services/ui/src/pages-next/` → 0 matches
- ✅ `grep -E '<a href={' RunDetail.tsx | grep -v downloadUrl` → 0 matches
- ✅ `grep -rE "transition: ['\"]?[0-9]+\.?[0-9]*s" services/ui/src/` → 0 matches
- ✅ `grep -i 'loading\.\.\.' services/ui/src/App.tsx` → 0 matches
- ✅ PrefsProvider: context + setDensity + setReduceMotion exported
- ✅ `grep '⚠️' ErrorState.tsx` → 0 matches
- ✅ `npm run lint` → 0 errors (6 pre-existing warnings, within threshold)
- ✅ `npm run test:fe` → 133 tests passed
- ✅ `npm run build` → success
