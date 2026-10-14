# ADR-0048 — Answer cascade T0/T1/T2: quyết định bằng tầng rẻ có kiểu, sinh chữ chỉ ở tầng cuối

**Status:** Proposed
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** L2 (đọc + trả lời; không ghi hệ thống ngoài)
**Affected pillars / streams:** Pillar 04 — Harness components **Orchestration**, **Context**, **Validation**, **AgentOps**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-13, R-14, R-15, D-11) · `docs/architecture/kb-policy-chatbot-architecture.html`

---

## Context

Mẫu "mọi câu hỏi → RAG → LLM sinh chữ" có hai vấn đề: (1) chi phí tuyến tính theo số câu hỏi (ước tính ~$0,006/câu với Haiku 4.5, ~$0,018 với Sonnet 4.6 ở ~4k token vào/400 ra); (2) mọi câu trả lời đều đi qua next-token generation nên đều có rủi ro bịa. B (KhoiPD) yêu cầu kiến trúc kiểu "System 1": nhận intent chính xác trước, trả lời/hành động chính xác, hạn chế sinh chữ.

Câu hỏi quy định nội bộ lặp lại nhiều và phần lớn có đáp án đóng (con số, điều khoản). Tỉ lệ lặp thực tế **chưa đo**.

## Decision

Pipeline trả lời MUST là cascade có điểm dừng sớm:

- **S — Scope resolver (chạy trước mọi tầng).** Theo giao thức không-đoán của **ADR-0054**: phạm vi người hỏi từ token; phạm vi nêu trong câu; ứng viên thuộc > 1 phạm vi ⇒ `needs_scope` (hỏi lại), cùng phạm vi mâu thuẫn ⇒ từ chối + `kb_conflict`.
- **T0 — Intent router (System 1).** Embedding e5 (in-process) kNN so với `kb_intent_example` + `kb_faq`. Điểm < τ_intent ⇒ decision model (ADR-0049) chọn 1 trong N intent kèm xác suất. Đầu ra là nhãn trong tập cố định: `policy_question | faq | action:<name> | out_of_scope | smalltalk`.
- **T1 — Không sinh chữ.**
  - Dữ kiện có cấu trúc / FAQ **đã xuất bản** qua cổng tự động (ADR-0055), đúng phạm vi, khớp ≥ τ_faq ⇒ trả **đoạn trích nguyên văn** + nguồn + nhãn phạm vi.
  - Evidence gate (ADR-0049/0050): P(đoạn trích đủ) < τ_evidence ⇒ từ chối có lý do, không gọi LLM.
- **T2 — Composer (System 2).** Chỉ khi qua T0/T1: LLM sinh chữ qua `gateway`, `max_tokens` chặt, bắt buộc marker trích dẫn, luôn đi qua Verifier (ADR-0050).
- Mỗi lượt MUST ghi `tier` + `intent` + lý do dừng vào `kb_message` và metric (`kb_answer_tier_total{tier}`), để tiết kiệm chi phí là số đo được, không phải ước tính.
- Ngưỡng τ là config (Settings), chốt bằng bake-off (spec T-12), không hardcode.

## Consequences

### Positive
- Phần câu hỏi dừng ở T0/T1 có chi phí ≈ 0 và không có chữ do model sinh.
- Bề mặt hallucination thu hẹp về đúng phần T2, và phần đó có Verifier.
- Đúng harness-first §1.2: độ tin cậy đến từ grounding + validation, không từ "prompt cho LLM đúng hơn".

### Negative
- Thêm bảng FAQ + câu mẫu intent (tự sinh từ văn bản — ADR-0055; không có người duyệt nên chất lượng dựa vào cổng xuất bản + tự gỡ theo 👎).
- Thêm 1–2 bước trước T2 làm tăng độ trễ cho câu đi tới T2 (kNN vài chục ms; decision model ~0,2–0,5 s theo benchmark tham khảo — chưa đo).
- Ngưỡng sai ⇒ từ chối quá nhiều hoặc FAQ trả nhầm câu; cần golden set để hiệu chỉnh.

### Neutral
- FAQ chịu cùng vòng đời/ACL với văn bản (hết hiệu lực không trả).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Mọi câu → RAG + LLM | Đắt nhất; mọi câu có rủi ro bịa |
| A2 | Semantic cache câu trả lời LLM cũ | Cache câu chữ do model sinh = cache cả lỗi; FAQ với đáp án trích nguyên văn an toàn hơn |
| A3 | LLM lớn làm router | Đắt, chậm, đầu ra tự do; decision model có kiểu + xác suất phù hợp hơn |
| A4 | Chỉ dùng FAQ, không RAG | Không phủ câu hỏi dài đuôi |

## Implementation Tasks

### Backend
- `services/runtime/ai/kb_answer.py` (mới) — cascade + metric tầng (spec T-5, T-11).
- `services/runtime/migrations/knowledge_layer.py` — `kb_faq`, `kb_intent_example` (T-11).
- `services/api/config.py` — ngưỡng `kb_tau_intent`, `kb_tau_faq`, `kb_tau_evidence` trong Settings.
- `services/api/routes_kb_admin.py` — CRUD FAQ thủ công, câu mẫu intent; nhật ký cổng xuất bản.

### Tests
- Golden intent (≥ 200 câu synthetic tiếng Việt); FAQ hit không sinh `ai_invocations` loại sinh chữ; FAQ hết hiệu lực không trả.

## References

- Spec: `docs/specs/kb-policy-chatbot.html` §Design "Answer cascade"
- Related ADRs: ADR-0047, ADR-0049, ADR-0050, ADR-0051, ADR-0054, ADR-0055
- Steering: `.kiro/steering/harness-first.md` §1.2, §2
