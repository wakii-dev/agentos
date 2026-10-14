# Stage 7B Done — Builder.tsx Decomposition + V2 Redesign

## Decomposed File List

| File | LOC | Purpose |
|------|-----|---------|
| `src/pages-next/Builder.tsx` | 64 | Thin orchestrator: VISUAL_V2 flag → V2, else V1 (both use shared decomposed pieces) |
| `src/pages-next/Builder.v2.tsx` | 65 | V2 layout: 3-panel polish, read-only badge, BrandAvatar in palette |
| `src/hooks/useBuilderGraph.ts` | 387 | Graph state hook: nodes/edges, mutations, validation, dagre, dirty tracking |
| `src/components/builder/BuilderCanvas.tsx` | 175 | ReactFlow canvas + inspector panel + dry-run panel + diff view |
| `src/components/builder/StepNode.tsx` | 40 | Custom xyflow node with inline validation marker (M-P2-19) |
| `src/components/builder/AgentPicker.tsx` | 79 | Sidebar drag-source palette (steps + agents with BrandAvatar in V2) |
| `src/components/builder/ValidationPanel.tsx` | 29 | Cycle/orphan error list UI |
| `src/components/builder/BuilderToolbar.tsx` | 159 | Save/validate/dry-run/publish toolbar + navigation guard dialogs |

**Total decomposed**: 998 LOC (was 735 monolith — growth from new features: unsaved guard, validation markers, V2 polish)

## Builder.tsx Final LOC: 64 (target ≤ 200 ✅)

## D4 Outcome (LOCKED)

- ✅ Old "Submit for Approval & Publish" button **removed** from toolbar
- ✅ New CTA label: `builder.publish.cta` = "Xuất bản" (vi) / "Publish" (en)
- ✅ `<ConfirmDialog>` wired with:
  - title: `builder.publish.confirm.title` = "Xuất bản template?" / "Publish template?"
  - description: `builder.publish.confirm.body` = "Hành động này áp dụng ngay." / "This action takes effect immediately."
  - confirmLabel: `builder.publish.confirm.confirm` = "Xuất bản" / "Publish"
  - cancelLabel: `builder.publish.confirm.cancel` = "Hủy" / "Cancel"
- ✅ onConfirm calls `publishMutation.mutate()` which calls `api.publishDraft()` (no BE change)
- ✅ `grep 'Submit for Approval' src/` → 0 matches

## M-P2-18: Unsaved-changes Navigation Guard

- ✅ `useBlocker` from react-router-dom v6 (v6.22+ supports it)
- ✅ When `dirty === true` and user navigates away → ConfirmDialog "Thay đổi chưa lưu — Rời đi?"
- ✅ `beforeunload` event listener fires on browser tab close
- ✅ Dirty state tracked via `lastSavedRef` snapshot comparison
- ✅ Dirty resets on save/publish/load

## M-P2-19: Inline Validation Marker on Nodes

- ✅ `StepNode` renders red border (`borderColor: var(--status-err)`) when `data.validationError` is set
- ✅ Small `AlertCircle` icon positioned at top-right corner with tooltip (title attr)
- ✅ `BuilderCanvas` annotates nodes with validation errors by matching error messages to node IDs
- ✅ `ValidationPanel` still shows full error list in inspector sidebar

## i18n Keys Added

| Key | EN | VI |
|-----|----|----|
| `builder.publish.cta` | Publish | Xuất bản |
| `builder.publish.confirm.title` | Publish template? | Xuất bản template? |
| `builder.publish.confirm.body` | This action takes effect immediately. | Hành động này áp dụng ngay. |
| `builder.publish.confirm.confirm` | Publish | Xuất bản |
| `builder.publish.confirm.cancel` | Cancel | Hủy |
| `builder.unsaved.title` | Unsaved changes | Thay đổi chưa lưu |
| `builder.unsaved.body` | You have unsaved changes. Leave this page? | Bạn có thay đổi chưa lưu. Rời khỏi trang? |
| `builder.unsaved.confirm` | Leave | Rời đi |
| `builder.unsaved.cancel` | Stay | Ở lại |
| `builder.toolbar.unsaved` | Unsaved | Chưa lưu |
| `builder.badge.readOnly` | Read-only | Chỉ đọc |
| `builder.validation.title` | Validation | Kiểm tra |

Also renamed: `builder.toolbar.submitApproval` → "Publish" / "Xuất bản" (was "Submit for Approval & Publish" / "Gửi duyệt & xuất bản")

## Test Results

- **26 test files passed** (134 tests total)
- `Builder.test.ts` (7 tests) — validateGraph still exported, all pass
- `BuilderEntry.test.tsx` (2 tests) — pass
- `useBuilderRBAC.test.tsx` (8 tests) — pass

## Exit Gate

- [x] `wc -l src/pages-next/Builder.tsx` → 64 (≤ 200)
- [x] Decomposed files exist: BuilderCanvas, StepNode, AgentPicker, ValidationPanel, BuilderToolbar, useBuilderGraph
- [x] `grep 'Submit for Approval' src/` → 0
- [x] ConfirmDialog wired in publish flow
- [x] `grep -E '<select [a-z]' ...` → 0
- [x] `npm run lint` → 0 errors
- [x] `npm run test:fe` → 134 tests pass
- [x] `npm run build` → success
