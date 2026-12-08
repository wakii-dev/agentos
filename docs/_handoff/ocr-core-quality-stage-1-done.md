# ocr-core-quality — Stage 1 done (2026-12-08)

Chi tiết từng lane: `tmp/ocr-core/handoff/stage1-{t1,t2,t4}.md` (local PMO). Code gộp vào `tmp/wt-2823` (chưa commit).

## Exit gate (lệnh + kết quả)
- `bash scripts/test-eks.sh <17 file test Stage 1 + KB OCR + llm_service + ams_2368> -o addopts='' -n 4` ⇒ `367 passed` (tmp/test-eks/20261208-150327-80920).
- `npm run check:fe` xanh; `npx vitest run` 3593/3594 — 1 đỏ sẵn trên `ci` (`scrollbarUtility.test.ts`, file `AnswerText.tsx` nhánh không chạm) ⇒ #2831.

## T-0 ✅
460/460 dòng rà bởi 6 sub-agent độc lập đọc ảnh ⇒ `review.jsonl` (keep 341 · drop 26 · pipeline 21 · set 18 · golden 15 · A 14 · B 8 · undecidable 17). 11 dòng `paid_at` ép undecidable: định nghĩa pack ("Thời gian của giao dịch") mơ hồ giữa giờ giao dịch và giờ đặt đơn, các lô hiểu khác nhau. Lên MinIO `agentos-eval/ocr-golden/v1/review.jsonl`.

## T-1 ✅ (runner)
- Tạo `ai/eval/ocr_golden_{run,score,report,data,norm,sandbox}.py` + `services/tests/test_ocr_golden_score.py` (38 test) + fixture tổng hợp.
- Scorer chấm lại raw S1 ra đúng từng số baseline (K1 90,3 · K3 74,7 · K4 78,5 · RSA 57,5).
- Hai lượt Job P280 mới: K1 trong ±1; K3/K4 lệch 1,2–3,2 điểm vì model không tất định (2 ảnh chạy loạn tới cap ở lượt mới, S1 thì không; bỏ 2 ảnh đó K4 khớp trong 0,4). Gốc ở lớp R-4 (T-3/T-4), không phải runner ⇒ T-6 so ≥ 2 lượt và đọc K6 cùng K4.
- K5: định nghĩa trong `ocr_golden_report.K5_SQL`; 30 ngày: 57/4.874 (ALL) — mẫu số chốt bỏ W1 (pack W1 không có trạng thái "giữ") ⇒ 57/491 = 11,6%.
- Sandbox runner chặn import `services.api.app` (boot + migrate + seed); gốc ở `config_flag_overrides` ⇒ #2832.
- Launcher Job: `tmp/ocr-core/handoff/stage1-t1-run_job.sh` (repo chưa có khuôn launcher eval).

## T-2 ✅ (ngân sách ảnh)
- `LLMService.complete`/`complete_with_tool` nhận `image_tokens` (qua `tier_cfg`); openai_compat + có ảnh ⇒ `mm_processor_kwargs.max_soft_tokens`, giữ khoá khác từ `LLM_EXTRA_BODY`. `llm_service.py` 499 dòng.
- `ai/image_budget.py`: `image_tokens_for((w, h))`, `retry_image_tokens()`; đọc setting qua `kb_settings_store.effective`.
- 4 khoá DB-only: `kb.ocr.image_tokens`=280, `kb.ocr.image_tokens_dense`=280, `kb.ocr.dense_min_megapixels`=1.5, `kb.ocr.image_tokens_retry`=1120. Hành vi hôm nay không đổi.
- `scoring/evaluate.py` không biết kích thước ảnh ⇒ dùng ngân sách thường (Autonomous Decision).
- FE nhãn + i18n + user guide VN/EN.

## T-4 ✅ (suy biến, phần thuần)
- `knowledge/ocr_degenerate.py` (221 dòng): bắt ký tự lặp liền ≥ 200 và ô rỗng liên tiếp ≥ 40; `cap_hit` ⇒ 1 retry với ngân sách do caller truyền; vẫn cap không lặp ⇒ giữ bản tốt hơn, không cắt. Test `test_ocr_degenerate_r4.py`; test cũ xanh.
- Nối vào `_complete_page` thuộc T-3.

## Stage 2 đọc
API: `image_budget.image_tokens_for`, `retry_image_tokens`; tham số `image_tokens=`; API `resolve_degenerate` mới (stage1-t4.md).
