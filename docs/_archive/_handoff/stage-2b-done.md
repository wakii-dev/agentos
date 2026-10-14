# Stage 2B Done — Navigation / Information Architecture

## Files Created
| File | Lines |
|------|-------|
| `services/ui/src/components/composite/Breadcrumb.tsx` | 45 |
| `services/ui/src/pages-next/BuilderEntry.tsx` | 106 |
| `services/ui/src/__tests__/BuilderEntry.test.tsx` | 51 |

## Files Modified
| File | Change |
|------|--------|
| `services/ui/src/components/AppShell.tsx` | Added ADMIN nav array (4 items), conditional admin section rendering, changed Builder link `/templates` → `/builder`, added lucide imports (Users, Server, ShieldCheck, Building2) |
| `services/ui/src/App.tsx` | Added BuilderEntry lazy import + `/builder` route before `/builder/:templateId` |
| `services/ui/src/i18n/vi.json` | +22 keys (shell.nav.admin.*, builder.entry.*, common.breadcrumb.*) |
| `services/ui/src/i18n/en.json` | +22 keys (same namespaces) |
| `services/ui/src/pages-next/RunNew.tsx` | Added Breadcrumb import + rendering above PageHeader |
| `services/ui/src/pages-next/Builder.tsx` | Added Breadcrumb import + rendering, wrapped content in flex-col for layout |
| `services/ui/src/pages-next/AuditTimeline.tsx` | Added Breadcrumb import + conditional rendering (run-scoped vs standalone) |
| `services/ui/src/pages-next/admin/Users.tsx` | Added Breadcrumb import + rendering |
| `services/ui/src/pages-next/admin/Runners.tsx` | Added Breadcrumb import + rendering |
| `services/ui/src/pages-next/admin/Policies.tsx` | Added Breadcrumb import + rendering |
| `services/ui/src/pages-next/admin/Departments.tsx` | Added Breadcrumb import + rendering |

## i18n Keys Added (22 per locale)
- `shell.nav.admin` (group label)
- `shell.nav.admin.users`, `shell.nav.admin.runners`, `shell.nav.admin.policies`, `shell.nav.admin.departments`
- `builder.entry.title`, `builder.entry.subtitle`, `builder.entry.empty.title`, `builder.entry.empty.body`, `builder.entry.cta.new`
- `builder.entry.col.name`, `builder.entry.col.version`, `builder.entry.col.updated`, `builder.entry.col.owner`
- `common.breadcrumb.dashboard`, `common.breadcrumb.templates`, `common.breadcrumb.runs`, `common.breadcrumb.builder`, `common.breadcrumb.audit`, `common.breadcrumb.admin`

## Test Count
- Before: 131 tests (26 files)
- After: **133 tests (26 files)** (+2 tests in BuilderEntry.test.tsx)

## Build Output
- `npm run lint` — ✅ PASS (0 warnings)
- `npm run test:fe` — ✅ PASS (133 tests, 26 files)
- `npm run build` — ✅ PASS (built in 1.73s)

## Exit Gate Verification
- [x] Sidebar Builder link → `/builder` (ADVANCED array `to: '/builder'`)
- [x] `/builder` route resolves before `/builder/:templateId` (App.tsx line 68-69)
- [x] Admin section only renders for `platform.admin` role (conditional `user?.roles?.includes('platform.admin')`)
- [x] Breadcrumb imported by 8 pages: RunNew, Builder, BuilderEntry, AuditTimeline, admin/Users, admin/Runners, admin/Policies, admin/Departments
- [x] BuilderEntry page renders draft workflows only (filtered by `status === 'draft'`)
- [x] BuilderEntry "New draft" CTA links to `/templates` (preserves existing Clone flow)
- [x] All i18n keys in both vi.json and en.json
- [x] No `as any` introduced
- [x] All lucide-react icons (no emoji)
- [x] Semantic CSS tokens only (no hardcoded hex)

## Admin Role Check Logic
- Field: `api.user()?.roles` (string array)
- Check: `.includes('platform.admin')`
- Consistent with existing CommandPalette admin command gating

## Deviations
- None. All deliverables implemented as specified.
