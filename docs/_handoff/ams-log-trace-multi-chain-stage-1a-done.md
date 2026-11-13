# ams-log-trace-multi-chain — stage 1a done (T-1: bound MCP target, R-6 / AD-4 / AD-5)

> Spec: `docs/specs/ams-log-trace-multi-chain.html` · Branch `feat/2034-ams-log-trace-multi-chain` · no commit.

## Files changed

| File | Change |
|---|---|
| `services/runtime/tools/mcp_targets.py` | **new**, stdlib-only: the one rule (`is_binding`, `is_bound`, `target_problems`, `call_targets`, `target_servers`, `target_refusal`, `ALLOWED_TARGETS_KEY`). |
| `services/runtime/activities/mcp_target.py` | **new**: `McpTargetNotAllowed(ApplicationError, type="McpTargetNotAllowed", non_retryable=True, reason="not_permitted")` + `check_target(inputs, server, tool)`. Separate module because `mcp_call.py` is at its 500-LOC budget. |
| `services/runtime/activities/mcp_call.py` | +2 lines: `check_target(...)` right after `server`/`tool` are read, before the ledger, credentials and hub. Two existing `raise` calls joined to one line each, so the file stays at 500. |
| `services/runtime/ai/mcp_step.py` | runs `target_problems` and copies `allowed_targets` into the `mcp_call` inputs. `allowed_targets` is now a reserved call input (`_MCP_INPUT_KEYS`). Docstring updated. |
| `services/runtime/tools/mcp_gate.py` | `mcp_step_levels`: a bound step gets every pair of `allowed_targets` resolved like a literal step (same effects check and delegation check), and takes the **highest** level. A step that is bound or has a list, but whose list is invalid ⇒ `ERR_MCP_BINDING`. |
| `services/runtime/tools/mcp_credentials_resolve.py` | `definition_usages`: one usage per distinct server of `target_servers(inputs)`. A literal step gives the same single usage as before. |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | `params_fetch`: `server`/`tool` anyOf literal or `mcpBinding`; new `allowed_targets`; a new `allOf` branch; new `$defs` `mcpBinding`, `mcpTarget`. `plan_time_slices` was NOT added. |
| `services/tests/test_mcp_bound_target.py` | **new**, 22 tests. |
| `services/runtime/tools/mcp_credentials.py` | **unchanged, on purpose**: `bind_credential` (~299) and the bulk bind (~363) already match `(usage_id, server_key)` from `definition_usages`, so binding the new pairs works with no edit. |

## Schema shape (`params_fetch`, source `mcp`)

```json
"server": { "anyOf": [{ "$ref": "#/$defs/mcpServerKey" }, { "$ref": "#/$defs/mcpBinding" }] },
"tool":   { "anyOf": [{ "$ref": "#/$defs/mcpToolName" },  { "$ref": "#/$defs/mcpBinding" }] },
"allowed_targets": { "anyOf": [
  { "type": "array", "minItems": 1, "uniqueItems": true, "items": { "$ref": "#/$defs/mcpTarget" } },
  { "$ref": "#/$defs/mcpBinding" } ] },
// allOf: if source == mcp and (server or tool matches mcpBinding) then required: [allowed_targets]
"mcpBinding": { "type": "string", "pattern": "^\\$\\{[^}]+\\}$" },
"mcpTarget":  { "type": "object", "required": ["server","tool"], "additionalProperties": false,
                "properties": { "server": {"$ref": "#/$defs/mcpServerKey"}, "tool": {"$ref": "#/$defs/mcpToolName"} } }
```

Rules beyond the schema, enforced at build by `mcp_targets.target_problems` (`McpStepError`) and in `mcp_gate` (`ERR_MCP_BINDING`):
- Only a READ (`fetch`) may bind. A `tool_call` write keeps literal targets: its schema is unchanged, and the compiler refuses a binding on a write.
- At build time, `allowed_targets` must be a **literal** list of distinct pairs. The string form `${<input>}` is accepted by the schema only as a **usage slot**. It must be filled before compile, or `McpStepError` "no binding".
- A literal side constrains the list: each pair must carry that literal server/tool. So `allowed_targets` beside two literals may only hold exactly that pair. (Rule picked: allowed but checked, not ignored.)

**Where the values come from.** Bound values and the list reach the op only through the existing usage path, `skill_library.apply_params`. Step `params` fill `${<input>}` slots that the definition declares in `spec.inputs`. A literal list in the definition cannot be overridden by a step: there is no "step wins" second path, so the definition's list wins.

## Authoring example (T-2)

Library definition (op of a `fetch` skill; `server`, `tool`, `from`, `to`, `phrase` declared in `spec.inputs` + `parameters`):
```json
{"id": "call_search_logs", "kind": "fetch", "params": {
  "source": "mcp", "server": "${server}", "tool": "${tool}", "idempotency": "none",
  "on_tool_error": "degrade",
  "allowed_targets": [{"server": "ict-log-read", "tool": "searchRsaOrderLogs"},
                      {"server": "lc-log-read",  "tool": "searchLcOrderLogs"}],
  "arguments": {"phrase": "${phrase}", "from": "${from}", "to": "${to}"}}}
```
Workflow step, one bound skill over the source rows `{server, tool, from, to}`:
```json
{"id": "s02_search", "type": "ai_generated", "depends_on": ["s01c_sources"],
 "for_each": {"over": "${s01c_sources.rows}", "as": "item", "max_items": 20,
              "on_item_error": "continue"},
 "params": {"server": "${item.server}", "tool": "${item.tool}",
            "phrase": "${s01b_scope.decisions.0.anchor}",
            "from": "${item.from}", "to": "${item.to}"},
 "skill_ref": {"skill_id": "mcp_log_search", "version": "1.0.0"}}
```
At run time each child `s02_search[i]` resolves its inputs (`workflow.py:1588` `_resolve(step.get("inputs"))`; `${item.*}` comes from the for_each scope). `mcp_call` then checks the pair. The `usage_id` stays `s02_search` (`step_for_each.py:226-228`), so the credential lookup is keyed `(tenant, workflow, s02_search, <resolved server>)`, which matches a usage that `definition_usages` emits.

## Error names
- `McpTargetNotAllowed` (non-retryable `ApplicationError`; message names `server.tool` and the allowed list). Raised before any ledger row or hub call.
- Build: `McpStepError` (→ GRAPH_INVALID) · gate: `McpGateError` `ERR_MCP_BINDING`.

## Readiness rule (AD-5)
- Usages of a bound step = (step id, each distinct server in `allowed_targets`).
- `missing_credentials` only counts servers present in `usage_strategies(...)`, which reads the tenant's `mcp_servers` rows with strategy `skill_owner_secret`. A server the tenant has no row for is therefore skipped, and `fptshop` is never blocked on a missing LC credential. This is the existing filter (`mcp_credentials_resolve.py` `missing_credentials`), now applied to the listed servers.
- Decision (G4.6): "enabled for the tenant" means "the tenant has the server row", the same rule literal steps already follow. A row with `enabled = false` still asks for a credential, as it does for a literal step. Not changed, so literal behaviour stays byte-for-byte.
- The credentials view (`services/api/_mcp_credentials_view.py:318`) also filters by tenant servers.
- Run time: a server not deployed for the tenant is refused by the hub's policy, `mcp_policy._resolve` (`unknown_server` "Không có máy chủ công cụ … cho đơn vị này" / `server_disabled`). That is a readable reason. With `on_tool_error: degrade` the item ends with `tool_error` and the run continues (R-8).
- Order checked by reading the code: `mcp_client_hub.call_tool` runs the policy before the credential ("policy BEFORE schema BEFORE credential", `mcp_client_hub.py:382-388`). So `unknown_server` is the reason shown. Not run end to end (T-2 E2E).

## Files that MUST change for T-2 (not edited, owned elsewhere)
- `services/runtime/workforce_seed/skill_library.py:133-139` `_check_declarations`: it compares the literal `params.server`/`tool` with the entry's `mcp_server`/`tools`. For a bound definition, either omit `mcp_server`/`tools` from the entry, or teach the check to use `allowed_targets` (`mcp_targets.call_targets`).
- These read `inputs.server`/`tool` as literals and should switch to `mcp_targets.call_targets`:
  - `services/runtime/workforce_seed/loader.py:172`
  - `services/runtime/workforce_seed/pack_checks.py:382,447`
  - `services/runtime/tools/mcp_egress_bindings.py:70,97` (writes only, so unaffected while binding is read-only)
  - `services/runtime/tools/mcp_provenance.py:164`
  - `services/runtime/capabilities/registry.py:110`
  - `services/runtime/workforce_seed/data_flow.py` (contract keys per tool)

## Exit gate output

```
$ ruff check <7 touched/new py files>
All checks passed!
$ ../../.venv/bin/python -m pytest --noconftest -q services/tests/test_mcp_bound_target.py
22 passed in 10.08s
# red-when-reverted: check_target line replaced by `pass` ⇒
FAILED test_mcp_bound_target.py::test_an_unlisted_pair_is_refused_before_any_call  (1 failed, 21 passed); restored.
$ bash scripts/lint-guardrails.sh   (no path mode; whole repo)
FAILED: 1 error — services/runtime/skill_types/__init__.py (624 LOC > ceiling 623): not a file of this stage; none of my files reported.
Sizes: mcp_call.py 500 (=budget), mcp_gate.py 439, mcp_credentials_resolve.py 483, mcp_step.py 264, mcp_targets.py 129, mcp_target.py 35, test 231.
```
Neighbour tests: see the section below.

## Neighbour tests (pure `--noconftest`)
Neighbour set: 124 test files that grep `mcp_step|mcp_gate|mcp_credentials|operation_kinds|mcp_call`, each run `--noconftest -n 0`.

- **Fully green (pure): 80 files.** Among them: `test_mcp_gate`, `test_mcp_soft_read`, `test_mcp_call_activity`, `test_mcp_call_approval_audit`, `test_dwf_gate_levels`, `test_dwf_gate_runs`, `test_dwf_s1_library_defs`, `test_dwf_lib_skill_refs`, `test_dwf_pack_lint`, `test_dwf_worker_pack_schema`, `test_skill_spec_schema_sot`, `test_s1c_data_for_each`, `test_for_each_item_cause`, `test_mcp_credentials_store`, `test_mcp_credentials_system_binding`, `test_wf_readiness`, `test_golden_e2e`, plus the pack tests.
- **10 files have pure-test failures. Not caused by this change.** I ran the same 10 files with only my 5 edited files swapped back to `HEAD` (everything else in the worktree as is). The failing-test list is **identical**: 21 failures before and 21 after, `diff` empty. The 10 files:
  - `test_ams_w1_access_confirmation` (1)
  - `test_approval_no_guard_failclosed` (4)
  - `test_dwf_s1b_gen` (1)
  - `test_dwf_pack_from_template` (8)
  - `test_operation_kinds_row_enrich` (1: `fill-no-sheet`, already red before any edit)
  - `test_run_terminal_degrade` (1)
  - `test_s2c_generator` (2)
  - `test_s3_w2_sr021` (1)
  - `test_usecase1_price_intel_golden` (1)
  - `test_usecase5_web_export_golden` (1)
- **Chưa kiểm (PG): 62 files.** They error under `--noconftest` because the PG fixtures (`pg_store`/`pg_conn`/conftest) are missing. Some are partly green, for example `test_approval_auto_rules` 12 passed / 10 errors and `test_dwf_gate_doors` 3 passed / 7 errors. Examples of files that need the full harness: `test_approval_options_owner_credential`, `test_mcp_credentials_*` routes.
- **Nothing ran: 10 files.** 6 collected nothing without conftest (`test_routes_mcp_credentials*`, `test_mcp_credentials_consent`, `test_sot_closeout_a1`, `test_x1_shared_credentials`). The 3 `*_support` files hold no tests. `test_mcp_gateway_kind` skipped all 8 tests (no gateway env).

## Chưa kiểm (PG)
- Every PG-bound test in the neighbour list (marked above).
- `scripts/test-eks.sh` on EKS. Temporary G13 exemption (local-overrides); it will run at the pre-commit/MR gate.
- Real run of a `for_each` over a table with a bound skill on Temporal (T-2 E2E).

## T-0 answer: can `for_each.over` read rows of an earlier table step?
**Yes, while the table is small.** `over` must be one full `${ref}` (`step_for_each.py:108-110`). It is resolved by the engine's `_resolve` (`step_for_each.py:257`). Then:
- In-process (dev executor) the value is a DataFrame. It is turned into records (`step_for_each.py:260-261`).
- On Temporal, a table step's output crosses the activity boundary as a frame envelope (`refs.FRAME_ENVELOPE_KIND`, `refs.py:119`). Its `records` are the items (`step_for_each.py:262-265`).
- So `${s01c_sources.<table output name>}` works, for example a `column_derive`/`filter` output. Use the output name the skill declares, the way the pack reads `${s03h_counts.rows_templated.0.…}`. Each item is a row dict, so `${item.server}` works.
- **Spilled-table limit:** a table above `AGENTOS_TABLE_SPILL_THRESHOLD_BYTES` (default 512 000 B, `services/api/config.py:98`) is a `TableRef` (`refs.TABLE_REF_KIND`, `refs.py:46`). `for_each` refuses it, fail-loud and non-retryable (`step_for_each.py:266-273`, #1887). The hint is to iterate a single column (`${<step>.<table>.*.<column>}`) or shrink the table first.
- Other limits:
  - `max_items` defaults to 50, with a ceiling of 200 (`:74-77`); more items ⇒ fail.
  - A non-list value ⇒ `ForEachError` (`:274-276`).
  - A source step that was skipped ⇒ 0 items (`:258-259`).
- A source registry of a few rows is far below the spill threshold.
