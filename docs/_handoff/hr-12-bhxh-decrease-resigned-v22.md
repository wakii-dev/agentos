# hr-12-bhxh-decrease-resigned v2.2 — Execution Prompt
> Plan: docs/specs/hr-12-bhxh-decrease-resigned.html (v2.2, B duyệt 2026-10-31) · Issue #1627 · Stages: 2 (+ verify) · Deliverables: R-19, R-20 / T-18…T-20

## TASK
Bảng quy đổi (kho → Mã QH/Vùng, chức danh, chuẩn hoá địa chỉ) đọc từ file Excel HR đã lưu một lần (input `bhxh_mapping`, `"stored": true`), thay 3 bảng pack.

## WORKING DIR
/Users/llg94th/Workplace/agentos, nhánh `feat/1627-hr-12-mapping-file` (từ `ci` d10bdc79). Không commit trong stage.

## CONTEXT
- v2.1 đã merge (MR !153): `template_store.py` (bản lưu có phiên bản, `for_run`), `template_source.py` (fallback stored cho mẫu báo cáo), `column_derive@1.1.0 replace_by_table`, pack 2.1.0.
- Đọc sheet theo tên đã có: `services/runtime/specs/upload_data.py` (`_upload_input_sheets`, `materialize_upload_inputs`, `csv_io.read_excel_robust`, `excel_sheets.resolve_workbook_sheet`) — sheet hiện khai CỐ ĐỊNH trong input decl của skill.
- File mapping thật (NGOÀI repo): /Users/llg94th/Downloads/HR-12-BHXH/hr12-bhxh-mapping.xlsx — sheet "Mapping vùng bảo hiểm" (Mã kho int 5 số, Mã QH, "Vùng BHXH -HongVTX check 29/10/2026"), "Mapping chức danh" (Mã chức danh text "00791", Chức danh, Chức danh chuyển đổi), "Mapping tỉnh" (Chữ trên Inside, Chữ chuẩn BHXH, Loại). CHỈ đọc tên sheet/cột để dựng fixture GIẢ; không chép dòng thật nào vào repo.
- Test: PG-only, máy dev không có PG; chạy offline bằng `bash -c '.venv/bin/python -m pytest --noconftest -q <files>'` (lỗi fixture pg_* là bình thường).

## STAGES
### Stage 1 — Agent E: T-18 + T-19 (R-20)
FILES: report_delivery/template_store.py, report_delivery/template_source.py, specs/upload_data.py, op/merge hoặc nơi đọc upload nếu cần, workforce_seed/packs/library-table.json (+ trials), schema nếu cần, test mới.
Gate: ruff, json, offline pytest các file đổi + test_template_store/test_upload_*; secret-scan. Handoff: …-v22-stage-1-done.md
### Stage 2 — Agent F: T-20 (R-19)   — Reads stage-1-done
FILES: packs/hr-bhxh-decrease.json, golden wf_hr_bhxh_decrease*.jsonl + files/ (mapping GIẢ), test_hr_bhxh_decrease_pack.py, docs/guide/user-guide.html + agentops-user-guide.html.
Gate: golden 2 tenant offline xanh; pack test; secret-scan. Handoff: …-v22-stage-2-done.md
### Verify — orchestrator: gate lại, review ngắn, commit/MR (user đã cho phép lên CI test), build CI, test thật với file mapping.
