# hr-12-bhxh-decrease-resigned — Execution Prompt
> Plan: docs/specs/hr-12-bhxh-decrease-resigned.html (B duyệt 2026-10-30) · Stages: 4 · Deliverables: T-1…T-11

## TASK
Thu hẹp WF-HR-12 về "báo giảm BHXH do nghỉ việc": nguồn API resigned của Inside (qua aegis), tra 3 bảng
pack, tính 14 cột vàng, kiểm dòng, điền D02-LT vào file mẫu của HR bằng chế độ `marker` (năng lực chung
mới của `report_delivery`), HR duyệt.

## WORKING DIR
`/Users/hungnt49/Workplace/agentos`, nhánh `feat/hr-12-bhxh-decrease-resigned` (tách từ `origin/ci` @ bff0db55).
Không commit trong stage. KHÔNG đụng các file chưa commit có sẵn của người khác
(`docs/devops-deployment/ci-factory-config-diffs/*`, `docs/specs/run-summary-tool-facts.html`,
`docs/_handoff/local-fresh-bootstrap-e2e-2026-10-19.md`).

## CONTEXT
- Python có đủ deps: `python3` hệ thống (pandas, openpyxl, psycopg, pytest, lxml, PIL; KHÔNG có defusedxml). `.venv` rỗng.
- Test PG-only: cần `AGENTOPS_TEST_PG_URL`. Hạ tầng (docker/kind) hiện CHƯA chạy ⇒ test chạy khi có PG.
- Pack `services/runtime/workforce_seed/packs/hr-h6-social-insurance.json`; bảng pack tham chiếu bằng `${table.<name>}`.
- Dispatch chế độ template: `services/runtime/report_delivery/renderers.py` (~dòng 141, nhánh `update_by_key`).
- Context7 không có trong phiên ⇒ ghi `unverified` ở §Design.

## QUYẾT ĐỊNH B
- Duyệt spec 2026-10-30. OQ chưa trả lời ⇒ chọn phương án an toàn, ghi "Autonomous Decisions":
  - OQ-10: bảng chức danh chuyển đổi (tên chức danh, không PII) dùng dữ liệu thật; bảng BO + MA_VUNG dùng SYNTHETIC.
  - OQ-2: giải mã `socialInsuranceRate` qua bảng pack (dữ liệu), mặc định synthetic; mã lạ ⇒ dòng lỗi.
  - OQ-4: cửa sổ lastDay = [ngày cuối tháng N-1, ngày cuối tháng N − 1].
  - OQ-8: điền file trước, duyệt sau. OQ-9: chức danh không có trong bảng ⇒ giữ nguyên + KHÔNG lỗi.
  - OQ-11: dịch dòng để sau; thiếu dòng trống ⇒ dừng + báo.

## CONSTRAINTS
§0 (Tool/Context/Validation/Governance), §3 (không per-case: engine marker không mang tên nghiệp vụ),
§5 (PG-only test, E2E qua kind), §6 (size budget 500 LOC, không os.getenv, đọc Excel qua csv_io nếu đọc bảng),
§9 (không PII thật trong fixture), §13 (đọc module + nơi gọi + khuôn trước khi viết).

## STAGES (DAG)
### Stage 1 — song song
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| A | T-1, T-2 engine marker | `services/runtime/report_delivery/template_marker.py` (mới), `renderers.py`, `services/requirements.txt` (defusedxml), `services/tests/test_template_marker.py`, `services/tests/fixtures/template_marker/*` | `template_update.py` + `test_template_update.py` |
| B | T-3 tool resigned | `docs/specs/_tools/dwf_catalog.py`, `services/runtime/workforce_seed/packs/library-inside.json`, `tools/mcp_mock/fixtures/inside.json`, `docs/integrations/mcp-requirements.*`, `docs/integrations/mcp-tool-contracts.html` | skill `mcp_inside_list_employee_changes` |
- Exit gate: `pytest services/tests/test_template_marker.py services/tests/test_mcp_requirements_doc.py services/tests/test_mcp_tool_contracts_doc.py` (khi có PG).
- Handoff: `docs/_handoff/hr-12-bhxh-decrease-resigned-stage-1-done.md`

### Stage 2 — T-4, T-5, T-6 (một agent, cùng file pack)
Files: `hr-h6-social-insurance.json`, `services/tests/fixtures/workflow_golden/wf_hr_12*`.
Exit gate: `pytest services/tests/test_workforce_seed_pack.py services/tests/test_workflow_golden_run.py` + golden wf_hr_12.

### Stage 3 — T-7 E2E kind → T-8 review (§8.8) → đồng bộ tài liệu → scan (§9) → B test → commit
### Stage 4 — bên ngoài: T-9 aegis, T-10 so file tay tháng 9, T-11 kho mẫu

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 ·
ghi handoff · stage kế.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · hạ tầng chết ⇒ dựng lại, không mock · Context7 không có ⇒ `unverified`.

## FINAL EXIT
T-1…T-8 ✅ · golden wf_hr_12 xanh · E2E kind đạt · review 0 P0–P1 · scan CLEAN · B test xác nhận ⇒ commit.
