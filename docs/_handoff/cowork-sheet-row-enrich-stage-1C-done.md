# cowork-sheet-row-enrich — Stage 1 · agent C done (H5 + H7 + `template.mode`)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · orchestrator `docs/_handoff/cowork-sheet-row-enrich.md`.
> Date 2026-10-25 · branch `feat/datnm11/cowork-social-engagement-automation` · no commit / push / stash.
> Harness components: **Context** (H5 profile grounds the plan on facts from the file) ·
> **Validation** (H7 writes only non-null, drop-checked values; fail-loud on lossy workbooks/bad keys).

## 1. Files changed (only my list)

| File | Change |
|---|---|
| `services/runtime/sheet_profile.py` | **new** (319 LOC) — H5 `profile_sheet`, `link_rows`; helpers `row_key`, `parse_row_key`, `is_http_url`, `check_workbook_supported`, `sheet_header_row`, `sheet_columns`; `WorkbookUnsupportedError(ValueError)` with `.code = "workbook_unsupported"`. |
| `services/runtime/report_delivery/template_update.py` | **new** (429 LOC) — H7 `update_cells_by_key` → `TemplateUpdate`; `REASON_TEXT`, `reason_text`, `approx_text`, constants `APPROX_NUMBER_FORMAT`, `MAX_DROP_RATIO=0.2`, `DROP_CHECK_MIN_BASE=50`, `STAMP_TIMEZONE="Asia/Ho_Chi_Minh"`, `NOTE_COLUMN_WIDTH=60`. |
| `services/runtime/report_delivery/renderers.py` | `_template_bytes` dispatches on `template["mode"]` (`update_by_key` ⇒ `update_cells_by_key`; else the unchanged `fill_template_sheet` path). `render_delivery(..., diff: list | None = None)` — new optional sink, extended with the H7 diff (additive, mirrors `warnings`). |
| `services/runtime/report_delivery/capabilities.py` | `TEMPLATE_MODES = ("fill", "update_by_key")`; `_template` validates `mode`; `fill` output dict is byte-identical to before (no `mode` key, same errors); `update_by_key` requires `input` (+`sheet` optional), `key{from, kind:"sheet_row"}`, non-empty `set[{header, from}]`, optional `stamp{header}` / `note{header, create?}`. `DeliveryRequest.template` typed `dict[str, Any]`. |
| `services/tests/test_sheet_profile.py` | **new** — 10 test functions (15 cases). |
| `services/tests/test_template_update.py` | **new** — 21 test functions (27 cases). |

`template_writer.py` NOT touched: `TemplateUpdate` is a frozen **subclass** of `TemplateFill` adding `diff: tuple[dict, ...] = ()` — `isinstance(result, TemplateFill)` holds, existing callers unaffected.

## 2. Contracts as implemented

### H5
- `profile_sheet(data, filename) -> {sheet, sheets[], header_row, row_count, columns[{name, filled, kind}], link_columns[{name, hosts{host:n}, valid, invalid_rows[]}]}`
  - `.xlsx`: first **visible** sheet; `sheets` = visible sheet names; `header_row` 1-based from the shared `csv_io.detect_excel_header_row` (last row of a multi-row header). `.csv/.tsv`: via `csv_io.read_csv_robust`, `sheet=None`, `sheets=[]`, `header_row=1`.
  - `row_count` = data rows non-empty in at least one header column (blank rows skipped).
  - `kind` = plurality of cell kinds over filled cells (tie ⇒ `text`); `url` = absolute http(s) with host (hyperlink target counts), `number` = int/float or numeric text, `date` = datetime/date/time or `dd/mm/yyyy`/`yyyy-mm-dd` text.
  - `link_columns` only for `kind == "url"`; `hosts` lowercased (`www.` kept, not merged); **`invalid_rows` are row keys (`"r6"`)**, same key space as `link_rows`.
- `link_rows(data, filename, column, *, sheet=None) -> [{row_key: "r<excel_row>", url}]` — hyperlink target first, else cell text; empty cells skipped; non-http values returned. `column` matched exact, else unique accent/case-folded; missing ⇒ `ValueError` listing headers. `sheet` resolved by `excel_sheets.resolve_configured_sheet` (fail-loud), default first visible. CSV row key = data index + 2.
- Refused with `WorkbookUnsupportedError` (`str` starts `workbook_unsupported: `): suffix not `.xlsx/.csv/.tsv` (incl. `.xlsm`, `.xls`), `xl/vbaProject.bin`, any `xl/drawings/` `xl/charts/` `xl/media/` part, > `TEMPLATE_MAX_BYTES`. Zip-bomb/bad-zip guard reused from `template_writer._zip_parts` (no second implementation).

### H7 `update_cells_by_key(frame, template, *, sheet, key, set, stamp=None, note=None, label="workbook", now=None, max_drop_ratio=0.2, drop_check_min_base=50) -> TemplateUpdate`
- `key.kind` must be `"sheet_row"`; `frame[key.from]` = `r<n>`. Malformed / duplicate / header-or-above / past-last-row key ⇒ `ValueError`.
- Header row: row matching the `set`/`stamp`/`note` headers (`template_writer._locate_header_row`), else the shared detector. Columns matched exact, else unique folded; missing set/stamp column ⇒ `ValueError`; note column absent ⇒ created after the last header (header style copied, width 60) when `create`, else `ValueError`.
- Per row: `__read_status == "failed"` ⇒ no cell written, note `❌ dd/mm HH:MM không lấy được dữ liệu: <reason_text(__read_reason)> — giữ nguyên số cũ`. Otherwise per `set` item: null ⇒ keep, reason = `reason_from` value or `missing`; old numeric ≥ 50 and new < old·0.8 ⇒ keep, `drop_suspicious`; else write (int). Approx ⇒ `[>=1000000]"~"0.0,,"Tr";[>=1000]"~"0.0,"K";0`; an exact value on a cell still carrying that format ⇒ `General` (spike rule).
- Note: all written & exact ⇒ `✅ Đã cập nhật đủ N chỉ số` (N = len(set)); else `⚠`/`✅` + `"; "`-joined parts `<label>: <reason text> — giữ nguyên` / `<label>: trang chỉ hiện số làm tròn (~1,3K)`. `<label>` = optional `set[].label` (additive key), default the column header.
- Stamp: only when ≥1 value written; value = `now` (default wall clock `Asia/Ho_Chi_Minh`, naive); a cell without a date format gets the column's existing date format.
- Frame missing a `set.from` column ⇒ `ValueError` **unless every row is `failed`** (H6 collect-only frame has no field columns).
- `diff` = one entry per row × set item: `{row_key, label, field, old, new, approx, note}`; `label` = the field's human label (set label / column header), `field` = `set.from`, `new=None` ⇒ cell left as is, `approx` true only when an approx value was written. Shape matches `chat_card_schema._RUN_DIFF`.
- `TemplateUpdate.rows` = frame rows applied; `warnings = ()` (lossy workbooks are refused, not warned).
- Reason table keys: `login_wall, post_id_not_found, id_mismatch, post_not_in_page, page_no_data, missing, unparsed, comments_restricted, drop_suspicious, link_invalid, login_required, timeout, expired, cancelled, device_offline, device_unavailable, device_revoked, origin_mismatch, step_failed, capture_too_large` (`step_<n>_<code>` matched by tail); unknown ⇒ `lỗi khi đọc trang (<code>)`; empty ⇒ `không rõ lý do`. No host/brand names in the text.

## 3. Tests (real output)

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest services/tests/test_sheet_profile.py \
    services/tests/test_template_update.py services/tests/test_report_template.py \
    services/tests/test_report_delivery.py services/tests/test_report_builder_delivery.py \
    services/tests/test_report_output_validation.py services/tests/test_intake_builder_report_formats.py -q -n 0
108 passed in 16.20s          # 15 + 27 new, 66 existing renderer/template/deliverable tests
$ .venv/bin/ruff check <6 files>
All checks passed!
```
(One earlier run hit `Connection refused` on 5433 mid-run — the shared port-forward restarting; rerun green, no code change.)

Red-when-removed, verified by temporary mutation then restore:
- drop rule → `return False`: `test_drop_rule_keeps_suspicious_old_value` FAILS.
- hyperlink target ignored in `sheet_profile._cell_payload`: `test_link_rows_prefers_hyperlink_target_over_cell_text` + `..._under_a_title_block` FAIL.
- writer clears hyperlinks before save: `test_untouched_cells_sheets_and_widths_are_kept` + `test_real_sample_round_trip_keeps_links_and_layout` FAIL.

Real sample `tmp/uc01-spike/user-machine/List - Social post.xlsx` read read-only (2 tests, skip when absent): profile = header_row 1, 3 rows, Link `url` 3 valid on one host; round trip keeps every non-target cell/style/hyperlink and all column widths.

## 4. Gaps for the orchestrator / Stage 2 (outside my file list — NOT changed)

1. **`services/runtime/specs/schemas/operation_kinds.schema.json`** — report deliverable `template` is `additionalProperties: false`, `required: ["input","sheet"]`, props `input/sheet/sheet_pattern` only. A skill spec with `mode/key/set/stamp/note` (or without `sheet`) will be rejected by spec validation before reaching the renderer. Needs: `mode` enum `fill|update_by_key`, `key` `{header: string|null, from, kind: "sheet_row"}`, `set[{header, from, approx_from?, reason_from?, label?}]` (minItems 1), `stamp{header}`, `note{header, create?: bool}`, and `sheet` required only when mode ≠ `update_by_key` (if/then). Likely Stage 2 H (or orchestrator small fix).
2. **`services/runtime/operations/report.py`** — passes `template_loader` + `warnings` but not the new `diff=` sink; to feed `run_result.diff` (H10) it must pass a list and expose it (e.g. `ctx.extra["report_diff"]` or on the artifact). Stage 2 H.
3. `template_source.template_loader_from_context` already resolves `template.input` (run input / attachment object key) — reused unchanged.

## 5. Deviations / autonomous decisions
- `diff.label` interpreted as the **field's** human label (column header or optional `set[].label`), since `row_key` already identifies the row.
- `set[].label` optional key added (additive) so the note can say "Bình luận" instead of the header "Lượt comment"; Stage 2 can fill it from the H3 profile `fields[].label`.
- `update_by_key` allows omitting `sheet` (⇒ first visible sheet, the same default `link_rows` used to mint the keys); `fill` still requires it.
- Unsupported workbooks are refused in update mode too (spike only wrote a sidecar copy); consistent with H5 and OQ-9 (always a copy).
