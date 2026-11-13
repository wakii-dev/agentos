# ams-inc-15-1-aegis — fix #2047 done (T-15): evidence-image display defects

> Spec `docs/specs/ams-inc-15-1-aegis.html` (§Design "#2047 — lỗi hiển thị ảnh bằng chứng", §Tasks T-15) ·
> issue #2047 · branch `fix/2047-ams-inc-15-1-aegis` · worktree `tmp/wt-2047`. Nothing committed / pushed.
> Regeneration as `ams-inc-15-1-aegis-draft4-stage-2-done.md`: authoring overlay → the ONE finish path
> (`services.tests._dwf_finish_support.finished_text`) → spliced into the finished pack for `wf_ams_inc_15_1` +
> `_comment` only (the other W2 workflows keep the pre-existing `shop_value` widen drift, same as before). Draft unchanged
> (no binding change). Finished pack never hand-edited; splice run twice from HEAD → same md5 `00b0040c…`.

## Reproduce

Offline: the 13-case golden through the fake engine with a spy on `renderers._png_bytes` (real reportlab + pymupdf),
PNGs inspected by a sub-agent (text only). Before: ledger dates "03:00 UTC"; "Dòng chính" cells "chưa có"; voucher
image "Đọc từ …" twice (info "Nguồn" + `source_note`); the 11-row windows on 2 PDF pages (header repeated), "Mô tả"
wrapping on every row. After: dates "10:00" (Asia/Ho_Chi_Minh), "–" in empty cells, source once, 11- and 13-row windows
one page, descriptions mostly one line.

## Root cause → fix (one per group)

| # | Root (layer · file) | Fix | Test red without it |
|---|---|---|---|
| 1 UTC times | expression language: an `ISO8601` column is UTC with the offset dropped (`datetime_util.parse_series`) and no primitive shows a moment in a reader's zone; WF wrote `+ ' UTC'` | NEW `dt_in_zone(value, zone)` (`specs/expr_dates.py`, registered + call shape + vocab; `_derive_dates._MOMENT_ARGS`) + NEW run-scoped name `run_zone` (`specs/expr_engine.RUN_ZONE`; bound by NEW `operations/_run_zone.bind_run_zone` in `derive_column.execute` and `transform._apply_rule`) = zone of the run's frozen clock (`run_param_check.clock_of`, same as `run_date`; no clock ⇒ its default zone; malformed ⇒ step fails named; a frame column `run_zone` keeps the bare name). WF `s03d.date_text = dt_text(dt_in_zone(col['transactionDate'], run_zone), 'dd/MM/yyyy HH:mm')` | `test_expr_run_zone.py` (9); golden pins; `test_s3_w2_inc151_evidence_images::test_ledger_times_are_local_and_empty_cells_are_not_called_missing` |
| 2 "chưa có" in empty cells | WF data: window flag `""`, voucher note `None`, `shopCode` empty → renderer's deliberate absent label (skill invariant `absent_is_stated`, kept) | WF only (renderer unchanged, other WFs' cells unchanged): `column_map` "Dòng chính" `map {"": "–"}`; voucher note "–" when there is nothing to say; `s03d.shop_text` (empty ⇒ "–") for "Nhà thuốc". Genuinely unread values (e.g. no serial row) still "chưa có" | golden pins; same test as #1 |
| 3 source twice | WF config: `s02c` had `source_note` AND info "Nguồn" | `source_note = "${s01b_order_facts.rows_derived.0.source}."`, info "Nguồn" dropped (`source_note` is required non-empty by the skill — tried `""`, the op refuses) | `test_the_voucher_image_states_its_source_once` |
| 4 2 pages / narrow "Mô tả" | renderer `report_delivery/renderers.py`: png PDF on A4 landscape with 1-inch print margins (~290 pt left for the table after the heading block) and `_column_widths` granting spare room "least needy first" including header labels, so a 1-line label beat a column wrapped on every row | png tile = A3 portrait (same width as A4 landscape, 2× height), margins 24 pt, `PNG_MAX_PAGES` 20 → 10 (same memory bound); `_column_widths(…, head=1)`: with more body rows than header rows, body cells get room before header labels (1-row tables: old order) | `test_report_png_window_page.py` (5, all red on the old renderer); `test_every_ledger_window_is_one_page` |

Blast radius: #1/#4 code is generic — every `table_evidence_image` png (e.g. INC-08.1) is laid out wider / on fewer
pages, data unchanged; `run_zone`/`dt_in_zone` act only when an expression names them.

## Files changed

| File | Change |
|---|---|
| `services/runtime/specs/expr_dates.py` | `dt_in_zone` (+ shape, vocab) |
| `services/runtime/specs/expr_engine.py` | `RUN_ZONE`, docstring, `__all__` |
| `services/runtime/operations/_run_zone.py` | NEW `bind_run_zone` (46 LOC) |
| `services/runtime/operations/derive_column.py` | bind `run_zone` before `_apply_plan` (494 LOC ≤ 500) |
| `services/runtime/operations/transform.py` | bind `run_zone` per rule beside `run_date` |
| `services/runtime/operations/_derive_dates.py` | `dt_in_zone` reads arg 0 as a moment |
| `services/runtime/report_delivery/renderers.py` | A3 tile, 24 pt margins, `PNG_MAX_PAGES` 10, `_column_widths(head=)` (500 LOC = budget) |
| `packs/authoring/ams-w2-order-payment-investigation.json` | INC-15.1 **1.3.0 → 1.3.1** (s02b note, s02c source, s03d date_text + shop_text, s04c column_map) + `pack._comment` line |
| `packs/ams-w2-order-payment-investigation.json` | finished (spliced, see top): only `wf_ams_inc_15_1` steps/version + `_comment` |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1.jsonl` | 121 cells re-pinned by a checker that only accepts the 4 intended changes (UTC→+7h without suffix, `null`/`""`→"–"); config comment |
| `services/tests/test_s3_w2_pack.py` | version pin 1.3.1 (1 line, 800 LOC unchanged) |
| `services/tests/test_expr_run_zone.py`, `test_report_png_window_page.py`, `test_s3_w2_inc151_evidence_images.py` | NEW (9 + 5 + 3 tests) |
| `docs/specs/ams-inc-15-1-aegis.html` | Changelog row, §Design "#2047" table (Failure / Root / Why not caught / Fix), §Tasks T-15 |

No library skill version changed (renderer + expression engine are code; `table_evidence_image@1.1.0`, `column_derive@1.0.1` unchanged).

## Gate outputs

```
ruff (11 changed/new py files): All checks passed!
golden wf_ams_inc_15_1.jsonl        rc 0 {"case_errors": 0, "decision_lenient": 1.0, "decision_strict": 1.0, "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}
golden wf_ams_inc_15_1_broken.jsonl rc 1 {"decision_lenient": 0.9167, "decision_strict": 0.0, …}
check_pack_versions --base origin/ci <W2>: rc 0 · pack_lint <W2>: OK (0 findings)
test_report_png.py + test_report_png_highlight.py: 74 passed (unchanged tests)
new tests: test_expr_run_zone 9 + test_report_png_window_page 5 + test_s3_w2_inc151_evidence_images 3 = 17 passed
red-on-revert: old renderer ⇒ window_page 5/5 FAILED + one_page FAILED; HEAD pack ⇒ source_once + times/cells FAILED
wide offline set (89 files: test_transform*, test_report_png*, test_expr*, test_s1e*, test_s3_w2*, test_pack*,
  test_library*, test_lc_*, test_derive*, test_mcp_tool_contracts*, test_operation_kinds*, test_dwf*; files importing
  services.api.app excluded — need AGENTOS_DB_URL), --noconftest -o addopts='' -n 8:
  branch   16 failed, 2164 passed, 2 skipped, 242 errors
  origin/ci 16 failed, 2147 passed, 2 skipped, 242 errors (same files minus the 3 new ones, run in /home/hungnt49/agentos)
  failing lists identical (258 = 258, comm empty both ways) — PG errors + pre-existing reds (incl. shop_value drift)
lint-guardrails (whole repo): rc 0; renderers.py 500 LOC = budget
scripts/secret-scan.sh (15 changed/new files): BLOCK=0 WARN=0 INFO=3 — CLEAN
```

## Not verified / follow-ups

- Real images on CI (T-14): the real ledger's `transactionDate` form (Z vs naive). A naive value is read as UTC by
  `ISO8601` already (unchanged); if the real API sends naive local time, the fix would shift it +7 h — check on the
  first CI run (the issue says the ledger showed UTC, so "Z"/offset is expected).
- Ticket note `s03e.refund_text`, voucher "Thời gian sử dụng" and "Thời gian huỷ" still format by regex and say " UTC"
  when the source carries offset 0 (correct, but a different display from the ledger table). Not in #2047's list;
  `s03e` cannot use `dt_*` (test: dates parsed once in s03d). Candidate follow-up issue.
- `run_zone` = the run clock's zone (workflow schedule zone, default Asia/Ho_Chi_Minh); "Ảnh tạo lúc" uses
  `tenant_timezone()` — both default to Asia/Ho_Chi_Minh today; they would diverge only if a tenant/schedule zone is set.
- PG pytest (EKS Job) not run (owner decision); teach-flow column checks (`referenced_columns`) do not know `run_zone`
  (same as `run_date`) — only matters if a taught rule uses it.
