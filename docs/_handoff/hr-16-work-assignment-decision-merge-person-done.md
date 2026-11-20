# hr-16-work-assignment-decision — gộp một nhân sự nhiều mã chức danh (#2343)

> Spec: `docs/specs/hr-16-work-assignment-decision.html` v1.8 (R-22, AD-15, T-15) · B duyệt 2026-11-19

## Việc đã làm
- Ca thật: shop 58204, nhân viên 67451 có 2 dòng API (00992 + 01025, cùng map về một chức vụ + công việc) ⇒ QĐPC 2 dòng giống nhau.
- Luật B: cùng `shopCode` + `employeeCode` ⇒ 1 dòng; chức vụ / công việc khác nhau xuống dòng trong ô, giống nhau giữ một.

## File đổi
- `services/runtime/operations/aggregate.py`: func `join_unique`, tham số `sort_groups`; `_chunked_ops.py`: `sort_groups=false` không đi đường chunked.
- `services/runtime/specs/schemas/operation_kinds.schema.json`: enum `join_unique`, `sort_groups`.
- `services/runtime/report_delivery/template_docx_marker.py`: `\n` trong giá trị ⇒ `<w:br/>`.
- `packs/library-table.json` 1.28.0 (`table_group_summary@1.1.0`) + `packs/trials/library-table.json` (ca hợp đồng).
- `packs/hr-h9-work-assignment-decision.json` 1.2.0: bước `s12b_merge` giữa `s12_keep` và `s13_order`; workflow + worker 1.2.0.
- `tools/mcp_mock/fixtures/lc-inside-hr.json`: ngày 2026-11-09; `workflow_golden/wf_hr_16*.jsonl`: ghi chú 1.2.0.
- Test: `test_aggregate.py`, `test_template_docx_marker.py`, `test_hr_work_assignment_pack.py`.

## Kiểm
- `pytest --noconftest` 4 file liên quan: 91 xanh; kiểm phiên bản pack 11 xanh; ca hợp đồng thư viện 261 xanh.
- Test pack đỏ khi `s13_order` đọc lại `s12_keep.unmatched` (bỏ `s12b_merge`).
- Đỏ có sẵn trên `origin/ci`: `test_operation_kinds_row_enrich.py::…[fill-no-sheet]`.
- Chưa chạy: pytest đầy đủ trên EKS (`scripts/test-eks.sh` lỗi `ecr:GetAuthorizationToken` của profile `agentos-dev`); E2E thật trên CI sau deploy.
