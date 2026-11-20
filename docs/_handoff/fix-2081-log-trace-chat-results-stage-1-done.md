# fix-2081 — log-trace result in the chat — stage 1 done

> Issue #2081 · branch `fix/2081-ams-log-trace-worker` · spec `docs/specs/ams-log-trace-worker.html`
> (Changelog Bản 2.16, Tasks T-24) · 2026-11-14 · not committed.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-log-trace.json` | wf `wf_ams_log_trace` 2.0.1 → **2.1.0**; `s07a_derive` + `main_raw`, `main_table`; new steps `s07c_main_actions`, `s06b_result`; `result_steps` reordered (below). `pack_version` unchanged (1.0.0; only the workflow unit changed). |
| `services/tests/test_ams_log_trace_chat_results.py` | **new**, 4 tests (red on `ci` before the change: 3 fail, golden one has no s07c). |
| `services/tests/test_ams_log_trace_pack.py` | version pin 2.0.1 → 2.1.0. |
| `scripts/e2e/fixtures/pack_goldens.json` | `ref` text notes 2.1.0 (#2081). |
| `docs/specs/ams-log-trace-worker.html` | Changelog row Bản 2.16 + Tasks row T-24. |

No generic code changed.

## Steps added (existing skills only)

* `s07a_derive` (column_derive 1.1.0, version unchanged): `main_raw` = per row of `runs` (the same
  deduped/collapsed rows the journal in the reply uses: main actions + `system_key` outcomes; no views,
  no outbound, no non-HTTP rows), `sort_rows(col['runs'], 'ts_utc')`; `main_table` = 5 keys
  `ts_vn, action, employee, status, log_id` (action = `listed_action` + ` ×N (đến …)`, label part capped
  at 160 chars with `…`; employee = `<id label> <code>[ (theo trace)]` | `hệ thống` | `chưa có mã NV`;
  status int or null; log_id = `id[ … last (N dòng)]` | `không có mã dòng (lượt đã gom ở Log Center)`).
* `s07c_main_actions` — `template_columns_select@1.0.1`, rows `${s07a_derive.rows_derived.0.main_table}`,
  columns the 5 above, guard `s07a_shown.rows_templated.0.main_rows > 0 or …system_key_rows > 0`
  (select on an empty frame fails, so the step is skipped when there is no action), title
  "Nhật ký thao tác chính".
* `s06b_result` — `template_columns_select@1.0.1` on `${s06_conclusion.decisions}`, 12 columns
  (`check_id, reason, log_rows, main_rows, identified, unidentified, errors, view_rows, unread_rows,
  matched, expected_missing, contradicted_expected`), title "Kết luận truy vết thao tác".
  (`s06_conclusion` keeps its long rule title as documentation.)

## result_steps

Before: `s06_conclusion` (25 declared + 8 appended = 33 cols) · `s04c_timeline` · `s04s_saved_timeline` · `s05_compare`.
After: `s06b_result` (headline `reason`, key_columns `log_rows, main_rows, identified, unidentified,
errors, expected_missing, unread_rows`) · `s07c_main_actions` (labels Giờ (Việt Nam) / Thao tác /
Người thao tác (mã) / HTTP / Mã dòng log) · `s04c_timeline` · `s04s_saved_timeline` · `s05_compare`.

Decision (recorded in spec): keep s04c (required — `prior_run_table` only reads a step in
`result_steps`), s04s (evidence of a use_saved run; test pins it) and s05 (runs when W2 hands off
`expected_events`) after the first two; the chat collapses tables 3+ under "Xem thêm". Removing them
would lose evidence on the run page.

## Chat card measured (offline golden, 20 runs, real `result_tables` + `chat_results`)

* `s06b_result`: always succeeded, 12 cols, 1 row.
* `s07c_main_actions`: succeeded with 1–5 rows in normal cases; 45-action case → 20 rows shown,
  `row_count` 45 (UI: "Còn 25 dòng — xem chi tiết"); skipped in no-action cases.
* Whole `results` 4.0–6.4 KB (cap 16 KB). Neither of the first two tables is ever too large.
* Still in the collapsed part: `s04c`/`s04s` always `too_large_for_chat` (51 cols) when run;
  **`s05_compare` is also `too_large_for_chat` when it runs** (keyed_reconcile output > 40 cols);
  not-run alternatives show "chưa chạy/bỏ qua".

## Tests

* Local venv, `--noconftest` (these tests need no PG): `test_ams_log_trace_chat_results` 4 ·
  `_golden` · `_pack` · `_support_view` · `_completeness` · `_error_message` · `_real_shape` ·
  `_multi_chain` · `test_spilled_table_refs` → **251 passed** (241 s).
* Baseline (ci, before change): golden + pack 83 passed. New test on baseline: 3 failed (red).
* Pack-wide: `test_dwf_worker_pack_schema`, `test_pack_lint_display_labels`, `test_dwf_lib_skill_refs`,
  `test_handoff_only_inputs` → 2 failed + 14 errors, **identical list on clean baseline** (PG fixtures
  absent with `--noconftest`; not caused by this change).
* `ruff check` on changed py: clean. `python scripts/check_pack_versions.py <pack>`: exit 0.
  `pack_checks.check_result_steps` + `check_skill_steps` + JSON-schema `worker-pack.schema.json`: OK.

## Not verified

* Chưa kiểm: pytest trên EKS (`scripts/test-eks.sh`) — tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.
* Chưa kiểm: deploy + lượt chat thật trên CI (`ci-agentos.frt.vn`), incl. `s07a_derive` spilled to
  object storage and `main_table` read back through `read_table_cells` (generic path, only unit-tested).
* Chưa kiểm: UI rendering of the new tables (no FE change; uses existing `ChatRunResults`).

## Open for B

* Hiding `not_run`/`skipped` tables and showing s05 compactly in chat needs either a generic change in
  `run_result_chat.chat_results` (omit non-succeeded tables from the chat card) or a compact
  `s05` view step — not done (generic change ⇒ owner decision).
