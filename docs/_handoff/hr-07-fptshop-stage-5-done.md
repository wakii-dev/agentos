# hr-07-fptshop — Stage 5 done: HĐTV - BO / HĐTV - FO by Khối (AD-28, T-20, B approved 2026-12-16)

> Reads `hr-07-fptshop-stage-4-done.md`. Spec `docs/specs/hr-07-fptshop.html` (Changelog 21, AD-28,
> T-20, OQ-27). Source: BU FPT Shop chat 15–16/12 (chị Thảo: form BO 15/12 + V2, form FO V4,
> file quy đổi 16/12 v2, two answer tables).

## Files
- `authoring/fragments/wf_hr_07a_fptshop.json` **1.9.0** (66 steps):
  - inputs: `tpl_hdtv` label "Mẫu import eContract HĐ thử việc (HDTV) - BO"; new `tpl_hdtv_fo`
    "… (HDTV) - FO" right after it (stored, required, `.xlsx`);
  - sheet Hợp đồng: required column "Khối" (C); `s04g` derives `hd_khoi_co` (folded, '' if blank),
    `hd_khoi_khoa` ('*' if blank), `hk_pn`, `hk_loai`; `s04h` groups by (pn, mã, khoi_khoa);
    new `s04n_contract_khoi_list` = Khối values per (pn, mã) (`join_unique`);
  - sheet Chức danh: required column "Khối" (cell may be blank) → `cd_khoi`, `cd_khoi_khoa`;
  - person chain: `s05a` inside · `s05b` entity · `s05e` job title (moved up) · new `s05g` Khối list ·
    new `s05h` key (`co_khoi`, `khoi_nv`, `khoi_nv_goc`, `khoi_tra`) · `s05c` contract on
    (pn, mã, khoi_tra) · `s05d` rule · `s05f` run inputs. Join status renumbered:
    `_join_status_3` Chức danh, `_4` Khối list, `_5` Hợp đồng, `_6` Rule warning HĐ;
  - rules: `e_khoi_thieu`, `e_khoi_khong_co`, `e_khoi_ma_cd` (new — the last added by the senior
    review: no jobCode on Inside + a code split by Khối was silently dropped, P1); `e_template_hd_khong_co`,
    `e_template_pl_khong_co` only when the code is not split by Khối; 7 templates
    (`HDTV-BO`, `HDTV-FO`, …) in `hop_le_mau`, the signer / stamp / trial-title checks and the
    "không có trong 7 mẫu" reason; `s07r` fills `§khoi_nv_goc§`;
  - branches: `s09/s10/s11_hdtv` = HDTV-BO (48 columns: + `so_hdld`, signer 2 = signer 1,
    stamp 2 = stamp 1, CC = CC 1; − `mapx`, `ngayob`); new `s09/s10/s11_hdtv_fo` = HDTV-FO
    (36 columns, 1 signer, 1 stamp, CC 1), file `hr07a-fptshop-hdtv-fo-{form_ec}.xlsx`.
- `packs/hr-h5-labor-contract-review.json` rebuilt by finishing ONLY the h5 draft + overlay
  (the full `--finish` / `_dwf_finish_support` currently fails on `ams-w1-ticket-coordination`,
  pre-existing on origin/ci); before the edit it reproduced the shipped file byte-for-byte.
- Fixtures `services/tests/fixtures/workflow_golden/files/`: `hr07a-fptshop-hdtv-marked-template.xlsx`
  (rows 1–2 of BU form BO 15/12; row 3 of the BU file has a real e-mail / phone — not copied),
  new `hr07a-fptshop-hdtv-fo-marked-template.xlsx` (rows 1–2 of FO V4), mapping synthetic + missing-sheet
  with column Khối (FPT SHOP 0004 Khối BO → HDTV-BO 'BO-HDTV-2025', Khối FO → HDTV-FO 'FO-HDTV-MOCK',
  VIỆT HÀN 0004 blank Khối → HDTV-BO).
- Golden `wf_hr_07a_fptshop.jsonl` (+ `_broken`): input `tpl_hdtv_fo`; 0701 (FPT SHOP, JD-MOCK-01 =
  Khối FO) → FO file, 0725 (Việt Hàn) → BO file; 1.8.0 values kept, moved to the new layouts.
- Tests: `test_hr_07a_fptshop_pack.py` (BRANCHES 7, labels, steps, slug rule only for the 5 BU
  FORM-sheet forms), `test_hr_07a_fptshop_pack_golden.py` (+4 Khối cases, +3 from review: blank jobCode, mapping without Khối, old BO template).
- E2E `services/ui-v2/e2e/hr-07a-fptshop.spec.ts`: 8 stored inputs, FO file in the 8 outputs.

## Contract / shape
- Run form: `contract_list` + `hdld_mapping` + 7 `tpl_*` (`tpl_hdtv`, `tpl_hdtv_fo`, `tpl_hdld12t`,
  `tpl_hdld36t`, `tpl_hdkxd`, `tpl_pl_chuc_danh`, `tpl_pl_bo_nhiem`).
- Mapping file (BU): sheet Hợp đồng + "Khối" column; sheet Chức danh "Khối" column must exist.
- Old saved files after deploy: old mapping (no Khối column) ⇒ s04e stops naming the column;
  `tpl_hdtv_fo` empty ⇒ run cannot start; old BO template (`mapx`) ⇒ s11_hdtv stops naming markers.

## Tests (local, `--noconftest`, fake engine)
- `test_hr_07a_fptshop_pack.py` + `_golden.py`: **62 passed** (baseline origin/ci 53).
- Neighbours (s3_h5, 07a LC, 07b, lc_hr_profile_contract, dwf schema): green except two reds proven
  on a clean origin/ci worktree (pack_portals fresh-finish = ams-w1 finish error, GitLab #3284; wl_hr defs needs PG).
- `check_pack_versions --base origin/ci` clean; ruff 0.17.6 clean; `tsc -p tsconfig.e2e.json` 0.
- Senior review pass 1 (spec Reviewer Log): 1 P1 fixed, 0 P0–P1 left.
- Not run: pytest / E2E on EKS (no `~/.kube/agentos-eks-dev.yaml` on this machine).

## BU files checked with the real filler
- FO V4: 36 markers, 3 rows fill; row 1 = eContract variable names (BU "khớp r").
- Mapping v2 (16/12 14:41): all columns, 7 templates, no duplicate key, 355 job titles with Khối.
- BO V2 (16/12 14:30, BU "khớp r"): not on this machine yet — run the filler on it before BU saves.
