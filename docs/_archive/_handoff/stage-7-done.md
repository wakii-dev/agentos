# Stage 7 Done — Page Redesign Wave 3 (RunDetail + Approvals + Builder)

> Generated 2026-05-22. Consolidates `stage-7a-done.md` + `stage-7b-done.md`.
> Resume from Stage 8.

## V2 pages (12 of 16 target after Stage 7)
1-9. Stages 5-6 (Dashboard, Login, Templates, AgentCatalog, Runs, AuditTimeline, Sessions, Settings, RunNew)
10. **RunDetail.v2.tsx** (295 LOC)
11. **Approvals.v2.tsx** (207 LOC, ≤ 400 target)
12. **Builder.v2.tsx** (65 LOC) + Builder.tsx orchestrator (64 LOC ≤ 200 target)

## Builder decomposition (8 files)

| File | LOC | Role |
|---|---|---|
| `pages-next/Builder.tsx` | 64 | Orchestrator + V1/V2 flag delegation |
| `pages-next/Builder.v2.tsx` | 65 | V2 3-panel layout |
| `hooks/useBuilderGraph.ts` | 387 | Graph state + mutations + validation |
| `components/builder/BuilderCanvas.tsx` | 175 | ReactFlow + inspector panel |
| `components/builder/StepNode.tsx` | 40 | Custom xyflow node + validation marker |
| `components/builder/AgentPicker.tsx` | 79 | Palette with BrandAvatar |
| `components/builder/ValidationPanel.tsx` | 29 | Error list |
| `components/builder/BuilderToolbar.tsx` | 159 | Save/preview/publish + dialogs |

(Plus existing `AgentConfigPanel.tsx` 172 LOC + `FilterRulesTable.tsx` 93 LOC unchanged.)

## Decomposition / new files (RunDetail + Approvals)

- `src/components/RunDetail/ArtifactList.tsx` (55 LOC) — unified attachments + source-files list
- `src/components/approvals/ApprovalDetailSheet.tsx` (300 LOC) — slide-over content extracted from Approvals.tsx
  - Uses shadcn Sheet
  - DiffViewer foundation
  - Inline validation marker (M-P2-19) — replaces toast-only validation
  - Link to RunDetail (M-P2-21) — closes dead-end navigation

## Files modified
- 3 wrapper files (`RunDetail.tsx`, `Approvals.tsx`, `Builder.tsx`)
- `src/i18n/vi.json` + `en.json` — +25 keys (13 from 7A: runDetail.v2.*, approvals.v2.*; +12 from 7B: builder.publish.*, builder.unsaved.*, builder.readonly, etc.)

## D4 LOCKED outcome (Builder publish CTA)

- Existing button text → '`Xuất bản`' (i18n key `builder.publish.cta`)
- Wired ConfirmDialog with title/body/confirm/cancel keys per spec
- `api.publishDraft()` call preserved unchanged

## M-P2-18 outcome (Unsaved-changes guard)

- `useBlocker` from react-router-dom v6.22 (verified compatible)
- `beforeunload` handler for browser tab close
- ConfirmDialog 'Unsaved changes — leave?' wired to navigate-away when `dirty === true`
- New i18n keys: `builder.unsaved.{title,body,confirm,cancel}`

## M-P2-19 outcome (Inline validation marker)

- Validation errors (orphan node, cycle) now show:
  - Red border on the node
  - Small `<AlertCircle />` icon overlay
  - Existing `ValidationPanel` continues to show full error list (complementary, not replacement)

## Foundation components consumed

| Page | Foundation |
|---|---|
| RunDetail | HeroGradient, StatusBadge, TimestampRelative, DiffViewer, motion |
| Approvals | StatusBadge, Toolbar, motion (stagger), DiffViewer (via Sheet) |
| Builder | BrandAvatar (in palette), motion |

## Behavior parity

- RunDetail: agent DAG canvas + approval flow + audit drilldown unchanged
- Approvals: filter/search + decide flow + bulk actions unchanged; slide-over UX upgrade
- Builder: ReactFlow + dagre + RBAC (canEdit/canPublish from useBuilderRBAC) + auto-save + validation unchanged; publish flow now confirms via dialog (D4)

## Exit gate verification

- [x] `wc -l Builder.tsx` → 64 ≤ 200 target
- [x] Approvals.v2.tsx 207 LOC ≤ 400 target; ApprovalDetailSheet extracted
- [x] RunDetail.v2.tsx artifact list unified (ArtifactList created)
- [x] V1 fallback works for all 3 pages
- [x] Builder navigate-away with unsaved changes → ConfirmDialog
- [x] No emoji, no native `<select>` in 3 V2 pages
- [x] `grep "Submit for Approval" src` → 0 matches (renamed)
- [x] `npm run lint` → 0 errors
- [x] `npm run test:fe` → **134/134 PASS** (existing useBuilderRBAC tests + Builder.test.ts via re-export)
- [x] `npm run build` → PASS
- [N/A] Screenshots deferred to Stage 9 visual-regression

## Outstanding
None blocking. Stage 8 (Wave 4: Admin ×4 + AppShell polish) unblocked.
