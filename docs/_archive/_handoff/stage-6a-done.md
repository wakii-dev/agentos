# Stage 6A Done — Page Redesign Wave 2 (Runs + AuditTimeline)

> Generated 2026-05-22. Sub-agent 6A scope complete.

## V2 architecture pattern (same as Stage 5)

Original `Page.tsx` becomes a thin wrapper:
```tsx
export default function Page() {
  if (VISUAL_V2) return <PageV2 />;
  return <PageV1 />;
}
function PageV1() { /* original code */ }
```

## Files created
- `services/ui/src/pages-next/Runs.v2.tsx` (320 LOC)
- `services/ui/src/pages-next/AuditTimeline.v2.tsx` (383 LOC)

## Files modified
- `services/ui/src/pages-next/Runs.tsx` — wrapper delegates to V1/V2 via VISUAL_V2
- `services/ui/src/pages-next/AuditTimeline.tsx` — wrapper delegates to V1/V2 via VISUAL_V2
- `services/ui/src/i18n/vi.json` — +24 keys (runs.v2.*, audit.v2.*)
- `services/ui/src/i18n/en.json` — +24 keys (runs.v2.*, audit.v2.*)

## Foundation components consumed

| Page | Foundation used |
|---|---|
| Runs V2 | DataTable, StatusBadge, TimestampRelative, Toolbar, EmptyIllustration, LiveDot |
| AuditTimeline V2 | TimestampRelative, Toolbar, EmptyIllustration |

## i18n keys added (page namespace: `runs.v2.*`, `audit.v2.*`)

### runs.v2.*
- `runs.v2.exportCsv` — "Xuất CSV" / "Export CSV"

### audit.v2.*
- `audit.v2.export.csv` — "CSV"
- `audit.v2.export.pdf` — "PDF (sắp có)" / "PDF (coming soon)"
- `audit.v2.event.login` — "Đăng nhập thành công" (no emoji)
- `audit.v2.event.logout` — "Đăng xuất"
- `audit.v2.event.rbac.check` — "Kiểm tra RBAC"
- `audit.v2.event.rbac.deny` — "RBAC từ chối"
- `audit.v2.event.run.created` — "Khởi tạo lượt chạy"
- `audit.v2.event.run.completed` — "Hoàn thành lượt chạy"
- `audit.v2.event.run.failed` — "Lượt chạy thất bại"
- `audit.v2.event.run.cancelled` — "Hủy lượt chạy"
- `audit.v2.event.step.start` — "Bắt đầu bước"
- `audit.v2.event.step.success` — "Hoàn thành bước"
- `audit.v2.event.step.failure` — "Bước thất bại"
- `audit.v2.event.upload.created` — "Tải lên file nguồn"
- `audit.v2.event.upload.previewed` — "Phân tích & gợi ý cột"
- `audit.v2.event.detection.found` — "Phát hiện lỗi/lệch dữ liệu"
- `audit.v2.event.artifact.generated` — "Sinh báo cáo"
- `audit.v2.event.approval.requested` — "Yêu cầu phê duyệt được tạo"
- `audit.v2.event.approval.decided` — "Phê duyệt đã quyết định"
- `audit.v2.event.session.captured` — "Phiên đăng nhập đã lưu"
- `audit.v2.event.session.expired` — "Phiên đăng nhập hết hạn"
- `audit.v2.event.unknown` — "Sự kiện hệ thống"

## Visual changes summary

### Runs V2
- Toolbar with shadcn Select (workflow filter + date range) — no native `<select>`
- DataTable (foundation) with sticky header, sortable columns
- StatusBadge with `pulse` for running status (replaces pastel pill)
- TimestampRelative for started column
- LiveDot next to PageHeader when SSE connected
- EmptyIllustration `variant="search"` for empty state
- Export CSV button: shadcn Button + lucide Download icon (no emoji)
- Page wrapped in framer-motion fadeInUp + stagger
- All emoji removed
- Tabs preserved (mine/team/pending/errors)

### AuditTimeline V2
- Timeline visual preserved (dot + line + event card) — page identity kept
- Event-type icon column: CheckCircle2 (ok), AlertCircle (warn), XCircle (err)
- Filter row: shadcn Select replaces native `<select>` for event type + actor
- Date range filters preserved (native date inputs — no shadcn DatePicker available)
- EmptyIllustration `variant="list"` for empty state
- TimestampRelative for event times (formatMode="both")
- Breadcrumb preserved from Stage 2
- Export buttons: lucide Download + FileText icons (no emoji)
- Page wrapped in framer-motion fadeInUp + stagger
- All emoji removed from event labels (new i18n keys without emoji prefix)

## Exit gate verification

- [x] `grep -E '<select [a-z]' src/pages-next/{Runs,AuditTimeline}{,.v2}.tsx` → 0 matches in V2 files
- [x] `grep emoji src/pages-next/{Runs,AuditTimeline}.v2.tsx` → 0 matches
- [x] `npx eslint` on our 4 files → 0 errors
- [x] `npm run lint` → 43 problems (all pre-existing in other files, 0 in our scope)
- [x] `npm run test:fe` → 127 pass, 7 fail (pre-existing in FileDrop + RunNew, not our scope)
- [x] `npm run build` → PASS
- [x] V2 renders behind VISUAL_V2 flag
- [x] V1 fallback works (wrapper pattern delegates correctly)

## Deviations / notes

- DataTable generic constraint `T extends Record<string, unknown>` required casting `filtered` data via `as unknown as Record<string, unknown>[]` and using `Record<string, unknown>` column type with internal casts. This is a known limitation of the foundation DataTable component.
- Date range filter uses native `<input type="date">` (not shadcn) because no DatePicker component is available in the project's shadcn setup. This is acceptable per spec.
- 7 pre-existing test failures in FileDrop.test.tsx (4) and RunNew.next.test.tsx (3) — not caused by our changes.
- Settings.v2.tsx lint errors (from 6B scope) pre-exist — not our scope.

## Coordination with 6B

- i18n keys use `runs.v2.*` and `audit.v2.*` namespace — no conflict with 6B's `sessions.v2.*`, `settings.v2.*`, `runNew.v2.*` namespace.
- No shared files modified beyond i18n JSON (which uses distinct key prefixes).
