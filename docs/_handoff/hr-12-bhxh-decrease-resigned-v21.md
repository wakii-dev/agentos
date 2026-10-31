# hr-12-bhxh-decrease-resigned v2.1 — Execution Prompt
> Plan: docs/specs/hr-12-bhxh-decrease-resigned.html (v2.1, B duyệt 2026-10-31) · Issue #1627 · Stages: 3 · Deliverables: R-11, R-12, R-14…R-18 / T-13…T-17

## TASK
WF-HR-12 `wf_hr_bhxh_decrease`: nguồn qua aegis `lc-inside-hr.getResignedEmployees`, tra theo mã kho / mã chức danh, chuẩn hoá địa chỉ bằng bảng, mẫu D02-LT lưu một lần dùng lại.

## WORKING DIR
/Users/llg94th/Workplace/agentos, nhánh `feat/1627-hr-12-aegis-d02lt` (tách từ `origin/ci` 780546de). Không commit trong stage.

## CONTEXT
- Probe CI 2026-10-31: aegis `https://ci-aegis.frt.local/mcp/lc-inside-hr`, tool `getResignedEmployees`, input `{fromDate, toDate}` (`YYYY-MM-DD`, bắt buộc), kết quả JSON `{totalEmployee, data[]}` trong `content[0].text`, 18 trường y hệt `tools/mcp_mock/fixtures/inside.json` (`list_resigned_employees`).
- Khuôn chuyển pack sang server aegis: commit `e3d2f0c9` (lc-leave / lc-leave-request). Khuôn phiên bản mới của operation: `row_rule_check@1.2.0` (`reason_column`, commit e4cea119).
- Nguồn mapping HR: `/Users/llg94th/Downloads/Bảng mô tả chi tiết tăng-giảm BHXH.xlsx` (NGOÀI repo, có dòng dữ liệu cá nhân thật ở sheet Giảm/Tăng — KHÔNG chép). Chỉ lấy sheet "Mapping chức danh" (20 dòng) và "Mapping tỉnh" (5 tỉnh + 13 phường) vào repo; "Mapping vùng bảo hiểm" chỉ dùng dòng SYNTHETIC trong repo (OQ-12).
- Test: harness PG-only; máy dev KHÔNG có PG và chưa có kubeconfig EKS ⇒ stage 1–2 chỉ chạy được kiểm tĩnh; bộ pytest chạy ở stage 3 qua `scripts/test-eks.sh` khi có kubeconfig.

## QUYẾT ĐỊNH B (2026-10-31)
L = địa chỉ Inside + chuẩn hoá "Mapping tỉnh" · chỉ ô vàng, AC trống · chức danh không có trong bảng ⇒ giữ tên Inside · làm giảm trước · OQ-12 mặc định: bảng kho thật nạp theo tenant qua `POST /admin/pack-tables/{name}/versions`, không vào repo.

## CONSTRAINTS
rules G0/§13 (đọc trước khi viết, không bịa, không vẽ vời), P2 code health (budget size, config chỉ trong `config_*.py`, csv/xlsx qua `csv_io`), P3 (PG-only, migration idempotent, MinIO cho artifact, soft-delete), P4 FE (token, router, typed `lib/api.ts`, a11y, `.tsx` ≤ 300 LOC), P9 security (không PII thật trong repo/fixture/log). Không sửa file ngoài danh sách của mình.

## STAGES (DAG)
### Stage 1 (song song — không trùng file)
| Agent | T | FILES TO WRITE | Khuôn |
|---|---|---|---|
| A | T-13 (R-14) | `workforce_seed/packs/library-inside.json`, `workforce_seed/packs/hr-bhxh-decrease.json` (CHỈ `mcp_servers` + step `s01_list_resigned`), `tools/mcp_mock/fixtures/lc-inside-hr.json` (mới), `tools/mcp_mock/__init__.py`, `infra/eks/mcp-mocks.yaml`, `docs/specs/_tools/dwf_catalog.py`, tài liệu MCP sinh lại, test mock/aegis liên quan | `e3d2f0c9` |
| B | T-14 (R-17) | `services/runtime/operations/derive_column.py` (+ helper mới nếu vượt budget), `workforce_seed/packs/library-table.json`, `packs/trials/library-table.json` (nếu có), `specs/schemas/operation_kinds.schema.json` (`params_derive_column`), test mới `services/tests/test_derive_replace_by_table.py` | `row_rule_check@1.2.0` |
| C | T-16 (R-11, R-12) | `report_delivery/template_source.py`, module kho mẫu mới `report_delivery/template_store.py`, migration idempotent mới, route mới `services/api/routes_workflow_templates.py` + đăng ký router, `services/ui-v2` (trang cấu hình workflow + form chạy + `lib/api.ts`), `docs/guide/user-guide.html` + `agentops-user-guide.html`, test BE/FE mới | `routes_admin_pack_tables.py`, `template_update.py` |
- Exit gate: `ruff check` trên file py đổi · `python -m py_compile` · JSON hợp lệ (`python -m json.tool`) · FE: `cd services/ui-v2 && npm run check:fe && npm run test` (agent C) · `bash scripts/secret-scan.sh <files>` CLEAN.
- Handoff: `docs/_handoff/hr-12-bhxh-decrease-resigned-v21-stage-1{a,b,c}-done.md`

### Stage 2 — T-15 (pack v2.1)   — Reads: stage-1{a,b,c}-done
| D | T-15 (R-15, R-16, R-17, R-18 + nối R-11) | `hr-bhxh-decrease.json`, golden `wf_hr_bhxh_decrease*.jsonl` + `files/d02lt-decrease-marked-template.xlsx`, `services/tests/test_hr_bhxh_decrease_pack.py` | pack hiện có |
- Exit gate: như stage 1 + offline loader/pack test nếu chạy được không cần PG.

### Stage 3 — test EKS (`scripts/test-eks.sh` các test đổi) → deploy CI (rai) → E2E → senior review (§8) → scan → commit (sau khi user test)

## ORCHESTRATOR
đọc lại spec mỗi stage · kiểm exit gate bằng lệnh · FAIL ⇒ §13.3 · ghi spec §Tasks + issue #1627
## ERROR RECOVERY
agent thiếu ⇒ chạy lại phần thiếu scope hẹp · không mock infra · không có PG ⇒ ghi rõ "PG chưa chạy", không giả xanh
## FINAL EXIT
R/T 100% ✅ · golden xanh · E2E CI · review 0 P0–P1 · scan CLEAN · commit chỉ sau khi user test
