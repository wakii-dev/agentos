# hr-07-fptshop — Stage 2 done: workflow + pack (T-14, T-15, T-10 scope)

> Reads `hr-07-fptshop-stage-1-done.md`. Spec `docs/specs/hr-07-fptshop.html` (AD-7 … AD-14).

## Files
- NEW `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_07a_fptshop.json` —
  `wf_hr_07a_fptshop` 1.0.0, `tenants: ["fptshop"]`, `mcp_servers: [ict-hr-profile]`, golden
  `services/tests/fixtures/workflow_golden/wf_hr_07a_fptshop.jsonl`, source_ref the spec.
- `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_07b.json` — ONLY `tenants` →
  `["fptshop", "long_chau"]` (B 2026-11-30: same bot FLC.BanNhanSu, same test recipients).
- `services/runtime/workforce_seed/packs/authoring/hr-h5-labor-contract-review.json` —
  `include_workflows` [wf_hr_07a, wf_hr_07b, wf_hr_07a_fptshop], `pack_version` 1.6.0, changelog line,
  pack `_comment` (deployed workflows / tenants).
- REBUILT `services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json` via
  `_dwf_finish_support.finished_text` (= `pack_from_template.finished()` on the committed drafts, AD-4).
- NOT touched: `authoring/fragments/wf_hr_07a.json` (`git diff origin/ci` empty).

## Contract / shape
Pack: `deployment = {kind: ho_shared, tenants: [fptshop, long_chau], workflow_tenants: {wf_hr_07a:
[long_chau], wf_hr_07a_fptshop: [fptshop]}}` (wf_hr_07b equals the pack tenants ⇒ no entry);
`mcp_servers` = lc-hr-profile + ict-hr-profile; `intent_labels` + `workflow:wf_hr_07a_fptshop`.
`wf_hr_07a` and `wf_hr_07b` objects == origin/ci (dict equality, checked).

Workflow (53 steps, no LLM, no approval):
- `s00_run_inputs` (string inputs `ma_inside_nguoi_tao`, `nguoi_day_hd`, `email_nguoi_day_hd`, OQ-15) ·
  `s01` list intake (14 cols, unique (Mã NV, Mã mẫu), ≤500) · `s02` rename · `s02d` keys (`pn_khoa` =
  `text_replace(fold_text(x),' ','')`, `ma_hd_ky`, `la_pl`, `khoa_loai` = Mã mẫu for appendix else code) ·
  `s02f` / `s03` one call `mcp_ict_hr_profile_get_employee_profiles_by_codes`@1.1.0.
- Mapping: Pháp nhân `s04a…s04d` (intake → working names → key → group, count) · Hợp đồng
  `s04e…s04h` (group by (entity, code|template), count) · Rule warning HĐ `s04i/j` (unique key) ·
  Chức danh `s04k…m` (unique (PHAPNHAN, Mã chức danh), signer birth date both formats).
- Joins `s05a…s05f`: Inside (`_join_status`), Pháp nhân (`_2`), Hợp đồng (`_3`), Rule (`_4`, on
  `currentContract`), Chức danh (`_5`, on (entity, jobCode)), run inputs (`_6`).
- `s06a` contract data, next-contract verdict `ky_tiep` (''/KHONG_CO_LUAT/KHONG_DOC_DUOC/CHAN),
  dates (TV: companyStartDate + days − 1; months: end + 1, + N months − 1; KXĐ: no end) ·
  `s06b` appendix dates, `so_tai_lieu` = ppxCode/ddMMyyyy/symbol/suffix, `ten_tai_lieu` by style,
  level (R-14), salaries, `thoi_gian_dam_nhiem`, flags.
- `s07` 78 checks (file, entity, sheet Hợp đồng, appendix fields, Inside V1 incl. ppxCode, 2-contract
  block from `Chặn 2 HĐ`, next-contract rule, Chức danh by template) · `s07w` 3 warnings · `s07r`
  values into reasons · `s08*` split / lists · 5 branches `s09/s10/s11_<b>` on `mau_agent`, fill
  `template_report_fill`@1.3.0 marker mode, `split_by: ten_to_chuc` (AD-8) · `s12/s13` Excel lists.

## Exit gate (run)
- `python3 scripts/check_pack_versions.py --base origin/ci <hr-h5 pack> <library-inside>` → `base=f7d9a17 (origin/ci)`, exit 0.
- pack lint (`pack_lint.lint_pack`) → only `[rai] RAI record signed for pack_version '1.5.0', pack is '1.6.0'` (T-7, A signs).
- `git diff origin/ci -- …/fragments/wf_hr_07a.json` empty; `wf_hr_07a`, `wf_hr_07b` pack objects == origin/ci.

## Gap found (NOT fixed — generic tier, out of this slice)
xlsx `marker` fill requires every table column to be a marker (`template_marker._check_fields`);
only docx drops the split column (`operations/report.py`). So `split_by` on the eContract form column
is impossible with the BU templates ⇒ AD-8 splits per legal entity (organisation-name marker); the
FPT SHOP / VIỆT HÀN `HDLD36T&KXD` file mixes the 36-month and KXĐ forms. Fix = generic change
(drop non-marker split columns for xlsx marker like docx) + then `split_by: form_ec`; needs an issue.
