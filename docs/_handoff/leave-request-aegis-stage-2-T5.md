# leave-request-aegis — Stage 2 / T-5 (OQ-1 option B, ADR-0096)

Harness component: **Governance** (one approval rule, `mcp_gate`) + **Context** (reply labels).
No commit. No change in `intent/**`, `mcp_options.py`, `pack_checks.py`, pack JSON.

## Files

| File | Change |
|---|---|
| `services/runtime/tools/mcp_policy.py` | `McpToolPolicy.destructive: bool = True` (new trailing field, default strict); `_resolve` sets it from `is_destructive(annotations)`, the same value `effective_level` already used. Cache round-trip unchanged (`asdict` / `McpToolPolicy(**d)`; an old cached dict without the key ⇒ default `True`). |
| `services/runtime/ai/mcp_tool_choice.py` | `McpToolView` + `destructive: bool = True`, `output_schema: dict = {}`; `needs_approval` (= `requires_approval(effective_level(level, effects, destructive))`); `gate_entry()`; `views_tool_lookup(views)`. `tenant_mcp_tools` fills both from the SAME policy resolve + catalog entry (no second read). `usage()` says "ghi, người gửi xác nhận" for an L2 non-destructive write. |
| `services/runtime/tools/mcp_gate.py` | `govern_mcp_writes(definition, *, tool_lookup=None)` → `assert_mcp_gate(..., tool_lookup=)`. None ⇒ unchanged (strict L3). |
| `services/runtime/ai/spec_workflow.py` | `build_workflow_definition(..., tool_lookup: Any = None)` passes it to `govern_mcp_writes`. Line-neutral (1051 = legacy ceiling). Other callers unchanged. |
| `services/runtime/ai/mcp_chat_plan.py` | `tool_graph`: approval node only when `view.needs_approval`. `compile_tool_plan`: passes `tool_lookup=views_tool_lookup(allowed)`, then `_carry_reply_schema`. `REPLY_SCHEMA_KEY="output_schema"`, `_reply_labels`. |
| `services/tests/test_mcp_chat_self_request.py` | new, 12 tests (below). |

## Lookup shape

`ToolLookup(server, tool) -> {"effects": "read"|"write", "delegation_level": "L0".."L5", "destructive": bool} | None`
— same keys as `mcp_gate.db_tool_lookup`. Built from the views `compile_tool_plan` already holds
(`allowed`, from `tenant_mcp_tools` → `mcp_policy.resolve_tool_policy`). A tool not in the views ⇒ `None` ⇒ strict.
Note: `delegation_level` in the view is the policy's EFFECTIVE level; re-running `effective_level` on it is idempotent.

## Runtime check (deliverable 3) — nothing re-demands an approval for an L2 non-destructive write

Grepped `requires_approval|needs_approval|ERR_MCP_APPROVAL_REQUIRED|assert_mcp_gate|govern_mcp_writes|requires_human_approval` across `services/runtime` + `services/api`:

- **Run start / version pin** — `workflow_versions/store.py:172` + `publish.py:98` re-run `assert_mcp_gate` with `db_tool_lookup` (tenant DB catalog: same effects/level/`is_destructive`) ⇒ an L2 non-destructive write passes there with the SAME resolution. A destructive or L3 one still needs the approval (which the graph then has).
- **`mcp_call` / `mcp_client_hub.call_tool`** — no approval check; only `compiled_effects == "read" and policy.is_write` refusal (not hit: compiled as write).
- **External zone only** — `mcp_egress_guard.needs_approval` uses `requires_approval(level)` where level = `mcp_external_call._step_level` → `mcp_gate.mcp_step_levels(db_tool_lookup)`: same resolver. (It also demands approval for audience / untrusted lineage — separate R-7 rules for the external zone, not hit for `lc-inside-service`, an internal aegis server.)
- `workflow.py`, `executor*.py`, `dag_scheduler.py`: no delegation-level approval logic (grep empty).
- `skills/lifecycle.py` `requires_human_approval(skill_type)` = skill authoring lifecycle, not run time.

## Chat gate (deliverable 4)

`intent/gate.policy_gate` (read only): MCP rows are projected into `ToolRegistry` by `mcp_catalog_sync.registry_descriptors` with `risk_level="high"` for every write ⇒ `_tool_effect` → `EFFECT_IRREVERSIBLE` ⇒ `GATE_ASK` (`irreversible_effect`), whatever the level. Test drives the real projection + real gate with an L2 write row. HITL for L2 = the `plan_hash` card (`chat_confirm`).

## output_schema approach (deliverable 5)

Chosen: **carry at compile time in the tool step's inputs** (`inputs.output_schema`), which `tool_reply` already reads from `run_steps.inputs_json`.
Safe because: `mcp_call` builds the call from `inputs["arguments"]` only (it never forwards other keys); `output_schema` is not in `_MCP_INPUT_KEYS` / `RESERVED_CALL_INPUTS`, and it's added AFTER `build_workflow_definition` so `derive_run_inputs` never sees it (no run-form field).
Hardening: the engine resolves `${…}` in every step input, so only a **label projection** is carried (`title` ≤120 chars + `properties`/`items` nesting, depth-bounded); a title containing `${`/`{{` is dropped. Not the raw schema (`enum`, `pattern`, descriptions…).
Rejected: reply-time lookup — needs a tenant catalog read on the reply path and could disagree with what ran.

## Tests (RED when fix removed)

`test_mcp_chat_self_request.py`: L2 non-destructive → no approval, builds, one `mcp_call` step · L3 / L2-destructive / L3-destructive keep the approval (+ enforced guard) · no lookup ⇒ L2 graph refused (strict) · lookup can't relax a destructive write · unknown tool ⇒ None · `needs_approval` == `requires_approval(mcp_step_levels(...))` for L0–L3 × destructive · views carry destructive + output_schema · L2 MCP write ⇒ chat gate `ask` · titles carried + reach reply, templated title dropped · `mcp_call` doesn't forward the schema.
Existing L3 tests (`test_mcp_chat_tool.py`, `test_mcp_catalog_aegis.py::test_seeded_create_leave_request_cannot_build_without_an_approval` — seed still L3) stay green.

## Results (2026-10-26) — EXIT GATE NOT YET CONFIRMED

- First full run (`test_mcp_chat_self_request` + `test_mcp_chat_tool` + `test_mcp_gate` + `test_spec_workflow` + `test_mcp_teach_proposal` + `test_mcp_catalog_aegis`, `-n 0`): **127 passed, 5 failed**. 4 failures were in the new test file (my test mistakes: L4/L5 exceed the `action` skill's L3 binding; the chat gate's reason is `irreversible_effect`; the label depth bound was too tight). All 4 have been fixed. 1 is a known pre-existing failure (below).
- `test_mcp_chat_self_request.py` then: `12 passed in 14.89s`. The last edits (depth bound, gate assertion, parametrize values) have **not** had a clean rerun. The kind API server (`kind-agentos`) began timing out and the PG port-forward on :5433 was refused mid-run. I did not restart the cluster: shared infra, another agent is active.
- Already failing before this change, not net-new: `test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output` also fails on a clean `git worktree add --detach HEAD`. It is already logged as TD-0639 / TD-0986 (Open). No new ledger row.
- ruff: the changed files are clean except `spec_workflow.py:889` F401 `_BUILD_HARD_CONTRACT_CODES`, which also fails on HEAD (not touched).
- LOC: mcp_chat_plan 321, mcp_tool_choice 284, mcp_gate 378, mcp_policy 343 (budget 500); spec_workflow 1051 (= legacy ceiling 1051); new test 211.

**To finish:** once PG is back on :5433, rerun
`AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos .venv/bin/python -m pytest services/tests/test_mcp_chat_self_request.py services/tests/test_mcp_chat_tool.py services/tests/test_mcp_gate.py services/tests/test_spec_workflow.py services/tests/test_mcp_teach_proposal.py services/tests/test_mcp_catalog_aegis.py services/tests/test_mcp_wire.py services/tests/test_mcp_file_ingest.py -q -p no:cacheprovider -n 0`
Expected: everything green except the one pre-existing failure.
