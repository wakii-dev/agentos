# hr-16-work-assignment-decision — Execution Prompt

> Plan: `docs/specs/hr-16-work-assignment-decision.html` (v1, B duyệt trước 2026-11-07) · Stages: 3 (+ review, EKS) · Deliverables: T-1…T-10
> GitLab #1930 · nhánh `feat/1930-hr-16-work-assignment-decision`. Không commit/push trong stage.

## TASK
Hiện thực WF-HR-16 "Quyết định phân công công việc TTTC": pack mới `hr-h9-work-assignment-decision`
(worker `wk_hr_h9`, chỉ `long_chau`), một file .docx QĐPC mỗi shop từ Inside BO-2558, cùng 4 khả năng
dùng chung: điền .docx theo ô (G-1), một file mỗi nhóm `split_by` (G-2), rule `sort` ổn định (G-3), lưu mẫu .docx (G-4).

## WORKING DIR
`/Users/llg94th/Workplace/agentos/tmp/wt-1930`, nhánh `feat/1930-hr-16-work-assignment-decision` (từ `origin/ci` @ `4073e606`).
Python: `/Users/llg94th/Workplace/agentos/.venv/bin/python` (chạy `-W ignore`).

## CONTEXT
- Tool aegis `lc-inside-hr.getCoreEmployeesByShopChange(date)` ở nhánh aegis `feat/lc-inside-hr-shop-change` (chưa commit, chủ = B);
  DTO 9 trường: shopCode, shopName, shopAddress, provinceCode, employeeCode, employeeName, jobTitleCode, jobTitleName, hasPracticeCertificate.
- Điền mẫu hiện chỉ xlsx (`report_delivery/template_marker.py`, `capabilities._template`, `template_store.ALLOWED_SUFFIXES`).
- Không có sort bảng, không có một-file-mỗi-nhóm. `aggregate first` bỏ null (đã thử).
- Test: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <paths> -n 4` (PG-only, EKS).
- File HR thật (có tên người) ở `reports/HR-16/` — KHÔNG đưa vào repo; chỉ `hr16-qdpc-mapping.xlsx` (không PII) và mẫu đã đánh dấu.

## OWNER DECISIONS (đã chốt, phải phản ánh)
Q-01 01025 xử lý theo mapping · Q-02 không người ⇒ không dòng, cảnh báo trên màn Kết quả · Q-03 loại hình theo tên pháp lý
(gồm Cơ sở, Phòng khám) · Q-04 địa chỉ API · Q-05 shop thiếu mapping ⇒ lỗi, không file · Q-06 số QĐ trống · Q-07 thứ tự API ·
mã shop trùng ⇒ dòng đầu · không bước duyệt · ngày = ngày chạy · ô đã điền bỏ tô vàng · pack/worker riêng (AD-1).

## CONSTRAINTS
G0 (không per-case, không tên use case trong code production), G4 (canonical path: report_delivery, transform, library data),
G5 (budget: test ≤ 800, còn lại ≤ 500; `template_store.py` đang 497 ⇒ phần docx đặt ở module mới), G9 (mock chỉ tên giả).
XML đọc bằng `defusedxml`; zip-bomb + macro check như xlsx. Không đổi byte các phiên bản skill cũ.

## STAGES (DAG)
### Stage 1 — khả năng nền (song song)
| Agent | T | FILES TO WRITE | Template |
|---|---|---|---|
| A | T-1 | `docs/specs/_tools/dwf_catalog.py`, `services/runtime/workforce_seed/packs/library-inside.json`, `tools/mcp_mock/fixtures/lc-inside-hr.json`, `services/tests/test_mcp_catalog_aegis.py`, `docs/integrations/mcp-tool-contracts.html`, `docs/integrations/mcp-requirements.{html,xlsx}` | tool `getMaternityEndEmployees` (spec 12d T-1) |
| B | T-2 | `services/runtime/report_delivery/{template_docx_marker.py (new), renderers.py, capabilities.py, template_store.py, template_source.py}`, `services/tests/test_template_docx_marker.py` (new) | `template_marker.py` + `test_template_marker.py` |
| C | T-3 | `services/runtime/operations/transform.py` (or new `_sort_rows.py`), `services/runtime/specs/schemas/operation_kinds.schema.json`, `packs/library-table.json`, `packs/trials/library-table.json`, `services/tests/test_transform_sort.py` (new) | rule `select` |
| E | T-5 | `services/tests/fixtures/workflow_golden/files/{qdpc-tttc-marked-template.docx, hr16-qdpc-mapping.xlsx}` | `d02lt-decrease-marked-template.xlsx` |
- Exit gate: test của từng agent + `test_template_marker.py test_report_delivery.py test_s2a_library_defs.py` xanh qua test-eks; ruff.
- Handoff: `docs/_handoff/hr-16-work-assignment-decision-stage-1-done.md`

### Stage 2 — một file mỗi nhóm · Reads: stage-1-done
| D | T-4 | `services/runtime/operations/report.py`, `report_delivery/capabilities.py`, `operation_kinds.schema.json`, `packs/library-report.json`, `packs/trials/library-report.json`, `services/tests/test_report_split_by.py` (new) | `template_report_fill@1.2.0` (minor bump) |
- Exit gate: `test_report_split_by.py test_report_delivery.py test_s2a_library_defs.py` xanh.
- Handoff: `…-stage-2-done.md`

### Stage 3 — pack · Reads: stage-2-done
| F | T-6, T-7, T-9 | `packs/hr-h9-work-assignment-decision.json` (new), `packs/sync/manifest.json`, `packs/library-table.json` (T-7), `services/tests/fixtures/workflow_golden/wf_hr_16{,_broken}.jsonl`, `services/tests/test_hr_work_assignment_pack.py` (new), `docs/_handoff/hr-16-work-assignment-decision-rai-draft.json` (new), `services/tests/fixtures/intent_golden/factory.jsonl` (if needed), `docs/specs/hr-12b-bhxh-decrease-maternity.html` | `hr-h8-hr-analytics.json`, `ams-log-trace.json` (hand-written), `test_hr_bhxh_increase_maternity_pack.py` |
- Exit gate: golden strict 1.0 (broken exit 1); test pack + manifest + `pack_checks` xanh.
- Handoff: `…-stage-3-done.md`

### Final: T-8 senior review (G8) → scan G9 → T-10 deploy + chạy thật EKS (sau khi B deliver tool aegis) → user test → user commit

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent `worker` · kiểm exit gate bằng lệnh · lỗi ⇒ G4.3 tại stage đó · viết handoff · cập nhật spec §Tasks + issue #1930.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · EKS/test-eks lỗi hạ tầng ⇒ chạy lại, không mock · việc dài ⇒ background ·
freshness không kiểm được ⇒ ghi `unverified`.

## FINAL EXIT
R-1…R-13 ✅ · golden strict 1.0 · so mockup khớp (trừ điểm lệch đã chốt) · review 0 P0–P1 · scan CLEAN · chạy thật EKS · user commit.
