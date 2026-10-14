# ADR-0049 — Decision tier: model quyết định nhỏ, tự host, đầu ra có kiểu + xác suất

**Status:** Proposed — chờ bake-off tiếng Việt (spec T-12) trước khi chọn model cụ thể
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** L2 (phân loại/gating; không thực thi ghi)
**Affected pillars / streams:** Pillar 04 — Harness components **Validation**, **Governance**; Pillar 05 (model serving)
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-13, R-15, R-16, D-12, T-12, T-13)

---

## Context

ADR-0048 cần một thành phần trả lời các câu hỏi *quyết định*: "câu này thuộc intent nào?", "đoạn trích có đủ để trả lời không?", "văn bản có chứa chỉ thị injection không?", "form hành động có hợp lệ không?". Dùng LLM sinh chữ cho việc này vừa đắt vừa trả đầu ra tự do.

Có một nhóm model chuyên cho việc này ("decision model", "Jev-class"): đầu vào là trạng thái + rubric giới hạn, đầu ra có kiểu (chọn 1/N, có/không + xác suất, chấm điểm), thường đọc qua logprobs của nhãn. Benchmark tham khảo benchmarkheaven.com JevBench v1.6.1 (board v1.7.13, đọc 2026-10-07):
- Mốc tham chiếu Jev 1.13.0 (API đóng, TypeSafe): ~$0,032/1.000 quyết định, p50 ~0,24 s.
- Open-weights đứng đầu: Quyet-1.0-Large (Gemma-4-31B) Capability 81,7; nhóm 12B (torchcast-decision-12b, Winnow-12B, Cygnet) ~71, ~$0,028/1.000.
- Hạng mục liên quan: "Rules, policy & law", "Model routing", "LLM guardrails".

Giới hạn của nguồn: trang tự ghi BETA, một người chạy đo; **bảng ngôn ngữ không có tiếng Việt**; license từng model khác nhau (một số base CC-BY-NC).

Client `openai_compat` hiện không đọc logprobs (`grep logprob services/runtime/ai` = 0 kết quả, kiểm 2026-10-07).

## Decision

1. Thêm **tier `decision`** vào `services/api/config_llm.py` (`LLM_PROVIDER_DECISION`, `LLM_BASE_URL_DECISION`, `LLM_MODEL_DECISION`), mặc định `openai_compat` trỏ tới endpoint tự host (vLLM) trong cluster.
2. Decision call MUST có đầu ra có kiểu: tập nhãn đóng hoặc có/không; xác suất lấy từ logprobs (ưu tiên) hoặc từ field xác suất trong structured output. Client MUST fail-loud khi tier decision bật mà endpoint không trả được xác suất.
3. Dùng cho: T0 intent fallback, evidence gate, guardrail injection trên chunk/câu hỏi, kiểm tra form hành động (ADR-0053). **Không** dùng để sinh câu trả lời.
4. Chọn model cụ thể **chỉ sau bake-off** trên golden tiếng Việt FRT (synthetic): e5-kNN · decision 12B · decision 31B · Haiku-as-classifier. Tiêu chí: accuracy, calibration (ECE), p50/p95 latency, cost từ `ai_invocations`, license được pháp chế duyệt (OQ-13), GPU sẵn có (OQ-12). Kết quả cập nhật vào ADR này → Accepted.
5. **Degrade mode:** khi chưa có GPU/model được duyệt, decision call dùng LLM tier `light` với structured output (nhãn đóng) — ghi nợ vào `docs/techdebt/TECHDEBT.md`, không chặn Phase 1.

## Consequences

### Positive
- Quyết định rẻ (thứ bậc ~$0,03/1.000 theo benchmark tham khảo), nhanh, có xác suất để đặt ngưỡng.
- Đầu ra có kiểu ⇒ không thể "bịa" ngoài tập nhãn.
- Dữ liệu không rời cluster khi tự host.

### Negative
- Cần GPU (~24–48 GB VRAM cho 12–31B) và vận hành vLLM.
- Chất lượng tiếng Việt chưa biết; có thể phải fine-tune hoặc chọn base đa ngữ khác.
- Thêm một model phải theo dõi version + license.

### Neutral
- Cùng hạ tầng serving với Qwen self-host đã có trong helm values.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | LLM sinh chữ lớn làm mọi quyết định | Đắt, chậm, đầu ra tự do |
| A2 | Jev API đóng (TypeSafe) | Dữ liệu ra ngoài; giá do vendor quyết; chưa rõ hỗ trợ tiếng Việt |
| A3 | Encoder/classifier nhỏ (ModernBERT…) | Trên benchmark tham khảo Intelligence rất thấp với rubric mở; có thể dùng sau cho intent cố định nếu bake-off cho thấy đủ |
| A4 | Chọn model ngay theo leaderboard | Không có tiếng Việt, nguồn BETA — vi phạm "verify trước khi claim" |

## Implementation Tasks

### Backend
- `services/api/config_llm.py` — tier `decision` (spec T-12).
- `services/runtime/ai/llm_openai_compat.py` — request `logprobs`/`top_logprobs`, parse xác suất nhãn; fail-loud.
- `services/runtime/ai/decision.py` (mới) — `choose(options, context) -> (label, p)`, `judge(question, context) -> p_yes`; metric latency + error counter.

### Infra
- `infra/helm/agentops-{api,worker}/values.yaml` — biến `LLM_*_DECISION`; endpoint vLLM (sau khi có GPU — OQ-12).

### Tests
- Mock endpoint có/không logprobs; calibration test trên golden synthetic; bake-off script ghi kết quả.

## References

- benchmarkheaven.com/jev-models (JevBench v1.6.1, board v1.7.13, đọc 2026-10-07)
- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0048, ADR-0050, ADR-0051, ADR-0053

---

## Implementation status 2026-10-09

> **Phụ lục, KHÔNG sửa Decision.** Ghi lại *đã dựng được gì* và *còn chờ gì*.
> Status của ADR vẫn là **Proposed**: §Decision 4 buộc chọn model **sau** bake-off,
> và bake-off chưa chạy được vì chưa có model để chạy (OQ-12/OQ-13).

### Đã dựng (T-12 plumbing — có test, mặc định TẮT)

| §Decision | Hiện trạng | Nơi sống |
|---|---|---|
| 1. Tier `decision` trong `config_llm.py` | ✅ `LLM_DECISION_ENABLED` + `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY,TOP_LOGPROBS}_DECISION`. Provider mặc định `openai_compat` (đường DUY NHẤT trả logprobs). **Tier mặc định TẮT** ⇒ mọi consumer phải có đường degrade. | `services/api/config_llm.py::get_decision_tier_config` |
| 2. Đầu ra có kiểu + xác suất từ logprobs; fail-loud khi endpoint không trả được | ✅ `choose(labels…)` / `judge_yes_no()`; `max_tokens=1`, `temperature=0`, `logprobs:true`, `top_logprobs:k`. Endpoint không trả logprobs ⇒ `LogprobsUnsupportedError` (cả ở `preflight()` lúc khởi động và ở lần gọi đầu). Provider `anthropic` bị từ chối **trước khi** gửi request (Messages API không có logprobs). | `services/runtime/ai/llm_decision.py` |
| 3. Dùng cho evidence gate | ✅ `p_sufficient(question, passages) -> float \| None`, nối vào cascade tại `T1_gate`. Câu hỏi được redact; đoạn trích đóng khung inert data 2 lớp (`<kb_context>` + `defended_prompt`). *Chưa dùng* cho T0 intent fallback / guardrail chunk / form hành động — xem "Còn lại" dưới. | `services/runtime/ai/kb_evidence_gate.py` |
| 4. Bake-off trước khi chọn model | ✅ Harness xong, **chưa có số**: chạy e5-kNN · decision model · light-tier-as-classifier trên golden tiếng Việt; đo accuracy, refuse precision/recall, **ECE + reliability bins**, p50/p95, cost từ `ai_invocations`; xuất HTML self-contained. | `services/runtime/ai/eval/kb_bakeoff{,_data,_report}.py` |
| 5. Degrade mode | ✅ **Đang chạy.** Không có model ⇒ `p_sufficient` trả `None` ⇒ cổng dùng lại heuristic RRF-rank, **không đổi một bit** (chứng minh bằng `test_kb_answer_cascade.py` + cổng golden `test_kb_golden_synth.py` xanh sau khi nối dây). Nợ đã ghi: **TD-0298** (và TD-0264 cập nhật trạng thái). | `kb_answer.min_rrf_score()` |

Wire shape đã verify qua Context7 (2026-10-09), vì §Decision 2 phụ thuộc vào nó:

- **vLLM** (`docs.vllm.ai` stable): request `{logprobs: bool, top_logprobs: int}`; validator từ chối `top_logprobs` âm khác `-1`; logprobs chỉ được sinh khi `request.logprobs and request.top_logprobs is not None`. Response `choices[0].logprobs.content[i] = {token, logprob, bytes, top_logprobs:[{token, logprob, bytes}]}`, `logprob` kẹp ở `-9999.0`.
- **ollama** (`openai/openai.go::ChatCompletionRequest`): có `Logprobs *bool` + `TopLogprobs int`; `api/types.go` ghi khoảng hợp lệ **0–20** (nên config kẹp `top_logprobs` ≤ 20). Bản ollama cũ hơn **bỏ qua** hai field này và trả về **không có** khối logprobs — đúng ca mà đường fail-loud tồn tại để bắt.

### Checklist license + hạ tầng (T-13) — phải xong TRƯỚC khi bật tier

Không có mục nào được "tạm bỏ qua": bật tier mà thiếu một mục là ship một cổng
chặn không ai đo được.

**A. License (OQ-13 — pháp chế)**

- [ ] Xác định license **chính xác** của weights ứng viên, không chỉ của base: Quyet-1.0-Large (base Gemma-4-31B ⇒ **Gemma Terms of Use**, không phải OSI), torchcast-decision-12b, Winnow-12B (base Gemma-4-12B ⇒ Gemma Terms), Cygnet.
- [ ] Gemma Terms: kiểm **Prohibited Use Policy** + nghĩa vụ truyền tiếp điều khoản cho bên nhận bản phái sinh. Có cho dùng thương mại nội bộ không?
- [ ] Loại thẳng ứng viên có base **CC-BY-NC** (phi thương mại) — ADR §Context đã cảnh báo một số base là NC.
- [ ] Nếu fine-tune: license có cho phép, và output có bị ràng buộc gì?
- [ ] Pháp chế FRT ký xác nhận bằng văn bản; đính kèm vào ADR này.
- [ ] Ghi license + version model đã chọn vào ADR §Decision 4 (model phải theo dõi version + license — §Consequences/Negative).

**B. GPU + vận hành (OQ-12 — DevOps)**

- [ ] VRAM: 12B q4 ≈ 10–14 GB · 31B q4 ≈ 20–26 GB · 31B fp16 ≈ 62 GB+. Chốt quantization **trước** khi chốt card.
- [ ] Card có sẵn trong cluster FRT? Nếu không: mua / thuê / dùng chung với Qwen self-host (§Consequences/Neutral: cùng hạ tầng serving).
- [ ] Node có GPU operator + `nvidia.com/gpu` resource + taint/toleration; helm values của vLLM khai `resources.limits`.
- [ ] Capacity: decision call nằm trên critical path của lượt chat (read timeout của client là **10 s**). Đo p95 dưới tải đồng thời thật, không đo 1 request.
- [ ] Khai config qua DevOps `ci-configuration/bo/ho-agentops-{api,worker}.git:env.ci` — **không** chỉ `kubectl patch` (deploy.md §12: live patch bị revert khi redeploy).
- [ ] `llm_decision.preflight()` chạy ở startup hook của API + worker (hiện đã có hàm, **chưa gắn vào startup** — xem "Còn lại").
- [ ] Alert trên `agentops_llm_decision_errors_total` + `agentops_llm_decision_seconds` (metric đã expose).

**C. Dữ liệu + chất lượng tiếng Việt**

- [ ] Golden tiếng Việt có nhãn (synthetic pack đã có; bản export golden thật nằm ở `data/knowledge-base/golden`, **không commit**).
- [ ] Chạy bake-off → chốt **τ** bằng số đo, thay `AGENTOPS_KB_EVIDENCE_GATE_TAU` mặc định **0.5 tạm thời**.
- [ ] Mục tiêu R-15 (≥ 80% lượt từ chối dừng ở evidence gate) phải đo được **trước** khi tuyên bố đạt.
- [ ] Decision model phải thắng baseline **e5-kNN** — nếu không, không có lý do mua GPU (ADR §Alternatives A3 để ngỏ đúng khả năng này).

### Còn lại (ngoài scope T-12, đã ghi nợ)

- §Decision 3 mới dùng cho **evidence gate**. T0 intent fallback (R-13), guardrail injection trên chunk, và kiểm form hành động (ADR-0053) vẫn chưa đi qua decision tier — bật được không cần code mới ở client, nhưng cần prompt + nhãn + golden riêng cho từng chỗ.
- `preflight()` chưa gắn vào startup hook của API/worker (hiện fail-loud ở **lần gọi đầu**, không phải lúc boot). Chỉ có nghĩa khi tier được bật.
- Nợ: **TD-0298** (degrade mode đang chạy, chờ OQ-12/OQ-13) · **TD-0264** (heuristic vẫn là đường chạy thật).
