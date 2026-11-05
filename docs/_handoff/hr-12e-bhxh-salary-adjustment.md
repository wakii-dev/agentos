# hr-12e-bhxh-salary-adjustment — Execution Prompt

> Plan: `docs/specs/hr-12e-bhxh-salary-adjustment.html` (v2, B duyệt 2026-11-05) · Stages: 2 (+ review) · Deliverables: T-1…T-5
> GitLab #1843 · Jira AIN-1490 · nhánh `feat/1843-hr-12e-bhxh-salary-adjustment`, worktree `tmp/wt-1843`. Không commit/push.

## TASK
Hiện thực WF-HR-12e "HR-12e - Điều chỉnh lương BHXH": fragment thứ năm của An Xử Lý BHXH
(`hr-h6-social-insurance`), chỉ `long_chau`, nguồn `lc-inside-hr.getSalaryChangeEmployees(currentDate)`, chạy tay.

## WORKING DIR
`/Users/hungnt49/Workplace/agentos/tmp/wt-1843` (từ `origin/ci` `0f72c9db`). venv: `/Users/hungnt49/Workplace/agentos/.venv/bin/python`.

## CONTEXT
- 12a–12d là fragment `services/runtime/workforce_seed/packs/authoring/fragments/wf_hr_12{a,b,c,d}.json`, pack 1.3.0.
- 12e gần 12a nhất: s02m/j/t, s02a, s02b (bảng mã tỷ lệ), s03, s04 chép NGUYÊN 12a (chỉ đổi `depends_on`/rows của bước đầu).
- Aegis: tool `getSalaryChangeEmployees` đang ở working tree `~/Workplace/aegis` (chưa commit, người khác làm) —
  `kong-routes/apis/lc-inside-hr/{tools.yaml,openapi.yaml}` là hợp đồng; chỉ đọc, không sửa aegis.
- Test offline: `.venv/bin/python -m pytest --noconftest -o addopts='' -q …` (test cần PG sẽ ERROR — baseline, không phải do nhánh).

## OWNER DECISIONS (B 2026-11-05)
OQ-1 chạy tay (không `schedule`); OQ-4 toàn bộ dòng API vào file, không lọc, không lỗi "lương không đổi"/"thiếu N-1";
OQ-5 không kiểm CCCD (chỉ kiểm trống). Mặc định còn lại theo §Open Questions của spec.

## CONSTRAINTS
G0 (không per-case), G4 (canonical path, không sửa engine — đường `run_date` theo §Design "Ngày chạy vào biểu thức";
không chạy được ⇒ DỪNG, báo lại), G5 (budget: test ≤ 800, `dwf_catalog.py` ≤ 500, còn lại ≤ 500). Dữ liệu mock chỉ GIẢ
(`NV-MOCK-06xx`, CCCD `009906xx`, SĐT `090****6xx`, `BHXH-MOCK-06xx`). Không dùng dữ liệu thật của `tmp/inside/`.

## STAGES (DAG)
### Stage 1 — nguồn (T-1, T-2)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A | tool mock + catalog + skill thư viện + allow_tools + tài liệu MCP | `tools/mcp_mock/fixtures/lc-inside-hr.json`, `docs/specs/_tools/dwf_catalog.py`, `services/runtime/workforce_seed/packs/library-inside.json`, `fragments/wf_hr_12{a,b,c,d}.json` (CHỈ `allow_tools`), `services/tests/test_mcp_catalog_aegis.py`, `docs/integrations/mcp-*.{html,xlsx}` | 12d stage 1 (`docs/_handoff/hr-12d-bhxh-increase-maternity-return-stage-1-done.md`) |
- Exit gate: `test_mcp_mock_catalog` + `test_mcp_tool_contracts_doc` + `test_s2a_library_defs` + `test_mcp_catalog_aegis` (phần không cần PG) xanh.
- Handoff: `hr-12e-bhxh-salary-adjustment-stage-1-done.md`

### Stage 2 — workflow (T-3, T-4, T-5 phần docs) · Reads: stage-1-done
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| B | fragment, mẫu marker giả, overlay, pack, golden, test, intent, hướng dẫn, RAI | `fragments/wf_hr_12e.json`, `services/tests/fixtures/workflow_golden/files/d02lt-salary-adjust-marked-template.xlsx`, `authoring/hr-h6-social-insurance.json`, `packs/hr-h6-social-insurance.json`, golden ×2, `test_hr_bhxh_salary_adjust_pack.py`, hằng số test 12a/H6/finish, intent golden, `docs/guide/*`, RAI | 12a + 12d stage 2 |
- Exit gate: golden 12e strict 1.0 + broken exit 1; test pack 12e + 12a–12d + H6 xanh (trừ baseline PG/RAI); finish 2 lần cùng sha256.
- Handoff: `hr-12e-bhxh-salary-adjustment-stage-2-done.md`

### Final: review G8 → scan G9 → user test → user commit

## ORCHESTRATOR / ERROR RECOVERY
Đọc lại spec mỗi stage; kiểm exit gate bằng lệnh; lỗi ⇒ G4.3. Không EKS từ máy dev ⇒ T-6 chạy trên CI sau merge.

## FINAL EXIT
R-1…R-13 ✅ offline; review 0 P0–P1; scan CLEAN; user test + commit.
