# ocr-core-quality — Stage 2 done (T-3 ∥ T-5, + T-5b)

> 2026-12-08 · worktree `tmp/wt-2823` (HEAD `1463f13d8` + code Stage 1/2, chưa commit) · issue #2823

## Exit gate (lệnh + output nguyên văn)
- `bash scripts/test-eks.sh services -n 8 -ra -q -o addopts=''` trên đúng bộ file này (lane T-5b; đã `cmp` 69 file code/test giống từng byte với `tmp/wt-2823`):
  `97 failed, 43618 passed, 124 skipped, 1 xfailed, 985938 warnings, 8 errors in 3896.50s` — run `tmp/test-eks/20261208-170900-486/`.
- So danh sách: đỏ mới so với trước T-5b = 0; 340 đỏ của T-5 xanh lại; 97 còn lại = 37 baseline T-5 + 61 đỏ sẵn trên HEAD sạch (chạy lại trên worktree HEAD: `60 failed, 21 passed … 8 errors`).
- Đỏ khi gỡ: hoàn tác reason `code_crosscheck` trong pack ⇒ 16 đỏ; hoàn tác thứ tự offered-first ⇒ 20 đỏ.

## Files (Stage 2)
- T-3: `knowledge/ocr_page.py` (mới), `knowledge/pdf_ocr.py`, `operations/_ref_document.py`, `knowledge/metrics_extra.py`, test `test_ocr_image_direct.py` + sửa `test_s2b_document.py`, `test_read_ref_image_sniff_2697.py`, `test_ams_2054_inc031_followups.py`.
- T-5: `operations/_code_crosscheck.py` (mới), `operations/extract.py`, `ai/eval/extraction_validation.py`, `specs/schemas/operation_kinds.schema.json`, test `test_code_crosscheck.py`, `test_document_image_read.py`.
- T-5b: pack W2 (finished + authoring; INC-03.1 2.17.0, INC-03.2 2.16.0), `_w2_inc03{1,2}_doubles.py` (`tiles` = nguồn (b)), 2323/2304/2426 (kỳ vọng đổi theo R-5, lý do trong `tmp/ocr-core/handoff/stage2-t5b.md`), pin version 9 file, `INC03_SHA` 2700.

## Hợp đồng
- Evidence mã chưa chắc: reason `code_crosscheck` (`offered_value` = đọc toàn ảnh, `read_value` = đọc theo dải) hoặc `cross_check`. Pack đọc `offered_value` trước, `read_value` sau.
- Luật xác nhận hệ thống (#2360) nhận cả `cross_check` và `code_crosscheck`.

## Còn mở → stage sau
- Nguồn (c) `code_candidates` từ mã ticket: cần library `document_image_extract` khai input + giữ kiểu list qua interpreter → T-7.
- INC-11.1, W4 dùng `document_image_extract`: soát ở T-7. Câu `sys_note` "(chữ OCR của ảnh đọc khác)": T-7.
- NGỜ: `tiles` (b) trong fixture chưa đo trên H100 → T-6 runner.
