# cowork-sheet-row-enrich — Stage 2b · agent H1 done (page read per sheet row, server half)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md`.
> 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash.
> Harness: **Context** (plan grounded on the sheet profile + a page-reader profile) · **Orchestration**
> (generic Process-IR compiler, no per-case composer) · **Tool** (platform-made reader recording) ·
> **Governance** (read grant before any run; canonical activate + `POST /runs` gates).

## 1. Files

| File | Change |
|---|---|
| `services/runtime/ai/page_read_plan.py` (new, 316) | public API: `propose`, `start`, `PageReadProposal`, `PermissionRequired`, `ProposalNotFound`, `PROPOSAL_KEY` |
| `services/runtime/ai/page_read_plan_sheet.py` (new, 164) | pure: `match_sheet` (link column → majority host → reader profile → targets/stamp/note), `plan_ir` (the IR) |
| `services/runtime/ai/page_read_plan_cards.py` (new, 76) | pure: `sheet_preview`, `work_plan` card dicts |
| `services/runtime/ai/page_read_plan_recording.py` (new, 111) | reader recording provisioning (`provision`, `param_schema`, `READER_STEPS`) |
| `services/runtime/ai/process_ir/compile_input.py` (new, 129) | generic: `compile_map_source` (moved out of `compile_dag.source` + input-fed map), `stamp_page_reader`, `output_template`, `run_input_of` |
| `services/runtime/ai/process_ir/compile_dag.py` (499→486) | `source()` delegates the mapped branch; one-shot device source gets `page_reader`; `outputs()` compiles `Output.template` |
| `services/runtime/ai/_device_map.py` | `build_map_group(..., over=None, on_item_error="fail")`; `MAX_ITEMS=500` static mirror + `max_items()` = `get_map_max_rows()` used by `iterate_of` (#8) |
| `services/runtime/activities/device_download.py` | #1: `load_device_table(..., page_reader=, map_row=)` branch BEFORE the sniff; caller passes `params.page_reader` + `inputs["_map_row"]` |
| `services/runtime/operations/report.py` | #3: `diff=[]` sink to `render_delivery` when a deliverable is `update_by_key`; returns `RowUpdateReport(ReportArtifact)` (+`diff`, `summary`) |
| `services/api/_teach_activation_extras.py` | #8: `_validated_param_sets` skips maps with `map.over.input`; copy "tối đa {get_map_max_rows()} dòng" |
| `services/runtime/devices/replay_test.py` | `origin_mismatch` keeps its own code (422, `OWN_CODE_REASONS`); **(F2 request)** job payload carries `effect` |
| **(F2 request, outside list)** `services/runtime/devices/session_probe.py` | `targets_for_workflow` skips capture-only recordings (`_capture_only`, same rule as extension `isCaptureOnly`) |
| `services/tests/test_page_read_plan.py` (14), `test_page_read_plan_run.py` (3), `test_page_read_plan_jobs.py` (5) | new |
| **(outside list)** `services/tests/test_teach_rec_replay.py` | 2 assertions pinned `"effect" not in payload` for a test replay — the F2-requested contract change; now `payload["effect"] == "write"` (still no `confirm`) |
| `routes_teams_activate.py`, `spec_workflow.py`, `process_ir/**` other files | **not changed** (not needed) |

## 2. API (exact, for H2)

```python
from services.runtime.ai import page_read_plan as prp

prp.propose(conn, *, tenant_id: str, user_sub: str, attachment: dict, text: str | None
            ) -> prp.PageReadProposal | None
await prp.start(conn, *, principal, tenant_id: str, proposal_id: str) -> {"run_id", "workflow_id"}
```
- **`start` is `async`** (the canonical activate + run-start doors are coroutines).
- `conn` = the chat surface's `dict_row` psycopg connection; used for the grant read
  (`site_grants.read_origins_for(store, conn, …)`). Everything else goes through the app store /
  teach-session store's own connections.
- `attachment` = the `chat_attachments` row (needs `attachment_id`, `object_key`, `filename`, `sha256`).
  `object_key` must be under `tenants/<tenant>/` (`ObjectKeyScopeError` otherwise).
- `propose` → `None` when: no link column with ≥1 valid link · no reader profile for the column's
  majority host · no reader field (label/aliases, `alnum_key_vi` fold) names an existing header.
  An unsupported workbook raises `sheet_profile.WorkbookUnsupportedError` (`ValueError`, `.code`) —
  H2 phrases it.
- `PageReadProposal` (frozen): `proposal_id` (`prp_`+16 hex), `profile_id`, `origin`
  (`site_grants.normalise_origin("https://<majority host>")`), `link_column`, `sheet`,
  `targets` (tuple of `{field, header, label}`), `stamp_header` (the one `date` column, else the
  one whose name says "cập nhật/update", else `None`), `note_header` (existing folded match of
  "Ghi chú cập nhật", else that name — created), `row_count`, `sheet_preview`, `work_plan`,
  `plan_hash` (sha256 of canonical `{ir, file{object_key, sha256}}`), **plus** `teach_session_id`,
  `attachment_id`. `.as_dict()` / `.from_dict()`.
- `work_plan` steps: `read_file` (self/Q0) · `<device step key>` (Q1, `origin`, `reader`=profile id,
  badge `permission` without a live read grant, `self` with one) · `verify` (self/Q0) ·
  `write_copy` (self/Q0). `readiness = {ok, missing:[{step_key: <device step>, text: "Cho phép em đọc
  trang <host>"}]}`. Re-calling `propose` (same file + sentence) returns the stored proposal with
  readiness re-derived for the current grant state. Both cards pass `chat_card_schema.validate_card`.
- `start` errors: `PermissionRequired(origin)` (`.origin`) · `ProposalNotFound` (unknown / someone
  else's / malformed — same error) · the canonical `workflow_problem` HTTP exceptions of
  `routes_teams_activate.activate` and `routes_runs.start_run` (gates, run permission
  `runs.trigger`, sessions, object key scope…). Idempotent: a second call returns the stored run.

## 3. Where the proposal persists
A **teach session** (`team_sessions`, owner = `user_sub`, name `"Cập nhật chỉ số – <file stem>"`):
- composed through the generic pipeline and written by `process_ir.compose.persist` (→ `mutate_draft`,
  draft_version, `draft_patch` event): `team_proposal`, `skill_specs`, `current_graph`,
  `process_ir = {ir, patches:[], turns, dry_run_clock, derived_questions, …, origin:"page_read_plan"}`;
- the reader recording bound to the device step by `step_recordings.bind` (`teach_step_recordings`,
  `recorded_here=False`), hydrated into the proposal cards by `persist`'s recording binding;
- blob key `page_read_plan` = `proposal.as_dict()` + `object_key`, `run_input`, `device_step`,
  `recording_id`, `workflow_name`, `output`, and after `start` `run = {run_id, workflow_id}`.
- `proposal_id = "prp_" + <the 12 hex of ts_…> + plan_hash[:4]` ⇒ `start` resolves the session with
  `get_scoped` (no new index/table). Re-propose idempotency scans the owner's 50 newest drafts.
- Chose this over `chat_confirm.park_confirmation` (`human_tasks`, 15-min TTL, consumed once, owned by
  H2's confirm flow): the plan must outlive the confirm TTL and be the draft the activate gate reads.

## 4. Definition + run inputs (as compiled)
IR (platform-composed, `page_read_plan_sheet.plan_ir`): `src_sheet` (upload, `sample_file`) ·
`src_pages` (device_recording, `page_reader`, `map_over = {over_param:"url", from_input:"src_sheet",
column:<link col>, on_item_error:"collect"}`) · `out_copy` (xlsx, input `src_pages`,
`template = {source:"src_sheet", mode:"update_by_key", sheet?, key{header:null, from:"__row_key",
kind:"sheet_row"}, set[{header, from, approx_from, reason_from, label}], stamp?{header},
note{header, create:true}}`) · param `url` (iterate).
Compiled (sample file): upload skill `list_social_post_xlsx` (input **`list_social_post_xlsx_upload`**
= the run input; slug of the file name) → map `trang_cua_tung_link_map` (`over = {input: <run input>,
column:"Link", key:"sheet_row"}`, `on_item_error:"collect"`, `login_policy:"shared"` by
`map_items.compile_item_config`; body fetch op `params.page_reader`; device `recording_id` = the
provisioned one) → merge concat → `report_output` (deliverable `template.input` = the run input).
**Run inputs** = `{<run_input>: <attachment object_key>}` (+ the canonical `chain`/`initiator` that
`routes_runs.start_run` adds). Step key of the device step = `trang_cua_tung_link` (slug of
`page_read_plan_sheet.PAGES_NAME`).
Report step outputs (`RowUpdateReport.public_dict()`): the usual artifact keys **+ `diff`**
(`[{row_key, label, field, old, new, approx, note}]`, H7/H10) **+ `summary`** `{ok, partial, failed,
total}` (from `__read_status`; a failed collect row counts `failed`). Terminal `partially_failed`
comes from `map_items.terminal_status` (E).

Reader recording (`page_read_plan_recording.provision`): owned by a personal `fetch` skill
`skl_pr_<sha256(tenant|user|profile|origin)[:16]>`; steps `[navigate ${url}, capture_page page.html]`,
`target_url = origin`, `effect='read'`, `status='active'`, `dynamic_param_config` = v2 schema with ONE
`iterate` param `url` (bind seq 0 `url`, through `recording_params.validate_schema`). Idempotent per
tenant×user×profile×origin. No store function creates a recording (all writers INSERT inline) ⇒
parameterised INSERT with the writers' column set.

## 5. Exit gate (real output)
```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_page_read_plan*.py \
    <39 existing test files of every edited module: test_process_ir_{compile,explain,exam,validate,compose,
    ground_columns,derive}, test_teach_rec_{gc_map_gate,pa_compose,r6c_fold,rev3,r2x_placement,s3m_compose,
    compose,map_compile,replay,s3k_evidence,trial,pb_map,s2l_activation,map_param_sets,pe_review,s2l_replays,
    probe,s3k_probe_runner,s3k_probe_url,rev2,pi_dispatch}, test_device_action_step,
    test_edge_dispatch_download_table, test_report_{path_scoping,delivery,projection,template,
    output_validation}, test_template_update, test_replay_payload_download_dir, test_trial_runner> -q -n 0
696 passed, 2 warnings in 87.72s
$ .venv/bin/ruff check <15 changed files>          → All checks passed!
$ bash scripts/secret-scan.sh <15 changed files>    → BLOCK=0 WARN=0 INFO=0 CLEAN
$ bash scripts/lint-guardrails.sh | grep <my files> → (none)
LOC: page_read_plan 316 · _sheet 164 · _cards 76 · _recording 111 · compile_input 129 · compile_dag 486 ·
_device_map 391 · device_download 170 · report 202 · _teach_activation_extras 325 · replay_test 339 ·
session_probe 414 · tests 352 / 181 / 104 (all within budget).
```
Red-when-removed (mutation, each restored — `scratchpad/mut.py`):
```
grant refusal                    -> 1 failed   (test_start_refuses_without_a_read_grant)
update_by_key wiring             -> 2 failed
map over.input                   -> 8 failed
page_reader on body              -> 3 failed
device_download page_reader      -> 2 failed
report diff                      -> 1 failed
replay_test effect               -> 1 failed
origin_mismatch code             -> 1 failed
probe capture-only               -> 1 failed
extras input map                 -> 1 failed
```

## 6. Deviations / gaps for the orchestrator
1. **IR contract (`contracts/schemas/process-ir.schema.json`, closed) not amended** (contracts/** off
   limits): the compiler now reads `Source.page_reader`, `ProcessIrMapSpec.{from_input, column,
   on_item_error}`, `ProcessIrOutput.template`. They are platform-composed (never LLM-filled); the
   compose path used here (`compose_from_ir`) does not schema-validate, but `ir_edit`/`validate.
   schema_issues` would flag them on a later clarify/edit of such a session. Needs a contract
   amendment (+ `make contracts-gen`).
2. Grant check before activation only; a revoke between start and the job is the host's job (F2).
3. Running needs the person's machine to have a download folder grant (`capture_page` ⇒
   `download_target`, F1): readiness does not list it yet (`download_grant_missing` surfaces at run).
4. `start` sets no `owner_sub` on the workflow (`activate_workflow` does not); visibility is the
   `personal` column default, `created_by` = username.
5. `session_probe.py` edited at the coordinator's request (F2 finding), outside the original list.
6. Activation goes through `routes_teams_activate.activate` directly (no `worker_id` / exam door of
   `routes_teach`) — the personal Cowork lane has no digital worker; same as the Portal-v2 facade.
