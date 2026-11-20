# ams-inc-15-1-aegis Draft 4 — stage 1 done


## Agent W (T-10 / R-10) — transform rule `window`

**Rule:** new transform rule type `window` (generic, no use-case names) — `services/runtime/operations/_window_rows.py::window_rows`,
dispatched from `transform.py::_apply_rule`. The match condition is the SAME row filter as `keep_rows`/`drop_rows`:
the mask code was lifted unchanged into `transform.py::_row_filter_mask` (used by keep/drop/window) — structured
`conditions[]` + `match` (vectorised) or legacy `predicate`. Not chunk-streamed (not in `_CHUNKABLE_TRANSFORM_RULES`
⇒ materialized path, like sort/dedupe).

**Param shape:** `{type:"window", conditions:[…]|predicate, match?:"all"|"any", before:int≥0, after:int≥0,
fill_other_side?:bool=false, flag_column?:<new col>, flag_value?:any="x", row_number_column?:<new col>,
on_no_match?:"none"(default)|"all"|"nearest", nearest_column?, nearest_value?}`.
- Input order kept (put a `sort` rule first). Window = `before` rows above the FIRST matched row … `after` rows below
  the LAST; everything between kept. `fill_other_side` tops up a short side from the other (total stays before+after
  besides the matched span while the table has rows).
- `flag_column` = `flag_value` on matched rows, `""` elsewhere. `row_number_column` = 1-based position BEFORE the cut.
- No match: `none` ⇒ 0 rows (columns kept) · `all` ⇒ every row · `nearest` ⇒ same window around the one row whose
  `nearest_column` is closest to `nearest_value` (number by value; else moment: ISO with optional offset, or
  day-first `dd/MM/yyyy[ HH:mm[:ss]]` via transform's `_single_date_token`; aware vs naive ⇒ wall-clock compare;
  ties ⇒ upper row); that row is NOT flagged.
- Unset usage params bound as `""`/`null` take defaults. Fail loud (`OperationError kind=transform`, prefix `window:`):
  before/after not an int ≥0 (bool rejected, digit strings accepted), unknown on_no_match, fill_other_side not bool,
  flag/row-number column already exists or the two equal, nearest without/absent nearest_column, nearest_value not
  number/moment, no comparable cell; condition column absent ⇒ `conditions failed`.
- Lineage kept (`select_lineage`), index reset 0..n-1.
- Schema: `operation_kinds.schema.json` `transformRule` enum + `if type==window` (rowFilterRule + required before/after).

**Example (INC-15.1: 5 newer + 5 older around rows of the order, fill other side, flag, no match ⇒ nearest cancel time):**
```json
{"kind": "transform", "params": {"rules": [
  {"type": "sort", "by": [{"field": "transactionDate", "order": "desc"}]},
  {"type": "window",
   "conditions": [{"column": "transactionCode", "op": "==", "value": "${order_code}"}], "match": "all",
   "before": 5, "after": 5, "fill_other_side": true,
   "flag_column": "Dòng chính", "flag_value": "x",
   "on_no_match": "nearest", "nearest_column": "transactionDate", "nearest_value": "${cancel_time}"}]}}
```
Caveat (shared condition engine, unchanged): an all-digit `value` compares numerically, so `"0123"` == `"123"`.

**How a workflow step calls it — NEEDS A NEW LIBRARY SKILL (not done here, for the orchestrator):** W2 pack steps call
transforms via `skill_ref {skill_id, version}` + `params` (e.g. `table_unnest@1.0.0`, `table_sort@1.0.1`), never a raw
op. No library skill exposes `window` yet. Proposed: `packs/library-table.json` pack 1.23.0 → 1.24.0, new
`table_row_window@1.0.0` ("Giữ các dòng quanh dòng khớp", skill_type transform, L0, credential none,
library_key `"transform:giữ dòng quanh dòng khớp"`), template = `table_unnest`: input `rows` (table, source skill) +
const params `match_column`, `match_value`, `before`, `after`, `fill_other_side`, `flag_column`, `flag_value`,
`on_no_match`, `nearest_column`, `nearest_value` (optional ones default ""), ONE op
`{kind: transform, input_ref: rows, params: {rules: [{type: "window", conditions: [{column: "${match_column}",
op: "==", value: "${match_value}"}], before: "${before}", after: "${after}", fill_other_side: "${fill_other_side}",
flag_column: "${flag_column}", flag_value: "${flag_value}", on_no_match: "${on_no_match}",
nearest_column: "${nearest_column}", nearest_value: "${nearest_value}"}]}}`, plus a contract case in
`packs/trials/library-table.json` (copy the table_unnest one). Verify at stage 2 that `${…}` binding reaches a value
nested inside `conditions[]` and that int params keep their type (the rule also accepts digit strings). Sort first
with `table_sort@1.0.1` (transactionDate desc).

**Tests:** new `services/tests/test_transform_window.py` — 31 passed (`--noconftest`, offline). Neighbours:
`test_transform*.py` + `test_conditions_vectorised*.py` + `test_operation_kinds*.py` → 143 passed, 1 failed:
`test_operation_kinds_row_enrich.py::test_a_fill_template_without_sheet_or_with_h7_members_is_refused[fill-no-sheet]`
— **pre-existing**: also red with the schema reset to HEAD (report params, not transform). ruff clean; secret-scan CLEAN.

**Files changed:** `services/runtime/operations/_window_rows.py` (new, ~190 LOC), `services/runtime/operations/transform.py`
(mask extracted to `_row_filter_mask`, `window` dispatch, docstring; 445 LOC), `services/runtime/specs/schemas/operation_kinds.schema.json`
(transform part only), `services/tests/test_transform_window.py` (new).

## Agent R (T-11 / R-11) — `table_evidence_image@1.1.0`: highlight + info lines

> Scope change (B, 2026-11-13): the Excel report is DROPPED. T-12 / R-12 / R-9 work was reverted —
> `template_marker.py`, `template_writer.py`, `template_source.py` untouched; no `template_report_fill` version;
> `docs/specs/assets/inc-15-1-evidence-template.xlsx` not modified (orchestrator removes it).

**Skill:** `table_evidence_image@1.1.0` (library-report pack 1.5.0 → **1.6.0**). Same library key `report:ảnh bằng chứng`;
`infer_bump(1.0.0, 1.1.0) == "minor"` (only OPTIONAL inputs added). 1.0.0 is byte-for-byte unchanged. L0, credential none.

**Inputs (1.0.0 + three optional):**
| input | type / source | shape |
|---|---|---|
| `rows`, `title`, `source_note`, `filename`, `columns`, `column_map` | as 1.0.0 | unchanged |
| `header` | table / `skill`, optional | ONE-row table (DataFrame or list of records); 0 rows / unbound ⇒ no values; ≥2 rows ⇒ fail loud |
| `info` | array / `const` (step `params`), optional | `[{label, from}]` (`from` = column of `header`) or `[{label, value}]` (literal text/number); a `from` field the header lacks ⇒ fail loud; null value prints "chưa có" |
| `highlight` | object / `const`, optional | `{column, equals, fill?: "#RRGGBB" (default "#FFFF00"), bold?: bool (default true)}`; `column` must be a column of the image (after `column_map`/`columns`) else fail loud; match = cell text as displayed (`_cell_text`), so `equals: -300` matches a number cell |

Op params of 1.1.0: 1.0.0's + `header_table: "header"` (literal) + `deliverables[0].info: "${info}"`, `.highlight: "${highlight}"`
(absent optional ⇒ key dropped by `apply_params`). Without info/highlight the bound op params equal 1.0.0's plus
`header_table` and the image is the same (no info block, no row style — test-pinned).

**Render:** title → info block (2 columns: bold label | value) → source line → "Ảnh tạo lúc…" → table; matched rows get a
`BACKGROUND` fill + bold face (column widths were already measured in the bold face, so wrapping is unchanged).

**(a) ledger image step** (window rows from T-10 flag `Dòng chính` = `x`; `s04_header` = a one-row table, e.g. `column_derive`):
```json
{"id": "s04e_ledger_image", "depends_on": ["s04c_window", "s04b_header"],
 "skill_ref": {"skill_id": "table_evidence_image", "version": "1.1.0"},
 "inputs": {"rows": "${s04c_window.rows_transformed}", "header": "${s04b_header.rows_derived}",
            "title": "Lịch sử tích / tiêu điểm đơn ${order_code}",
            "source_note": "Dữ liệu đọc qua API tại thời điểm chạy lượt ${run_id}, không phải ảnh chụp màn hình.",
            "filename": "points-history-${run_id}.png"},
 "params": {
   "column_map": [{"as": "STT", "from": "row_no"}, {"as": "Ngày giao dịch", "from": "txn_date"},
                  {"as": "Mô tả", "from": "description"}, {"as": "Mã giao dịch / mã đơn", "from": "txn_code"},
                  {"as": "Hệ thống", "from": "from_system"}, {"as": "Số tiền", "from": "amount", "number": true},
                  {"as": "Điểm giao dịch", "from": "point", "number": true},
                  {"as": "Điểm thực", "from": "actual_point", "number": true},
                  {"as": "Nhà thuốc", "from": "shop_code"}, {"as": "Dòng chính", "from": "is_main"}],
   "columns": ["STT", "Ngày giao dịch", "Mô tả", "Mã giao dịch / mã đơn", "Hệ thống", "Số tiền",
               "Điểm giao dịch", "Điểm thực", "Nhà thuốc", "Dòng chính"],
   "info": [{"label": "Mã đơn", "from": "order_code"}, {"label": "SĐT khách", "from": "customer_phone"},
            {"label": "Tên khách hàng", "from": "customer_name"}, {"label": "Kết luận", "from": "conclusion"},
            {"label": "Nguồn", "from": "source"}],
   "highlight": {"column": "Dòng chính", "equals": "x"}}}
```
**(b) voucher image step** (no highlight):
```json
{"id": "s04f_voucher_image", "depends_on": ["s02b_vouchers", "s04b_header"],
 "skill_ref": {"skill_id": "table_evidence_image", "version": "1.1.0"},
 "inputs": {"rows": "${s02b_vouchers.rows_derived}", "header": "${s04b_header.rows_derived}",
            "title": "Voucher của đơn ${order_code}",
            "source_note": "Dữ liệu đọc qua API tại thời điểm chạy lượt ${run_id}, không phải ảnh chụp màn hình.",
            "filename": "vouchers-${run_id}.png"},
 "params": {
   "column_map": [{"as": "Mã voucher", "from": "voucher_code"}, {"as": "Tên voucher", "from": "voucher_name"},
                  {"as": "Serial", "from": "serial"}, {"as": "Trạng thái voucher", "from": "voucher_status"},
                  {"as": "Thời gian sử dụng", "from": "used_at"}, {"as": "Mã đơn sử dụng", "from": "used_order"}],
   "columns": ["Mã voucher", "Tên voucher", "Serial", "Trạng thái voucher", "Thời gian sử dụng", "Mã đơn sử dụng"],
   "info": [{"label": "Mã đơn", "from": "order_code"}, {"label": "Trạng thái đơn", "from": "order_status"},
            {"label": "Thời gian huỷ", "from": "cancel_time"}, {"label": "Nguồn", "from": "source"}]}}
```
Step ids / upstream field names above are illustrative — stage 2 wires the real ones. The `header` table must hold every
`from` field (one header row may serve both images; extra columns are ignored).

**Schema** (`operation_kinds.schema.json` `params_report`, report part only): `header_table` (string) at op level;
`deliverables[].info` (array of `{label, value|from}`, oneOf) and `deliverables[].highlight` (`{column, equals, fill pattern #RRGGBB, bold}`), both
`additionalProperties: false`. Runtime shape checks (fail loud, png only) in `capabilities._image_rows`.

**Tests:** new `services/tests/test_report_png_highlight.py` — 25 passed (pixel inside flagged row = (255,255,0), other rows
(255,255,255), bold span only on the flagged row, custom fill/bold, no-match, number flag, absent column fails; info labels +
values in the source PDF text, order title → info → source → table; header unbound / missing field / 2 rows / not a table
fail; 9 bad shapes; png-only; 1.1.0 minor of 1.0.0 + same key; contract case through binder + interpreter; bound without new
params = 1.0.0 op params + header_table). Report/template/library suite (23 files, offline `--noconftest`): 510 passed,
1 skipped, 2 failed + 13 errors — the SAME failure list as a clean HEAD worktree (485 passed there; the 2 failures
`test_operation_kinds_row_enrich::…[fill-no-sheet]`, `test_report_template::test_template_deliverable_requires_xlsx_download_and_input_sheet`
and `test_wl_gen::test_every_no_step_binding_has_no_tool_and_a_note` are pre-existing; the errors need the PG fixture).
ruff clean; `scripts/secret-scan.sh` on every touched file: CLEAN (BLOCK=0 WARN=0).

**Files changed (Agent R):** `services/runtime/report_delivery/{capabilities.py, renderers.py, image_info.py (new — info block,
split out to keep renderers.py at 487 LOC < 500)}`, `services/runtime/operations/report.py` (`header_table` → one record
from `_blackboard`), `services/runtime/specs/schemas/operation_kinds.schema.json` (params_report only),
`services/runtime/workforce_seed/packs/library-report.json` (1.6.0, new entry + `_comment`),
`services/runtime/workforce_seed/packs/trials/library-report.json` (contract case 1.1.0),
`services/tests/test_report_png_highlight.py` (new).

## Reviewer — stage 1 (G8, generic platform code)

Scope: `transform.py` refactor + `window` rule, `table_evidence_image@1.1.0` (renderer / capabilities /
report op / schema / library-report pack). Loop exited with 0 actionable P0–P2.

| Sev | File:line | Finding | Fix |
|---|---|---|---|
| P1 | `operations/_window_rows.py` (flag_value) | `flag_value` bound as `""`/`null` (an unset usage param of a library skill) gave an all-blank flag column ⇒ the image highlight silently matched nothing; the handoff claimed unset params take defaults | `""`/`null` ⇒ default `"x"`; tests `test_unset_flag_value_takes_the_default_mark[""/None]` |
| P2 | `operations/_window_rows.py` (flags) | non-string `flag_value` (e.g. `1`) crashed with a raw numpy `DTypePromotionError` (not an `OperationError`) | flags built as an object list; number kept; test `test_number_flag_value_is_kept_as_a_number` |
| P2 | `services/tests/` | no regression test pinning keep_rows/drop_rows equivalence after the mask moved to `_row_filter_mask` | new `test_transform_row_filter_parity.py`: pre-refactor inline code as `_reference_apply` vs `_apply_rule`, 4×400 generated cases (all 10 ops + bad op, match all/any/ANY/"", predicate form, NaN/None, numeric strings, dates, empty frames, non-default index, lineage, error text); red when the shared mask is mutated (checked) |
| P3 | `report_delivery/capabilities.py` (`_image_rows`) | `equals: 5.0` normalised to `"5.0"`, never matching a cell shown `5`; `info.value: true` accepted at run time (schema rejects) | whole float ⇒ int before `str`; bool value rejected; tests added |
| P3 | `renderers._highlighted` docstring, schema `highlight` description | said "as displayed", but matching is on plain digits (a quantity column shows `-1.000`, matches `equals: -1000`) | wording corrected; test pins the behaviour |

Verified, no change needed: refactor is a pure extract-method (line-by-line diff + 5 000-case property run of the FULL
origin/ci `transform.py` vs the branch: 0 diffs, 2 506 non-error cases); `window` edges / multi-match span /
fill_other_side / nearest (number, ISO+offset, day-first, aware vs naive wall-clock, ties ⇒ upper) / order / lineage /
params fail-loud; `window` is not chunk-streamed. png with no new params: byte-identical PNG to origin/ci `renderers.py`
(3 frames incl. markup, empty, 30×8 wide). Markup in cells, highlighted cells, info labels and values is printed as text
(new test `test_markup_in_info_and_highlighted_cells_is_printed_as_text`). `PNG_MAX_PAGES` / size caps unchanged.
library-report 1.0.0 and every old trial case unchanged (JSON-level compare); schema edits only in transformRule + params_report.
G5: all files < budget (renderers 488, capabilities 454, transform 445, _window_rows 200), ruff clean, no env reads /
bare except, `lint-guardrails.sh` no finding on these files, `secret-scan.sh` CLEAN.

Tests (offline `--noconftest`, 125 test files touching transform/conditions/report/library packs, `-n 6`):
branch 3 513 passed / 85 failed / 236 errors (PG fixture) · clean `origin/ci` 3 446 / 82 / 236. Failing list diff =
3, all from the CONCURRENT `library-table.json` edit (other agent, out of this review's scope):
`test_library_contract_trial` + `test_library_packs_trial_green` `[library-table:table_row_window@1.0.0]`
("tham số bắt buộc 'nearest_value' chưa có giá trị" — make `nearest_value` (and the other optional window params)
`required: false` in the pack, or give the trial case a value) and
`test_transform_explode::test_library_skill_table_unnest_is_published_hand_authored` (pins pack_version 1.23.0; pack is now 1.24.0 — update the pin).
