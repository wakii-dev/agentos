# Stage 7A Done — RunDetail + Approvals V2 Redesign

> Generated 2026-05-22. Sub-agent 7A (Page Redesigner: RunDetail + Approvals).

## Files created

| File | LOC | Purpose |
|------|-----|---------|
| `src/pages-next/RunDetail.v2.tsx` | 295 | V2 RunDetail page |
| `src/pages-next/Approvals.v2.tsx` | 190 | V2 Approvals list page |
| `src/components/RunDetail/ArtifactList.tsx` | 55 | Unified artifact list component |
| `src/components/approvals/ApprovalDetailSheet.tsx` | 300 | Extracted slide-over detail (decomposed from Approvals) |

## Files modified

| File | Change |
|------|--------|
| `src/pages-next/RunDetail.tsx` | Added VISUAL_V2 gate → delegates to RunDetail.v2.tsx |
| `src/pages-next/Approvals.tsx` | Added VISUAL_V2 gate → delegates to Approvals.v2.tsx |
| `src/i18n/vi.json` | +13 keys (approvals.v2.*, runDetail.v2.*, status.*) |
| `src/i18n/en.json` | +13 keys (same) |

## Decomposition details

### RunDetail V2
- **Hero header**: `<HeroGradient variant="subtle">` wraps header card with V2 typography (text-h1 32px, StatusBadge, TimestampRelative)
- **Artifacts**: Consolidated into `<ArtifactList>` — single unified list with Download lucide icon
- **DAG canvas**: Preserved behavior, wrapped in motion fadeInUp
- **Approval section**: Click opens `<ApprovalDetailSheet>` with DiffViewer foundation + brand accent gradient approve button + ghost outlined reject
- **Audit link**: Preserved as `<Link>` (Stage 4 fix), timestamps via `<TimestampRelative>`
- **Motion**: stagger + fadeInUp on all sections

### Approvals V2
- **List**: Stagger framer-motion, StatusBadge per row, lucide icons (CheckCircle2/XCircle/Clock) replace emoji
- **Risk badge**: StatusBadge with RISK_STATUS_MAP (low→ok, med→warn, high→err)
- **Filter**: Toolbar + Tabs (shadcn TabsList). No native `<select>`.
- **Detail**: Extracted to `ApprovalDetailSheet.tsx` (shadcn Sheet)
- **Inline validation** (M-P2-19): `showValidation` state triggers inline error messages next to fields instead of toast-only
- **Link to RunDetail** (M-P2-21): `<Link to={/runs/${approval.run_id}}>` in sheet header

### ApprovalDetailSheet
- Props: `{ approval, open, onOpenChange, onApprove, onReject, deciding }`
- Uses shadcn `<Sheet>` from `components/ui/sheet.tsx`
- DiffViewer foundation for diff section
- Risk badge → StatusBadge
- Reason category: shadcn `<Select>` (no native select)
- Approve button: brand accent gradient (no sparkles — clean)
- Reject button: outlined ghost with err color

## Foundation consumed

| Component | Used in |
|-----------|---------|
| HeroGradient | RunDetail.v2 header |
| StatusBadge | RunDetail.v2 (status, approvals), Approvals.v2 (risk, status per row), ApprovalDetailSheet |
| TimestampRelative | RunDetail.v2 (started_at, finished_at, audit), Approvals.v2 (created_at) |
| DiffViewer | ApprovalDetailSheet (diff section) |
| Toolbar | Approvals.v2 (filter row) |
| EmptyIllustration | Approvals.v2 (empty state) |
| fadeInUp, stagger | RunDetail.v2, Approvals.v2 (motion) |

## i18n keys added

### vi.json
- `approvals.v2.viewRun`: "Xem lượt chạy"
- `approvals.detail.why.v2`: "Vì sao cần duyệt"
- `approvals.detail.diff.v2`: "Thay đổi sẽ áp dụng"
- `approvals.detail.artifacts.v2`: "Tài liệu đính kèm"
- `approvals.detail.past.v2`: "Quyết định gần đây tương tự"
- `runDetail.v2.loadError`: "Lỗi tải dữ liệu lượt chạy"
- `status.pending`: "Chờ duyệt"
- `status.running`: "Đang chạy"
- `status.succeeded`: "Hoàn tất"
- `status.completed`: "Hoàn tất"
- `status.failed`: "Lỗi"
- `status.cancelled`: "Đã huỷ"
- `status.awaiting_approval`: "Chờ duyệt"

### en.json (same keys, English values)

## Exit gate verification

- [x] `grep -E '<select [a-z]' src/pages-next/{RunDetail,Approvals}{,.v2}.tsx src/components/approvals/*.tsx` → 0
- [x] No emoji in V2 files: `grep -E '🔥|📄|✓|✕|⚠|🔍' ...` → 0
- [x] `grep -c . src/pages-next/Approvals.v2.tsx` = 190 (≤ 400)
- [x] `npm run lint` → 0 errors, 5 pre-existing no-console warnings
- [x] `npm run test:fe` → **134/134 PASS**
- [x] `npm run build` → PASS

## Behavior parity

- RunDetail: all queries, mutations (cancel, rerun), SSE refetch, DAG interaction preserved
- Approvals: tab filter, SSE invalidation, decide mutation, auto-open from URL param preserved
- V1 fallback works when VISUAL_V2=false

## Notes for Stage 7B (Builder)

- `ApprovalDetailSheet` is reusable — Builder can import if needed for inline approval preview
- `ArtifactList` pattern can be reused for Builder artifact display
