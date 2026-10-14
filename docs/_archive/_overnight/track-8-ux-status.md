# Track 8 — UX Foundation Status

## Unit 1 — Version Verification (Context7) ✅
- **shadcn**: v4.7.0 CLI (`npx shadcn@latest init -t vite`) — verified via Context7 /shadcn-ui/ui
- **Tailwind CSS**: 4.3.0 installed (CSS-first @theme, @tailwindcss/vite plugin)
- **React**: 19.2.6 installed
- **Vite**: 6.4.2 installed

## Unit 2 — Bootstrap ✅
- Manually updated package.json (shadcn init conflicts with existing project)
- Installed: react@19.2.6, react-dom@19.2.6, tailwindcss@4.3.0, @tailwindcss/vite@4.3.0, vite@6.4.2
- Added: @tanstack/react-query, react-intl, @microsoft/fetch-event-source, @dnd-kit/core, @dnd-kit/sortable, lucide-react
- Added: clsx, tailwind-merge, class-variance-authority (shadcn deps)
- TypeScript: 5.8.x, tsconfig.json created

## Unit 3 — Tailwind 4 CSS @theme ✅
- Replaced styles.css with CSS-first @theme inline block
- Ported all tokens from docs/prototypes/shared/tokens.css
- Multi-tenant theming via [data-tenant="frt"|"fptshop"|"longchau"]
- Light + dark mode tokens
- Converted vite.config.js → vite.config.ts with @tailwindcss/vite plugin
- shadcn added sidebar CSS variables automatically

## Unit 4 — Core Providers + Libs ✅
- src/lib/featureFlags.ts — AGENTOPS_UI_NEXT env flag
- src/lib/tenant.tsx — TenantProvider (JWT claim / query param / default 'frt')
- src/lib/i18n.tsx — react-intl IntlProvider with vi/en catalogues
- src/lib/queryClient.ts — TanStack Query 5 QueryClient
- src/lib/sse.ts — @microsoft/fetch-event-source wrapper
- src/lib/utils.ts — cn() utility (clsx + tailwind-merge)
- src/i18n/vi.json + en.json — 30 keys each

## Unit 5 — shadcn Components ✅
- 14 components installed: badge, button, card, command, dialog, input, label, separator, sheet, sidebar, skeleton, sonner, tabs, tooltip
- components.json configured for @/ alias
- All deps installed

## Unit 6 — Composite Components ✅
- MappingMatcher.tsx — dnd-kit 2-column drag matcher with AI suggestion badges
- ApprovalCard.tsx — status pill + summary + decision form
- ProgressTimeline.tsx — vertical step timeline with status icons
- FileDrop.tsx — drag/drop file input wrapper

## Unit 7 — Page Migration ✅
- pages-next/Templates.tsx — department gallery with Card + Badge, TanStack Query
- pages-next/Dashboard.tsx — Inbox + Recent runs + Quick actions (skeleton)
- pages-next/RunDetail.tsx — ProgressTimeline + Artifacts + ApprovalCard + SSE
- App.jsx updated with AGENTOPS_UI_NEXT feature flag routing
- Legacy pages preserved in src/pages/ (parallel)

## Unit 8 — Build Verification ✅
- `npm run build` → 0 errors, 737ms
- Output: 335.94 kB JS (103.59 kB gzip), 38.72 kB CSS (7.62 kB gzip)

## Unit 8 — Git Commit ✅
- Commit: `9a279cc` — feat(track-8-ux): shadcn components + composites + page migration
- 21 files changed, 2056 insertions

## Unit 9 — Remaining TODOs
- [ ] Update docs/plans/sprint-13-ux-foundation-plan.html with implementation status section
- [ ] Wire SSE endpoint for RunDetail (currently connects to /api/runs/:id/events — backend TBD)
- [ ] Dashboard inbox section (currently skeleton — needs notification API)
- [ ] E2E test with VITE_AGENTOPS_UI_NEXT=true to verify routing

## Installed Versions (actual)
| Package | Version |
|---------|---------|
| react | 19.2.6 |
| react-dom | 19.2.6 |
| tailwindcss | 4.3.0 |
| @tailwindcss/vite | 4.3.0 |
| vite | 6.4.2 |
| typescript | 5.8.3 |
| shadcn CLI | 4.7.0 |
| @tanstack/react-query | 5.x |
| react-intl | 7.x |
| lucide-react | 0.511.x |
| @dnd-kit/core | 6.x |
| @dnd-kit/sortable | 10.x |
