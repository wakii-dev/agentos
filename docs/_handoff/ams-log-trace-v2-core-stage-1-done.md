# ams-log-trace-v2-core — stage 1 done

## #1852 — pack reads the deployment environment as DATA (`${deploy.env}`)

**Mechanism (new, generic, install-time).** A worker pack references `${deploy.env}` in a workflow
`definition` / `triggers` (same scope as `${tenant.<name>}`). `loader.seed_worker_pack` binds it
before installing (`document = deploy_view(document, current_deploy_params())`), so it never
reaches the run DSL. One pack file serves CI and prod; no per-copy value.
- `services/runtime/workforce_seed/pack_deploy.py` (new, pure except `current_deploy_params`):
  `DEPLOY_REF`, `DEPLOY_PARAM_NAMES=("env",)`, `deploy_params`, `current_deploy_params`,
  `check_deploy_refs`, `bind_deploy_params`, `deploy_view`.
- `loader.py` (+2 lines: import + bind inside the existing `PackShapeError → PackValidationError` try).
- `pack_files.py::_validate_document` (+2 lines): `check_deploy_refs` at load.
- Test: `services/tests/test_pack_deploy_env.py` (16 pure tests).

**Evidence (existing setting, reused — no new env var).**
- `AGENTOS_ENVIRONMENT` already names the deployment: ONE reader `services/api/config_infra.py:229-242`
  (`get_deploy_environment`, default `development`); ONE vocabulary
  `services/api/config_environments.py:24-60` (`classify_environment` → `production` | `staging` |
  `ci` | `development` | `unknown`; `prod`→production, `uat`→staging). Consumers already:
  `services/runtime/browser_context_opts.py:60-139` (TLS bypass), dev-auth fail-safe.
- Prod sets it: `infra/helm/values-*.yaml`, `regions/values-*.yaml` = `"production"`;
  `scripts/deploy/preflight.sh:74-76` refuses anything but `production`; `render-helm.sh`/`deploy-prod.sh` pass it.
- Dev EKS (`agentos-{api,worker}/values-{local,dev-eks}.yaml`) does NOT set it ⇒ `development`.
  CI `env.ci` lives in DevOps GitOps (not in repo) — its value is **not checked** from here.
- Why not `tenant_params`: `pack_v2.py:234-261` is `{tenant: {name: value}}` inside the pack file,
  identical in every deployment (that is why ams-log-trace fixes `log_env: "ci"`, pack `_comment` line 6).
- Precedent for deployment-varying pack data bound at install from settings: aegis `base_url`
  (`writers.py:85-154`, `AGENTOS_MCP_AEGIS_BASE_URL` overrides the pack's mock URL).
- Pack sync runs in the **API** process (`services/api/_app_bootstrap.py:259-270`, `pack_sync.start_background`)
  and the manual `scripts/seed_worker_pack.py`; both bind with that process's environment.

**How the pack should reference it (later stage, not done here).** Replace `'${tenant.log_env}'` with
`'${deploy.env}'` in the 4 retention `expr`s (`packs/ams-log-trace.json` ~l.1223-1235), drop
`tenant_params.fptshop.log_env` + the `_comment` gap line, and key `log_index_registry.env` with the
TIER names `ci` | `staging` | `production` (+ `development` rows if dev EKS should resolve) — NOT
`uat`/`prod`; the binding is the classified tier, never the raw variable.

**Fail-loud.** Unknown name (`${deploy.region}`) ⇒ refused at load. Reference installed where
`AGENTOS_ENVIRONMENT` classifies `unknown` (typo) ⇒ `PackValidationError` at install.

**DevOps / env.ci (requirements only).** The service that runs pack sync (api; set it on worker too
for consistency) must have `AGENTOS_ENVIRONMENT` = `ci` on the CI cluster (`env.ci`), `production`
on prod (already via helm values). Verify 3 tiers (ConfigMap → Deployment `env:` → pod env). Note:
`ci` is also read by the TLS-bypass allowlist and refuses dev-auth — intended semantics.

**Gaps.**
1. Unset ⇒ `development` (documented default): a CI cluster missing the key binds `development`
   silently. Today the pack's retention expr then yields `0` (`or [0]`) — the pack should fail loud /
   flag when no registry row matches (data-side, later stage).
2. Already-installed instances re-bind only on the next pack sync/reseed (fingerprint is of the
   source document, so an env change alone does not trigger a resync).
3. `${deploy.*}` binds only workflow `definition`/`triggers` (not `mcp_servers`, tables).

**Exit gate.** `ruff check services/runtime/workforce_seed/ services/tests/test_pack_deploy_env.py`
→ All checks passed. `pytest --noconftest -o addopts='' services/tests/test_pack_deploy_env.py
services/tests/test_ams_log_trace_pack.py` → 53 passed (conftest needs PG; `--noconftest` = pure only).
No raw env read in new code (grep `os.environ|getenv` = none). Chưa kiểm: `scripts/test-eks.sh`
(PG suites incl. `test_workforce_seed_pack.py`, `test_dwf_lib_pack_v2.py`) — tạm miễn G13
(local-overrides), sẽ chạy ở chốt chặn trước commit/MR.

## #1850 — `reconcile` time-window match (R-8 / R-15), no new op kind

**Contract (optional params on the existing `reconcile` op).** `time_fields: {left, right}` (time
column on each side) + `time_window_seconds` (number ≥ 0) — both or neither (schema
`dependentRequired` + runtime check). With them: rows pair on the key AND
`|left.time − right.time| ≤ window`, each row used at most once, candidates taken nearest-time
first, ties by input order (left row, then right row). Unpaired rows ⇒ `missing_right` /
`missing_left` (a repeated key no longer multiplies matches). Same columns / `_match` values as
before + `_time_delta_seconds` (abs seconds; NaN on unmatched rows). Time = ISO-8601, explicit
offset honoured, NO offset ⇒ UTC. Empty / unparseable value or absent time column on a non-empty
side ⇒ `OperationError` naming side + column (fail loud; an empty side gets its time column like
keys). Both absent ⇒ the old code path, unchanged.
- `services/runtime/operations/_time_window_match.py` (new, 108 LOC): `window_params`,
  `with_time_column`, `pair_ids`, `TIME_DELTA_COLUMN`. Mechanism: a per-row pair id appended to the
  join key, so the ordinary outer join + lineage + compare logic is reused.
- `services/runtime/operations/reconcile.py` (140 → 167 LOC, budget 500).
- `services/runtime/specs/schemas/operation_kinds.schema.json` `params_reconcile`: + `time_fields`,
  `time_window_seconds`, `dependentRequired`.
- `packs/library-reconcile.json` 1.3.0 → **1.4.0**: + `keyed_reconcile@1.1.0` (1.0.0 + optional
  `time_fields`, `time_window_seconds`; NO library key ⇒ generator stays on 1.0.0; 1.0.0 untouched).
- `packs/trials/library-reconcile.json`: + case `keyed_reconcile@1.1.0` (duplicate key, nearest
  wins, outside window, naive ⇒ UTC, 2 refuse cases) — passes `case_trial`.
- No version-assert test on library-reconcile's pack_version existed (grep), none changed.

**Evidence.**
- `services/tests/test_reconcile_time_window.py` 13 passed (window match + delta, outside ⇒ both
  missing, one-to-one with duplicates, nearest wins, tie by order, naive ⇒ UTC, compare_fields on
  pairs, no-window ⇒ identical frames ×3, bad time, missing column / half config, empty side).
- Byte-identical vs HEAD: old `reconcile.py` (git show HEAD) vs new on 48 param × input combos
  (compare_fields, tolerance, key_normalize, on_mismatch, empty sides, NaN keys) —
  `assert_frame_equal` + `attrs` equal (scratch script, not committed).
- Reconcile-related suites (`--noconftest`): 611 passed, 1 skipped; reds all PG/fixture-only.
- Chưa kiểm: PG — `test_group_key_reconcile.py::TestActivateGroupKeyReconcile` (4),
  `test_s2b/s2a/dwf_s1_library_defs` publish tests, `test_pack_catalog_reseed` (2),
  `test_s3_w2_pack` (2), `test_s1_w3_pack::…publishes` — tạm miễn G13 (local-overrides), chạy ở chốt
  chặn trước commit/MR.
- Pre-existing red (HEAD, without this change, checked on a `git archive HEAD` copy):
  `test_s1_w3_pack.py::test_the_pack_only_fills_the_generated_draft` (extra server
  `jira-requester-read`) — unrelated.
- Chưa kiểm: `scripts/lint-guardrails.sh --staged` (nothing staged; no commit in this stage).

## #1851 — reuse the saved result table of an earlier run (R-14)

**Research (reuse, no 2nd store).** Step outputs already persist per run: `run_steps.outputs_json`
(+ resolved `inputs_json`), written once by `Store.step_finished` (`store.py:505-530`; DDL
`migrations/_core_ddl_lifecycle.py:204-222`, `runs` 176-193, both carry `tenant_id`). Big frames
spill to `runs/<run_id>/spill/…` (`perf/table_transport.py:221`), swept by
`artifact_retention.py` per data-class days; DB rows are never deleted (no `DELETE FROM run_steps`).
`run_result_tables.py` already reads a run's declared `result_steps` table from those rows. No op
reads another run today (`read_ref` = object refs, `comment_staleness` = row logic, `dataset_*` =
period datasets keyed by portal/business_date — wrong shape, would copy evidence a 2nd time).
**Mechanism (new, generic, no new op kind, no migration):** live capability `prior_run_table`
(`specs/live_capabilities.py`, `generic_resolvable`, new flag `allow_empty`) + activity
`activities/prior_run_table.py` (registered in `activities/__init__.py`), dispatched by the
existing `resolve_live_fetch_data` (run path `workflow.py:977`, trial path too). The resolver now
threads an EMPTY frame when the capability `allow_empty` (else still raises on 0 rows).
**Selection:** newest `runs.status='succeeded'` run, same `tenant_id` + `workflow_id` as the current
run, `run_id <>` current, where THIS step succeeded with the same resolved input `anchor_input`
(`run_steps.inputs_json ->> anchor_input`) AND step `step` succeeded; optional `max_age_days`.
Rows get `_saved_run_id`, `_saved_finished_at`; a hit is audited `workflow.prior_table_reused`.
**Guards (fail-closed):** no tenant / current run missing / run of another tenant ⇒ raise;
`step` ∉ the pinned definition's `result_steps` ⇒ raise (only a table the workflow already shows,
never raw MCP output); empty anchor ⇒ `[]` without querying; >50 000 rows ⇒ raise; spilled table
expired ⇒ raise (fail-loud). Params validated by `validate_live_config` (strict).
**Pack use (later stage; `packs/ams-log-trace.json` untouched):** publish a library skill
`prior_run_table@1.0.0` (skill_type `fetch`, one op `{kind: fetch, params: {source: live,
access_method: prior_run_table, params: {step, anchor_input: "anchor", max_age_days?}}}`, output
`rows` table) — e.g. library-table 1.14.0 + trial case with a `fetch_data` fixture. Pack step
`s00_saved` (deps []), inputs `{anchor: "${order_code || payment_trans_code || ''}"}`, params
`step: "s04c_timeline"` (redacted timeline: ts/method/path/status/employee_code/log id). s01a adds
`saved_rows` (count of `s00_saved.rows`); s01b gets rule `use_saved` = log source expired (fully)
AND saved_rows > 0, ordered before `log_expired`; live sources still in retention ⇒ `search`
(fresh evidence wins). In `use_saved`, a guarded step re-emits `s00_saved.rows` as the timeline
(s04c stays skipped ⇒ the next reuse still points at the ORIGINAL live-evidence run, no laundering);
s06/s07 cite `_saved_run_id` / `_saved_finished_at` ("dùng kết quả đã lưu ngày …").
**Tenancy proof:** tenant comes from the activity (`runs.tenant_id`, `workflow.py` run_skill_spec);
the scope query re-reads the current run and refuses a mismatch; the find query binds
`r.tenant_id = %s AND r.workflow_id = %s` (parameterized); tests assert both
(`services/tests/test_prior_run_table.py`, 11 pure tests).
**Gaps:** (1) Chưa kiểm: PG — the find SQL (JSONB `->>`, `make_interval`) runs only at the commit
gate (`scripts/test-eks.sh services/tests/test_prior_run_table.py` + a PG case to add). (2) The
capability shows in the FE live-source picker (`list_live_capabilities`) — acceptable (generic), but
B may want it hidden. (3) Inline (non-spilled) saved tables live as long as `run_steps` rows (no DB
retention sweep) — existing behaviour, not widened. (4) Prior runs pinned to an older definition
version are accepted (same workflow id); add a version check if the timeline shape changes.
(5) No library skill / usage-param substitution into nested op params verified yet.
