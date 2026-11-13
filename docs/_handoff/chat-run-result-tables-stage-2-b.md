# chat-run-result-tables — stage 2 agent B (T-2, 2026-11-04)

> Không commit. Không sửa spec, `worker.py`, file của agent C/D/E.

## Files
- MỚI `services/runtime/run_result_chat.py` (186) — builder chung + metric.
- `services/runtime/run_summary.py` (487 → 495) — `run_result_card(summary, *, results=None)`; `_push_chat_card` gọi builder.
- `services/runtime/ai/kb_run_message.py` (160 → 182) — `message_for` truyền `result_card` (helper `_result_card`).
- `services/runtime/ai/chat_run_followup.py` (274 → 280) — `compose(..., result_card=None)`.
- `services/api/_chat_dispatch.py` (378 → 364) — `_bare_result` xoá, gọi builder.
- MỚI `services/tests/test_run_result_chat.py` (264, 21 test, không PG).
- `services/tests/test_kb_chat_run_followup.py` (396 → 450, +2 test PG) · `services/tests/test_run_summary_row_enrich.py` (342 → 368, +1 test PG, +1 assert R-8 trong test có sẵn).

## Builder API (`services/runtime/run_result_chat.py`)
- `chat_results(tables) -> list[dict]` — thuần, không đổi input. Hằng import từ `ai/chat_card_run_result.py` (không khai lại). Luật:
  - giữ ≤ 8 bảng đầu (dư ⇒ log warning; outcome vẫn theo các bảng giữ lại);
  - bảng > 40 cột, > 20 dòng, hoặc có ô > 500 ký tự (chuỗi: `len`; list/object: độ dài JSON) ⇒ `status="too_large_for_chat"`, `columns=[]`, `rows=[]`, `row_count` giữ, `truncated = row_count > 0`, `column_labels=[]` (nếu có, thẳng hàng `columns`), bỏ `value_labels`/`headline_column`/`key_columns` (để client không vẽ khối "Kết luận" trên 0 dòng);
  - tổng `json.dumps(results, ensure_ascii=False)` UTF-8 > 16 KiB ⇒ chuyển bảng thành too-large từ bảng CUỐI ngược lên tới khi vừa;
  - không bao giờ cắt chữ trong ô; log chỉ step id + kích thước.
- `result_card_for(run, *, store, door, summary=None, definition=None, steps=None) -> dict | None`:
  - `door` ∈ `DOORS = ("kb_chat","teach_chat","cowork_chat")`, khác ⇒ `ValueError`;
  - `run.status ∉ run_summary.SUMMARY_STATUSES` ⇒ `None` (outcome `none`);
  - `definition=None` ⇒ `definition_for_activity(store, workflow_id, run_id=…)` (bản ghim, AD-6);
  - `results` = `chat_results(result_tables(steps, definition, max_rows=20))` CHỈ khi định nghĩa khai `result_steps`; không khai ⇒ thẻ không có khoá `results` (R-8; test so thẻ == `run_result_card` cũ);
  - `summary=None` ⇒ `run_summary.load`; không có hàng ⇒ bản trần `compute_numbers(steps, definition)` + artifacts của run (= `_bare_result` cũ), narrative none — không chờ / không ghi `run_summaries`;
  - → `run_summary.run_result_card(summary, results=results)` (validate_card).
- Không LLM: `grep -n "LLMService\|ai.gateway" services/runtime/run_result_chat.py` = 0 (test `test_the_builder_never_calls_a_model` chốt).

## Metric
`agentos_chat_run_results_total{door,outcome}` (`CHAT_RUN_RESULTS`, prometheus `Counter` theo mẫu `CHAT_RUN_MESSAGE`), outcome ∈ `attached | none | too_large | error`. Đăng ký ở registry mặc định khi import module — worker (qua `run_summary._push_chat_card` / `kb_run_message`) và api (`_chat_dispatch`, `_kb_chat_follow`).

## Wiring theo cửa
- kb-chat: `kb_run_message.py:120-124` (`message_for` lấy steps 1 lần, truyền `result_card=_result_card(...)`), helper `:127-146` — chỉ gọi builder khi bản ghim khai `result_steps`; builder raise ⇒ log + đếm `error`, tin chữ vẫn đi. `chat_run_followup.py:262` — `result_card` đứng ngay sau `run_status`, bỏ khi guard refusal (R-10); chữ tin không đổi (AD-3). Cả relay (`_kb_chat_follow._record`) và hook (`post_result`) đi qua `message_for`.
- Dạy việc: `run_summary.py:474-478` — `_push_chat_card` gọi `result_card_for(run, door="teach_chat", summary=summary, store=store)`; `run_result_card` thêm `results` ở `:440-441`. `attach_narrative → publish` đi cùng đường.
- Cowork `/chat`: `_chat_dispatch.py:256-261` — `result_card_for(run, store=store, door="cowork_chat", steps=steps)` trong `asyncio.to_thread`, KHÔNG truyền `prepared["definition"]`; `_bare_result` xoá (`grep -rn "_bare_result" services/` = 0). Thẻ `None` (pha không có kết quả) ⇒ `end_cards` như trước (nó đã lọc pha).

## Quyết định tự chủ (đề nghị orchestrator ghi vào spec §Design)
- AD-B1: dựng BẢNG hỏng (kể cả nạp định nghĩa ghim hỏng) ⇒ thẻ vẫn đi KHÔNG có `results`, outcome `error`, log — không làm mất thẻ số mà Dạy việc/Cowork vốn có. Lỗi dựng thẻ số (validate_card…) vẫn raise như trước; riêng kb-chat bắt ở `_result_card` (thẻ mới, chữ tin là chính). Lý do thêm: `test_chat_page_read_turn_run.py` dùng store giả không có `_conn` — nạp định nghĩa ghim lỗi ⇒ suy biến về số trần với `definition=None` (đúng như test truyền `definition: {}` hôm nay), test xanh mà không sửa file của nó.
- AD-B2: bảng too-large bỏ `value_labels`/`headline_column`/`key_columns`, `column_labels=[]`, `truncated = row_count > 0`.
- AD-B3: > 8 bảng ⇒ giữ 8 bảng đầu + log (schema `maxItems 8`); không xảy ra với pack hiện có.

## Test (chạy local `--noconftest -o addopts=''`, không PG)
- `test_run_result_chat.py` 21 passed · `test_run_result_tables.py` 53 · `test_chat_card_run_result.py` 19 · `test_chat_cards_schema.py` 90 · `test_run_status_contract.py` 11 · `test_guard_surfaces.py` 17 · `test_worker_metrics_endpoint.py` 20 · `test_teach_rec_params.py` 49 · `test_run_summary_row_enrich.py` 7 passed/11 error (PG) · `test_teach_rec_summary.py` 9/7 error (PG) · `test_chat_page_read_turn_run.py` 4/3 error (PG) · `test_chat_page_read_turn.py` 5/11 error (PG) · `test_teach_rec_events.py` 10 error (PG).
- FAILED/ERROR ⊆ `tmp/baseline-1818/baseline-1818.txt` — ngoại trừ đúng 1 dòng mới: `ERROR test_run_summary_row_enrich.py::test_the_pushed_chat_card_carries_the_declared_result_tables` = test MỚI cần `pg_store`.
- Chưa chạy (cần PG): `test_kb_chat_run_followup.py` (import `services.api.app`; +2 test mới `test_a_result_message_carries_the_run_page_tables`, `test_a_held_result_message_has_no_tables`), test mới PG ở `test_run_summary_row_enrich.py`. Cả hai `py_compile` OK. Cần chạy bằng `scripts/test-eks.sh` khi có kubeconfig.
- Red-when-reverted (`test_run_result_chat.py`): tắt trần ô ⇒ 3 failed; tắt trần 16 KiB ⇒ 1 failed; bỏ điều kiện `result_steps` (R-8) ⇒ 1 failed; bỏ điều kiện trạng thái ⇒ 4 failed; bỏ "drop khi refusal" ở `compose` ⇒ 1 failed. Đã khôi phục (diff sạch).

## Cổng khác
- `ruff check` 8 file: All checks passed · `wc -l` ≤ 500 (test ≤ 800) như trên · `bash scripts/secret-scan.sh <8 file>`: BLOCK=0 WARN=0 INFO=0 CLEAN · `bash scripts/lint-guardrails.sh`: PASSED WITH WARNINGS (không FAIL) · 2 grep = 0.

## Điểm mở
- Cho agent C/D (FE): bảng `status != "succeeded"` có thể vẫn mang `headline_column`/`key_columns` (từ `run_result_tables`, ví dụ `skipped`) — FE phải xét `status` trước khi vẽ khối "Kết luận". Bảng too-large đã bỏ hai khoá đó.
- Metric `none` đếm cả tin relay kb-chat khi lượt chạy còn chạy và định nghĩa khai `result_steps` (builder trả `None` vì trạng thái).
- `run_summary.py` 495/500 — còn 5 dòng.
- `.githooks/pre-commit` dòng `STAGED_CONTRACTS` (điểm mở của stage 1) chưa xử lý — không thuộc file của B.
