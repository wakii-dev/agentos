# hr-12f-bhxh-decrease-long-leave — Execution Prompt

> Plan: `docs/specs/hr-12f-bhxh-decrease-long-leave.html` (v1, B duyệt 2026-11-19) · Stages: 2 (+ review) · Deliverables: T-1…T-5
> GitLab #2344 · Jira AIN-1619 · nhánh `feat/2344-hr-12f-bhxh-decrease-long-leave`, worktree `tmp/wt-2344`. Không commit/push.

## TASK
Hiện thực WF-HR-12f "HR-12f - Giảm BHXH nghỉ ốm / không lương": fragment thứ sáu của An Xử Lý BHXH (`hr-h6-social-insurance`), chỉ `long_chau`, nguồn `lc-inside-hr.getLongLeaveEmployees(month, year)`, chạy tay.

## WORKING DIR
`/home/hungnt49/agentos/tmp/wt-2344` (từ `origin/ci`). venv: `/home/hungnt49/agentos/.venv/bin/python`.

## CONTEXT
- Mẫu: 12e (`docs/specs/hr-12e-*.html`, `docs/_handoff/hr-12e-bhxh-salary-adjustment-*.md`, fragment `wf_hr_12e.json`, test `test_hr_bhxh_salary_adjust_pack.py`) cho tool + đường tham số lượt chạy; 12a (`wf_hr_12a.json`) cho s02*/s03/s04/s05/s06/s07/s08 và mẫu D02-LT "Giảm BHXH".
- Nguồn rule: `/home/hungnt49/agentos/.orca/drops/hr12f-logic-dien.xlsx` (đọc mọi sheet). Response thật (dữ liệu thật, KHÔNG commit, KHÔNG chép vào mock): `/home/hungnt49/agentos/tmp/inside/hr12f-long-leave-2026-11.json` — chỉ để lấy hình dạng 21 trường.
- Aegis chưa có route (T-0 ngoài): tool đặt tên `getLongLeaveEmployees`, arg `month`, `year` (số); path Inside `GET /api/inside/v2/agentos/get-list-long-leave-employees?Month=&Year=`.
- Test offline: `.venv/bin/python -m pytest --noconftest -o addopts='' -q …` (test cần PG sẽ ERROR — baseline).

## OWNER DECISIONS (B 2026-11-19)
F-01…F-11 theo đề xuất, trừ F-09: kiểm CCCD đủ 12 số (lỗi "Số CCCD không đủ 12 số"). Không lọc ngưỡng phía agentos; không cộng ODS+OKL; X, Y, AF, AG, AC trống; AD = Z; tỷ lệ 0,5 vẫn vào file; chạy tay, form hai ô số `run_month` (1–12) + `run_year`.

## CONSTRAINTS
G0 (không per-case), G4 (canonical path, KHÔNG sửa engine; month/year vào s05 qua bảng literal 1 dòng + table_lookup như 12e; không chạy được ⇒ DỪNG, báo lại), G5 (budget: test ≤ 800, `dwf_catalog.py` ≤ 500, còn lại ≤ 500). Dữ liệu mock/golden chỉ GIẢ (`NV-MOCK-07xx`, CCCD `009907xx`, `BHXH-MOCK-07xx`). Không đụng 12a–12e ngoài `allow_tools` + hằng số test đếm workflow/version. Không commit.

## STAGES (DAG)
### Stage 1 — nguồn (T-1, T-2)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A | tool mock + catalog + skill thư viện + allow_tools (6 fragment) + test catalog + tài liệu MCP | `tools/mcp_mock/fixtures/lc-inside-hr.json`, `docs/specs/_tools/dwf_catalog.py`, `services/runtime/workforce_seed/packs/library-inside.json`, `packs/authoring/fragments/wf_hr_12{a,b,c,d,e}.json` (chỉ allow_tools), `services/tests/test_mcp_catalog_aegis.py` (+ test catalog liên quan) | 12e stage 1 |
- Exit gate: `test_mcp_mock_catalog` + `test_mcp_tool_contracts_doc` + `test_s2a_library_defs` + `test_mcp_catalog_aegis` (phần không cần PG) xanh.
- Handoff: `docs/_handoff/hr-12f-bhxh-decrease-long-leave-stage-1-done.md`

### Stage 2 — workflow (T-3, T-4, phần docs của T-5) · Reads: stage-1-done
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| B | fragment `wf_hr_12f.json`, mẫu marker giả, include + pack 1.5.0 (finish), golden + broken, test pack, intent golden, hướng dẫn VN/EN, RAI nháp, tài liệu MCP sinh lại | xem spec §Design "Vị trí và file sẽ sửa" | 12e stage 2 |
- Exit gate: finish 2 lần cùng sha256; golden strict 1.0, broken exit 1; `test_hr_bhxh_long_leave_pack.py` xanh; danh sách đỏ không thêm so baseline.
- Handoff: `…-stage-2-done.md`

### Final stage: senior review (G8) → security scan (G9) → dừng, chờ user test + xác nhận commit

## ORCHESTRATOR
Re-read spec mỗi stage · chạy stage bằng sub-agent · verify exit gate bằng lệnh · FAIL ⇒ G4.3 · ghi handoff · spec §Tasks cập nhật cùng stage.

## FINAL EXIT
R/T ✅ (trừ T-0, T-6 ngoài) · review 0 P0–P1 · scan CLEAN · chờ user xác nhận trước khi commit.
