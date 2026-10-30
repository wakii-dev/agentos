# hr-12-bhxh-decrease-resigned — Stage 2 (T-4, T-5, T-6) — BLOCKED, chờ B

> Spec: `docs/specs/hr-12-bhxh-decrease-resigned.html`. Not committed. The pack was **NOT changed**.

## Blocker (§3.8 / §13.1: hỏi B, không đoán)

`services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` is a **finished pack**:
`drafts/hr-h6-social-insurance.json` (generated from B's `HR-Workflow-AI-v02-template.xlsx`, kept outside
the repo, not present on this machine) + `authoring/hr-h6-social-insurance.json` (authored values only),
merged by `scripts/pack_from_template.py --finish`. Its header says "never hand-edited", and tests pin it:

| Test | Pins |
|---|---|
| `test_s1d_finish.py::test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts` (offline) | shipped pack == draft + overlay |
| `test_s1d_finish.py::test_the_shipped_finished_packs_are_a_fresh_finish` (skipped without the xlsx) | draft == fresh generation from the xlsx |
| `test_s2_h6_pack.py::test_only_author_data_differs_from_the_generator_draft` | same step ids/skills as the draft; only `params/approver_role/guard/inputs/…` differ |
| `test_s2c_data.py::test_wf_hr_12_template_columns_carry_the_nested_bhxh_fields` | v1 step `s02_transform` + `bhxh.*` columns |
| `test_s2_h6_golden.py`, `test_s2_h6_pack.py::…expected = {"wf_hr_12": 1}`, `test_s2a_library_defs.py:199`, `test_gov_rai_records.py:94`, `test_s2_h4_pack.py:89` | v1 draft / golden shape |

The overlay can only set authored values or `omit` steps (`_pack_from_template_finish.py`: "a structural need
(a step, an id, a skill) goes to the generator"). v2 needs 9 steps with new skills (3× `table_lookup`,
`column_derive`, `template_report_fill`) ⇒ the **structure must come from the generator**, i.e. from the
WF-HR-12 rows of B's xlsx. Editing only the finished pack (the files given to this stage) turns the tests
above red; editing the draft by hand contradicts its "do not hand-edit; regenerate" contract.

**Options for B:**
1. **(canonical)** B updates the WF-HR-12 rows of `HR-Workflow-AI-v02-template.xlsx` (9 rows, step titles below)
   + `docs/specs/_tools/dwf-tool-bindings.json` (`WF-HR-12#1` → `inside.list_resigned_employees`), regenerate
   with `--finish`, then author the overlay. Needs the xlsx on the machine.
2. Hand-edit `drafts/` + `authoring/` + regenerate the finished pack, accept that the xlsx is stale until B
   updates it (the skipped fresh-finish test goes red when the xlsx is present). Ledger item required.
3. Move WF-HR-12 v2 out of the factory pack (overlay `deploy: false` for v1, a hand-authored pack for v2) —
   bigger change, new pack id, RAI record.

Every option also edits test files outside this stage's list (`test_s2c_data.py`, `test_s2_h6_*.py`, …).

## Done (independent of the decision)

| File | Status |
|---|---|
| `services/tests/fixtures/workflow_golden/files/d02lt-decrease-marked-template.xlsx` | **new**, SYNTHETIC marked D02-LT: sheet `Giảm - BHXH`, A1 title, rows 2–4 3-level headers (merged groups), row 5 column numbers 1–36, row 6 codes (CT02…CT21, HLDenThang, MaVung), **row 7 markers** in the 17 spec columns (A,B,C,D,E,F,G,L,M,Z,AA,AB,AD,AE,AG,AI,AJ), others blank; number formats on the marker cells (dates `dd/mm/yyyy`, AA `mm/yyyy`, M `#,##0`, text `@`); DV list GH/GL on AB7; no data rows. English slug (§13.1). Headers are generic — the real sheet was **not** read. |

Generator script (kept outside the repo, not in the file list):
`/private/tmp/claude-503/-Users-hungnt49-Workplace-agentos/c9c9b9ed-5d3f-471d-a96b-7fe19143ee7e/scratchpad/stage2/make_d02lt_template.py`
(re-run: `python3 make_d02lt_template.py <out.xlsx>`). Smoke test: `fill_marker_template` on a 2-row frame
of the 17 fields → `rows=2`, row 8 written, Z8 a real date with `dd/mm/yyyy`, AB8 `GH`.

Job-title table (T-4) extracted, **not** placed (it belongs in `authoring/…json` `pack.tables`):
`…/scratchpad/stage2/hr_bhxh_job_title_map.rows.json`. Only sheet "CHỨC DANH CHUYỂN ĐỔI" was opened.
**It has 20 data rows, not 37** (`max_row` = 38 but rows 22–38 are empty; spec says 37 — fix the spec).
"Bác Sĩ" → "Nhân sự khám sàng lọc" is present; "Chức Danh Mock Ngoài Bảng" is not.

## Feasibility checked with existing mechanisms (for when the structure is unblocked)

- **R-2 window — works with the existing relative-date resolver, no engine code**, for the schedule
  (cron `0 8 1 * *`): `from_date = {"relative":"M-2:EOM","format":"yyyy-MM-dd"}`,
  `to_date = {"relative":"D-2","format":"yyyy-MM-dd"}`, `period = M-1`. Verified with
  `resolve_run_inputs`: fire 2026-10-01 → 2026-08-31 … 2026-09-29 (period 2026-09); 2026-11-01 → 2026-09-30 …
  2026-10-30; 2027-02-01 → 2026-12-31 … 2027-01-30; 2026-03-01 → 2026-01-31 … 2026-02-27. These match the
  mock `from_date` keys. `D-2` is exact only because the cron fires on day 1.
  **Chat runs:** `${…}` refs have no arithmetic (`workflow_resolve._lookup`), so `period` alone cannot give
  the MCP dates before s01 ⇒ a chat run must take `from_date`/`to_date` as inputs (period kept as label), or
  the engine needs a period→window feature (not added). B to choose.
- **Lookups keep unmatched rows**: `table_lookup@1.0.0` = left join + `mark_unmatched` (`_join_status =
  left_only`), key `trim`. Three lookups chained (job title on `jobName`, rate code, ward). BO fallback
  department → region needs two lookups on the same table (by `shopOrganCode`, then by `regionCode`) and a
  `column_derive` coalesce — doable with existing skills, but column-name clashes from two joins of the same
  table must be checked against the merge op's suffixing.
- **Reasons into `ghi_chu`**: `row_rule_check` emits an `exceptions` table only (one row per violation), it
  does not write back. No aggregate/concat-by-key skill exists ⇒ either compute `ghi_chu` in `column_derive`
  with conditional expressions (duplicates the checks), or add a generic "join exceptions back" capability.
  Needs B's call (R-5 wants AJ).
- **`template_report_fill` mode**: deliverable already accepts `mode: "marker"` (`capabilities.py`,
  uncommitted on this branch). A library 1.1.0 with a `mode` parameter is needed, but note
  `_pack_from_template_library._pick` prefers the **newest version** for the same key ⇒ a 1.1.0 answering
  `report:lập báo cáo theo` would move wf_hr_08's draft to 1.1.0 on the next regeneration. Follow the
  `table_report_file@1.0.1` precedent (own `provenance.library_keys`) and add a trial case in
  `packs/trials/library-report.json`. Not done (depends on option chosen).

## Not run / not done
- T-4 tables, T-5 workflow, T-6 golden jsonl, library-report 1.1.0 + library-def test, MCP doc regeneration:
  **not done** (blocked above). `mcp-tool-contracts.html` will still lack `list_resigned_employees` until a
  pack step calls it.
- No pytest run this stage (nothing in the pack changed); PG/kind down.
- Commands run: `resolve_run_inputs` check (above); `bash scripts/secret-scan.sh <template xlsx>` → CLEAN
  (BLOCK=0 WARN=0); `uvx ruff check` on the generator script → All checks passed.
