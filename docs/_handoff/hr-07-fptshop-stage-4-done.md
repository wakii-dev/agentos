# hr-07-fptshop — Stage 4 done: one file per eContract form (OQ-16, B "ok" 2026-12-01)

> Reads `hr-07-fptshop-stage-3-done.md`. Spec `docs/specs/hr-07-fptshop.html` (K-12…K-14, D-5, AD-15, AD-16, OQ-16/24/25).

## Files
- Generic tier (orchestrator, AD-15): `services/runtime/operations/report.py` (split path drops split /
  file-name columns that are not markers of an xlsx marker template, like docx),
  `services/runtime/report_delivery/template_marker.py` (`xlsx_marker_names`),
  `services/tests/test_report_split_by.py` (+2 tests; the first is red without the fix).
- `authoring/fragments/wf_hr_07a_fptshop.json` — 6 branches (HDTV, HDLD12T, HDLD36T, HDKXD, PL CHUC DANH,
  PL BO NHIEM; 56 steps), `s10_<b>` columns = markers of the BU FORM sheet row 1 + `form_ec`,
  `s11_<b>` `split_by: form_ec`, filename `hr07a-fptshop-<b>-{form_ec}.xlsx`; inputs `tpl_hdld36t`,
  `tpl_hdkxd` replace `tpl_hdld36t_kxd`; slot vocabulary 6; per-slot check lists; signer birth-date
  checks + derivations removed (AD-16).
- `authoring/hr-h5-labor-contract-review.json` (changelog line, still 1.6.0) + rebuilt
  `packs/hr-h5-labor-contract-review.json` (`_dwf_finish_support.finished_text`).
- Fixtures `services/tests/fixtures/workflow_golden/files/`: 6 marker templates rebuilt from row 1 of
  FSHOP-FORM-HDTV / -12T / -36T / -KXD, FORM-PL CHUC DANH / BO NHIEM (headers only; HDTV from column C;
  HDTV SĐT người ký / đóng dấu unmarked); `hr07a-fptshop-hdld36t-kxd-marked-template.xlsx` deleted;
  new `hr07a-fptshop-hdld36t-marked-template.xlsx`, `hr07a-fptshop-hdkxd-marked-template.xlsx`;
  mapping: FPT SHOP 0007 → HDLD36T / HD_THOI-HAN-36-THANG, 0008 → HDKXD / HD_KHONG_XAC_DINH_THOI_HAN,
  VIỆT HÀN 0007 + 0008 → HDLD36T / VH_36T&KXĐ.
- Golden `wf_hr_07a_fptshop.jsonl` (+ `_broken`): inputs, 8 files, s10 records of the new layouts.
- Tests `test_hr_07a_fptshop_pack.py` (BRANCHES 6, split = `form_ec`, seven stored files),
  `test_hr_07a_fptshop_pack_golden.py` (field names of the forms; +3: file content per form without
  the form column, unknown slot 'HDLD36T&KXD' rejects naming it, empty form rejects).
- Spec + `docs/_handoff/hr-07-fptshop.md` (stage 4).
- Generator (not in repo): scratchpad `stage4/gen.py` — reads only row 1 of the BU FORM sheets.

## Contract / shape
Files of the golden batch: hdtv BO-HDTV-2025 + FRTVH-HĐTV · hdld12t VH_12T · hdld36t
HD_THOI-HAN-36-THANG (0715, 0717) + VH_36T_KXĐ (0704 36T, 0722 KXĐ) · hdkxd HD_KHONG_XAC_DINH_THOI_HAN ·
pl_chuc_danh PLHD_CHUCDANH_VER2 · pl_bo_nhiem PHU_LUC_BO_NHIEM_VER2. Marker counts 43/50/43/38/32/45.

## Exit gate (run 2026-12-01)
- pytest --noconftest -o addopts='' -n 6: fptshop_pack, fptshop_pack_golden, report_split_by,
  hr_07a_econtract_import_pack*, s3_h5_pack, hr_07b_signing_reminder_pack → 233 passed, 2 skipped.
- Red check: fills switched back to `split_by: ten_to_chuc` ⇒ 2 failed (golden gate + file test); restored.
- `check_pack_versions --base origin/ci` → exit 0; `wf_hr_07a.json` diff vs origin/ci empty;
  `wf_hr_07a` / `wf_hr_07b` pack objects == origin/ci.
- `scripts/secret-scan.sh` on changed files + fixtures: CLEAN. BU people grep (118 candidate strings
  from rows ≥2 of the BU person sheets, incl. 27 e-mails): hits only company names / generic labels.
- `uvx ruff check` on changed Python: clean.

## Not done
PG-only tests / EKS pytest (no kubeconfig); BU answers OQ-24/25 and SĐT columns of the HDTV form (T-17).
