# hr-12d-bhxh-increase-maternity-return — Execution Prompt

> Plan: `docs/specs/hr-12d-bhxh-increase-maternity-return.html` (v4, Pass 3, đã duyệt 2026-11-03) · Stages: 2 (+ review) · Deliverables: T-1…T-5
> GitLab #1785 · Jira AIN-1487 · làm trên CÙNG nhánh với 12c, sau commit `7b3a2735`. Không commit/push.

## TASK
Hiện thực WF-HR-12d "Tăng BHXH do nghỉ thai sản đi làm lại": fragment thứ tư của An Xử Lý BHXH
(`hr-h6-social-insurance`), chỉ `long_chau`, nguồn `lc-inside-hr.getMaternityEndEmployees`, dùng chung
mọi bước với 12c trừ s01 và `s05x_variant`.

## WORKING DIR
`/Users/hungnt49/Workplace/agentos/tmp/wt-1784`, nhánh `feat/1784-hr-12c-bhxh-increase-new-contract`
(HEAD `7b3a2735` = 12c). Thay đổi để ở working tree.

## CONTEXT
- 12c đã đưa AD, AG, cờ `bat_buoc_so_so_bhxh` vào `s05x_variant`; check chung `thieu_so_so_bhxh` bật theo cờ.
- aegis `a435a8a6`: `EmployeeMaternityEndDto` = 21 trường của `EmployeeFirstContractDto` với `maternityEndDate`
  thay `contractSignDate`; 403 `InsideForbidden`.
- Test offline: `.venv/bin/python -m pytest --noconftest -o addopts='' -q …` (venv ở `/Users/hungnt49/Workplace/agentos/.venv`).
- Không có quyền EKS: chỉ code + test offline.

## OWNER DECISIONS (đã chốt, phải phản ánh)
X = AD = `maternityEndDate` + 1 (ô ngày Excel dd/mm/yyyy); AG null; `bat_buoc_so_so_bhxh` = true; AB TL/TM theo
`dualInsuranceFlag`; AC số thứ tự; gọi tool với đúng from/to của form; không đối chiếu 12b; chỉ `long_chau`;
403 qua `tool_error_hook`. OQ-10, OQ-11 còn mở (không tự quyết). Tên workflow theo yêu cầu giao việc:
"HR-12d - Tăng BHXH do nghỉ thai sản đi làm lại" (spec R-7 ghi "…đi làm lại sau thai sản").

## CONSTRAINTS
G0 (không per-case), G4 (canonical path, không mở đường thứ hai), G5 (budget: test ≤ 800, còn lại ≤ 500;
`dwf_catalog.py` giữ 500). Bộ biểu thức không gọi thuộc tính. Dữ liệu mock chỉ GIẢ (CCCD `009905xx`, SĐT `090****5xx`,
`NV-MOCK-05xx`, `BHXH-MOCK-05xx`). Không commit trong stage.

## STAGES (DAG)
### Stage 1 — nguồn (T-1, T-2)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A | tool mock + catalog + skill thư viện + allow_tools + tài liệu MCP | `tools/mcp_mock/fixtures/lc-inside-hr.json`, `docs/specs/_tools/dwf_catalog.py`, `…/packs/library-inside.json`, 3 fragment cũ (`allow_tools`), `services/tests/test_mcp_catalog_aegis.py`, `docs/integrations/mcp-*.{html,xlsx}` | 12c stage 1a |
- Exit gate: `test_mcp_mock_catalog` + `test_mcp_tool_contracts_doc` + `test_s2a_library_defs` xanh.
- Handoff: `hr-12d-bhxh-increase-maternity-return-stage-1-done.md`

### Stage 2 — workflow (T-3, T-4, T-5) · Reads: stage-1-done
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| B | fragment, overlay, pack, golden, test, hướng dẫn, RAI | fragment 12d, `authoring/hr-h6-social-insurance.json`, `packs/hr-h6-social-insurance.json`, golden ×2, `test_hr_bhxh_increase_maternity_pack.py`, test 12a/H6/finish (hằng số), `docs/guide/*`, RAI, spec | 12c stage 2 |
- Exit gate: lệnh trong stage-2-done.
- Handoff: `hr-12d-bhxh-increase-maternity-return-stage-2-done.md`

### Final: review G8 → scan G9 → (user test, user commit)

## ORCHESTRATOR / ERROR RECOVERY
Đọc lại spec mỗi stage; kiểm exit gate bằng lệnh; lỗi ⇒ quy trình bug G4.3 tại stage đó. Không có EKS ⇒ ghi lệnh
chưa chạy vào handoff stage 2.

## FINAL EXIT
R-1…R-12 ✅ offline; golden strict 1.0, broken exit 1; review 0 P0–P1; scan CLEAN; user test + commit.
