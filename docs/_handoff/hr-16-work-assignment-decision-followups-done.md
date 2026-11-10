# hr-16-work-assignment-decision — follow-ups (GitLab #1931) — progress

> Worktree tmp/wt-1931, branch feat/1931-hr-16-followups (từ origin/ci 42dec034). Không commit/push.

## Progress log (một dòng mỗi mục xong)
- [start] context read (issue, spec, stage-3 + fix-r20 handoffs).
- item 1 done: factory_scenario.json (+wf_hr_16, text refreshed from pack) + factory.jsonl f-0216..f-0222 (6 task, 1 status); test_intent_router_golden + r8_kb_golden: 91 passed, 2 PG errors. Rows hand-written by the worker (not blind-authored, G7 limitation).
- item 2 STOPPED with options (nothing built; probe edits to derive_column.py + test reverted, git status clean for them). Evidence below.

## Item 2 — empty day: findings and options (STOPPED, needs owner decision)

Reproduced: `test_a_day_with_no_change_does_not_produce_files` (run_date 2026-11-07, `totalEmployee 0`, `data []`) ⇒ `s03_scope` fails: `column_derive` derivations are applied one by one and `derive_column._apply_plan` recomputes `untyped_empty = not columns and out.empty` per derivation, so the first derived column (`pham_vi`) makes the column-less frame "typed" and the 2nd derivation (`khoa` reads `jobTitleCode`) fails closed.
Probe (applied, then reverted): computing "untyped" once from the INPUT frame (+ a red-before/green-after test on `pd.DataFrame([])` with 3 chained derivations) makes `s03_scope` pass — but the run then stops at `s05_shop` (`table_lookup`, `left_on shopCode`): `specs/interpreter.py` grounds column refs against the UNION of headers of every frame in the namespace; with an empty source `shopCode` is absent, so `intake_column_resolve` fuzzy-matches it against the shop mapping table's headers ('Mã shop', 'Tên shop') and raises "khớp với nhiều cột". So the chain would go red one op-kind at a time: table_lookup, table_sort, table_group_summary, row_rule_check, rule_partition, table_union, template_columns_select, template_docx_fill (~30 of the 38 steps depend on s01_list). A partial fix only moves the error to a more confusing message, so it was not kept.

Existing generic mechanisms checked: step `guard` (tristate, `specs/guard.py`; precedent `ams-w1-ticket-coordination` `s01_jira_search.total > 0`) — skips ONE step, no cascade in `dag_scheduler`; `degrade_when_skipped` ends the run `degraded`, not clean. No golden/pack in the repo finishes cleanly on an empty fetch today (HR-12 goldens have no empty-fetch case either).

Options (recommendation first):
1. Engine/interpreter rule (generic, recommended): "a skill whose primary table input is an untyped-empty frame (no column, no row) returns untyped-empty for every declared output and runs no op" in `specs/interpreter.py` (one place, all packs). Needs owner sign-off: it turns today's fail-loud on an empty fetch into a clean empty result for ALL packs; add a per-skill opt-out if some pack must keep failing. Then the pack ends `succeeded` with `s14_fill` producing 0 files; a "no data" note needs one more declared output/result row (decision: where the note shows).
2. Op-tier tolerance: each of the 8 op kinds above accepts zero-row input (declare output columns from params, skip column resolution) + fix the grounding seam to ignore refs when the owning frame is untyped-empty. Many files, many tests; more precise, much larger.
3. Pack-data guards: `guard: "s01_list.totalEmployee > 0"` on all ~33 dependent steps (+ one guarded note step). No engine change, but boilerplate every pack must repeat, so it is per-pack, not generic.
Current behaviour kept: loud failure at `s03_scope`, pinned by the pack test; no file is produced.
- item 3 done: operations/report.py split_by names -> normalize_output_filename (then case-insensitive clash, also across deliverables), trailing dot stripped in _name_part; capabilities._safe_filename length bound MAX_FILENAME_CHARS=200 (shared by all download names); 5 new tests in test_report_split_by.py (27 passed).
- item 4 done: library-inside pack_version 1.1.0 -> 1.2.0 (minor: new skill mcp_lc_inside_hr_get_core_employees_by_shop_change); pin EXTENDED in test_wl_hr_library_defs.py updated; infer_bump guard green.
- item 5 done: new report_delivery/template_accept.py (check_accepted/accepted_suffixes; template_store.py is exactly at its 500-LOC budget so the rule lives beside it), routes_workflow_templates._stored_input returns the declaration and the upload route calls check_accepted(safe_filename(..), decl accept) -> 422 'Chưa lưu: ô này chỉ nhận tệp mẫu .docx, ...'; new services/tests/test_template_store_accept.py (7 tests, no PG).
- FINAL: done-when set 393 passed, 2 skipped, 5 errors (all missing pg_store/pg_conn fixture, not counted) (s2a/s2b/wl_hr trialled_and_published, intent router stage_gate + 2k_kb); ruff clean; lint-guardrails no BLOCKED; secret-scan CLEAN. Spec hr-16: Changelog v1.2, AD-11, AD-12, T-11, Q-10.
