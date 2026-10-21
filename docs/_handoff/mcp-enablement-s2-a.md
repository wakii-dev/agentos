# mcp-enablement · Stage 2 · Agent A: R-4 Dạy việc proposes MCP steps · R-7 chat → tool (T-4, T-7 part)

> Plan: `docs/specs/mcp-enablement.html` (B approved 2026-10-21). Reads `mcp-enablement-s1-a.md`, `-s1-b.md`, ADR-0073.
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. Nothing committed, nothing stashed, nothing deployed.
> Owner KhoiPD@fpt.com · 2026-10-21

## 0. Before coding (rules §13.1)

Harness components: **Context** (ground on the ONE catalog: name, description, input schema), **Validation**
(deterministic allow-list check, fail-closed), **Governance** (every write behind an approval; chat tool runs
behind `plan_hash`), **Orchestration** (tool steps are ordinary skills through `op_to_skill` → `mcp_step` →
`mcp_call`; chat tools run as ephemeral workflows on Temporal via `start_run` — no second executor).

Templates read: `team_compose` + `_intake_build_parts.build_api_skill` (source skill), `intent/dispatch.compile_ephemeral`
(ad-hoc plan), `intent/examples.refresh_workflow_examples` (corpus), `test_mcp_gate.py` (tests).

## 1. Deliverables

| ID | Deliverable | Status | Evidence |
|---|---|---|---|
| R-4 grounding | Teach chat prompt + `list_tools` show the TENANT's slice of the ONE catalog: built-ins + allowed `mcp:<server>.<tool>` with side + arguments | ✅ | `test_mcp_teach_proposal.py::test_grounding_catalog_shows_only_the_tenant_tools_with_their_usage` |
| R-4 analysis shape | `data_sources[].access_method="mcp"` + `tool` + `arguments`; new `system_actions[] {tool, description, arguments}` on BOTH writers (`submit_analysis`, `submit_refined_analysis`) | ✅ | `…::test_both_analysis_writers_can_carry_tool_and_system_actions` |
| R-4 composition | read → `fetch` skill (`source:"mcp"`), write → `action` skill (`tool_call`), tail approvals → writes → notify; default approval when the analysis has no human gate; tool reads stay out of the tabular chain | ✅ | `…::test_onboarding_proposes_fetch_mcp_then_approval_then_action_tool_call` (fetch(mcp)+approval+action(tool_call), builds), `…::test_a_write_without_a_human_gate_still_gets_an_approval` |
| R-4 validation | tool outside the tenant's allowed set (catalog ∩ `mcp_policy.resolve_tool_policy`) or on the wrong side ⇒ proposal REFUSED with an issue naming the tool; unreadable catalog ⇒ refused | ✅ | `…::test_a_tool_outside_the_tenant_allow_list_refuses_the_proposal`, `…_write_tool_cannot_be_a_read_source`, `…_unreadable_catalog…`, PG `…::test_tenant_tools_are_the_catalog_intersected_with_the_allow_list` |
| R-4 FE business field | card `config_draft.{tool, tool_effects}` → `TeachStepView.system` (derived from the reducer's draft; no op editor, no sidecar state) → "Hệ thống: inside · new_hires · Chỉ đọc / Ghi — cần duyệt trước" | ✅ | `teachDraftModel.test.ts` (stepSystem ×4), `teachReducer.test.ts` (HYDRATE carries/replaces the tool) |
| R-7 confirm | `action:mcp:*` plans are confirmable (`chat_confirm.is_startable`); preview compiles the ephemeral workflow and binds its id to the `chat_confirm` row; tenant-refused tool ⇒ held card, nothing parked | ✅ | `test_mcp_chat_tool.py::test_park_compiles_…`, `…::test_a_tool_the_tenant_may_not_use_parks_nothing` |
| R-7 write | write = approval step → `action`/`tool_call`; without the approval it does not build | ✅ | `…::test_a_write_runs_behind_an_approval_and_its_params_are_run_inputs` |
| R-7 read reply | after the run: templated reply quoting the tool output, through `guard_answer` (Cowork `/chat` stream text; Portal `/kb/chat/confirm` `data.reply`, bounded wait 20 s) | ✅ unit · ⏳ kind | `…::test_the_reply_quotes_the_systems_number_after_the_guard`, `…::test_await_returns_…`, `IntentCards.test.tsx` R-7 case |
| R-7 routing | `action:mcp:*` intent examples from the tool description (`ai/mcp_tool_examples`) | ✅ code · ❌ not wired | `…::test_tool_examples_are_written_per_tool_and_replaced` — see §5 IR-1 |
| R-7 "xem số ngày phép còn lại" on the mock | needs IR-1 + IR-2 below, then the S3 kind lane | ❌ | — |

## 2. Files

New: `services/runtime/ai/{mcp_tool_choice.py, _mcp_compose.py, mcp_chat_plan.py, mcp_tool_examples.py}`,
`services/tests/{test_mcp_teach_proposal.py, test_mcp_chat_tool.py}`.

Edited (runtime/ai): `team_compose.py` (MCP part + `_gate_cards` moved to `_mcp_compose.compose_tail`, 495 → 471 LOC),
`platform_context.py` (tenant catalog; stays at its 501 ceiling), `_job_analyzer_schema_parts.py`, `job_analyzer.py`,
`analysis_refiner.py`, `chat_confirm.py` (`is_startable`), `surface_cowork.py` (`workflow_context`, tool plans in
`run_turn`/`park_confirmation`).
Edited outside my slice, minimal: `intent/dispatch.py` (`insert_ephemeral_workflow` extracted — ONE writer of chat
workflows), `intent/plan.py` (`_tool_schema` skips requester-bound args), `api/_chat_dispatch.py` (`run_context(…,
workflow_id)`, `tool_reply_now`, `await_tool_reply`), `api/routes_chat_gateway.py` (3 lines), `api/_intent_chat.py`
(3 lines), `api/routes_kb_chat_intent.py` (`data.reply`).
FE: `components/teach/{teachDraftModel.ts, TeachDraftPanel.tsx, *.test.ts}`, `components/kb/{IntentCards.tsx,
IntentCards.test.tsx}`, `lib/teachApi.ts` (+`config_draft.tool/tool_effects`), `lib/kbTypes.ts` (+`KbConfirmResult.reply?`).
No `contracts/openapi` change (`/kb/chat/confirm` is not in the OpenAPI; chat card union unchanged).

## 3. Contracts

- **Analysis** (LLM tool schemas): `data_sources[] += {tool?: "mcp:<s>.<t>", arguments?: object}` with
  `access_method:"mcp"`; `system_actions?: [{tool, description, arguments?}]`.
- **Skills**: read `{skill_type:"fetch", operations:[{kind:"fetch", params:{source:"mcp", server, tool, arguments}}],
  outputs:[{<id>_data, structured_data}]}`; write `{skill_type:"action", operations:[{kind:"tool_call", params:{server,
  tool, arguments}}]}` (S1-A contract unchanged).
- **Arguments** (`bind_arguments`): schema-declared literal values only (anything with `${`/`{{` dropped); other
  required args → `{{runtime.<arg>}}` (run form); `"x-agentos-bind":"initiator"` property → `${initiator}`.
- **Card** `config_draft += {tool: "mcp:<s>.<t>", tool_effects: "read"|"write"}` ↔ FE `TeachSkillCard.config_draft`.
- **Chat**: confirm row `human_tasks.workflow_id` = the ephemeral workflow; `run_context(conn, plan, turn, tenant,
  workflow_id)` uses it for tool plans (refuses 409 `tool_plan_unbound` without it). Step ids `tool_read` /
  `tool_approval` → `tool_write`. Portal `POST /kb/chat/confirm` `data.reply: string|null` (new, optional).

## 4. Tests (PG 5434, `-n 0`)

- New: `test_mcp_teach_proposal.py` 11 passed · `test_mcp_chat_tool.py` 11 passed.
- Regression batch (S1-B list + every test module touching team_compose / chat / intent / platform_context /
  analyzer / guard surfaces, 85 files): **1255 passed, 8 skipped, 4 failed**. The 4 are exactly the known
  pre-existing reds (TD-0639 ×2 `test_spec_workflow` divergent-input + `test_v2_setup_recording_contracts`;
  TD-0640 ×2 `test_contract_shapes`) ⇒ no net-new failure.
- FE: `npm run check:fe` exit 0 · `npm run test` 72 files / 646 passed.
- ruff on all changed .py: clean · `scripts/lint-guardrails.sh` (whole repo): exit 0 (warnings only, none in my files).
- Red-when-reverted (each piece disabled, its test re-run, all RED, then restored + re-verified 100 passed):
  allow-list check · side check · compose refusal · default write gate · tenant policy filter · `is_startable` ·
  `x-agentos-bind` in `_tool_schema` · compile-at-park · output guard on the reply.

## 5. Open items / integration requests

- **IR-1 (wire the corpus).** Call `ai.mcp_tool_examples.refresh_tool_examples_safely(tenant_id=…, connection=…)`
  after `POST /admin/mcp/refresh`, `PUT …/allow-tools` and `PUT …/label` in `api/routes_mcp_servers.py` (S1-B /
  R-12 owner). Until then no `action:mcp:*` label has examples, so the router cannot pick a tool from free text.
- **IR-2 (R-9 contract).** Annotate requester arguments in `tools/mcp_mock/fixtures/*.json` AND the pack in lockstep
  (`test_mcp_mock_contract` deep-equals them): `inside.leave_balance.employee_id`, `inside.manager_of.employee_id`,
  `ssc.ticket_create.requester` → `"x-agentos-bind": "initiator"`; document the keyword in `tool-mcp-protocol.md`.
  Without it "xem số ngày phép còn lại" asks for `employee_id` (clarify) instead of answering.
- **Debt (please ledger):** (a) P2 `intent/context._tool_labels` offers EVERY registry tool as a label, not the tenant's
  slice (harmless — compile refuses with a held card — but noisy candidates); (b) P2 an ad-hoc chat WRITE's approval step
  has no `approver_role` (engine default approver); pick the requester's manager like the pack does; (c) P2 Dạy việc
  trial (`trial_runner`) has no MCP-step handling verified — check in S3; (d) P3 a Cowork tool plan with missing
  params shows a clarify card, not a typed form (no workflow definition exists yet at that point).
- Spec §Tasks (single owner): T-4 → ✅ (backend + FE glue, unit), T-7 R-7 part → ✅ code, kind E2E pending (S3).
