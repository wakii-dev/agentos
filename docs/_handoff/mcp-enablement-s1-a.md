# mcp-enablement · Stage 1 · Agent A: R-1 op-family and R-5 activate gate (T-2, T-5)

> Plan: `docs/specs/mcp-enablement.html` (B approved 2026-10-21; OQ-5 and OQ-6 decided). Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`.
> Nothing committed and nothing stashed. `contracts/openapi` untouched.
> Harness components (§0):
> - **Tool**: an MCP read or write is a skill.
> - **Governance**: the one approval gate runs on every activate path.
> - **Orchestration**: the build compiles skills to `mcp_call`.
> - **Validation**: the schema and the gate fail loud.

## 1. Deliverables

| ID | Deliverable | Status | Evidence |
|---|---|---|---|
| R-1 read | `fetch` with `params.source="mcp"` (`server`, `tool`, `arguments`, `idempotency`) compiles to the existing `mcp_call`. `{{runtime.X}}` becomes `${X}` (the same run input a recording binds). Read binds at L0 (OQ-6). | ✅ | `test_mcp_gate.py`, `test_fetch_sources.py` |
| R-1 write | New op kind `tool_call`, owned by `action` only. Effective level is `max(tool, L3)`. `idempotency` is always `run_step`. | ✅ | `test_op_family.py::test_action_owns_exactly_the_mcp_write_op` |
| R-1 ADR | `docs/roadmap/decisions/0073-action-owns-tool-call-op-kind.md` | ✅ | — |
| Pack | `hr-leave-request` 1.1.0 is built from a `fetch`/mcp skill, the approval, and an `action`/`tool_call` skill. The loader is backward compatible: hand-written `mcp_call` steps still load. | ✅ | `test_workforce_seed_pack.py` (parity with 1.0.0 and the legacy shape) |
| R-5 | One resolver and gate, `tools/mcp_gate.py`, wired into build, `activate_flow`, `publish_version`, the loader, and the ad-hoc dispatch. The route returns 422 naming the step. | ✅ | `test_mcp_gate.py`, `test_routes_teams_activate.py -k mcp/catalog_reason` |
| Golden 2 kind lane | — | ⏳ S3 | Unit parity proven (§4). Not run on kind. |

## 2. Files changed

New files:
- `services/runtime/ai/mcp_step.py`: the compiler.
- `services/runtime/tools/mcp_gate.py`: the resolver, the gate, the DB lookup and `activation_block_reason`.
- `services/tests/test_mcp_gate.py`
- `docs/roadmap/decisions/0073-action-owns-tool-call-op-kind.md`

Edited files:
- `specs/schemas/operation_kinds.schema.json`
- `specs/fetch_sources.py`
- `skill_types/__init__.py`
- `ai/intake_mapper.py`
- `ai/skill_labels.py`: `action` maps to persona `An Thao Tác`.
- `ai/_skill_factory.py`: MCP ops output `structured_data`.
- `tools/binding.py`: `check_mcp_tool_delegation`.
- `ai/spec_workflow.py`: compile plus static gate. Stays at the 1051 ceiling.
- `ai/activate_flow.py`: stays at the 675 ceiling.
- `workflow_versions/publish.py`
- `workforce_seed/loader.py`
- `intent/dispatch.py`
- `api/routes_teams_activate.py`
- `workforce_seed/packs/hr-leave-request.json`

Tests edited: `test_api_fetch.py` (pinned source set), `test_op_family.py`, `test_workforce_seed_pack.py`, `test_tool_binding.py`, `test_fetch_sources.py`, `test_routes_teams_activate.py`.

Also edited: `docs/techdebt/TECHDEBT.md` (TD-0639).

Not mine, but present in the same worktree from S1-B: `mcp_client_hub.py`, `mcp_schema_ddl.py`, `registry.py`, `app.py`. `app.py` is now 501 LOC, which is over budget, so `lint-guardrails` BLOCKs on it.

## 3. Op/skill contract (field by field)

**Read: `fetch` op**, `kind:"fetch"`, `params`:

| field | type | required | note |
|---|---|---|---|
| `source` | `"mcp"` | ✓ | new member of `params_fetch.source` |
| `server` | `^[a-z][a-z0-9_-]{0,63}$` | ✓ | `mcp_servers.server_key` |
| `tool` | `^[A-Za-z][A-Za-z0-9_.-]{0,127}$` | ✓ | |
| `arguments` | object | – | `${ref}` / `{{runtime.X}}` |
| `idempotency` | `run_step`\|`none` | – | default `none` |

**Write: `tool_call` op** (`$defs.params_tool_call`, `additionalProperties:false`):
- `server` and `tool` are required.
- `arguments` is optional.
- `idempotency`, if given, must be `run_step`.

**Op-family:** `SKILL_TYPE_OP_FAMILY["action"] == {"tool_call"}` and `_OP_KIND_TO_SKILL_TYPE["tool_call"] == "action"`. `fetch` still owns `{fetch}`.

**Compiled step.** It replaces the `ai_generated` step and keeps the same `id`, `title`, `depends_on`, `guard` and `degrade_when_skipped`:
```
{type:"activity", activity:"mcp_call",
 inputs:{<wired skill inputs and each {{runtime.X}} key as "${X}">, step_id, server, tool, idempotency, arguments},
 outputs:[<spec.outputs[].name>],
 mcp_for:{skill_id, skill_type, op_id, op_kind}}
```
Rules the compiler enforces:
- `run_id` is no longer emitted. The context carries it (`workflow.py` sets `_run_id`), and emitting it would put `run_id` on the run form.
- A wired input may not use a key `mcp_call` reads (`tenant_id`, `principal_token`, `worker_id`, `delegation_level` and the others). The build fails if one does.
- An MCP op must be its skill's only op, and its kind must match the skill type.

**Gate (`assert_mcp_gate`).**
- Effects: only "read according to both the op and the catalog" counts as read. Anything else is write.
- A `fetch` calling a tool the catalog marks write is refused with `ERR_MCP_BINDING`.
- Level: the catalog's level, or L0 for a read and L3 for a write when there is no catalog. Then `effective_level` applies.
- An L3+ step needs an `approval` ancestor, otherwise `ERR_MCP_APPROVAL_REQUIRED`.

Where it runs:

| Path | Catalog used | Error mapping |
|---|---|---|
| build | none (static) | — |
| activate | tenant DB | `GRAPH_INVALID: ERR_MCP_*`, then the route returns 422 with `errors[].code` |
| `publish_version` | DB via the same `cur` | `PublishRefused('approval_required' / 'mcp_binding')` |
| loader | the pack's tools | — |
| dispatch ad-hoc | — | `DispatchError` |

Activate paths covered: `v2_activate` → `activate_taught_workflow` → `routes_teams_activate.activate` → `activate_flow.activate_workflow`. Republish and new-version go through `publish_version`.

## 4. Test output

The command for every run below: `AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos .venv/bin/python -m pytest -n 0`

- Baseline before any change: 137 passed (10 modules).
- `test_mcp_gate.py`: 19 passed.
- Seed pack and op family: 33 passed.
- Binding and fetch sources: 34 passed.
- Route mcp/catalog tests: 3 passed.
- Golden 2 parity: `test_published_definition_runs_exactly_like_the_hand_written_one` passes. The compiled 1.1.0 steps equal 1.0.0 except for `mcp_for` and `run_id`.
- Broad regression (105 modules): 1712 passed, 3 failed.
  - `test_api_fetch.py::test_live_still_in_fetch_sources` pinned the old source set. I updated it deliberately to include `mcp`, and the file now passes (76 passed).
  - `test_spec_workflow.py::…::test_divergent_input_wired_to_sole_dependency_output` and `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` are also red on clean HEAD `e396bc6` (checked in a detached worktree, since removed). I logged them as TD-0639. The branch adds no new failure.

**Red-when-reverted.** Each change was disabled in turn and its test re-run; every one went RED:
- the build gate
- the `activate_flow` gate
- the route branch
- the `publish_version` gate
- the loader gate
- the build compile
- the loader compile
- the OQ-6 L0 read level
- the `action` family
- the `mcp` source in the schema

## 5. Open items for the orchestrator

- **Spec.** I did not edit the spec, because only one owner may edit it at a time. Please mark T-2 and T-5 ✅ and record ADR-0073.
- **R-4.** A run form only shows a `{{runtime.X}}` that the compiler promotes. When Dạy việc proposes MCP steps, it should declare user inputs on the skill.
- **S3: Golden 2 kind lane.** The pack is now 1.1.0, so a re-seed publishes a second `workflow_versions` row. `golden2-leave.sh` does not pin the version.
