# ocr-core-quality — Execution Prompt
> Plan: docs/specs/ocr-core-quality.html (B duyệt 2026-12-08) · Stages: 4 (+T-0, T-8, T-9 ngoài DAG code) · Deliverables: T-0..T-9 · Issue #2823

## TASK
Sửa lõi OCR ảnh dùng chung (tiền xử lý → OCR → hậu xử lý → kiểm mã) để đạt ngưỡng R-7 trên golden 82 ảnh AMS, rồi gỡ bản vá OCR theo pack.

## WORKING DIR
`tmp/wt-2823`, nhánh `feat/2823-ocr-core-quality` (từ `origin/ci` 1463f13d8). Lane code chạy trong worktree riêng tách từ cùng commit (`tmp/wt-2823-t<N>`), không commit; PMO gộp diff vào `tmp/wt-2823` ở cuối stage.

## CONTEXT
- Baseline S1 (P280, production): K1 90,3% · K3 74,7% · K4 78,5% (RSA 57,5%) · K2 2 mã sai-chấp nhận · cap 4 / lặp 3 trên golden.
- Golden v1 (nhãn S1) ở MinIO dev `agentos-eval/ocr-golden/v1/` (bucket riêng, không policy ⇒ private); bản local `tmp/ocr-core/golden/` (0700, PII).
- Model: H100 vLLM gemma-4-26B-A4B-it (tier vision); test backend qua `scripts/test-eks.sh`.

## OWNER DECISIONS (B 2026-12-08)
- OQ-3: giai đoạn đầu benchmark liên tục bằng Opus 5.5 (skill offline R-8). Chỗ lưu golden: Autonomous Decision trong spec.
- OQ-4: dùng tạm 82 ảnh làm cổng; ảnh mới từ R-8 bổ sung dần thành held-out.
- OQ-5: ưu tiên chất lượng; K7 latency chỉ báo cáo, không chặn.

## CONSTRAINTS
G0, G4, G5, P1.5, P2.2, P5 của `.kiro/steering/rules.md`; không đụng `config_llm.py`, `config_tunables.py`, chart/values; runner không `Store()`/migrate, không import `services.api.app`; không commit trong stage.

## STAGES (DAG)
### T-0 (PMO, song song Stage 1): rà 403 disputed + 57 review_queue bằng 6 sub-agent độc lập đọc ảnh ⇒ `review.jsonl` ⇒ MinIO `ocr-golden/v1/review.jsonl`.
### Stage 1: T-1 ∥ T-2 ∥ T-4
| Lane | Deliverables | FILES TO WRITE |
|---|---|---|
| t1 | T-1 runner/score/report + K5 | `ai/eval/ocr_golden_{run,score,report}.py`, `services/tests/test_ocr_golden_score.py` (+ fixture tổng hợp) |
| t2 | T-2 ngân sách ảnh + setting + UI | `ai/llm_service.py`, `ai/llm_openai_compat.py`, `ai/image_budget.py`, `kb_settings_store.py`, `scoring/evaluate.py`, FE nhãn + i18n, user guide VN/EN, test |
| t4 | T-4 suy biến (thuần) | `knowledge/ocr_degenerate.py`, `services/tests/test_ocr_degenerate_r4.py` |
- Exit gate: test-eks các file test của lane xanh; `npm run check:fe` + `npm run test` (t2); runner tái lập P280 ±1 điểm K1/K3/K4 (t1).
- Handoff: `docs/_handoff/ocr-core-quality-stage-1-done.md`.
### Stage 2: T-3 ∥ T-5 (đọc handoff stage 1)
| t3 | `knowledge/ocr_page.py` (tách), `knowledge/pdf_ocr.py`, `operations/_ref_document.py`, test |
| t5 | `operations/_code_crosscheck.py`, `operations/extract.py`, `ai/eval/extraction_validation.py`, `specs/schemas/operation_kinds.schema.json`, test |
### Stage 3: T-6 deploy dev + runner tới ngưỡng (vòng đo–sửa, luật 2 lần) ⇒ chốt setting.
### Stage 4: T-7 gỡ bản vá pack W2/W3 + golden workflow xanh + E2E 3 ticket TADS-68439/68219/68375.
### Cuối: senior review (G8) → scan (G9) → B test xác nhận → commit + MR `Closes #2823`.

## ORCHESTRATOR
Đọc lại spec mỗi stage; tự kiểm exit gate bằng lệnh; FAIL ⇒ G4.3 trong stage; ghi handoff; cập nhật spec §Tasks + issue.

## FINAL EXIT
R/T 100% ✅ · runner exit 0 trên dev EKS · golden workflow W2/W3 xanh · review 0 P0–P1 · scan CLEAN.
