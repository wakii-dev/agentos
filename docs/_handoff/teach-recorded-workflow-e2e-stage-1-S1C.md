# teach-recorded-workflow-e2e — Stage 1 · S1-C (T-3: R-7 map / fan-out + R-20 core side)

Owner: KhoiPD@fpt.com · 2026-10-21 · branch `feat/v3-teach-recorded-workflow` (uncommitted)

Harness component: **Orchestration** (map is a DSL structure, skill-type registry of 17
unchanged) + **Context** (the list is data, `workflow_param_sets`) + **Validation** (rows through
the ONE validator `recording_params.validate_params`; merge fail-closed `parts_missing`).

## Files changed

| File | Change |
|---|---|
| `services/runtime/map_step.py` | **new** (500 LOC = budget) — pure, stdlib-only at module level: compile fold, run-start expansion, collect, profile key, `publish_map_item` + metric |
| `services/runtime/workflow_param_sets_store.py` | **new** — store (get/replace rows, mint `wps_`/`wpr_`), iterate-schema + row validation, `expand_maps_for_run` (run-start seam) |
| `services/api/routes_workflow_param_sets.py` | stub → GET/PUT `/workflows/{wf_id}/param-sets/{step_id}` |
| `services/runtime/ai/spec_workflow.py` | +2 calls (`repoint_body_edges`, `compile_map_steps`), import collapsed — still 1051 = ceiling |
| `services/runtime/workflow.py` | `load_workflow_def` returns `expand_maps_for_run(Store(), defn)` — still 2218 = ceiling |
| `services/runtime/workflow_frontier.py` | binds `map_collect` (no Temporal command); unexpanded `map` ⇒ `MAP_NOT_EXPANDED` non-retryable |
| `services/runtime/dag_scheduler.py` | in-process engine refuses `map`/`map_collect` by name (it cannot expand from data) |
| `services/runtime/operations/merge.py` | `PartsMissing(OperationError)` (`code = "parts_missing"`), counted before type checks; non-int `expected_parts` fails loud |
| `services/runtime/migrations/workflow_param_sets.py` | unchanged (S0-B DDL fits) |
| `services/tests/test_teach_rec_map_compile.py` | **new** — 29 pure tests (generic_warehouse fixture) |
| `services/tests/test_teach_rec_map_param_sets.py` | **new** — 15 PG tests (store/route/run start/idempotent job/metric) |
| `services/tests/test_workflow_module_split.py` | EDITED (module I own changed): `map_step` added to `_ALLOWED_RELATIVE`; its module-level imports are pinned stdlib-only by a new test in `test_teach_rec_map_compile.py` |
| `services/tests/test_device_action_step.py` | EDITED (behaviour of `build_workflow_definition` changed): compiled submit step's `inputs` now carry `profile: {mode: default, key: null, label: null}` |

## DSL shape (graph → what the composer T-8 must emit)

```json
{"id": "map_0", "type": "map", "data": {"label": "…", "body": "fetch_0",
  "over": {"param_set_id": "wps_…"}, "concurrency": 1, "collect": "list", "on_item_error": "fail"}}
{"id": "fetch_0", "type": "fetch", "data": {…}}       // a normal device-recording fetch skill node
```
- `data.body` = node id of a skill whose only device op is `fetch` + `access_method: device_recording`
  (else GRAPH_INVALID). `over`/`concurrency`/`collect`/`on_item_error` optional (defaults shown;
  only `list`/`fail` accepted; concurrency int ≥ 1).
- Edges touching the body are re-pointed to the map (a `map_0 → fetch_0` containment edge is dropped).
  Wire upstream → `map_0` → consumer.
- A consumer input must be named like a body output (`_wire_inputs` rule 1); it is rewritten to
  `${map_0.<output>}` and re-declared `file[]`. A consumer `merge` whose `input_ref` is that input gets
  `expected_parts = N`, `on_missing_part = fail` at run start (N = rows of the active list).

## Compiled shape (stored `definition.steps`)

```json
{"id": "map_0", "type": "noop", "kind": "map", "title": "…", "depends_on": [...],
 "inputs": {<body skill non-underscore inputs, so free refs reach the run form>},
 "map": {"over": {"param_set_id": "wps_…"|null},
         "body": {"device": <edge_dispatch step "fetch_0__device">, "skill": <ai_generated "fetch_0">},
         "concurrency": 1, "collect": "list", "on_item_error": "fail", "outputs": ["ton_kho"]}}
```
Every other `edge_dispatch` step with `inputs.kind == "replay_web"` gets
`inputs.profile = {"mode": "default", "key": null, "label": null}` (compile AND run start, so
definitions activated before R-20 send it too).

## Run-start expansion (`load_workflow_def` activity → frozen in history)

For row i of the ACTIVE list of (run tenant, workflow id, map step id):
- `fetch_0__device[i]` — the device template, `inputs.step_id` = child id,
  `inputs.dynamic_params = {**fixed, **row.values as strings}` (`true`, `3`, `2.5`),
  `inputs.profile` = `{"mode":"isolated","key":sha256("tenant|workflow_id|map_step_id|row_key"),"label":row.label}`
  when `login_policy = fresh`, else `{"mode":"default","key":null,"label":row.label}`,
  `inputs.map_item = {"step_id": "map_0", "index": i, "total": N, "row_label": …, "row_key": "wpr_…"}`,
  `map_of: "map_0"`; depends on the map's upstream + `fetch_0__device[i-c]` (c = concurrency).
- `fetch_0[i]` — the skill template, `inputs._device_object_key = ${fetch_0__device[i].object_key}`.
- `map_0` — `{"type":"noop","kind":"map_collect","depends_on":[fetch_0[0..N-1]],"map_collect":{param_set_id,total,outputs,items}}`.
  The frontier binds `vars_["map_0"] = outputs["map_0"] = {param_set_id, total, expected_parts, parts:[{index,row_key,row_label,step_id,ok}], <output>: [one value per row, None if missing]}` — not flattened.
- Ids are stable for a list ⇒ a retried child is the same `(run_id, step_id)` edge job.
- No active list / empty / bad row_key / unknown login_policy ⇒ `ApplicationError(type="MAP_EXPANSION_FAILED", non_retryable)`.
- One `map_item` event per row, status `pending`, on `runs:{run_id}` (existing `sse_bus.publish_sync`).

## Store API (`services/runtime/workflow_param_sets_store.py`)

`map_step_of(definition, step_id)` (→ `NotAMapStep`) · `iterate_schema(store, tenant_id=, step=)` ·
`validate_rows(schema, rows)` (→ `ParamSetInvalid(errors)`, CodedFieldError items) ·
`get_active(store, tenant_id=, workflow_id=, step_id=)` · `active_for_steps(store, conn, …)` ·
`replace_rows(store, tenant_id=, workflow_id=, step_id=, rows=, login_policy=, actor=)` →
`{param_set, previous_id, added, removed}` (archive + insert in one tx, old row `FOR UPDATE`) ·
`expand_maps_for_run(store, defn, run_id=None)` (run id from `runtime_load.current_run_id()`).

## Route shapes (contract `get_workflow_param_set` / `put_workflow_param_set`)

- `GET /workflows/{wf_id}/param-sets/{step_id}` — `workflow.edit`; tenant-scoped load (other
  tenant ⇒ 404). 200 `WorkflowParamSet`. 404 when the step is not a map step **or the map has no
  list yet** (detail text differs: "chưa có danh sách tham số").
- `PUT` — `workflow.edit` + owner/admin (`load_for_write`: other tenant 404, non-owner 403). Body
  `WorkflowParamSetPut` (pydantic, `extra=forbid`, strict scalar values, 1–50 rows). 422
  `{detail:[CodedFieldError]}`: `param_invalid`/`param_missing` (validator reason), `reason:"unknown"`
  for a key that is not an `iterate` param of the body recording or a `row_key` outside the
  current list, `reason:"duplicate"`, `recording_invalid` when the body recording is gone.
  200 `WorkflowParamSet` (new `param_set_id`, rows with minted/kept `row_key`).
- Audit `param_set.updated` (actor = sub, tenant): `{workflow_id, step_id, param_set_id,
  previous_param_set_id, rows, login_policy, added_row_keys, removed_row_keys}` — no values.

## Tests (PG 5434, `-n 0`)

- `test_teach_rec_map_compile.py` 29 passed · `test_teach_rec_map_param_sets.py` 15 passed.
- Red-when-removed, verified by mutation (7/7 red): child ids stable · merge `PartsMissing` ·
  profile key (3-part hash) · isolated vs default swap · frontier collect · `load_workflow_def`
  wiring · one-shot default profile.
- Touched-module regression (69 files: spec_workflow / dag_scheduler / frontier / merge /
  load_workflow_def / DAGScheduler users): 952 passed, 7 failed →
  - 3 **pre-existing on HEAD `5f65119`** (proved in a detached worktree): `test_column_flow_gate::…carry_no_column_ops`,
    `test_er2_operation_provenance::test_concat_join_and_reconcile_union_all_contributing_sources`,
    `test_spec_workflow::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output`.
  - 2 caused by **S1-E's notify change** (`step_vocab.py` / `activity_graph.py`, not mine):
    `test_step_vocab::…route_by_spec_presence`, `test_device_action_step::test_the_onboarding_lane_double_compiles_to_the_golden_s_steps` (`notify_send` vs None).
  - 2 mine, fixed by the two test edits listed above (now green).
- `ruff` clean on my files except a pre-existing F401 in `spec_workflow.py:889` (same on HEAD).
  `scripts/lint-guardrails.sh` (whole repo): exit 0, no finding on my files.
- Context7: n/a — no new library API (prometheus `Counter`, temporalio `ApplicationError`, pydantic
  `Strict*` already used in repo); versions `unverified` (unchanged lockfile).

## Decisions (autonomous)

- AD-S1C-1: expansion at **run start** in `load_workflow_def` (I/O allowed, recorded in history),
  not at activate — N is data, so the stored definition keeps one map step; replay never re-reads.
- AD-S1C-2: the map resolves its list by (tenant, workflow, map step) ACTIVE row; `over.param_set_id`
  is informational (an edit mints a new `wps_` id, so a pinned id would go stale).
- AD-S1C-3: the body skill is expanded per row too (`fetch_0[i]`) so each file becomes a table
  through the existing `device_download` path — no change to `activities/device_download.py`.
- AD-S1C-4: stored step `type` stays `noop` (+ `kind`) because `dsl.StepType` (not mine) has no
  `map`; every engine refuses an unexpanded map by name instead of no-oping it.
- AD-S1C-5: profile/map_item travel in the machine step's `inputs` (S1-D handoff reads
  `inputs.profile`); `map_item` also carries `step_id` (the map id) for `RunMapItemEvent`.
- AD-S1C-6: profile key hash input = `"|".join([tenant, workflow_id, map_step_id, row_key])`;
  a part containing `|` or empty fails loud.

## REQUESTS TO OTHER OWNERS

1. **S1-D (`activities/edge_dispatch.py`)**: when `inputs.map_item` is set, call
   `map_step.publish_map_item(run_id=, item={**map_item, "child_step_id": step_id}, status=…, tenant_id=)`
   with `running` at queue, `ok` on success, `failed` / `account_mismatch` / `awaiting_login` on those
   outcomes (the metric `agentos_map_items_total{status}` is inside it). Lift `inputs.profile` and
   strip `inputs.map_item`/`inputs.profile` from the job payload if you don't want them on the wire.
   Child step ids contain `[` `]` — check `artifacts.mint_object_key` keeps them S3-safe.
2. **S1-F (stream contract)**: event name is `map_item`, data = `RunMapItemEvent`.
3. **T-8 composer (Stage 2)**: emit the DSL shape above; name the consumer input like the body output.
4. **trial_runner owner (D-9)**: a stored definition now may hold a `kind: "map"` noop step — trial
   must use ≥ 1 row's evidence for it (it is not expanded outside a run).
5. **S1-E**: `step_vocab`/`activity_graph` notify change reds `test_step_vocab::…route_by_spec_presence`
   and the `mcp_onboarding` golden test (above).
6. Machine-side profile deletion for `removed_row_keys` (contract: "scheduled for deletion on the
   machine") is not implemented server-side — the audit row carries the keys; owner T-7/S1-D.

## Debt (for the orchestrator to ledger)

- P3: `map_step.py` sits exactly at the 500-LOC budget — split publish/metric out if it grows.
- P3: the contract validator does not see the folded body skill (it lives inside `map.body`);
  body ops are not re-checked by `contract_validate` at activate.
- P3: concurrent first PUT on a map with no list can hit `uq_workflow_param_sets_active_step` → 500
  (no 409 in the contract); rare, single-editor UI.
- P2 (pre-existing, proved on HEAD): the 3 red tests listed above.
