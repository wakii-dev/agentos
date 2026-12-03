# run-rerun — stage 1 backend done (T-1, T-2, T-3, T-4 written)

> Spec `docs/specs/run-rerun.html` · branch `feat/2684-run-rerun` · worktree `tmp/wt-2684` · 2026-12-03
> Status: code + tests written, static gates green. **EKS pytest NOT run, blocked by infra (see ❌ below).**

## Files changed

| File | Change |
|---|---|
| `services/runtime/run_param_check.py` | `run_start_clock(..., at=None)`: optional frozen instant, which must carry an IANA zone (otherwise `ParamClockInvalid`). Default = now, same as before. |
| `services/runtime/session_runner_gate.py` | new `RERUN_OF_INPUT_KEY = "_rerun_of"`, added to `SERVER_OWNED_RUN_INPUT_KEYS` + `__all__` |
| `services/api/_run_start_service.py` | `assert_recording_params(..., at=None)` passes `at` through. Still 500 LOC (the same count as on `ci`). |
| `services/api/_run_start_flow.py` **new** | `start_run_flow(req, p, creds)` = the body of `start_run` moved verbatim, plus the `rerun_of` branch; `assert_input_objects_exist` + metric `agentos_run_input_object_check_total{outcome=ok\|missing\|error}` |
| `services/api/_run_rerun_service.py` **new** | `TERMINAL_STATUSES`, `stored_inputs`, `declared_inputs`, `user_inputs`, `file_keys`, `rerun_inputs_of`, `has_clock`, `rerun_clock`, `rerun_mode`, `load_rerun_source`, `assert_terminal`, `can_rerun`, `without_source_files` |
| `services/api/routes_runs.py` | `start_run` is a thin route; `RunRequest.rerun_of: str \| None`; canonical codes add `RUN_NOT_FOUND`, `VALIDATION_ERROR` (399 → 281 LOC) |
| `services/api/routes_v2_workflows.py` | `V2RunBody.rerun_of`, forwarded; upload ownership check skips the source run's own file keys (AD-4) |
| `services/api/routes_v2_runs_inputs.py` **new** | `GET /v2/runs/{run_id}/inputs` |
| `services/api/_v2_bootstrap.py` | registers `routes_v2_runs_inputs.router` (app.py is at 500/500, AD-7) |
| `services/api/_v2_shapes.py`, `services/api/routes_v2_runs.py` | `run_detail(..., can_rerun=)`, computed in `v2_get_run` |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` | `RunCreate.rerun_of` |
| `services/tests/test_run_rerun.py` **new** | 17 test functions (26 cases with parametrize) |
| `services/tests/test_{scheduled_run_dispatch,routes_sessions_runs_characterization,mcp_user_token}.py` | source-inspection pins now read route + `start_run_flow` (D-4 move, AD-9) |
| `docs/specs/run-rerun.html` | §Design Autonomous Decisions AD-1…AD-9 (only that paragraph) |

## Final API shapes

```
GET /v2/runs/{run_id}/inputs          perm runs.trigger + require_run_access
200 {"workflow_id": str, "has_clock": bool,
     "inputs": {<name>: <value>},                       # non-file values only
     "files": {<name>: [{"key": "tenants/…", "filename": "<basename>"}]},
     "dropped_inputs": [str]}                           # sorted
403 no runs.trigger / not the caller's run · 404 unknown · 409 RESOURCE_CONFLICT (not ended,
reason rerun_source_not_finished) · 404 WORKFLOW_NOT_FOUND (workflow no longer in caller tenant)

POST /runs  and  POST /v2/workflows/{wf}/run   body adds "rerun_of": str | null
200 {"run_id", "workflow_version_id"} + "dropped_inputs": [str] ONLY when rerun_of is set
source errors (problem+json, extensions.reason):
  404 RUN_NOT_FOUND (rerun_source_missing) · 403 PERMISSION_DENIED (rerun_source_forbidden)
  422 VALIDATION_ERROR (rerun_workflow_mismatch) · 409 RESOURCE_CONFLICT (rerun_source_not_finished
  | clock_invalid)
file gone (EVERY run with tenants/… keys, when S3 is configured): 422 detail list
  [{"loc":["body","inputs",<name>],"msg":"Tệp của ca trước không còn — chọn lại tệp.",
    "type":"param_invalid","key":<name>,"reason":"file_missing"}]
S3 error other than not-found: 503 DEPENDENCY_UNAVAILABLE

GET /v2/runs/{id}  adds "can_rerun": bool
audit  event_type "run.rerun_requested", run_id = new run,
       payload {"run_id", "rerun_of", "mode": "as_is"|"edited", "dropped_inputs": [str]}
run inputs_json of the new run: "_rerun_of": <source id>, "_param_clock" = source clock (or now)
```

FE cross-check: `services/ui-v2/src/lib/types.ts::RunInputs` / `api.ts::getRunInputs`,
`runWorkflow(id, inputs, {rerunOf})` use the same field names.

## Exit gate results

- `ruff check` on every changed/new Python file: **All checks passed**.
- `scripts/lint-guardrails.sh` (whole repo): rc=1 with 90 errors that were already there (e.g. legacy-name
  in `test_hr_07a_fptshop_pack_golden.py`). **None of them is in a file changed here.** Size
  budgets: routes_runs 281/400, routes_v2_runs 152/400, routes_v2_runs_inputs 46/400,
  routes_v2_workflows 183/400, _run_start_flow 242/500, _run_rerun_service 234/500,
  _v2_shapes 342/500, _run_start_service 500/500 (unchanged), test_run_rerun 459/800.
- `scripts/error_contract_inventory.py --check-baseline`: passed.
- `make contracts-gen` OK. `make contracts-check`: OK when run against a temporary index that has
  `contracts/` staged (`GIT_INDEX_FILE=<tmp> git add contracts/`; the real index was not touched).
  Against the unstaged tree it fails by design (`git diff` against the index). Stage
  `contracts/openapi` together with `contracts/generated` at commit time.
- Smoke without a DB (python, no pytest): `run_start_clock(at=)`, fixed-offset refusal,
  `rerun_inputs_of`, `rerun_mode` as_is/edited, "M-1:SOM" on the 2026-10-05 clock → `01/09/2026`,
  `assert_input_objects_exist` → 422 file_missing / pass / 503: all as expected.
- ❌ **`scripts/test-eks.sh` did NOT run.** `ECR get-authorization-token failed (profile agentos-dev)`:
  the current IAM user lacks `ecr:GetAuthorizationToken`, so the in-cluster test image cannot be pushed.
  The command to run once access is restored (rerun + 32 existing start-run / v2-run / clock /
  upload / RBAC files):

```
DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh \
  services/tests/test_run_rerun.py services/tests/test_run_trigger_server_owned.py \
  services/tests/test_run_start_not_runnable.py services/tests/test_session_gate_no_dispatch_pg.py \
  services/tests/test_er2_run_execution_options.py services/tests/test_run_form_derive.py \
  services/tests/test_start_run_session_required.py services/tests/test_tb_perm_runs_door.py \
  services/tests/test_routes_sessions_runs_characterization.py services/tests/test_version_pin_api_pg.py \
  services/tests/test_run_declared_numbers.py services/tests/test_temporal_fail_loud.py \
  services/tests/test_teach_rec_s2l_runstart.py services/tests/test_teach_rec_pb_clock.py \
  services/tests/test_v2_upload_access.py services/tests/test_mcp_user_token.py \
  services/tests/test_mcp_requester_identity.py services/tests/test_dwf_gate_runs.py \
  services/tests/test_multi_tenant_isolation.py services/tests/test_rbac.py \
  services/tests/test_run_detail_workflow_name_pg.py services/tests/test_run_outcome.py \
  services/tests/test_recording_binding_propagation.py services/tests/test_runs_list_filters.py \
  services/tests/test_session_death_reason.py services/tests/test_scheduled_run_dispatch.py \
  services/tests/test_api_route_prefixes.py services/tests/test_error_contract_foundation.py \
  services/tests/test_download_token_auth.py services/tests/test_run_step_notes.py \
  services/tests/test_kb_chat_viewer.py services/tests/test_intent_gateway.py \
  services/tests/test_ams_2201_w1_01_chat_confirm.py -n 4 -ra
```

## Test coverage (test_run_rerun.py, real app + cloned PG, Temporal = recorder)

run_start_clock(at) · `_rerun_of` server-owned · GET inputs filtering (`_handoff`/`_spawn_key`/
`_on_behalf_of`/`chain`/`_param_clock` hidden, `old_field` dropped, file → `files`) · as-is
re-run (values + file key + `_param_clock` + `_rerun_of` on row AND Temporal args, new id,
initiator = clicker, audit as_is) · "tháng trước" on the old clock → 01/09/2026 · client
`_param_clock`/`_rerun_of` dropped · edited ⇒ audit edited · newly required recording param ⇒
422 param_missing `branch`, no row · file_missing 422 no row, then 200 when present · S3 error
503 no row · approver (no runs.trigger) 403 + can_rerun false · co-worker / other-tenant run
403 no row · unknown 404 / running 409 / other workflow 422, GET inputs 409 · spawned
(ticket_poll) re-run: no `_spawn_key/_handoff/_on_behalf_of/_trigger`, parent_run_id NULL,
auto_run_failures unchanged · can_rerun table (9 statuses) · can_rerun false when workflow left
tenant · v2 door forwards rerun_of, source files exempt from upload registry, a NEW foreign file
still 403.

## Autonomous Decisions

AD-1…AD-9 are recorded in the spec's §Design. Short version: AD-1 `mode` = whether the filtered user
inputs are equal (compared before number typing). AD-2 "declared" = `definition_json.inputs`,
or derived from the steps when absent. AD-3 file inputs appear only under `files`. AD-4 the v2
upload-ownership check skips the source run's file keys. AD-5 canonical problem codes, each
with a `reason`. AD-6 `_rerun_of` is stamped into both snapshots. AD-7 the router is registered
in `_v2_bootstrap.py` and the S3 gate lives in `_run_start_flow.py` because of the LOC budgets.
AD-8 no new generic "required" check: R-3 is enforced by the run-door checks that already exist.
AD-9 three source-pin tests now read the moved body.

## Left / ❌

- ❌ T-4 has not run on EKS (blocked on ECR permission, above). Every test result is pending.
- Open for B (not built, AD-8): plain declared inputs marked `required` (text/date, not a
  recording param / number / pack table) are NOT enforced at `POST /runs` today, for rerun or
  normal runs. If B wants R-3 to cover them, it needs a generic check (behaviour change for all runs).
- `mode` may read `edited` when a client sends a declared number as text ("12" vs stored 12).
