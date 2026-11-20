# hr-07a v12 — Execution Prompt
> Plan: docs/specs/hr-07a-econtract-import-prep.html §Design "v12 — Không quy đổi" + AD-32 + T-12 (B duyệt 2026-11-13) · Stages: 3 · Deliverables: T-12

## TASK
Mã loại HĐ HR ghi (cột C) = mã HĐ sẽ ký, không quy đổi. Sheet HĐ 5 cột (file BU 13/11); cặp (mã, mẫu) đọc từ sheet; bảng cố định 7 mã.

## WORKING DIR
/Users/macbook/orca/workspaces/agentos/HR-07, nhánh `feat/1997-hr07a-v12-no-conversion` (tách từ `origin/ci` 8df4d348).

## CONTEXT
- wf_hr_07a 1.2.2 (37 bước) chạy trên EKS; v11.2 quy đổi qua s04m / s05d.
- File BU mới (ngoài repo, có dữ liệu thật ở sheet Chức danh): `/Users/macbook/Downloads/Template Econtract.PPX. Mapping (2).xlsx`.
- Test: `.venv/bin/python -m pytest --noconftest -o addopts='' <files> -q -p no:cacheprovider`. Pack regen: `bash tmp/hr07a-t5/regen.sh`.

## QUYẾT ĐỊNH B (theo đề xuất spec v12)
OQ-B22: 0024 ⇒ HĐ12TH, 0007 ⇒ HĐ36TH · OQ-B23: 0007 Loai_HD "Hợp đồng lao động xác định thời hạn 36 tháng" · OQ-B24: tiêu đề cột C "Mã loại HĐ mới" · OQ-B25: PLBN chỉ với cặp có trong sheet · OQ-T25: fragment khai tiêu đề đã cắt khoảng trắng · OQ-T26: giữ currentContract trong aegis, quy trình không đọc.

## CONSTRAINTS
§0 / §3 (không per-case, không skill mới, không đổi code nền tảng) · §6 size · §9 R-17 chỉ dữ liệu tổng hợp trong repo · §13 · không commit trong stage.

## STAGES
### Stage 1 (song song)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A core | fragment 1.3.0, fixtures, golden, tests, pack regen, RAI record, e2e spec / Cowork script | `packs/authoring/fragments/wf_hr_07a.json`, `packs/authoring/hr-h5-labor-contract-review.json`, `packs/hr-h5-labor-contract-review.json`, `services/tests/fixtures/workflow_golden/{wf_hr_07a.jsonl,files/hr07a-*.xlsx}`, `services/tests/test_hr_07a_*.py`, `services/tests/test_s3_h5_pack.py`, mock `lc-hr-profile.json` (nếu cần), `docs/governance/rai/hr-h5-labor-contract-review.json`, `services/ui-v2/e2e/hr-07a-econtract-import.spec.ts`, `scripts/e2e/hr_07a_cowork_e2e.py`, file sinh từ lệnh repo (factory_scenario, MCP docs) |
| B artefacts | file mẫu tải về, hdld_mapping v3, file dữ liệu test CI, báo cáo BU | `tmp/hr07a-v12/*` (ngoài git), `tmp/hr07a-stored-templates/hdld_mapping.xlsx`, `~/Downloads/hr07a-mau-danh-sach-ky*.xlsx`, `docs/_handoff/hr-07a-bu-template-issues.html` |
- Exit gate: pytest 3 module hr_07a + s3_h5 xanh; regen ×2 cùng sha; `pack_lint` chỉ còn finding RAI; B: openpyxl đọc lại file.
- Handoff: `docs/_handoff/hr-07a-econtract-import-prep-v12-stage-1-done.md`.

### Stage 2: golden sheet HĐ thật (file BU 13/11, `tmp/v11-realhd/run.py`) + senior review (§8) + scan (§9) + commit.
### Stage 3 (B bảo push): push, MR, merge, deploy; lưu hdld_mapping v3 + sample contract_list trên CI; E2E Playwright + Cowork.

## ORCHESTRATOR / ERROR RECOVERY / FINAL EXIT
Theo §2. FINAL: T-12 ✅, golden xanh, review 0 P0–P1, scan CLEAN, commit.
