# Stage P1 — Done (handoff)

> Plan: docs/plans/run-orchestrate-node-ux.html · SDD: docs/design/run-orchestrate-node-ux.html
> Status: CODE COMPLETE · FE verified · BE pytest + E2E-on-kind DEFERRED (cluster cmds cancelled in this session)

## What landed (D7–D11; D9 deferred per plan)
- **D7** mission provenance: composed spec carries `config.agent_spec.mission` + `.operations` (team_compose/_intake/spec_generator). Registry `AgentSpec` has none → invocation path falls back to `capabilities[0].description`. Logged in SDD.
- **D8 BE** `services/api/_runs_helpers.py` (+27): every node dict now carries `mission` + `planned_op_count`.
  - planned-graph path: `mission = spec.get("mission")`, `planned_op_count = len(spec.operations)` (lines ~245–256, 582–583).
  - bare-graph fallback: `mission = data.desc`, count 0 (line ~287).
  - invocation path: `mission = capabilities[0].description` fallback, count 0 (lines ~165–172).
  - steps fallback: `mission=""`, count 0 (line ~625).
- **D8 FE** `types/agent-work.ts` (+13): `mission?: string` + `planned_op_count?: number` (nullable, back-compat). Snake_case matches BE.
- **D9** SSE per-op: **DEFERRED** — `execute_agent_spec_step` runs the whole spec through the Interpreter in one call behind the Temporal activity boundary (no clean per-op publish hook). Using `planned_op_count` → "N bước" instead. Documented in SDD.
- **D10 FE** `NeonAgentNode.tsx`: mission line (`node.mission` → fallback capability label), "N bước" when `planned_op_count>0`; mission added to `AgentHoverCard.tsx`.
- **D11 FE** `NeonStepNode.tsx` (+31) + `NeonOrchestrationDiagram.tsx` (+12): mission 2-line CSS clamp (replaces 60-char hard cut), archetype text label, full mission on hover via `title`.

## Tests
- BE: `test_agent_work_planned_graph.py` (+73), `test_agent_work_routes.py` (+8) assert nodes carry `mission` + `planned_op_count`.
- FE: `NeonStepNode.test.tsx` (new), `NeonOrchestrationDiagram.test.tsx` (+), `NeonAgentNode.test.tsx` (5→9).

## Verified (this session)
- ✅ FE vitest: 7 files / **59 tests pass**.
- ✅ tsc --noEmit: **0 new errors** (6 pre-existing in api.test/BuilderToolbar.test/useCatalogHooks.test — untouched).
- ✅ check:tokens: net-zero (2 pre-existing: Dashboard.tsx:239, TeamCreation.tsx:2962).
- ✅ i18n en==vi (1941/1941, drift 0).
- ✅ Boundary shape: `mission`/`planned_op_count` snake_case identical BE producer ↔ FE type ↔ NeonAgentNode consumer.

## DEFERRED (needs kind cluster — cluster cmds were being cancelled)
- ⏳ BE pytest run against kind Postgres (`AGENTOPS_TEST_PG_URL`). Code + tests written; not executed here.
- ⏳ E2E synthetic on kind (deploy-fast.sh api+worker, verify node shows mission/"N bước" live).

## Next: Stage 3 (P2)
- D12 shared `AgentNodeCore` (consolidate Neon vs classic node) + senior review (loop to 0 P0–P1) + security scan before any commit.
- NOT committed.
