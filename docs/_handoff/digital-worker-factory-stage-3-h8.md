# digital-worker-factory — Stage 3 H8 "Phân tích nhân sự (HRBP)" (WF-HR-13, WF-HR-14) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Validation** (every number is a fixed formula: rule_partition, short_return_flag, grouped_rate, grouped_summary_report; no model step) · **Security** (aggregates only, the per-person list is withheld, minimal columns, no names) · **Governance** (both workflows held at `tested`, HRBP approval on WF-HR-14).

## Result
| Workflow | Steps | Status | Missing |
|---|---|---|---|
| `wf_hr_13` Báo cáo luân chuyển (Dược) | s01 `inside.fetch_report` (report 4205, `${period}`) → s02a `ref_table_read` → s02b `rule_partition` (drops báo hồng) → s02c `short_return_flag` (≤5 days then back, the definition default) → s03 `grouped_rate` (events / `headcount` run input, by vùng × nhóm thâm niên) → s04 `grouped_summary_report` (vùng/chức danh/thâm niên: `luot_chuyen`, `so_nv_chuyen`, `staff-transfer-report.xlsx`) → s05 `dataset_store` **guarded off, degrades with the reason** | **tested** | IR-H8-1 min group size 5; OQ-H8-1/2/3 |
| `wf_hr_14` Báo cáo nghỉ việc (Dược) | s01a `ssc.search_tickets` (resignation, `${since}`, `company_code=${tenant.ssc_company}`) → s01b `get_ticket` for_each (≤200) → s02 `rule_partition` (`khong_ghi_ly_do`; everything else is unmatched = "Chưa phân loại") → s03 HRBP approval (`hr.approver`) → s04 `grouped_summary_report` (by `check_id`) | **tested** | IR-H8-2 (stops loud at s02: `column 'ly_do' not found`); IR-H8-1; OQ-H8-4 (no reason-group table) |

The pack is L1 and has no step at L3 or above, so it needs no RAI record. Deployment is `ho_shared [fptshop, long_chau]` with `tenant_params.ssc_company` set to FPTSHOP / LONGCHAU (the synthetic stand-ins from H6). The template says long_chau, "cần HR xác nhận".

## Gates (real output)
- Run in-process for THIS stem only (draft regenerated, finished pack written by the real `--finish` code after `config` landed in STEP_KEYS). Test `test_this_finished_pack_is_reproducible_from_the_generator` passes: the draft is unchanged and the finished pack is byte-identical.
- The whole-repo `--check` gives rc 1. That drift is NOT mine: `drafts/hr-h2-candidate-screening.json` and the mapping report come from H2's in-flight generator work. An earlier run showed `hr-h7-employee-support.json` drifting, also another worker's.
- `pack_lint.py packs/hr-h8-hr-analytics.json --json` gives `"ok": true, "findings": []`.
- Goldens on the shared fake engine:
  - `wf_hr_13` (2 cases) and `wf_hr_14` (1 case) give exit 0 in both tenants, with strict 1.0, writes 0 and pii 0.
  - Both `_broken` sets exit 1.
- PG :5434 under the mutex: seed installs both workflows in both tenants as `tested`. Publish is refused with `mcp_credential`, then credentials are bound (wf_hr_13 1 usage, wf_hr_14 2), then it is `published`.
- `test_s3_h8_pack.py` + `test_s3_h8_golden.py`: **`16 passed in 11.04s`**.
- ruff clean, `legacy_name_gate` rc 0, `secret-scan.sh` (8 files) `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (finished pack mutated, run, restored: 15 passed)
| Revert | Result |
|---|---|
| báo hồng rule value changed | 3 failed |
| short-return reads `matched` instead of `unmatched` | 3 failed |
| s05 `degrade_when_skipped` removed (silent skip) | 4 failed |

## Files
- **New:**
  - `services/runtime/workforce_seed/packs/authoring/hr-h8-hr-analytics.json`
  - `services/runtime/workforce_seed/packs/hr-h8-hr-analytics.json` (written by `--finish`)
  - `services/tests/fixtures/workflow_golden/wf_hr_{13,14}{,_broken}.jsonl`
  - `services/tests/test_s3_h8_pack.py` (189 LOC)
  - `services/tests/test_s3_h8_golden.py` (82 LOC)
- No shared file edited. The report-4205 rows are generated in-test.

## Contracts / shapes
- Report 4205 columns, **synthetic**: `ma_nv, vung, chuc_danh, nhom_tham_nien (duoi_6_thang|tu_6_thang), so_ngay_o_shop_moi, ve_lai_shop_cu (bool)`.
- `headcount` run input (table): `vung, nhom_tham_nien, nv_co_mat`.
- `s03.rates`: `vung, nhom_tham_nien, nv_co_mat, events, rate`. A missing or ≤0 denominator gives `rate = null`, and the group is kept (golden case 2).
- `s04.summary`: `vung, chuc_danh, nhom_tham_nien, luot_chuyen, so_nv_chuyen`. It has no `ma_nv`.

## Integration requests
- **IR-H8-1 (library-hr owner): minimum group size.** No definition can suppress a small group today.
  - Add new versions `grouped_summary_report@1.1.0` and `grouped_rate@1.1.0` with a parameter `min_group_size` (integer, default **5**, admin may raise and never lower below 5).
  - Ops to add: `derive_column _members=1` → aggregate count per group → `detect` with `emit: valid` on `members >= ${min_group_size}` → output the kept groups. Add a second output `suppressed` that holds only the number of suppressed groups (no keys, no counts). For `grouped_rate`, the test is on both `events` and the denominator.
  - Then the generator picks 1.1.0, I bind nothing (the default is 5), switch both workflows to `published`, and update `test_both_workflows_stay_tested_until_small_groups_can_be_suppressed`. That test goes red by design when `min_group_size` appears.
  - Today golden case 1 shows a Vùng 2 group with 1 event, which is exactly the risk.
- **IR-H8-2 (generator, same gap as H2): list of objects → table.** A for_each per-item read whose result feeds a table step needs a generated `template_columns_select@1.0.1` part in between.
  - The part takes `rows=${<for_each step>.items}` and `columns=[{field:"fields.ly_do", as:"ly_do"}, …]`. Dotted select is already supported by the transform `_nested_source` from S2c.
  - For WF-HR-14 it sits between `s01b_get_ticket` and `s02_detect`. Then re-pin `wf_hr_14.jsonl` (it currently pins the loud stop).
- **IR-H8-3 (generator / template): WF-HR-13 has no approval row.** The template says "Đề xuất HRBP kiểm tra số liệu trước khi phát hành", but the generated chain has no approval before the file.

## Autonomous decisions
- Every workflow is `tested`, as the orchestrator directed. The publish gate is proven on PG, but the hold is the pack status.
- TT5 "DS luân chuyển chi tiết" (per-person rows) is guarded `False` and degrades with a reason. B asked for aggregates only, and `dataset_store` also needs a server-owned envelope (WL-gen P2). Its `config` is filled with synthetic column names so the markers are gone.
- No reason groups were invented. The only rule is the generic "no reason written" check, and the rest stays "Chưa phân loại", which is the template's own fallback. An empty rule table is refused by lint and the loader (fail-loud), so it is not shipped.
- The denominator is a run input, because the template names no system source for "NV có mặt trong tháng". `inside.get_headcount` is per org_unit with nested `by_position` and has no seniority band.
- Trigger is chat only. The template wants monthly, but `relative_date` has no `yyyy-MM` format (H6 debt).
- File names are English (§13.1).

## Open questions (B / HRBP)
- **OQ-H8-1**: the real columns of insidepharmacy report 4205 (vùng, chức danh at transfer, seniority at transfer, stay days, return flag).
- **OQ-H8-2**: the system source for headcount present in the month, per vùng × seniority.
- **OQ-H8-3**: may a per-person transfer list be kept (TT5), where, and who sees it (DPIA OQ-7)?
- **OQ-H8-4**: the HRBP reason-group table for HR-14 ("chưa có bảng nhóm lý do"). It goes in as a pack table bound to `rule_partition.rules`.
- **OQ-H8-5**: tenant. Is "Dược" long_chau only? The generator keeps both tenants.

## New debt (orchestrator to ledger)
- **P2**: intermediate step outputs (`s02b`/`s02c`) keep per-person rows (`ma_nv` only, no names) in the run record. Only the report file is aggregate-only. A run-output retention/redaction rule for analytics is needed.
- **P2**: free-text resignation reasons (health/family) will reach the rule step unredacted once IR-H8-2 lands. No model is involved, but the run outputs hold them, so field minimisation is needed before the DPIA.
- **P3**: `grouped_rate` returns `events` as float (`3.0`).

## Versions
No new dependency. Context7 not used (no library API) — `unverified`.
