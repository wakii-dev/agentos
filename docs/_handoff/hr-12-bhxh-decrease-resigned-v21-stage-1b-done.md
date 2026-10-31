# hr-12-bhxh-decrease-resigned v2.1 — Stage 1b done (Agent B, T-14 / R-17)

> Spec: docs/specs/hr-12-bhxh-decrease-resigned.html (v2.1) · Template: `row_rule_check@1.2.0` (e4cea119) · Not committed.

## Harness / position
Context component (the pairs are pack-table DATA) inside the generic `derive_column` op. Nothing in the code names an address, a province or D02-LT.

## Files changed
| File | Change |
|---|---|
| `services/runtime/operations/_replace_by_table.py` | **new** (169 LOC): validate, load pairs, one-pass replace, apply |
| `services/runtime/operations/derive_column.py` | +28/−2 (465 → 491, budget 500, not in baseline): a `{"op": ...}` derivation is planned as a structured descriptor (`_structured_derivation`), applied in `_apply_plan`; `{"as","expr"}` path unchanged |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | new `$defs/derivation` = `oneOf` [expr shape (unchanged), replace_by_table shape]; `params_derive_column.derivations/rules.items` → `$ref` |
| `services/runtime/workforce_seed/packs/library-table.json` | `pack_version` 1.7.0 → **1.8.0**, comment line, new entry `column_derive@1.1.0` (1.0.0 / 1.0.1 byte-identical) |
| `services/runtime/workforce_seed/packs/trials/library-table.json` | contract case `column_derive@1.1.0` (+2 refuse cases) |
| `services/tests/test_derive_replace_by_table.py` | **new**, 32 tests |

## Contract — what the pack author writes (stage 2, T-15)
Skill: **`column_derive` version `1.1.0`** = the same op-chain as 1.0.x, plus an OPTIONAL table input **`replacements`**.
```json
{
  "skill_ref": {"skill_id": "column_derive", "version": "1.1.0"},
  "inputs": {
    "rows": "${<prev step>.rows_mapped}",
    "replacements": "${table.hr_bhxh_address_normalize}"
  },
  "params": {
    "column_formats": {},
    "derivations": [
      {"op": "replace_by_table", "as": "noi_lam_viec", "column": "shopOrganAddress",
       "table": "replacements", "from": "<from col of the pack table>", "to": "<to col>"}
    ]
  }
}
```
- `table` = the name of the **definition input** (always `"replacements"` in 1.1.0), NOT the pack-table name. The pack table is bound to that input with `${table.<name>}`, the same way `table_lookup` binds `reference` and `row_rule_check` binds `rules` (the op reads it from the interpreter blackboard like `detect` `checks_table`; no second table-loading path).
- `as` may equal `column` (overwrite). Expression derivations can be mixed in the same list and see the rewritten column (declared order).
- Required keys: `op, as, column, table, from, to`; no other key (no `expr`, no `_vec`).

## Matching rules (documented in `_replace_by_table.py` + schema description)
1. At each position the longest matching `from` wins (ties: table order).
2. Whole phrase only: char before/after = cell edge or not a letter/digit; Unicode-aware (`str.isalnum`), and a combining mark (category M) counts as a letter, so decomposed Vietnamese is never split.
3. One left-to-right pass; replaced text is never re-scanned ("Hoà"→"Hòa" then "Hòa"→X does not chain).
4. **Idempotency rule (chosen):** for an *expansion* pair whose `to` contains its own `from` (e.g. `Hồ Chí Minh` → `Thành phố Hồ Chí Minh`), if the cell already reads that `to` at the scan position (whole phrase), the span is copied as-is. A longer `from` match at the same position still wins. So `Thành phố Hồ Chí Minh` stays unchanged, `Quận 1, Hồ Chí Minh` → `Quận 1, Thành phố Hồ Chí Minh`.
5. Null / empty / non-text cell, and a text cell with no match ⇒ returned unchanged (same object; dtype of the source column kept).
6. Exact code-point match (no case folding, no NFC/NFD normalisation).

Fail loud (`OperationError`, kind `derive_column`, names table/column): input `replacements` unbound/None; value not a table; `from`/`to` column absent (incl. empty table with no columns); blank or non-text `from` (with row number); null `to`; same `from` mapped to two `to`; source `column` absent from rows; unknown `op`; missing/blank key; `from == to` column; extra key.

## Old versions unchanged
- `column_derive@1.0.0/1.0.1` entries and their contract cases untouched; trial signatures unchanged (`603d077d…` both).
- 1.1.0 declares **no** `provenance.library_key(s)`: the template generator (`scripts/_pack_from_template_library.load_library`) never sees it, so phrase matching and the H2 `follow_up` (`_definition` picks newest) stay on `1.0.1` — verified (`{1.0.0, 1.0.1}`, `_definition → 1.0.1`). Generated packs stay byte-identical. 1.1.0 is for hand-authored packs.
- Schema: the shared `params_derive_column` now also accepts the replace shape for 1.0.x usages; such a usage would fail loud at run (`replacements` not bound) — no valid 1.0.x usage changes behaviour.

## Checks run (output)
- `.venv/bin/ruff check` (3 py files): `All checks passed!` · `py_compile`: ok
- `python3 -m json.tool` library-table.json, trials/library-table.json, operation_kinds.schema.json: ok
- `bash scripts/secret-scan.sh <6 files>`: `BLOCK=0 WARN=0 INFO=0 CLEAN`
- Throwaway `/private/tmp/claude-501/rbt/check.py` (`.venv/bin/python -I`):
```
longest-first          'Tỉnh A Mới, Tỉnh A' -> 'Tỉnh Z, Tỉnh B'
no chained             'Phường Hoà' -> 'Phường Hòa'        (pairs Hoà→Hòa, Hòa→X)
idempotent expansion   'Thành phố Hồ Chí Minh' -> 'Thành phố Hồ Chí Minh' same_obj=True
expansion applied      'Quận 1, Hồ Chí Minh' -> 'Quận 1, Thành phố Hồ Chí Minh'
whole word (Hoàng)     'Phường Hoàng Mai' -> unchanged same_obj=True
no match               'Không khớp gì' -> same_obj=True ; '' -> same_obj=True
NFD boundary           'Hoà Bình, Hoa Lư' with Hoa→Y -> 'Hoà Bình, Y Lư'
op: ['Phường Hòa Bình', None, 'Thành phố Hồ Chí Minh', nan]
fail-loud: unbound table / missing 'dst' column / unknown op / missing key / dup from / absent source col → OperationError (messages name table/column)
expr path: a + b -> [4, 6]
contract trial (offline): 1.0.0 603d077d…, 1.0.1 603d077d…, 1.1.0 c9719067… ; drifted expectation → ContractTrialError
```
- `pytest --noconftest` (no PG; these tests need no DB): `services/tests/test_derive_replace_by_table.py` **32 passed**. Neighbours: `test_op_derive_column`, `test_derive_date_format`, `test_derive_locale_numbers`, `test_wl_gen`, `test_s3_h2_follow_up`, `test_dwf_s1_library_defs` pass (DB-fixture tests only error at setup — PG not running, expected).

## Test ids to run on EKS (`scripts/test-eks.sh`)
`services/tests/test_derive_replace_by_table.py` (all) · `services/tests/test_op_derive_column.py` · `services/tests/test_dwf_s1_library_defs.py` · `services/tests/test_wl_gen.py` · `services/tests/test_s3_h2_follow_up.py` · `services/tests/test_s2b_library_defs.py` · `services/tests/test_project_role_groups.py` · `services/tests/test_s1e_pack_tables_admin.py` (seeds library-table).

## Open issues (for orchestrator)
1. **Needs a one-line edit outside my file list (2 tests now red because of the mandatory version bump):** `services/tests/test_s2b_library_defs.py:44` and `services/tests/test_project_role_groups.py:131` assert `load_pack("library-table")["pack_version"] == "1.7.0"` → change to `"1.8.0"`. The bump is required: loader refuses same `pack_version` + changed definition.
2. `services/tests/test_hr_bhxh_decrease_pack.py` (`test_the_steps_and_skill_versions_are_pinned…`, `test_one_read_tool…`, golden `calls.inside.list_resigned_employees` expected 1 observed 0) fail in the working tree right now. These match Agent A's in-flight `inside` → `lc-inside-hr` change; my files are not read by them (the pack still pins `column_derive@1.0.1`). Not proven by stash (forbidden here) — re-check after stage 1a.
3. Intake column-ref scan (`ai/_intake_column_refs._derive_columns`) only reads `expr`, so it does not report the `column` of a replace derivation as an input ref. Harmless for hand-authored packs (op fails loud on an absent column); file not in my list → candidate ledger P3.
4. Matching is exact on code points: if Inside sends NFD text and the HR table is NFC, nothing matches (no silent-wrong, just no change). Pack test in stage 2 should use NFC like the HR sheet.
