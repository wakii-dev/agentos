# kb-dialog-quality — Execution Prompt
> Nguồn: B test tay 2026-10-12 (hội thoại `kbc_5f1e98406ed6`, 15 lượt, ~4/15 đạt) · B duyệt thứ tự sửa 2026-10-12 20:39 ("ok làm thôi") · Bug-fix trong phạm vi spec KB hiện có (persona R-32, verifier R-6, guard, router) — không thêm tính năng.

## TASK
Sửa chất lượng hội thoại thật của Tím: câu mở/kết máy móc, đồng cảm sai chỗ, FAQ nguyên văn lọt rác định dạng, sai ý định, chọn nhầm FAQ, câu HR cốt lõi hỏng — và sửa PHÉP ĐO để golden bắt được những lỗi này.

## WORKING DIR
repo root, nhánh `feat/khoipd-kb-policy-chatbot` (tách từ `ci`). Không commit trong stage.

## NHÓM LỖI (root cause đã kiểm — §13.3)
| # | Lỗi | Gốc | Vì sao golden không bắt |
|---|---|---|---|
| G1 | Mọi câu trả lời đều có câu mở đầu từ 4 câu cố định, lặp liền nhau | `kb_persona.faq_reply/wrap_reply` luôn gắn opener, chọn hash(turn_id), không biết lịch sử hội thoại | golden chấm từng lượt riêng lẻ, không chấm lặp giữa các lượt |
| G2 | Đồng cảm sai chỗ ("Tím hiểu là việc này quan trọng…" cho thủ tục nghỉ việc) | `SENSITIVE_TERMS` có `nghi viec`/`thoi viec` | như trên |
| G3 | FAQ nguyên văn lọt "TRẢ LỜI: Bạn…", "Tím xin trả lời anh chị… ạ:" | T1 trả `answer_spans` nguyên văn từ sheet Q&A, không làm sạch lúc publish; tone lint chỉ quan sát | tone check không áp vào thân FAQ / không chặn |
| G4 | Chọn nhầm FAQ (lương ↔ thai sản); rewrite kéo ngữ cảnh lượt trước | TD-0323 (`faq_hit_is_unambiguous` overlap 1 chiều) | golden thiếu cặp bẫy |
| G5 | Sai ý định: tâm sự → "chưa thấy văn bản, ghi lại bổ sung tài liệu"; "log nghỉ phép ở đâu" → từ chối hành động; "Hoàng Sa" → copy thiếu tài liệu | router `decide_intent` + copy | golden ít câu smalltalk/cảm xúc |
| G6 | "chế độ nghỉ thai sản" verify_failed; "chế độ nghỉ sinh" guard lỗi 47ms → "Em đang bận" | chưa rõ / khả năng TD-0317 guard nguội | golden chạy liên tục nên model luôn nóng |

## QUYẾT ĐỊNH (Autonomous Decisions — B chưa chọn G3, lấy phương án an toàn nhất)
- G3: làm sạch lúc PUBLISH (bỏ nhãn kiểu "TRẢ LỜI:" ở đầu và câu dẫn mở đầu không chứa fact); thân fact giữ NGUYÊN TỪNG CHỮ và vẫn là substring liền của nguồn (giữ R-24/R-32). KHÔNG viết lại nội dung, KHÔNG đưa T1 qua composer.
- G1: mặc định không câu mở đầu; chỉ thêm ở lượt trả lời đầu của hội thoại; không lặp câu mở/kết đã dùng trong hội thoại. Vẫn deterministic (tái lặp được), vẫn là tập đóng `PERSONA_FRAME_LINES`.

## STAGES (DAG)
### Stage 1 (song song)
| Agent | Việc | FILES TO WRITE |
|---|---|---|
| A measure | check đa lượt trong score (lặp opener/closer, xưng hô sai trong thân, nhãn rác) + bộ probe từ transcript thật | `ai/eval/kb_golden_score.py`, `ai/eval/kb_golden_probes.py`, `ai/eval/kb_golden_report.py`, module check mới trong `ai/eval/`, test eval tương ứng |
| B persona | G1 + G2 + tone lint câu cuối thành cổng | `ai/kb_persona.py`, `ai/kb_answer_progressive.py`, `ai/kb_answer_stages.py`, `ai/kb_answer_prompt.py`, `ai/kb_tone.py`, test persona/tone/stages |
| D faq-clean | G3 lúc publish + backfill FAQ đã publish | `knowledge/faq_publish.py`, `knowledge/faq_gen.py`, `knowledge/faq_store.py`, module/CLI làm sạch mới trong `knowledge/`, test faq |
| E core | G6: tái hiện thai sản verify_failed + guard nguội | `ai/kb_answer_verify.py`, `infra/helm/agentops-{api,worker}/values-local.yaml`, test verify |
### Stage 2
| C intent | G4 + G5 | `ai/kb_answer_router.py`, `ai/kb_answer.py`, `ai/kb_rewrite*.py`, `ai/kb_answer_store.py`, `ai/kb_persona.py` (copy mới), test router/rewrite |
### Stage 3 (orchestrator)
deploy `--helm api worker` → probe transcript thật qua ingress → golden mẫu + score check mới → so run trước → handoff.

## CONSTRAINTS
§0 harness (sửa ở tầng generic, không `if` cho 1 câu) · §4.6–4.7 (persona không đổi fact; verifier vẫn chứng minh mọi số) · §13 (đọc module + caller + ví dụ trước khi viết; test đỏ-khi-gỡ mỗi nhóm; luật 2 lần) · PG-only test (`AGENTOPS_TEST_PG_URL`) · file ≤ budget §6.2.
