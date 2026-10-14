# Track 10 — PWA + Admin Scaffolds Status

## UNIT 1 — Version Verification ✅

| Package | Latest (npm) | Installed |
|---------|-------------|-----------|
| vite-plugin-pwa | 1.3.0 | 1.3.0 |
| idb-keyval | 6.2.2 | 6.2.2 |
| @use-gesture/react | 10.3.1 | 10.3.1 |
| @tanstack/query-async-storage-persister | 5.100.10 | 5.100.10 |
| @tanstack/react-query-persist-client | 5.100.10 | 5.100.10 |

## UNIT 2 — Install + VitePWA Config ✅

- `npm install` → 272 packages added
- `vite.config.ts` updated with VitePWA plugin (registerType: autoUpdate, manifest with AgentOps name)
- Placeholder icons: `public/icons/icon-192.svg`, `public/icons/icon-512.svg`

## UNIT 3 — offline-inbox.ts ✅

- `src/lib/offline-inbox.ts` created
- Exports: `loadInbox()`, `saveInbox()`, `appendDecision()`, `clearInbox()`
- Exports: `asyncStoragePersister` (createAsyncStoragePersister backed by idb-keyval)
- Exports: `queryClientPersisted` (QueryClient with 24h gcTime)
- Conflict resolution: console.warn("TBD: Sprint 15") + optimistic return

## UNIT 4 — Admin Page Stubs ✅

| File | Content |
|------|---------|
| `src/pages-next/admin/Users.tsx` | RBAC matrix table, hardcoded sample data, Edit button → toast |
| `src/pages-next/admin/Runners.tsx` | Card grid with status badges, Open Grafana button → toast |
| `src/pages-next/admin/Policies.tsx` | Form skeleton with disabled inputs + Skeleton component |
| `src/pages-next/admin/Departments.tsx` | Tabs wizard (Info/Users/Policies), Create button → toast |

All pages use shadcn components from Track 8. All marked `[TBD: Sprint 15]` badge.

## UNIT 5 — Admin Routes ✅

- `/admin/users` → Users
- `/admin/runners` → Runners
- `/admin/policies` → Policies
- `/admin/departments` → Departments
- All behind `AGENTOPS_UI_NEXT` flag, lazy-loaded, wrapped in `<Protected>`

## UNIT 6 — SDD Updated ✅

- `docs/design/sprint-15-accessibility-and-mobile-sdd.html` — added Track 10 Implementation Notes section

## VERIFICATION ✅

- `npm run build` → 0 errors, 802ms
- PWA v1.3.0 generateSW mode, 9 precache entries
- `dist/sw.js` ✅
- `dist/manifest.webmanifest` ✅
- `dist/registerSW.js` ✅
- `src/pages-next/admin/` → 4 files (Users, Runners, Policies, Departments) ✅

## STATUS: ✅ SUCCESS

PWA config + offline-inbox.ts + 4 admin stubs + SDD updated + build green.
