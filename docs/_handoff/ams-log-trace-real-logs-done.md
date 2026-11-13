# ams-log-trace — log thật lần đầu (#1866, spec ams-log-trace-worker bản 2.4) — done

Branch `fix/1866-log-trace-real-logs` (worktree `tmp/wt-1866`, from origin/ci 171cf959). Not committed.
Trigger: first CI E2E on a real order (`run_40170c913b024b89`, rsa-v2 40 hits, rsa-ecom 4) failed
`GuardUnevaluable` at `s04_identify`.

## Root cause per group (G4.3)

| Group | Failure | Root (layer, file) | Why not caught before |
|---|---|---|---|
| 1 GUARD_UNEVALUABLE | `s01b… == 'search' and s03c_union.rows.0` unevaluable | Guard evaluator (Validation/Orchestration) `services/runtime/specs/guard.py::_rewrite` pasted `repr(value)` into the expression. The union of two sources leaves a missing cell; over the Temporal JSON boundary it is `NaN` ⇒ `{… 'employee_code': nan}` ⇒ `nan` not a name. A spilled table (`TableRef`) was worse: `.0` read `handle["0"]` = None ⇒ guard **silently false**. | The offline fake engine `_no_nan`s every step output (JSONB view), the real Temporal wire keeps NaN; mocks never spill (no run_id / S3). |
| 2 inbound vs outbound | rsa-v2 lines are mostly outbound calls (absolute URLs) ⇒ counted as unidentified user actions | Pack: s02t only tagged the source | Mock had only inbound relative paths |
| 3 employee_code absent | outbound / rsa-ecom lines have no employee field | Pack | Mock always had the field |

## Fix

1. **Generic, guard engine** (`services/runtime/specs/guard.py`): `table_aware` value reading —
   NaN/inf ⇒ None, frame envelope / frame ⇒ its rows, `TableRef` ⇒ row count (`table.0` = has a
   first row), a path INTO a spilled row ⇒ raise ⇒ unevaluable (fail-loud, never silent None),
   other non-literals ⇒ text. Gated `workflow.patched("guard-table-values-v1")` in `select_guard`
   and `barrier_skip` (in-flight runs replay the old verdict); dev executor / fake engine /
   readiness default on; `eval_guard` (pre-strict legacy path) unchanged. Supported "has rows"
   form stays `step.table.0`. New test `services/tests/test_guard_table_values.py` (6/7 red on the
   clean baseline — checked in a detached worktree at HEAD).
2. **Contract**: optional hit field `kind` (string|null) in all 4 tools' `output_schema`
   (`tools/mcp_mock/fixtures/ict-log-read.json`), library `_comment` + missions, test HIT_FIELDS;
   generated `docs/integrations/mcp-tool-contracts.html` rebuilt.
3. **Pack** `ams-log-trace.json` (existing skills only, no new op kind):
   - `s02t_*` (column_derive): normalise every field (absent ⇒ ''), `direction` = outbound if
     `kind == CoreService` or absolute URL, other if no method/path, else inbound;
     `target_service` = first host label; `path` = URL path; `svc_path` only for inbound;
     `trace_key` / `trace_ref` / `trace_any` for the trace lookup.
   - Orchestrator request — employee by trace: `s03d_trace_ref` (template_columns_select) →
     `s03e_trace_join` (path_template_lookup as a 1-1 exact-key lookup; 2 inbound lines of one
     trace ⇒ `ambiguous`, nothing inherited; `table_lookup` would multiply rows) → `s03f_rows`
     (template_columns_select, drops join columns) → `s03g_rows` (column_derive:
     `employee_code` own or inherited, `employee_from` = log | trace). Applies to every line
     without a code (outbound, other and an inbound of another service in the same trace).
   - `s04b`: counts inbound / outbound / other / with-employee; identified, unidentified and
     error only on inbound; `outbound_error_row` apart. `s06` uses `user_rows` (inbound) for
     action_found / no_action_in_log (reason text of no_action changed accordingly).
   - B 06/11 (main actions only): `s04c_timeline` keeps ALL rows + `ts_sec`, `action_label`
     ("Hệ thống gọi <service>"…); new `s07a_shown` (column_derive) keeps inbound rows with
     method+path that are catalog `is_user_action` or unidentified (R-8 queue), plus every
     inbound ≥ 400; drops outbound / other / catalog non-actions / duplicates (method+path+NV+HTTP)
     within `log_trace_limits.dedupe_seconds` (= 10, new table column); reply prints
     "Đã lọc khỏi nhật ký N dòng hệ thống/không có giá trị (…)" and "Chưa có mã NV trong log
     nguồn" when no line has a code; a line without code reads "chưa có mã NV", inherited
     "(theo trace)".
   - `s04s_saved_timeline` defaults the new columns for rows saved before this change.
4. Golden `wf_ams_log_trace.jsonl`: +2 cases on real-shape mock orders `00000TEST00000005`
   (mixed in/out, null-method line, inheritance by trace, a duplicate, a 500) and `…06`
   (rsa-ecom without employee) — 13 cases; o1 reply now omits 2 catalog non-actions
   (payment request, e-invoice) and o3 reason text changed. `_broken` still exits 1.

## Decisions / limits (autonomous)

- Unidentified inbound lines stay in the reply (R-8 "chưa định danh → hàng chờ") though B's list
  says "only user actions"; ask B if they should be hidden too.
- Kong gateway URLs give `target_service = kong-kong-proxy` (strictly "host's first label");
  the real service is the first path segment — a data rule if B wants it.
- `ts_sec` uses yyyyMMdd*86400 + seconds of day: a duplicate across UTC midnight is not merged
  (shown twice, never hidden wrongly).
- Offline golden runner never spills (no run_id/S3, threshold 512 KB
  `AGENTOS_TABLE_SPILL_THRESHOLD_BYTES`); the spilled-table guard is pinned by
  `test_guard_table_values` + `test_ams_log_trace_real_shape` (every has-a-row guard of the pack
  evaluated with a TableRef and with a NaN envelope).
- R-10 recheck in approval amendments uses `eval_guard_tristate` (now table-aware by default,
  ungated) — only differs on NaN / TableRef values.

## Evidence (offline, --noconftest)

`pytest test_ams_log_trace_pack test_ams_log_trace_golden test_ams_log_trace_real_shape
test_ict_log_library_defs test_mcp_mock_catalog test_guard_table_values
test_guard_evaluator_parity test_mcp_tool_contracts_doc` → 396 passed. ruff clean. secret-scan
CLEAN. Sizes: guard.py 368/500, test_ams_log_trace_pack 506/800, new tests 98 / 131.

Chưa kiểm: pytest PG (`scripts/test-eks.sh`), deploy, E2E on CI with the real order — tạm miễn
G13 (local-overrides), chạy ở chốt chặn trước commit/MR. aegis `kind` select = later MR (agentos first).
