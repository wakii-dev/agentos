# cowork-sheet-row-enrich O1b — Stage 1, agent B (writer + plan, H11 §5–6, T-22)

## Files changed (only these)
- `services/runtime/report_delivery/template_update.py` (431 → 457 LOC, budget 500)
- `services/runtime/ai/page_read_plan_sheet.py` (164 → 177 LOC)
- `services/tests/test_template_update.py` (418 → 528 LOC, budget 800)
- `services/tests/test_page_read_plan.py` (399 → 428 LOC)

## Plan shape (H11 §5)
- `match_targets` → `{field, header, label}` + `"kind": "text"` ONLY when the reader field has `kind == "text"`.
- `plan_ir` `template.set[]` item:
  - number (no `kind` or `kind: "number"`): `{header, from, approx_from: <f>__approx, reason_from: <f>__reason, label}` — unchanged, no new key.
  - text: same keys + `"kind": "text"`.
- Proven: the FB-style plan is byte-identical to `HEAD` (`json.dumps(plan_ir(...))` old == new, run ad hoc); tests `test_plan_marks_only_text_fields_and_keeps_number_items_unchanged` + an extra assert in `test_definition_maps_over_the_run_file_and_writes_the_copy_by_row` (no `kind` in the FB set).

## Writer behaviour (H11 §6)
- `set[].kind` ∈ `{"number" (default), "text"}`; anything else ⇒ `ValueError` (`'set[].kind' phải là …`), like the module's other config errors.
- Text item: the value is written only if it is a non-empty `str` (a value that is null, empty or not a string ⇒ `None`). Formula guard: a value starting with one of `FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")` is written as `"'" + value`. No drop check. `approx` is ignored (always False). A cell already in `APPROX_NUMBER_FORMAT` goes back to `"General"`. `None` ⇒ the old cell is kept, with reason `reason_from` (else `missing`), exactly like numbers.
- Diff entry shape is unchanged: `{row_key, label, field, old, new, approx, note}`; for text, `new` = the string actually written (escaped if needed) or `None`; `approx` = False.
- Notes follow the number pattern exactly. A written text adds no part: a row where everything was written reads `✅ Đã cập nhật đủ N chỉ số` (N counts the text item too). A text that wasn't written reads `⚠ <label>: <reason_text> — giữ nguyên`. Note that `REASON_TEXT["missing"]` / `["unparsed"]` still say "số" (number). I left those strings alone because changing them would be new UX. B to decide whether text needs its own wording.
- Stamp: the row is stamped when ≥1 item was written (a text item counts too), as before.

## Tests (red-when-removed checked by mutating the code)
- `test_text_field_writes_the_string_and_diffs_it` (fails if text goes through `_number`)
- `test_text_field_escapes_a_formula_looking_value` ×6 (fails without the guard; `=` would become `data_type == "f"`)
- `test_text_field_skips_the_drop_check` (fails if the drop check runs on text)
- `test_text_field_ignores_approx_and_resets_an_approx_format` (fails if approx applies to text)
- `test_text_field_without_a_value_keeps_the_old_cell_with_the_reason` ×5 (None / unparsed / no reason / "" / non-str)
- `test_number_items_keep_their_rules_next_to_a_text_item` (drop + approx still work for numbers)
- `test_unknown_set_kind_fails_loud_and_the_request_keeps_kind` (also checks that `normalize_deliverables` passes `kind` through)
- All existing number tests are unchanged and green.
- Run: `pytest services/tests/test_template_update.py services/tests/test_page_read_plan.py -n 0 -q` → **59 passed, 1 skipped** (the skip is the real-sample test; the file isn't on this machine).

## BOUNDARY GAP — orchestrator action needed (files outside B's list)
Two schemas validate template set items with `additionalProperties: false` and leave out `kind`. Once a real text field is matched, a plan with `"kind": "text"` will be **rejected**:
- `contracts/schemas/process-ir.schema.json` → `$defs.ProcessIrTemplateSet` (+ regenerate `contracts/generated/**` via `make contracts-gen`)
- `services/runtime/specs/schemas/operation_kinds.schema.json` → report deliverable `template.set.items`
Fix: add `"kind": {"enum": ["number", "text"]}` to both. FB plans aren't affected because they never carry `kind`.

## Deviations from H11
None. Additions: unknown `kind` fails loud with `ValueError`, and a non-`str` text value is treated as `None` (fail-safe).

## Neighbouring tests
`test_page_readers.py` + `test_operation_kinds_row_enrich.py` + `test_run_summary_row_enrich.py`: 185 passed, 1 failed, `test_page_readers.py::test_hostile_page_is_read_in_linear_time[<script ]`. That is a timing test in agent A's reader module, which is being edited in parallel, and it doesn't touch B's code. Not investigated.
