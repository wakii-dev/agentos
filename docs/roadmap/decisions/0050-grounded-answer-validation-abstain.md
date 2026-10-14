# ADR-0050 — Câu trả lời KB phải được kiểm định deterministic; không đủ bằng chứng thì từ chối

**Status:** Proposed
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** L2
**Affected pillars / streams:** Pillar 04 — Harness components **Validation**, **Security**; Pillar 03 (FE contract)
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-06, R-07, R-08, D-7, D-8)

---

## Context

Chatbot quy định trả lời sai (bịa con số, trích văn bản không tồn tại) gây hại thật: nhân viên làm theo sai quy định. Yêu cầu "hãy trích dẫn" trong prompt không phải cơ chế đảm bảo (harness-first §2). Repo đã có `services/runtime/ai/eval/grounding.py` (`extract_atomic_claims`, `verify_against_fact_pack`), `gateway.py` (redact → injection-defend → LLM → unredact) và SSE vocabulary `delta/tool_call/done/error`.

## Decision

1. **Prompt contract:** chunk được đóng khung là DỮ LIỆU không tin cậy (không phải chỉ thị); LLM MUST gắn marker `[c:<chunk_id>]` cho mỗi ý; `max_tokens` cấu hình theo intent.
2. **Verifier deterministic (sau LLM, trước khi chấp nhận):**
   - Có ≥ 1 marker; mọi `chunk_id` ⊆ tập retrieve của chính lượt đó.
   - Mọi claim số/ngày (`extract_atomic_claims`) MUST xuất hiện trong text của chunk được trích.
   - Không còn sentinel redaction sót lại (gateway leftover gate).
3. **Verdict 3 trạng thái** trong `done.data.verdict`: `answered | abstained | verify_failed`, kèm `tier`, `intent`, `citations[]`, `contact` (đầu mối nếu văn bản có khai).
4. **Streaming:** `delta` được stream ngay; nếu `verdict ≠ answered` FE MUST thay toàn bộ câu đã stream bằng thông điệp từ chối. (Phương án buffer-rồi-gửi để ở OQ-8.)
5. **Từ chối** (`abstained`/`verify_failed`) MUST ghi `kb_unanswered` (câu hỏi đã redact, lý do, tầng dừng) để bổ sung tài liệu.
6. Mọi lượt LLM đi qua `gateway` (redact PII câu hỏi + lịch sử, injection-defend); không gọi LLM trực tiếp.

## Consequences

### Positive
- Câu trả lời có con số/ngày sai lệch so với nguồn không tới tay người dùng.
- Backlog câu chưa trả lời được biến lỗi thành việc bổ sung tài liệu có thể đo.
- Contract FE/BE rõ ràng, kiểm được bằng boundary-shape review.

### Negative
- Verifier có thể từ chối câu đúng nhưng diễn đạt lại số (vd "15 ngày" vs "mười lăm ngày") — cần chuẩn hoá số trong verifier, đo false-reject trên golden.
- Stream rồi thay có thể gây giật UI ở lượt fail.

### Neutral
- Verifier không kiểm được claim phi số (định tính); phần đó dựa vào citation hợp lệ + review feedback.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Chỉ dựa prompt yêu cầu trích dẫn | Không có đảm bảo — anti-pattern harness-first §2 |
| A2 | LLM-as-judge kiểm câu trả lời | Lại là non-deterministic + tốn thêm token; có thể dùng bổ sung bằng decision model (ADR-0049) nhưng không thay verifier deterministic |
| A3 | Hiển thị câu trả lời kèm cảnh báo khi verify fail | Người dùng vẫn đọc và làm theo câu sai |

## Implementation Tasks

### Backend
- `services/runtime/ai/kb_answer.py` — prompt contract, verifier, verdict (spec T-5).
- `services/runtime/ai/eval/grounding.py` — tái dùng; bổ sung chuẩn hoá số tiếng Việt nếu cần.
- `services/api/routes_kb_chat.py` — SSE `done` mang `verdict/tier/intent/citations/contact` (T-6).

### Frontend
- `services/ui-v2/src/pages/` (màn Hỏi đáp) — thay nội dung khi verdict ≠ answered; render citation (T-7).

### Tests
- LLM mock trả citation ngoài tập retrieve / số không có trong chunk ⇒ `verify_failed`; golden negative từ chối ≥ 95%; injection trong văn bản không đổi hành vi.

## References

- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0005 (SSE contract), ADR-0047, ADR-0048, ADR-0049
- Code: `services/runtime/ai/eval/grounding.py`, `services/runtime/ai/gateway.py`, `services/runtime/ai/chat_agent_contract.py`
