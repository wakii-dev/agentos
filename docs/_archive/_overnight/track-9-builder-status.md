# Track 9 — Sprint 14 Workflow Builder

## Status: ✅ SUCCESS

## UNIT 1 — @xyflow/react Version Verification ✅

- Library: `@xyflow/react`
- Installed: `12.10.2` (latest stable)
- Context7 verified: `/xyflow/xyflow` — source reputation HIGH
- API: `ReactFlow`, `useNodesState`, `useEdgesState`, `useReactFlow`, `ReactFlowProvider`, `addEdge`, `Controls`, `Background`, `Handle`, `Position`
- Drag-and-drop: `screenToFlowPosition` for coordinate conversion
- Custom nodes: `nodeTypes` object passed to `<ReactFlow />`

## UNIT 2 — Dependencies ✅

| Package | Version |
|---------|---------|
| @xyflow/react | 12.10.2 |
| dagre | 0.8.5 |
| react-hook-form | 7.76.0 |

## UNIT 3 — Builder.tsx ✅

- [x] React Flow canvas with 6 node types (Transform, Rules, Reconcile, Report, Approval, Action)
- [x] Step palette (left sidebar, draggable cards with color-coded borders)
- [x] Inspector pane (right, shadcn Tabs: General | Inputs | Outputs | Advanced)
- [x] Top toolbar (Save Draft / Validate / Dry-run / Publish via TanStack Query mutations)
- [x] Route mounted at `/builder/:templateId` behind AGENTOPS_UI_NEXT flag
- File: `services/ui/src/pages-next/Builder.tsx`

## UNIT 4 — REST Endpoints ✅

- [x] GET /api/templates/{tid}/drafts → 501
- [x] POST /api/templates/{tid}/drafts → 501
- [x] GET /api/templates/{tid}/drafts/{did} → 501
- [x] POST /api/templates/{tid}/drafts/{did}/validate → 501
- [x] POST /api/templates/{tid}/drafts/{did}/dry-run → 501
- [x] POST /api/templates/{tid}/drafts/{did}/publish → 501

Pydantic models: DraftRef, DraftBody, CreateDraftRequest, ValidationReport, DryRunReport, PublishResult

## UNIT 5 — SDD Update ✅

- File: `docs/design/sprint-14-workflow-builder-sdd.html`
- Sections: Context, Requirements, Design Decisions, File Changes, Verification, Implementation Notes

## Verification Results

- `npm run build` → 0 errors (794ms)
- 6 draft endpoints registered: confirmed via `app.routes`
- `pytest services/tests/test_builder_endpoints.py -v` → **6 passed**
- Build output: 335.94 kB JS, 39.67 kB CSS
