# ams-log-trace-multi-chain — stage 2b done (T-2, T-3 data, T-11, T-12: workflow 2.0.0)

> Spec `docs/specs/ams-log-trace-multi-chain.html` (R-5, R-7, R-8, R-12..R-18; AD-4..AD-8, AD-11..AD-17).
> Worktree `tmp/wt-2034`, branch `feat/2034-ams-log-trace-multi-chain`. Nothing committed.
> Everything below is pack DATA and existing generic ops. `services/runtime` was not touched in this stage.

## Files

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-log-trace.json` | wf `2.0.0` (49 steps, listed below). 6 Log Center servers + jira-write. Tables: `log_index_registry` 2.0.0, `log_trace_limits` 1.5.0, `log_source_identity` 1.1.0. Deployment: tenants fptshop + long_chau, `tenant_params.<t>.log_chains`. New inputs `order_created_at` and `log_chain`. |
| `packs/library-log-center.json` | **new**: `mcp_log_search`, `mcp_log_profile`, `mcp_log_views`, `mcp_log_errors` @1.0.0. Each is bound (`${server}`/`${tool}`), lists its `allowed_targets` (8 pairs per role, across ict/lc/vac) and has `on_tool_error: degrade`. The errors role also has `redact_items`. |
| `packs/library-ict-log.json` | **deleted** (retired). Its 8 per-source skills had no other user, and its 4 error skills named `ict-log-read`, which breaks the contract since T-4. Installed DB rows stay untouched. |
| `packs/sync/manifest.json` | `library-ict-log` → `library-log-center` |
| `packs/library-table.json` 1.25.0 (1.24.0 = #2035 table_row_window, rebased) + `packs/trials/library-table.json` | new skill `plan_time_slices@1.0.0` (output `slices`) + its contract case |
| `packs/ams-w2-order-payment-investigation.json` + `packs/authoring/…` (overlay) | SR-02.1 wf `1.2.4`: the hand-off now passes `order_created_at: ${s01b_get_order_check_snapshot.createdDate?}` |
| `tools/mcp_mock/fixtures/{ict,lc,vac}-log-read.json` | Search tools now honour `scope` as data: `fixture_by_argument [phrase, scope, from, to]`, and `<phrase>\|actions` holds the tier-A rows. HEAVY-TIMEOUT keys now carry `\|actions`. 0009: the REDIS GET is in no group or cell. HEAVY-TIMEOUT: profile 140+150 (one slice that times out), views 200+83. |
| `docs/specs/_tools/dwf_catalog.py` + **new** `dwf_catalog_logs.py` | 6 Log Center servers (read/errors × 3 chains) instead of the single ict row |
| `services/tests/_golden_fake_engine.py` | `mcp_call` resolves the bound server/tool, then runs `activities/mcp_target.check_target`, the same as the activity |
| golden `wf_ams_log_trace*.jsonl` | `ict-log-errors` mock server added. Values re-derived; every conclusion is unchanged (see below). |
| tests | Edited: `test_ams_log_trace_{pack,golden,completeness,error_message,real_shape,support_view}`, `test_ict_log_library_defs`, `test_mcp_mock_catalog`, `test_mcp_mock_selectors`, `test_s3_w2_sr021`. **New**: `test_ams_log_trace_multi_chain.py` (13 tests). |

## Steps of wf 2.0.0 (id → purpose)

`s00_saved` saved timeline (unchanged) · `s01e_events` expected-event times → seconds · `s01a_scope` sets the chain (`log_chain` or the tenant, limited to `log_chains`) and reads the registry rows for chain × env. It builds `sources` [{source, server, tool, profile_tool, views_tool, err_server, err_tool}] for the live ones, then the window (order_created_at → earliest event → date window / estimate), `win_*_arg` exact second +07:00, and retention · `s01b_scope` rules, adding `chain_off` and `no_source` · `s02p_profile` for_each source → profile (5m) · `s02q_profiles` produces cells per source, totals, `err_sources`, `view_sources`, plus `unavailable` + reason (auth/policy/timeout…) and `all_unavailable` · `s02r_cells` (table_unnest) · `s02s_slices` (plan_time_slices 300/300/40, partition source, carry server/tool) · `s02_search` for_each slice, scope=actions · `s02x1_status`/`s02x1_split`/`s02x1_halves`/`s02y1_search` = bisect round 1 · same for round 2 (`x2…`, `y2…`) · `s02x3_status` final outcome · `s02v_views` views page 1 · `s02u_pages` next page (needs `after` AND non-empty groups) · `s02w_views` page 2 · `s02f_found` gathers tier-A rows (deduped by id/ts/method/path/status per source), turns view groups into rows (`group_count`, `last_ts`, ≤ max_view_groups), accounts each source (profile total vs reads, see below), and computes final failed ranges and the view note · `s02g_lines` (table_unnest, carry source/source_total/source_unread) · `s02t_rows` = ONE normalise step (`log_source` from the column, `dup_view`) · `s02c…s03l, s03g, s04_identify` as before, on `s02t_rows` · `s03i_errors` for_each `err_sources` on `<chain>-log-errors` · `s03j_err_table` built from the for_each items · `s04c_timeline` adds `group_count`, `end_utc/end_vn`, `keep_key` · `s04s` (+ the same columns for old saved tables) · `s04b` counts lines (groups and dup GET lines do not inflate outbound/other/system/error) · `s04f_sorted` + `s04g_grouped` only run when `log_row > max_detail_rows`. They group write rows by (listed_action, employee, status); failed, system and view rows keep their own key · `s05*` unchanged · `s07a_derive` weights views by `group_count`, adds per-source coverage, `writes_rows`, `total_lines`, `unknown_views`, `grouped_note`, sessions → `journal` · `s07a_shown` (+journal etc., `listed` dropped: nothing downstream reads it) · `s06_conclusion` adds `log_source_unavailable` (chain_off/no_source, or all sources unavailable) · `s07_reply` opens with a numbers line, then the journal by session · `s08a/s08b` unchanged.

Grep proof (R-5): `grep -cwE "rsa_order|rsa_ecom|einvoice|payment_gateway|lc_rsa_order|lc_oms|lc_payment_gateway|vac_rsa_order" <workflow JSON>` → **0**. The source names appear only in the tables. The test `test_no_step_column_or_expression_names_a_log_source` pins this.

## Table schemas

- `log_index_registry` 2.0.0 columns: tenant_chain, service, env, **server, tool, profile_tool, views_tool, err_server, err_tool**, logger_family, index_pattern, retention_days, has_user_actions.
  - Rows: 16 ICT, plus LC `lc_rsa_order` / `lc_oms` / `lc_payment_gateway` (production only; retention 7/7/18) and VAC `vac_rsa_order` (production).
  - The LC/VAC index names are not settled yet: "chốt ở aegis T-6".
- `log_trace_limits` 1.5.0 adds pre_buffer_minutes 5, post_buffer_minutes 30, slice_target_hits 300, max_slices 40, es_timeout_seconds 10, bisect_depth 2, max_detail_rows 3000, max_view_groups 300, session_gap_minutes 15. max_calls goes from 8 to 40.
- `log_source_identity` 1.1.0 adds:
  - `lc_rsa_order`, `lc_oms`, `vac_rsa_order` → `none`;
  - `lc_payment_gateway` → `login_name` (fields.UserName). This is a new type, so it never compares with the order code.
- `log_action_catalog`: no LC/VAC rows. An unknown action shows as "chưa định danh".

## Decisions (for spec §Autonomous Decisions)

1. **Slices plan on `count`** (all lines, as the spec says), with a fixed interval of 5m and plan params that are install-time constants. A test pins them to the `log_trace_limits` values, because op params cannot read a table cell.
2. **Bisect** = 2 fixed rounds. `bisect_depth` from data can turn rounds off, but values above 2 have no effect. A slice shorter than 2 s is re-read whole.
3. **Item outcome**: a tool error (degraded) or `partial: true` counts as a failed read (orchestrator note 2). It is never complete.
4. **Views paging**: 2 fixed pages. The engine has no cursor loop. A page ends on no `after` OR on empty `groups` (orchestrator note 1). A source that still has groups after page 2 is named "đã gom, chưa liệt kê".
5. **Coverage per source** = profile total − (tier-A rows read without the GET family + group counts + `missing_path_count`), never below the per-call cut (total − hits).
   - `missing_path_count` is added separately (orchestrator note 3).
   - Failed GET lines appear in both tier A and the group; they are counted once.
6. Tier-A rows are deduped across slices and bisect halves by (id, ts, method, path, status).
7. A view group is a timeline row (id '', `group_count`).
   - It is **listed** only when the Catalog marks it change / key_read / system_key (OQ-7, e.g. continue-buying).
   - An unidentified group is counted as a view and named with its path (`unknown_views`, R-8).
8. **Errors are fetched for sources whose profile shows failed > 0**, instead of after scanning the rows. This avoids a comprehension over all rows (5000 ceiling).
9. **Window**: precedence is order_created_at > window_from (date input) > earliest expected event > estimate (old date way).
   - `to` = max(last event, ticket time = `_handoff.parent_started_at` or as_of 23:59:59) + post_buffer.
   - The date modes keep the old day bounds exactly, so the ICT goldens are unchanged.
10. **Sessions**: a new session starts when the gap between listed lines exceeds session_gap_minutes. The gap is measured on the first time of each collapsed run. Sessions are not split per person; the header names the people.
11. Every Log Center role uses `on_tool_error: degrade` ⇒ readiness never asks a tenant for another chain's key (AD-5, via `mcp_soft_read`). A missing key at run time ⇒ that source is unavailable, with the reason.
12. LC/VAC have production rows only (OQ-5). Tests turn a chain on by adding CI rows, which is a data change.
13. Retired `library-ict-log` (see Files).
14. `log_rows` now counts tier-A lines only. Views are reported as weighted counts.

## Deviations from 2.14/1.11 (golden before → after; all conclusions identical)

- Reply format: a numbers line, then the journal by session (R-18). The "— phần chưa đọc là các dòng mới nhất" clause is gone, because reads go by slice.
- GET lines are now view groups (R-15):
  - `log_rows` falls (10→4, 41→3, …);
  - continue-buying is listed with no log id;
  - views no longer borrow an employee via trace (0005 and 0007 breakdown: "không có mã NV: 1"). Trace lending now needs a tier-A line (#1855).
- Error tools are on `ict-log-errors` (R-7). Per-source search counts follow the slices: a source with no rows is profiled but not searched.
- 0009: the REDIS GET is dropped in the query (AD-14 C) ⇒ `system_rows` 3→2.

## Engine gaps (not hacked)

- **No per-tenant MCP server scope.** `mcp_servers[]` has no `tenants` key, so all 6 log servers install in both tenants.
  - Harmless for runs and readiness because of degrade (decision 11).
  - Still, the credential status view lists LC/VAC servers for fptshop.
  - Generic fix: `mcp_servers[].tenants` in `writers._seed_servers`, `instance_view` and the schema.
- **Op params cannot read table cells.** This affects plan_time_slices target/max_slices/interval and the bisect/page counts. They are pinned by tests.
- **No cursor loop in the engine**, hence 2 fixed view pages.
- `max_calls` is not enforced by any step; the call count is bounded only by max_slices + bisect + sources.
- **Expression ceiling of 5000 elements per comprehension.** Above about 5000 tier-A rows per source, `s02f` fails loud instead of grouping.
- **Credential re-binding needed.** Usage ids changed (`s02p_profile`, `s02_search`, `s02y1_search`, `s02y2_search`, `s02v_views`, `s02w_views`, `s03i_errors`), and `credential_system` `log-center` became `log-center-ict`, so the CI admin must re-bind the ICT key after deploy. Until then every ICT source ends as log_source_unavailable (auth).

## Exit gate (ran, `--noconftest -n 0`, per file)

| File | Result |
|---|---|
| test_ams_log_trace_pack | 57 ✓ |
| test_ams_log_trace_golden | 26 ✓ |
| test_ams_log_trace_completeness | 39 ✓ |
| test_ams_log_trace_error_message | 45 ✓ |
| test_ams_log_trace_real_shape | 22 ✓ |
| test_ams_log_trace_support_view | 28 ✓ |
| test_ams_log_trace_multi_chain (new) | 13 ✓ |
| test_ict_log_library_defs | 26 ✓ |
| test_mcp_mock_catalog | 297 ✓ |
| test_mcp_mock_selectors | 11 ✓ |
| test_library_packs_trial_green | 207 ✓ |
| test_library_contract_trial | 212 ✓ |
| test_mcp_bound_readers | 12 ✓ |
| test_mcp_bound_target | 22 ✓ |
| test_plan_time_slices | 29 ✓ |
| test_op_family | 5 ✓ |
| test_dwf_pack_lint | 40 ✓ |
| test_dwf_worker_pack_schema | 37 ✓ |
| test_mcp_mock_list_tools | 14 ✓ |
| test_image_ships_tool_contracts | 3 ✓ |
| test_s3_w2_sr021 | 21 ✓ (its stale version pin is fixed) |
| test_s3_w2_golden | 62 ✓ |

- Pre-existing reds, identical with my changes reverted or on clean ci: `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` (shop_value overlay drift) and `test_s3i_gen_platform::test_the_dispatcher_targets_every_published_route_workflow`.
- PG (not run here): `test_workforce_seed_pack` (18), `test_dwf_lib_skill_refs` (14), `test_mcp_catalog_aegis` (15), `test_mcp_gate` (7), and 1 each in `test_mcp_mock_contract`, `test_mcp_arg_constraints`, `test_dwf_s1_library_defs`, `test_wf_readiness`.
- `ruff check` on the touched Python: clean. `lint-guardrails.sh`: PASSED WITH WARNINGS, none on the touched files. JSON/JSONL: all valid.
- `scripts/pack_lint.py` on ams-log-trace: only `[rai]` remains, as on HEAD, and as `test_the_pack_lints_with_only_rai_left` pins. On library-log-center and library-table: 0 findings.
- Offline golden:

  | Golden | Before (clean ci, wf 1.11.0) | After (wf 2.0.0) |
  |---|---|---|
  | wf_ams_log_trace (29 cases) | decision 1.0 / evidence 1.0 / 0 writes / 0 PII | 1.0 / 1.0 / 0 / 0 |
  | env_unknown | 1.0 / 1.0 | 1.0 / 1.0 |
  | broken | exit 1 (decision 0.0) | exit 1 (decision 0.0), evidence 1.0 |

## Chưa kiểm
- PG pytest on EKS (`scripts/test-eks.sh`), the orchestrator runs it.
- Deploy + E2E on ci-agentos (R-9 comparison of saved CI runs, R-10).
- Mock pods (`tools/mcp_mock/selftest.py`): the mcp SDK is not in the local .venv.
- aegis T-6/T-10 (summarize/profile/scope on the real Log Center).
