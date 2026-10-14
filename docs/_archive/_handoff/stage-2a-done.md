# Stage 2A Done — Type-safety / Auth Engineer

## Files Created/Modified

| File | Action | Lines |
|------|--------|-------|
| `services/ui/src/components/ui/sonner.tsx` | Modified | 42 (import + theme prop fix) |
| `services/ui/src/components/AdminGuard.tsx` | Created | 18 |
| `services/ui/src/__tests__/AdminGuard.test.tsx` | Created | 61 |
| `services/ui/src/components/BrowserView.tsx` | Created (replaces .jsx) | 206 |
| `services/ui/src/components/BrowserView.jsx` | Deleted | — |
| `services/ui/src/pages-next/Sessions.tsx` | Modified | 1 line (import path fix) |
| `services/ui/src/App.tsx` | Modified | AdminGuard import + 4 route wraps |
| `services/ui/tsconfig.json` | Modified | `allowJs: false`, comment removed |
| `services/ui/src/i18n/vi.json` | Modified | +1 key (`admin.guard.denied`) |
| `services/ui/src/i18n/en.json` | Modified | +1 key (`admin.guard.denied`) |
| `services/ui/package.json` | Modified | `next-themes` removed |

## Test Count

- Before: 128 tests (25 files)
- After: **131 tests** (25 files) — +3 from AdminGuard.test.tsx

## Build Output

- `npm run lint` — PASS (0 warnings)
- `npm run test:fe` — PASS (131 tests, 25 files)
- `npm run build` — PASS (no tsc errors)

## Exit Gate Verification

- [x] `grep -r "from 'next-themes'" services/ui/src` → 0 matches
- [x] `grep next-themes services/ui/package.json` → 0 matches
- [x] `find services/ui/src -name "*.jsx"` → 0 matches
- [x] `cat services/ui/tsconfig.json | grep allowJs` → `"allowJs": false`

## Admin Role Check Logic

- `api.user()` returns `User | null` (from localStorage)
- `User.roles?: string[]`
- Admin check: `user?.roles?.includes('platform.admin')` — matches `hooks/useBuilderRBAC.ts:26`

## BrowserView WebSocket Message Types

Outgoing (FE → BE):
- `mousemove` — `{ x, y }`
- `click` — `{ x, y }`
- `scroll` — `{ x, y, deltaX, deltaY }`
- `keydown` — `{ key }`
- `type` — `{ text }`
- `capture` — (no payload)

Incoming (BE → FE):
- `captured` — triggers `onCaptured` callback
- `error` — `{ message?: string }`
- Binary (ArrayBuffer) — JPEG frame data

## Deviations

- BrowserView Vietnamese strings preserved as-is (i18n migration is separate task per constraints).
- Replaced `↻` and `✓` characters with lucide-react `<RotateCw>` and `<Check>` icons per design language doc § 6.
- Added `display: inline-flex` + `alignItems: center` + `gap` to buttons to properly align icons with text.
