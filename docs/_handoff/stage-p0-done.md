# Stage 1 (P0) — DONE · Run/Orchestrate Node UX

> FE-only. No backend, no op-chain edit surface, no new npm deps.
> Plan: `docs/plans/run-orchestrate-node-ux.html` §8 (Phase 0). SDD: `docs/design/run-orchestrate-node-ux.html`.

## Scope completeness (D1–D6 — all ✅ code + test + wired)
- **D1** `hooks/useElapsed.ts` — `useElapsed(startedAt, isTerminal)` + `formatElapsed`. Tick 1s while running, freeze on terminal/no-start, `mm:ss` / `h:mm:ss`. SSR-safe, cleanup. (8 tests)
- **D2** `NeonAgentNode.tsx` + `neon-flow.css` — running badge ("Đang chạy" uppercased via CSS) + CSS spinner + live elapsed clock; keeps `neon-breathe`; `prefers-reduced-motion` block now also stops `.neon-node__spinner`.
- **D3** `NeonAgentNode.tsx` — succeeded result line from `node.summary` + `Paperclip` output indicator ONLY when `node.output_ref` present.
- **D4** `lib/runFailure.ts` — `mapErrorToCta` / `agentIdFromReason` / `FailureCategory` MOVED out of `RunDetail.tsx` (re-exported back — DRY). New `failureCategoryLabelKey()`. Failed node shows category label + 1-line reason + "Xem chi tiết" cue; node click still opens `AgentDetailPanel` (onNodeClick unchanged). (8 tests)
- **D5** `components/neon-flow/AgentHoverCard.tsx` + `NodeToolbar` inside `NeonAgentNode`. `isVisible = hovered || kbFocused`; `className="nopan"`; opens on keyboard focus (focusin/out on `.react-flow__node` wrapper).
- **D6** `NeonAgentNode.tsx` — truncated title (scrollWidth>clientWidth) → Radix tooltip full name.

## Files created
- `services/ui/src/hooks/useElapsed.ts`
- `services/ui/src/lib/runFailure.ts`
- `services/ui/src/components/neon-flow/AgentHoverCard.tsx`
- `services/ui/src/__tests__/useElapsed.test.ts`
- `services/ui/src/__tests__/runFailure.test.ts`
- `services/ui/src/__tests__/NeonAgentNode.test.tsx`
- `docs/design/run-orchestrate-node-ux.html` (SDD)

## Files modified
- `services/ui/src/components/neon-flow/NeonAgentNode.tsx`
- `services/ui/src/components/neon-flow/NeonAgentWorkDAG.tsx`
- `services/ui/src/components/neon-flow/neon-flow.css`
- `services/ui/src/components/neon-flow/index.ts`
- `services/ui/src/pages-next/RunDetail.tsx`
- `services/ui/src/i18n/en.json`, `services/ui/src/i18n/vi.json`

## Node data/shape change (boundary)
`NeonAgentNodeData` gained `hovered?: boolean`. Set by `NeonAgentWorkDAG` as `hovered: focusId === n.task_id` (separate from `focused` which also includes selection). `areEqual` memo compares it. No change to `AgentWorkNode` (BE contract untouched).

## New i18n keys (en/vi, balanced — 1939 each)
`neon.node.hasOutput`, `neon.node.fail.session`, `neon.node.fail.permission`, `neon.node.fail.notRunnable`, `neon.node.fail.generic`, `agent.hover.status`, `agent.hover.role`, `agent.hover.reruns`, `agent.hover.error`.

## Verification
- vitest: **50/50 pass** across 6 files (useElapsed, runFailure, NeonAgentNode, NeonAgentWorkDAG, AgentNode, RunDetail.failure).
- lint: 0 errors (4 pre-existing warnings in untouched `NeonOrchestrationDiagram.tsx`; within max-warnings=6).
- check:tokens: **net-zero** (0 new; 2 pre-existing in `Dashboard.tsx` / `TeamCreation.tsx`, untouched).
- tsc: 0 errors in any touched file (6 pre-existing errors in `api.test.ts` / `BuilderToolbar.test.tsx` / `useCatalogHooks.test.tsx` — confirmed via stash; unrelated to this feature, out of P0 scope).
- E2E-on-kind (deploy-fast + visual 3 states) NOT run here — pending per Stage-1 deploy exit gate.

## Notes for Stage 2 (P1)
- `useElapsed` + `TERMINAL_AGENT_STATUSES` are the place to read live-vs-settled time; reuse in any new running UI.
- `AgentHoverCard` already renders `role`, `rerun_count`, status+time, error. When BE adds `mission` / `planned_op_count` (D8) + SSE per-op (D9), extend the card + `NeonAgentNode` running row (op i/N + progress) — the running block is `.neon-node__running` (D2).
- Node height contract held at NODE_H=120 (dagre const + CSS pin `.react-flow__node-neonAgent{height:120px}`); if P1 adds mission/progress lines, bump BOTH together (dimension-contract comment in `neon-flow.css`).
- Not committed (per instruction).
