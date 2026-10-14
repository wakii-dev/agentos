# ADR-0063 — Tier `decision` (Jev-class): BUILD readout logprob trên base tự host đã có (Gemma 4 E4B/26B-A4B qua vLLM); EVAL Quyet-1.0 / H2O-Lightning-4B trên golden tiếng Việt; AVOID Jev API

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified HF/PyPI/BenchmarkHeaven 2026-10-14)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L2** (model chỉ chọn nhãn/đánh giá; không quyết quyền, không sinh chữ cho người dùng)
**Affected pillars / streams:** Pillar 04 (`services/runtime/ai/llm_decision.py`, `ai/intent/`, `ai/guard/`, `ai/kb_evidence_gate.py`) · Pillar 05 (vLLM chart `infra/helm/vllm`, tier `decision` trong `config_llm.py`)
**Related plan(s):** spec R-14 (S3), OQ-12 · kiến trúc §7 bảng JEV · ADR-0049 (decision tier), ADR-0057 (self-host)
**Reuse strategy:** **BUILD** (harness readout ~200 LOC trên vLLM đã có) · **EVAL** Quyet-1.0-Medium/Large (Apache-2.0, "tuned for Vietnamese"), H2O-Lightning-4B (Apache-2.0, stock vLLM) · **LEARN** decisio (readout lib trên Gemma 4 nguyên bản) · **AVOID** TypeSafe Jev API (đóng, ngoài công ty), decider-12b v2 (calibration xấu, server riêng), model VN đời cũ (PhoGPT/Vistral/SeaLLM: license lẫn lộn, lỗi thời).

---

## Context

Cổng ý định (§7) cần tầng T1 trả lời câu hỏi typed có xác suất hiệu chỉnh: Choice (chọn ý định trong top-k), Noul (mệnh đề đúng không: "hỏi cách làm hay muốn làm", "đoạn trích trả lời được câu hỏi"), Score (độ đủ tham số). ADR-0049 đã đặt tier `decision` (logprobs, max_tokens=1) nhưng mới nối evidence gate. B hỏi có nên dùng "JEV".

Phát hiện quan trọng khi nghiên cứu (2026-10-14): trên bảng JevBench độc lập, **Gemma-4-12B-it nguyên bản, không huấn luyện, chỉ đọc logit chữ cái lựa chọn** (decider-12b v1) đạt 72.2 — cách Jev 1.13 (77.1) 5 điểm; decisio (#4, 79.6) cũng là Gemma 4 31B **không chỉnh sửa** + readout. Tức là **"model quyết định" phần lớn là harness readout + hiệu chỉnh nhiệt độ** trên base đa ngữ đông lạnh — đúng tinh thần §0 (engineer the harness). Ứng viên có nhắc tiếng Việt duy nhất: **Quyet-1.0** (Chinh Nguyen, Apache-2.0, Large = Gemma-4-31B + LoRA merge, #1 bảng 81.7; Medium = Qwen3.5-4B, 16 GB GPU) — nhưng **chưa công bố số đo tiếng Việt**. JevBench không có tiếng Việt. Gemma 4 là Apache-2.0; vLLM 0.31.0 có `logprobs`/`top_logprobs` và `structured_outputs.choice` (deterministic nhưng không có xác suất).

## Decision

1. Tier `decision` MUST là **readout logprob tự host** qua `ai/gateway` + vLLM: prompt typed (state + câu hỏi + lựa chọn A/B/C…), `max_tokens=1`, `top_logprobs=k`, chuẩn hoá xác suất trên tập nhãn, **hiệu chỉnh nhiệt độ per-question-type** từ golden; thiếu logprobs ⇒ fail-loud (giữ ADR-0049). Tổng quát `llm_decision.choose` thành `DecisionRequest{state, questions[Choice|Score|Noul]}` chạy song song trên cùng state.
2. **Substrate mặc định** = Gemma 4 đã có trên cluster: E4B (tier `guard`) cho câu hỏi ngắn/rẻ, 26B-A4B (tier `standard`) khi cần độ chính xác; không thêm model mới để chạy bước đầu.
3. **Bake-off tiếng Việt bắt buộc trước khi khoá model** (ADR-0049): golden ý định per-tenant (≥300 câu HR/kế toán, nhãn kỳ vọng) + guard held-out + evidence-gate held-out; đo strict accuracy, ECE, p50/p95, $/1k decisions bằng khuôn `eval/kb_bakeoff.py`. Cánh so sánh: (a) Gemma 4 E4B readout, (b) Gemma 4 26B-A4B readout, (c) Quyet-1.0-Medium, (d) Quyet-1.0-Large (FP8 nếu tự lượng tử), (e) H2O-Lightning-4B (control English-centric). Chọn theo accuracy + ECE; ngưỡng hành động (tự chạy / hỏi lại / từ chối) lưu Settings.
4. **AVOID** Jev API và mọi API quyết định ngoài công ty (ADR-0057); Jev chỉ là mốc tham chiếu trong báo cáo eval.
5. `structured_outputs.choice` của vLLM MAY dùng làm fallback xác định khi endpoint không trả logprobs; khi đó ghi `calibrated=false` và không dùng ngưỡng xác suất.
6. Decision tier **không bao giờ** quyết quyền, RBAC, cấp L, tính ngày; chỉ chọn/chấm/đúng-sai cho harness.

## Consequences

### Positive
- Không thêm model, không gửi dữ liệu ra ngoài; chi phí ≈ 0 (self-host); readout tái dùng cho T1, guard, evidence gate, model routing.
- Đánh giá có số (accuracy/ECE) trước khi tin; nếu Quyet thắng rõ ở tiếng Việt thì nâng cấp là đổi config tier.

### Negative
- Phải tự viết và duy trì readout + hiệu chỉnh; phải xây golden tiếng Việt (công sức nghiệp vụ).
- Quyet-1.0-Large cần GPU 80 GB bf16 (hoặc tự FP8) và là bản merge LoRA ⇒ bản sao model thứ hai cạnh Gemma 4 31B nếu chọn.

### Neutral
- decisio/quyet đều là Apache-2.0: có thể đọc code readout để đối chiếu, không cần phụ thuộc package.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Gọi Jev API (TypeSafe) | API đóng, dữ liệu rời công ty — trái ADR-0057. |
| A2 | ADOPT decisio làm dependency | Weights = Gemma 4 nguyên bản; giá trị nằm ở code readout + entrypoint vLLM riêng (không stock) → tự viết readout trên vLLM của ta sạch hơn. |
| A3 | ADOPT decider-12b v2 | Fine-tune hẹp, ECE hard-tier xấu hơn v1, server riêng, maintainer ẩn danh. |
| A4 | Model VN chuyên biệt (PhoGPT, Vistral, SeaLLM) | Không phải decision model; license lẫn lộn/không OSI; đời 2023–2024. |
| A5 | Dùng `structured_outputs.choice` thay logprobs | Không có xác suất ⇒ không hiệu chỉnh, không ngưỡng clarify. |

## Implementation Tasks

### Backend
- `services/runtime/ai/llm_decision.py` — tổng quát `DecisionRequest`/`DecisionResult` (Choice/Score/Noul), hiệu chỉnh nhiệt độ từ Settings; audit `ai_invocations model_tier=decision`.
- `services/runtime/ai/intent/router.py` — nối S3 (top-k → Choice), Noul "hỏi/làm", Score đủ tham số (spec T-15).
- `services/api/config_llm.py` — tier `decision` trỏ vLLM (không ollama: TD-0310), `LLM_EXTRA_BODY_DECISION` logprobs.

### Eval
- `services/runtime/ai/eval/intent_bakeoff.py` (mới, khuôn `kb_bakeoff.py`): golden ý định VN + held-out; runner exit≠0 dưới ngưỡng; báo cáo accuracy/ECE/latency/cost per cánh.

### Infra
- `infra/helm/vllm` — profile thêm cho cánh EVAL (Quyet-Medium 16 GB; H2O 10 GB; Quyet-Large FP8 tuỳ GPU).

## References

- Báo cáo nghiên cứu lane D (2026-10-14): BenchmarkHeaven JevBench v1.7.46; HF cards decisio / Mapika/decider-12b / chinhnc/Quyet-1.0-* / h2oai/h2o-lightning-4b; Gemma 4 terms (Apache-2.0); vLLM 0.31.0 structured outputs & pooling docs; docs.typesafe.ai (Choice/Score/Noul).
- ADR-0049, 0057 · spec R-14, OQ-12 · kiến trúc §7.
