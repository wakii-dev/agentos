# ams-log-trace-v2-core — stage 2 done (wire #1850/#1851/#1852 into the pack)

Branch `feat/1850-log-trace-v2-core` (worktree `tmp/wt-1850`, stacked on feat/1846 = MR !329). No commit.

## Files (stage 2)
| File | Change |
|---|---|
| `services/runtime/workforce_seed/pack_deploy.py` | `deploy_params` now binds the tier `unknown` too (orchestrator decision: unknown ⇒ run-time `env_unknown`, no longer refused at install). `bind_deploy_params` still fails loud on a missing value. |
| `services/runtime/workforce_seed/packs/ams-log-trace.json` | see "Pack" below |
| `services/runtime/workforce_seed/packs/library-table.json` | 1.13.0 → **1.14.0**: + `prior_run_table@1.0.0` (fetch, `source: live`, `access_method: prior_run_table`, params `{step, anchor_input: "anchor", max_age_days?}`, input `anchor` (source skill), output `rows`; NO `library_key` ⇒ the Teach generator never proposes it). |
| `services/runtime/workforce_seed/packs/trials/library-table.json` | + contract case `prior_run_table@1.0.0` (fetch_data snapshot, refuse `max_age_days: "seven"`). |
| `services/runtime/skills/contract_trial_cases.py` | generic: a case may carry `fetch_data` `{op id: rows}` → `extra["fetch_data"]` (what the run's resolvers thread in). Needed: no live fetch definition could be trialled before. |
| `services/tests/_golden_fake_engine.py` | `compile_workflows(..., deploy_env="ci")` binds `${deploy.*}` with the seed's own `deploy_view`; records resolved step inputs (`step_inputs`, = `run_steps.inputs_json`); stamps `run.finished_at`; threads `fetch_data` from the new double. |
| `services/tests/_golden_fake_prior_runs.py` (new) | offline double of `prior_run_table`: answers from the engine's OWN run history (earlier cases), reusing `validate_live_config`, `check_step`, `table_records`; `max_age_days` not modelled (fail loud). |
| `services/tests/test_ams_log_trace_pack.py` | deploy-tier tests, env_unknown, use_saved rules, no-laundering, time window inside/outside + window pinned to the limits table (50 tests). |
| `services/tests/test_ams_log_trace_golden.py` | +4 tests: saved reply names the earlier run, reuse alone ⇒ log_expired, env_unknown golden, conclusions incl. claim_contradicted (14 tests). |
| `services/tests/test_prior_run_table.py` | + usage binding into nested live params (with / without optional), library def shape, contract case (15 tests). |
| `services/tests/test_prior_run_table_pg.py` (new) | PG test of the run-lookup SQL via `pg_store` (newest wins; other tenant/workflow/anchor/failed run/failed saved step/self never match; `max_age_days`; foreign-tenant run refused; audit row). **Chưa kiểm: PG.** |
| `services/tests/test_pack_deploy_env.py` | unknown ⇒ `{"env": "unknown"}`; missing value fails loud. |
| `services/tests/test_s2b_library_defs.py` | library-table version assert 1.14.0. |
| goldens `wf_ams_log_trace.jsonl` (11 cases), `wf_ams_log_trace_env_unknown.jsonl` (new, 1 case) | see "Goldens" |
| `docs/specs/ams-log-trace-worker.html` | Changelog "Bản 2.3"; "Phạm vi v1" rows R-8/R-15, R-14, Môi trường; Tasks T-3, T-5. |

## Pack (`ams-log-trace.json`, steps 24 → 26)
- **#1852 env:** `'${tenant.log_env}'` → `'${deploy.env}'` in the 4 retention exprs; `tenant_params.fptshop.log_env` dropped; `_comment[3]` rewritten. `log_index_registry` 1.1.0: `env` = tier — `development` + `ci` (CI indices/retention, CI does not set AGENTOS_ENVIRONMENT), `staging` (UAT), `production` (PROD); 20 rows. New s01a derivations `env_rows`, `env_ok`; `ret_*` = `(rows or ([0] if env_ok else [None]))[0]` ⇒ an unmapped env yields NULL, never a silent 0 (`ret_floor` uses `0 - max_ret`, null-safe). s01b rule `env_unknown` (anchor ok, env_ok 0) right after `missing_anchor`; every other non-anchor rule now requires `env_ok == 1`. s06 rule `env_unknown`; s06 facts `searched_sources`/`partly_expired` and s07 `win_from/win_to` got `|| 0` / `|| ''` (they are NULL on env_unknown — the run failed with UnresolvedReferenceError before).
- **#1850 window:** s05 → `keyed_reconcile@1.1.0`, `time_fields {left: ts, right: ts}`, `time_window_seconds: 600`. `log_trace_limits` 1.1.0 + column `match_window_seconds` = 600. **Gap:** an op param cannot read a table cell (`bind_tables` binds only whole tables into `inputs`; op params are install-time literals; `_substitute_scalar_params` only for `source: user` inputs) ⇒ the param is a literal and `test_s05_matches_within_the_time_window_from_the_limits_table` pins it equal to the table row. `expected_events` input got a `note` documenting `process_step, employee_code, ts` (ISO with offset; none ⇒ UTC). Result table s05 shows `ts_left`, `ts_right`, `_time_delta_seconds`.
- **#1851 saved evidence:** `s00_saved` (deps [], input `anchor: ${order_code || payment_trans_code || ''}`, `step: s04c_timeline`). s01a input `saved: ${s00_saved.rows}` → `saved_rows`, `saved_run_id`, `saved_at`. s01b `use_saved` = anchor ok, env ok, span ok, covered > 0, searchable == 0, saved_rows > 0 (before `log_expired`, which now needs saved_rows == 0); a source still in retention ⇒ `search` (fresh wins). New `s04s_saved_timeline` (column_derive on `s00_saved.rows`, guard `use_saved`, `saved_note`) + result step. s04b / s05 read `${s04_identify.rows_mapped || s04s_saved_timeline.rows_derived}`; s06 `search` rules → `scope in [search, use_saved]`; s07 actions `${s04c_timeline.rows_derived || s04s_saved_timeline.rows_derived || null}` and the reply adds ". Dùng nhật ký đã lưu của lượt chạy <run> (kết thúc <finished_at>) vì log nguồn đã hết hạn lưu". No laundering: s04c is guarded on live rows, so a use_saved run is never itself selected.
- **Usage params into nested op params (flagged unchecked by #1851):** checked — `skill_library._substitute` recurses dicts; `apply_params`/`bind_usage` give `{"step": …, "anchor_input": "anchor"}` (optional omitted, never `"${max_age_days}"`), integer type kept; `validate_live_config` accepts it (`test_usage_params_reach_the_nested_live_params`).
- **FE picker / hidden flag:** the capability IS listed by `GET …/fetch/live-capabilities` (`services/api/routes_teams_specs.py:55`, `list_live_capabilities`). `services/ui-v2/src` has NO consumer of that route (grep). `LiveCapability` has NO hidden/internal flag ⇒ nothing set, no FE change (B may want a flag later).

## Goldens
- `wf_ams_log_trace.jsonl` 11 cases: + `tw_expected_event_inside_time_window` (242 s ⇒ match, action_found), + `tw_expected_event_outside_time_window` (2942 s ⇒ missing_right + missing_left ⇒ **claim_contradicted**, closes a stage-3 gap), + `saved_evidence_reused_after_log_expired` (0001, as_of 2026-11-20 ⇒ use_saved, 0 log calls, evidence `no_tools`). It reuses the run of an EARLIER case (offline = engine history; on EKS = real history) ⇒ must stay after a succeeded 0001 case. `log_expired_no_call` moved to anchor 0003 (never has a saved timeline) — with 0001 it would now (correctly) reuse.
- `wf_ams_log_trace_env_unknown.jsonl`: compiled with `deploy_env="producton"` ⇒ env_unknown, no call, reply pinned.
- Results (offline): main PASSED decision_strict 1.0 / evidence 1.0 / 0 writes / 0 PII; `_broken` exits 1 (0.0); env_unknown 1.0.

## Exit gate (2026-11-05, local)
- `python -m json.tool` on ams-log-trace.json, library-table.json, trials/library-table.json: OK; jsonl 12 + 2 lines parse.
- `ruff check` on the 12 touched/new py: All checks passed.
- `pytest test_ams_log_trace_pack test_ams_log_trace_golden test_reconcile_time_window test_prior_run_table test_pack_deploy_env test_live_resolver test_live_capabilities test_s2b_library_defs --noconftest`: **156 passed, 1 error** (the error = `test_s2b_definitions_are_trialled_and_published_in_both_tenants`, fixture `pg_store` not found under `--noconftest`).
- Wider pure: pack lint / ict-log defs / display labels / pack_sync_plan / workflow_golden_run / s1e_compare / dwf_s1 + s2a defs: 449 passed, 2 errors (pg_store fixture).
- Fake-engine regression (all 42 files using `_golden_fake_engine`): 38 failed + 24 errors with my engine == the same list with the HEAD engine minus my 5 new tests that need it (diff: only my tests) ⇒ no new failure in other packs.
- `scripts/secret-scan.sh` on 16 touched files: CLEAN 0/0/0.
- Size: pack_deploy.py 106, contract_trial_cases.py 226 (budget 500); tests: _golden_fake_engine 711, test_ams_log_trace_pack 497, others < 200 (budget 800). None in the size baseline.

## Chưa kiểm (tạm miễn G13 — local-overrides, chạy ở chốt chặn trước commit/MR)
- PG: `scripts/test-eks.sh services/tests/test_prior_run_table_pg.py` (+ stage-1 PG list: library publish tests incl. `test_s2b_library_defs` publish, `test_pack_catalog_reseed`, `test_workforce_seed_pack`).
- E2E/real golden through the ingress; on EKS the reuse case depends on real history and the reply contains a real run id (not pinned in the golden).
- Whether the run API accepts inline rows for the `table` input `expected_events` (offline fake engine passes them through; Portal form has no table field).
- `scripts/lint-guardrails.sh --staged` (nothing staged).

## Open for orchestrator/B
1. `unknown` no longer refused at install (stage-1 behaviour changed per decision) — every `${deploy.env}` pack must carry its own fail-loud rule.
2. Window seconds duplicated param ↔ table (test-pinned) until op params can bind a table cell.
3. `max_age_days` unused by the pack (no bound on saved evidence age) — B may want one.
4. Capability visible to the live-capabilities API; no hidden flag exists.
