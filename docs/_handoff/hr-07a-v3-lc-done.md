# hr-07a — Long Châu form V3 (wf_hr_07a 1.9.0) — done

> Spec `docs/specs/hr-07a-econtract-import-prep.html` (R-19, AD-38 … AD-41, T-15, OQ-LC1 … OQ-LC7).
> B 2026-12-01: "A, làm 07a 1.9.0 cho Long Châu". Branch `feat/2530-hr-07-fptshop` (HEAD 302a7693). No commit.

## Input

HR LC file `Script AI_HĐLĐ_V3` (read with openpyxl, hidden sheets included, outside the repo).
Only header rows, form names and contract type names were copied; no person data.

## Files changed

- `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_07a.json`: 1.8.1 → 1.9.0
  - s04h: sheet "Phân loại HĐ"; required columns A "Mã loại Hợp đồng hiện tại", B "Ký hiệu Hợp đồng hiện tại", E "Tên loại Hợp đồng"; A is read as text.
  - s04j: trimmed key "Mã loại Hợp đồng" taken from column A.
  - s04k: symbol and type name (first + nunique).
  - s06a:
    - `loai_hd_ten` comes from data (no fixed map).
    - New `thoi_han_hd`.
    - 0024 = 6 months, HĐ06TH.
  - s06b: `trung_ten_loai`.
  - s07:
    - New `e_file_trung_ten_loai`.
    - `e_template_ten_loai` now also covers HD12T.
    - Reasons say "Sheet Phân loại HĐ".
  - s10_hd12t / s10_hd24t / s10_hd24t_plbn: V3 layouts with 45 / 33 / 66 fields. Field names follow the marker rule on the V3 headers.
  - Input labels and step titles use the new eContract names.
  - `_comment` gains a 1.9.0 entry.
- `packs/authoring/hr-h5-labor-contract-review.json`: changelog line added; pack_version stays 1.6.0. The built `packs/hr-h5-labor-contract-review.json` is rebuilt with `_dwf_finish_support.finished_text`.
- Fixtures in `services/tests/fixtures/workflow_golden/files/`:
  - `hr07a-hd12t|hd24t|hd24t-plbn-marked-template.xlsx` rebuilt: row 1 = V3 header, row 2 = markers.
  - `hr07a-mapping-synthetic|no-code-0005|conflicting-symbol.xlsx`: sheet "HĐ" replaced by "Phân loại HĐ" (6 columns, V3 rows, "0024 " trailing space kept).
- `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl`: decisions regenerated from the run, plus a config comment.
- Tests:
  - `test_hr_07a_econtract_import_pack.py`: 1.9.0, marker counts 45/33/66, sheet "Phân loại HĐ" columns.
  - `test_hr_07a_econtract_import_pack_golden.py`: 0720 is refused (AD-40); new V3 field names; 0024 = 06 months.
  - `test_hr_07a_econtract_import_pack_pairs.py`:
    - SPEC_TABLE has 3 columns plus TYPE_NAME.
    - New tests:
      - Loai_HD follows column E (red with a fixed map — checked);
      - a code with no name is refused (red without `e_template_ten_loai`);
      - two names ⇒ E-FILE (red without `e_file_trung_ten_loai`).
  - `test_hr_07a_fptshop_pack.py`: the LC pin is now "own fragment 1.9.0, long_chau only", and wf_hr_07b is still byte-equal to ci.
- Docs:
  - 07a spec: Changelog, R-19, layout-table notes, AD-38 … AD-41, T-15, OQ-LC1 … OQ-LC7.
  - `hr-07-fptshop.html`: Changelog (6), R-6, diagram node.
  - `docs/guide/digital-worker-team-test-guide.html`: input labels.

## Exit gate

- pytest `--noconftest -o addopts='' -n 6` on test_hr_07a_econtract_import_pack{,_golden,_pairs}, test_hr_07a_fptshop_pack{,_golden}, test_s3_h5_pack, test_hr_07b_signing_reminder_pack, test_report_split_by → **236 passed, 2 skipped**.
- `scripts/check_pack_versions.py --base origin/ci` → exit 0.
- `uvx ruff check` on the changed tests → clean.
- `scripts/secret-scan.sh` on the changed files → CLEAN.
- 56 person strings (names / emails) from the V3 sample rows and sheet Chức danh, grepped in the added text and the unzipped xlsx → 0 hits.
- Pack objects wf_hr_07a_fptshop and wf_hr_07b are equal to HEAD.

## Not done

- PG-only and EKS pytest.
- Saving the real V3 mapping and the 3 V3 templates to CI.
- E2E on CI.
- A signs RAI 1.6.0.
- HR LC answers to OQ-LC1 … OQ-LC7.
- PDF page cut for Inside (UC-11, future spec).
