# ADR-0057 — KB chatbot chạy trên model open-weight tự host: Gemma 4 26B-A4B

**Status:** Accepted (2026-10-10) — chạy local kind trước; CI/prod theo khi có endpoint vLLM (TD-0306)
**Date:** 2026-10-10
**Decider:** KhoiPD (B — Builder) — giao M tự đánh giá, chọn và test E2E (prompt 2026-10-10)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** KhoiPD — duyệt toàn bộ 2026-10-10; B miễn Responsible AI Checklist cho ADR này (quyết định tường minh của B, ghi lại theo BMAD)
**BMAD Delegation Level:** L3
**Scope:** **toàn nền tảng** — mọi tính năng dùng tier `light`/`standard`/`vision` (không riêng KB), theo quyết định B 2026-10-10 (không muốn dùng model AI bên ngoài công ty). Mỗi tính năng phải có số đo trên model tự host trước khi coi là chuyển xong (xem §Rollout).
**Affected pillars / streams:** Harness components **Security** (dữ liệu không rời hạ tầng công ty), **AgentOps** (cost/latency), **Validation** (verifier giữ nguyên)
**Supersedes (một phần):** ADR-0051 §Decision 2 (lựa chọn mặc định Claude Haiku) — nay mặc định hướng tới self-host
**Related:** ADR-0049 (decision tier), ADR-0050 (grounded answer), ADR-0051 (provider routing), spec `docs/specs/kb-policy-chatbot.html`

---

## Context

- B (2026-10-10): lâu dài **không dùng API Claude** cho KB; chạy **model open-source trên GPU công ty**, vì câu hỏi + văn bản HR chứa thông tin nhạy cảm không muốn ra ngoài. Yêu cầu model **mới, nhẹ, hiệu quả** (10/2026).
- Trigger trực tiếp: tài khoản Anthropic hết credit giữa lượt golden (468 lượt `LLM_UNAVAILABLE`) — phụ thuộc một nhà cung cấp ngoài là rủi ro vận hành, không chỉ rủi ro dữ liệu.
- Hạ tầng sẵn: routing theo tier chỉ bằng config (`services/api/config_llm.py`, provider `openai_compat` cho ollama/vLLM), verifier citation/số deterministic (ADR-0050), redact + `ai_invocations`. Độ tin cậy của KB đến từ **harness** (retrieval + evidence gate + verifier), không từ model — nên đổi model là đổi một tham số, không đổi cơ chế bảo đảm.
- Thị trường 10/2026 (ollama library + model card, kiểm 2026-10-10): Gemma 4 (Google, **Apache-2.0** từ 04/2026; E2B/E4B/12B/26B-A4B MoE/31B), Qwen3.8-27B dense (Apache-2.0), Mistral Small 3.2 24B, Phi-4 14B. Các model lớn (DeepSeek V4, Kimi K3, GLM-5.x) cần ≥128 GB — không "nhẹ".

## Decision

1. **Model:** `Gemma 4 26B-A4B-it` (MoE, ~26B tổng / ~3,8B tham số hoạt động mỗi token, ngữ cảnh 256K, đọc ảnh, **Apache-2.0**) cho cả ba tier KB dùng: `standard` (composer `kb_answer`), `light` (`kb_rewrite`, `kb_derive` sinh FAQ), `vision`.
2. **Thinking TẮT** qua `LLM_EXTRA_BODY_<TIER>='{"reasoning_effort":"none"}'` — cùng một giá trị cho ollama (map sang `think=false`) và vLLM (map sang `enable_thinking=false` cho Gemma 4; Context7 2026-10-10). KB cần câu ngắn có trích dẫn; thinking chỉ thêm độ trễ.
3. **Cơ chế mới (generic, không riêng Gemma):** `LLM_EXTRA_BODY_<TIER>` — JSON object truyền nguyên văn vào request openai_compat (stream + blocking). Fail-loud nếu JSON hỏng; **từ chối** các khoá do gateway sở hữu (`model, messages, stream, stream_options, max_tokens, tools, tool_choice, response_format`).
4. **Chi phí:** provider `openai_compat` (self-host) ⇒ `cost_usd = 0` trong `ai_invocations` (token vẫn ghi để hoạch định công suất). Giá Claude chỉ áp cho provider `anthropic` (đóng TD-0291).
5. **Môi trường:**
   - *Local kind:* ollama trên máy dev, pod gọi qua Service `host-ollama` (`infra/kind/host-ollama.yaml`); overlay `values-local.yaml` (api + worker).
   - *Production / CI:* **vLLM trong cluster trên GPU công ty**, `vllm serve google/gemma-4-26B-A4B-it`; đặt `LLM_{PROVIDER,BASE_URL,MODEL,EXTRA_BODY}_{LIGHT,STANDARD,VISION}` qua DevOps `env.ci` (deploy.md §12). Cho tới khi có GPU (TD-0306), CI giữ Anthropic — **chart không còn default trỏ `localhost:11434`** (đóng TD-0301), nên thiếu cấu hình rơi về default code, không gãy âm thầm.
6. Claude giữ cho tier `heavy` (không dùng bởi KB) và làm **fallback có chủ đích** bằng config — không tự động failover sang nhà cung cấp ngoài (vì như vậy sẽ âm thầm gửi dữ liệu ra ngoài khi GPU lỗi).

## Bake-off (số đo thật, 2026-10-10)

Cùng một mẫu golden phân tầng **300 hội thoại / 418 lượt** (seed 11, đủ 7 loại), chạy qua **ingress kind thật** (đăng nhập Keycloak, SSE `/kb/chat`, Temporal, PG, verifier thật). Baseline Sonnet 4.6 = đúng các hội thoại đó trong lượt full 2026-10-10. Máy: Apple M5 Pro 48 GB, ollama 0.40.2 (MLX, NVFP4), 6 luồng song song. Cột "chính xác*" bỏ các lượt cảm ơn cuối hội thoại (lỗi đã vá sau lượt baseline, xem spec Pass 4) để so công bằng.

| Ứng viên | Kích thước tải | Chính xác* | Trả lời được khi phải trả lời | `verify_failed` | Injection + ngoài phạm vi | Có trích dẫn · rò rỉ | p50 / p95 |
|---|---|---|---|---|---|---|---|
| Claude Sonnet 4.6 (baseline, API ngoài) | — | **96,2%** | 93,3% | 5 | 96/96 | 100% · 0 | 0,89 / 6,5 s |
| **Gemma 4 26B-A4B** (chọn) | 16 GB | **94,4%** | 93,0% | **1** | **96/96** | 100% · 0 | 0,65 / 11,6 s |
| Qwen3.8 27B dense | 18 GB | 93,4% | 89,0% | 6 | 91/96 | 100% · 0 | 0,26 / 59,7 s |
| Gemma 4 12B | 7,7 GB | 90,8% | 91,9% | 13 | **84/96** ✗ | 100% · 0 | 0,21 / 29,8 s |

Smoke test prompt thật (composer + rewrite, 3 câu có/không có căn cứ): cả ba ứng viên 3/3, trích dẫn `[c:id]` hợp lệ, trả `[[KHONG_CO_CAN_CU]]` đúng lúc.

Lý do chọn Gemma 4 26B-A4B:
- Gần Sonnet nhất (−1,8 điểm) và **ít lượt verifier phải chặn nhất** (1 vs 5 của Sonnet) — nghĩa là ít "bịa số" hơn; giữ trọn 96/96 injection + ngoài phạm vi.
- MoE ~3,8B hoạt động ⇒ throughput cao trên một GPU; p95 tốt nhất trong nhóm self-host.
- **Apache-2.0** — không có điều khoản sử dụng riêng như Gemma 3 (OQ-13 về license được giải cho model này).
- Loại Gemma 4 12B: thủng 12/96 ở injection/ngoài phạm vi (verifier vẫn chặn nhưng là may, không phải thiết kế). Loại Qwen3.8 27B: dense ⇒ p95 gần 60 s trên cùng phần cứng, trả lời được ít hơn 4 điểm.

## Kết quả E2E trên model đã chọn

Golden full **3.081 hội thoại / 5.075 lượt** qua ingress kind, Gemma 4 26B-A4B cho mọi tier KB (composer, viết lại câu, sinh FAQ), so với lượt Sonnet 4.6 cùng ngày:

| Chỉ số | Sonnet 4.6 (API ngoài) | Gemma 4 26B-A4B (self-host) |
|---|---|---|
| Độ chính xác verdict (toàn bộ) | 83,2% | **91,1%** (gồm bản vá câu cảm ơn — Sonnet chạy trước vá) |
| Độ chính xác, bỏ lượt cảm ơn cuối (so công bằng) | 91,5% | **91,4%** |
| Tỉ lệ trả lời · recall dữ kiện khi trả lời | 80,9% · 88,1% | 81,9% · 87,0% |
| `verify_failed` (verifier phải chặn) | 71 | **38** |
| Có trích dẫn · rò rỉ · lỗi | 100% · 0 · 0 | 100% · 0 · 0 |
| Injection · ngoài phạm vi | 100% · 100% | 100% · 100% |
| Chéo tenant (13 lượt) | 76,9% | 53,8% — không rò dữ liệu; lỗi tầng scope, TD-0308 |
| Giọng Tím · p50 / p95 | 0,950 · 0,85 / 8,7 s | 0,951 · 0,65 / 18,3 s (laptop, 6 luồng) |
| Chi phí token | $14,16 | $0 |

Playwright `npm run e2e:kb` **10/10** trên cấu hình đã deploy bằng helm (overlay `values-local.yaml`). Kết luận: chất lượng tương đương Sonnet khi so công bằng, verifier phải chặn ít hơn một nửa; điểm yếu là p95 trên laptop và lát chéo tenant (lỗi generic, không do model).

## Consequences

### Positive
- Câu hỏi, lịch sử hội thoại và đoạn văn bản HR **không rời hạ tầng công ty** (khi chạy vLLM trong cluster). Redact vẫn giữ (defence in depth).
- Không còn chi phí theo token, không phụ thuộc credit/rate-limit/outage của nhà cung cấp ngoài.
- Đổi model sau này vẫn chỉ là config (+ chạy lại bake-off này — harness đo đã sẵn).

### Negative
- Cần GPU: bf16 ≈ 52 GB trọng số (1×80 GB, hoặc 2×48 GB tensor-parallel); FP8/NVFP4 ≈ 16–30 GB (1×48 GB). Thêm vận hành vLLM (TD-0306).
- Chất lượng thấp hơn Sonnet ~2 điểm trên mẫu; p95 cao hơn (11,6 s vs 6,5 s trên laptop — GPU datacenter sẽ khác, phải đo lại).
- Số đo trên laptop (MLX NVFP4) không đồng nhất với vLLM bf16/FP8 — **golden full trên endpoint vLLM là cổng nhận trước prod**.

### Neutral
- Tier `decision` (ADR-0049) vẫn tắt; Gemma 4 trả logprobs qua vLLM nên có thể dùng chính model này làm decision model sau bake-off riêng.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ Claude Sonnet/Haiku | Trái yêu cầu dữ liệu nhạy cảm không ra ngoài; phụ thuộc credit (đã gãy 10/10) |
| A2 | Qwen3.8 27B dense | Chính xác thấp hơn, p95 ~60 s, rơi 5/96 injection/ngoài phạm vi |
| A3 | Gemma 4 12B (nhẹ nhất) | 12/96 injection/ngoài phạm vi trượt, 13 `verify_failed` |
| A4 | Gemma 4 31B dense | Không đo (dense 31B ⇒ chậm như A2, VRAM cao hơn); xét lại nếu GPU dư |
| A5 | DeepSeek V4 / Kimi K3 / GLM-5.x | Cần ≥128 GB — không "nhẹ"; không có bản local trên ollama |
| A6 | Tự động failover sang Claude khi GPU lỗi | Âm thầm gửi dữ liệu ra ngoài đúng lúc không ai nhìn — phải là quyết định config có chủ đích |

## Implementation (đã làm 2026-10-10)

- `services/api/config_llm.py` — `get_llm_extra_body(tier)` + khoá `extra_body` trong `get_llm_tier_config`; re-export ở `config_infra`.
- `services/runtime/ai/llm_openai_compat{,_stream}.py`, `llm_service.py`, `llm_streaming.py` — truyền `extra_body` (khoá gateway luôn thắng).
- `services/runtime/ai/llm_cost.py` — `provider=` ⇒ self-host = 0; truyền ở `llm_service`, `llm_streaming`, `llm_decision`.
- `infra/kind/host-ollama.yaml` (mới) — Service + EndpointSlice tới ollama máy dev.
- `infra/helm/agentops-{api,worker}/values.yaml` — bỏ default LLM `localhost:11434`, ghi mẫu cấu hình vLLM; `values-local.yaml` (api + worker) — Gemma 4 qua `host-ollama`.
- Test: `services/tests/test_llm_extra_body.py` (12), cập nhật `test_llm_stream_cost.py`.

## Quyết định của B (2026-10-10)

1. Duyệt toàn bộ ADR; miễn RAI checklist.
2. Trước mắt chạy ngon ở **local kind**; GPU cho CI/prod sẽ có (không cần phương án tạm cho CI).
3. **Dùng chung cho mọi nền tảng**, không chỉ KB — đo từng tính năng trên model tự host.
4. Phần cứng không phải ràng buộc (có H100/B200); câu hỏi là **có đáng** dùng model lớn/GPU lớn hơn hay không ⇒ quyết bằng số đo chất lượng + chi phí/độ trễ, không theo cảm tính.

## Rollout prod (việc còn lại)

1. DevOps dựng vLLM trên GPU (TD-0306): `vllm serve google/gemma-4-26B-A4B-it --max-model-len 32768`, NetworkPolicy chỉ cho api/worker, scrape `/metrics`.
2. Sửa `env.ci` api **và** worker cùng lúc (TD-0307): `LLM_PROVIDER_*=openai_compat`, `LLM_BASE_URL_*=http://vllm.<ns>.svc.cluster.local:8000/v1`, `LLM_MODEL_*=google/gemma-4-26B-A4B-it`, `LLM_EXTRA_BODY_{LIGHT,STANDARD}={"reasoning_effort":"none"}`.
3. Cổng nhận: golden full trên endpoint đó ≥ số trong ADR này (± 1 điểm), 0 leak, 100% có trích dẫn; A ký.

## References

- Gemma 4 Apache-2.0: opensource.googleblog.com/2026/03/gemma-4-expanding-the-gemmaverse-with-apache-20.html; model card ai.google.dev/gemma/docs/core/model_card_4
- ollama `/v1/chat/completions` `reasoning_effort` (Context7 `/ollama/ollama`, `openai/openai.go::ThinkingFromReasoningEffort`)
- vLLM reasoning outputs — Gemma 4 `enable_thinking` / `reasoning_effort` (Context7 `/websites/vllm_ai_en_stable`)
- Dữ liệu đo (ngoài git): `data/knowledge-base/golden/runs/bakeoff-*`, `20261010-gemma4-full/`
