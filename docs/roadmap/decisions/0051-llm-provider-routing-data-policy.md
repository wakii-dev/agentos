# ADR-0051 — LLM sinh chữ cho chatbot KB: chọn bằng tier config, theo chính sách dữ liệu + bake-off

**Status:** Superseded một phần bởi ADR-0057 (2026-10-10) — chính sách dữ liệu B chốt: KB chạy model open-weight tự host (Gemma 4 26B-A4B); §Decision 2 lựa chọn Claude không còn là mặc định
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** L2
**Affected pillars / streams:** Pillar 04 — Harness components **Security**, **AgentOps**; Pillar 05
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-16, D-13, OQ-11, T-12)

---

## Context

Routing LLM đã có: `services/api/config_llm.py` chọn `{provider, base_url, model}` theo tier (`light|standard|heavy|vision`), provider `anthropic` hoặc `openai_compat`. Mặc định code: Claude Haiku 4.5 / Sonnet 4.6 / Opus 4.7. Helm local (`infra/helm/agentops-{api,worker}/values.yaml`): light/standard = Qwen3-30B-A3B qua ollama, heavy = Claude Opus 4.7. Cấu hình CI thật (`env.ci` ở repo DevOps) chưa kiểm.

Giá tham khảo (trang tổng hợp, 10/2026 — chưa đối chiếu trang chính thức): Haiku 4.5 $1/$5, Sonnet 4.6 $3/$15 per 1M token; DeepSeek V4-Flash $0,14/$0,28. Với ~4k vào/400 ra: Haiku ~$0,006/câu, Sonnet ~$0,018/câu. Cascade ADR-0048 giảm số câu tới T2.

## Decision

1. Chatbot KB dùng tier **`standard`** cho Composer; model chọn **chỉ bằng config** (`LLM_PROVIDER/MODEL/BASE_URL_STANDARD`), không hardcode.
2. **Chính sách dữ liệu (cần B/pháp chế chốt — OQ-11):**
   - Nếu được phép gửi ra ngoài sau redact: mặc định đề xuất **Claude Haiku 4.5** (đã tích hợp, tiếng Việt tốt).
   - Nếu không: **Qwen self-host** (`openai_compat`, vLLM trong cluster).
   - Provider có máy chủ ngoài vùng/không có cam kết không-train MUST NOT dùng cho tới khi pháp chế duyệt (Nghị định 13/2023 / luật BVDLCN — ngoài phạm vi kỹ thuật).
3. Mọi lượt MUST qua `gateway` (redact) và ghi `ai_invocations` (model, token, cost qua `llm_cost.py`).
4. **Bake-off bắt buộc** trước khi chuyển Accepted: Haiku 4.5 vs Qwen self-host (+ 1 lựa chọn rẻ nếu chính sách cho phép) trên golden FRT: tỉ lệ đúng, citation hợp lệ, từ chối đúng, p50/p95 latency, cost/1.000 câu thật.
5. Đặt trần chi phí theo tenant/ngày (cấu hình) + circuit breaker hiện có (`llm_breaker.py`); vượt trần ⇒ degrade về T1 (chỉ FAQ + trích nguyên văn) và báo admin.

## Consequences

### Positive
- Đổi model/provider không cần code; quyết định dựa trên số đo của chính FRT.
- Chi phí có trần, quan sát được.

### Negative
- Chất lượng tiếng Việt khác nhau giữa model; Qwen self-host cần GPU + vận hành.
- Bake-off tốn công chuẩn bị golden set.

### Neutral
- Ước tính GPU/hạ tầng tương lai lấy từ công cụ tính giá của nhà cung cấp, không ghi trong ADR.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Chốt Sonnet cho chất lượng | Gấp ~3 lần Haiku; câu hỏi quy định không cần |
| A2 | Chốt provider rẻ nhất ngay | Chưa qua chính sách dữ liệu + chưa đo tiếng Việt |
| A3 | Chỉ self-host | Phụ thuộc GPU chưa có (OQ-12); giữ làm lựa chọn khi chính sách bắt buộc |

## Implementation Tasks

- `infra/helm/agentops-{api,worker}/values.yaml` + DevOps `env.ci` — đặt `LLM_*_STANDARD` theo quyết định (sửa `env.ci` cùng lúc, `deploy.md §12`).
- `services/api/config.py` — Settings trần chi phí KB theo tenant/ngày.
- `services/runtime/ai/kb_answer.py` — degrade về T1 khi breaker mở/vượt trần.
- Bake-off script + báo cáo (spec T-12) → cập nhật ADR này.

## References

- Code: `services/api/config_llm.py`, `services/runtime/ai/{llm_service,llm_openai_compat,llm_cost,llm_breaker}.py`
- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0048, ADR-0049, ADR-0050
