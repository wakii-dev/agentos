# ocr-core-quality — Stage 3 done (T-10 ∥ T-11 ∥ T-12 → T-13)

> 2026-12-09 · worktree `tmp/wt-2823` · issue #2823 · B duyệt R-10/R-11/R-5b/R-6b (2026-12-08) và
> hai đề xuất sau đo (2026-12-09, nguyên văn "Ok cả 2")

## Exit gate (lệnh + output nguyên văn)
- Golden 82 ảnh, runner production, dev EKS H100, ngân sách ảnh 1120, run `tmp/ocr-core/runs/r5ocr-prod-1120`:
  `PASS k1_accepted_precision=0.9875` · `PASS k2_identifier_silent_wrong=0` · `PASS k3_coverage=0.908` ·
  `PASS k3_order_code_coverage=0.8649` · `FAIL k4_ocr_recall=0.9092 (need >= 0.92)` · `PASS k4_rsa_recall=0.9085` ·
  K7 p50 8365 ms / p95 19862 ms (không chặn).
- `order_code` trên run này: 32 verified đúng, 0 verified sai (t13-prod trước đó: 24 đúng, 0 sai).
- Test EKS: `740 passed, 1 failed` (14 file OCR/W2; test đỏ `test_s3_w2_inc031_pack.py::test_the_rsa_reads_carry_the_monitors_own_sso` có trong danh sách đỏ sẵn của `ci` db0eb423e); sau sửa metric: `149 passed` (`test_code_crosscheck.py`, `test_extraction_validation_grounding.py`).
- Sau merge `origin/ci` (c680a4d03) + evidence `source` (R-5b): test-eks subset `-k "ams or w2 or w3 or w4 or ocr or …"` nhánh `207 failed, 15001 passed` vs `ci` sạch `207 failed, 14714 passed`; danh sách đỏ trùng khớp, 0 đỏ mới (`comm` rỗng). `test_2259_w1_02_handoff_keys.py` đỏ sẵn trên `ci` ⇒ #2907.
- Review độc lập lane L1/L2/T-5c/T-13: 0 P0/P1, 0 đỏ mới trên 29 nhóm module; review phần chữ OCR: 0 P0/P1.

## Files (Stage 3)
- T-10 (R-10 lưới 3×2): `ai/image_tiles.py` (mới), `knowledge/ocr_page.py`, `knowledge/pdf_ocr.py`, `kb_settings_store.py` (`kb.ocr.tile_layout`), `knowledge/metrics_extra.py`, test `test_ocr_tiling.py`, `test_kb_settings_admin.py`.
- T-11 (R-11 `pattern`, R-5b, R-6b `datetime`): `ai/extraction_contract.py`, `ai/eval/extraction_validation.py`, `ai/eval/grounding.py`, `operations/_code_crosscheck.py`, `specs/schemas/operation_kinds.schema.json`, `skill_types/extractor_skill_type.py`, test `test_code_crosscheck.py`, `test_extraction_validation_grounding.py`.
- T-12 (nguồn (c) mã ticket): `specs/interpreter.py`, `packs/library-text.json` (+ trials), `ai/eval/ocr_golden_run.py`, test `test_ocr_2823_code_candidates_wiring.py`, `test_interpreter_param_substitution.py`.
- T-13: pack W2 (finished + authoring; INC-03.1 2.19.0 → 2.19.1, INC-03.2 2.18.0 → 2.18.1: s02e `code_source` đọc evidence `source`), golden workflow `wf_ams_inc_03_{1,2}.jsonl` (tên ví không phải mã GD), test W2 pin version, `test_ocr_2823_t13_w2_field_contracts.py`.

## Hợp đồng
- Field `pattern` (regex, `re.fullmatch` trên giá trị đã chuẩn hoá mã): sai hình dạng ⇒ `unverified`, reason `shape`, `offered_value` giữ, không `read_value`.
- Field mã rỗng được điền chỉ khi đúng một ứng viên (c) khớp `pattern` được đọc lại (ô ảnh hoặc chữ OCR dạng token nguyên). Metric `agentos_extraction_span_recovered_total{reason="code_band_read"|"code_ocr_text"}`. Evidence của mã được điền có `source` = `band_read` | `ocr_text` (lượt đọc cả ảnh: không có); pack W2 s02e đọc nó ⇒ `code_source` `reread` | `ocr_extract`, giữ nguồn như đường #2368.
- Kiểu `datetime`: ngày + giờ, hoặc chỉ giờ (HH:MM[:SS]); mọi phần giá trị mang phải có trong nguồn.
- Setting `kb.ocr.tile_layout` (`grid_3x2` trên dev EKS), `kb.ocr.dense_min_megapixels=1.0`.

## Còn mở (issue riêng)
- #2896 K4 .909 < .92: màn `desktop_pos_other` và `phone_app_other`.
- `wallet` (8 ô giữ): định nghĩa "ví trả sau" (p27).
- #2897 FE: nhãn, i18n, user guide của `kb.ocr.tile_layout`.
- #2898 P2 `grounding._code_pattern`: `-`/`.` là dấu phân cách nhưng biên token không xét qua dấu phân cách (`0912-<mã>` vẫn khớp).
- #2899 P3: regex pack không timeout; hai chỗ tự dựng data URI; schema nhận `pattern` cho mọi kiểu field; `""` vs `null` cho mã rỗng.
