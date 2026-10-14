# Stage 4 Done — Builder Mobile-Responsive Redesign

## Files Modified
- `services/ui/src/pages-next/Builder.tsx` — Rewritten (removed DesktopRequiredOverlay, added Sheet drawers for mobile)
- `services/ui/src/components/builder/BuilderCanvas.tsx` — Added touch props, MiniMap hidden on mobile, extracted InspectorContent, added onNodeTapMobile/hideInspector props
- `services/ui/src/i18n/en.json` — Removed `builder.desktop.*`, added `builder.mobile.*`
- `services/ui/src/i18n/vi.json` — Removed `builder.desktop.*`, added `builder.mobile.*`
- `services/ui/src/__tests__/stage6-pwa-tenant.test.tsx` — Rewritten D3.6 describe block → Stage 4 tests
- `docs/design/visual-parity-100.html` — Appended Stage 4 section

## New Components Created
- `BuilderCanvas.InspectorContent` — Extracted static sub-component (renders inspector body, used inline on desktop and in Sheet on mobile)

## Existing Components Reused
- `useIsMobile()` hook at `src/hooks/use-mobile.tsx` (already existed, breakpoint 768px)
- `<Sheet>` from `@/components/ui/sheet` (shadcn, side="bottom" for mobile drawers)

## i18n Keys
### Added
- `builder.mobile.palette.open` — "Add step" / "Thêm bước"
- `builder.mobile.palette.title` — "Agent palette" / "Thư viện agent"
- `builder.mobile.inspector.title` — "Step properties" / "Thuộc tính bước"

### Removed
- `builder.desktop.title`
- `builder.desktop.body`

## Test Changes
- `stage6-pwa-tenant.test.tsx`: Describe block renamed from "Stage 6 D3.6 — Builder Desktop-required overlay" to "Stage 4 — Builder mobile-responsive (no overlay)"
- 4 tests: no overlay rendered, canvas always visible (no hidden gate), desktop sidebar uses `hidden md:flex`, canvas renders without old overlay

## Verification Results
- `vitest run`: **193/193 pass** (30 test files)
- `npm run check:fe`: **0 new violations** (10 pre-existing in TeamCreation.tsx + Diagnostic.tsx)
- TypeScript (`tsc --noEmit`): 0 errors in changed files (1 pre-existing in RunNew.tsx)

## Context7 Verifications
| Library | Version | Key APIs Confirmed |
|---------|---------|-------------------|
| @xyflow/react | v12.10.x | `panOnDrag` accepts array of mouse buttons `[0, 2]`; `zoomOnPinch`, `zoomOnScroll` boolean props |
| @playwright/test | v1.51+ | `hasTouch: true` in browser context; `page.touchscreen.tap(x, y)`; `locator.tap()` |
| @radix-ui/react-dialog (Sheet) | existing | `side="bottom"` variant supported in shadcn Sheet |

## ReactFlow Touch Settings Applied
```tsx
panOnDrag={[0, 2]}   // left mouse button + right-click (2-finger on trackpad)
panOnScroll={false}
zoomOnPinch           // pinch-to-zoom enabled
zoomOnScroll          // scroll-to-zoom enabled
```
MiniMap: `className="hidden md:block"` — hidden on mobile.

## Mobile Layout Summary
- **<768px**: Canvas full-screen, palette via bottom Sheet (opened by "+" button in header), inspector via bottom Sheet (auto-opens on node tap)
- **≥768px**: 3-panel layout unchanged (sidebar palette + canvas + inline inspector)

## Deferrals
- Playwright E2E touch test: No `comprehensive-mobile` project found in playwright.config.ts. Touch interaction testing deferred to when E2E mobile project is configured. [DEFERRED-FE]
- Toolbar collapse (secondary actions in dropdown on mobile): Toolbar already uses `flex-wrap` which handles narrow viewports. Full dropdown collapse deferred as P3 enhancement. [DEFERRED-FE]
