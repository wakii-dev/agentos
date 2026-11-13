# leave-request-aegis — Stage 2 done (2026-10-26)

Orchestrator-verified exit gate on a pgvector PG18 test container (`127.0.0.1:5433`; kind cluster was lost when colima was recreated after the host disk filled):
- 7 owned suites (Stage 1 + T-4 + T-5): **165 passed**.
- 51 neighbouring suites (mcp_gate, tool choice, hub, aegis, spec_workflow, chat gateway, intent gateway, workforce seed, pack, chat cards, cowork): **830 passed, 19 skipped, 1 failed**.
- The 1 failure `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` reproduces on a clean `origin/ci` worktree (pre-existing, TD-0639) ⇒ no net-new failure.
- ruff clean on all changed files; LOC within budget (gateway 491, chat_cards 491, routes_chat_gateway 400 = route budget, spec_workflow 1051 = legacy ceiling).

| T | Handoff | Contract |
|---|---|---|
| T-4 (R-4) | `leave-request-aegis-stage-2-T4.md` | `"x-agentos-options-from": {server?, tool, items: <JSON pointer>, value, label}` on a workflow input item or tool schema property; source must be read + no-approval level (`mcp_options.source_tool_problem`, also at seed via `pack_checks.check_option_sources`); loaded once per turn with the user's token (`intent/slot_options.py`); failure ⇒ slot missing + Vietnamese reason |
| T-5 (OQ-1=B) | `leave-request-aegis-stage-2-T5.md` | `McpToolView.needs_approval`; `build_workflow_definition(..., tool_lookup=None)`; write plans still `ask` at the chat gate |

Stage 3 input: put `x-agentos-options-from` on `leave_type` (drop static `values`/`default`), `x-agentos-date-format: dd/MM/yyyy` + `format: date` on `startDate`/`endDate`, `createLeaveRequest` L2 + non-destructive annotation.
