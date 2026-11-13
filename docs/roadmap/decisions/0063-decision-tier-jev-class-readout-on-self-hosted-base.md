# ADR-0063 — Tier `decision` (Jev-class): BUILD readout logprob trên base tự host đã có (Gemma 4 E4B/26B-A4B qua vLLM); EVAL Quyet-1.0 / H2O-Lightning-4B trên golden tiếng Việt; AVOID Jev API

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified HF/PyPI/BenchmarkHeaven 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký (tier này ở L2; A vẫn ký khi bật T1 cho bề mặt end-user). Miễn RAI phải ghi trong một ADR riêng (rules §11).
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

## Cập nhật quyết định (B, 2026-10-14 — vòng 3)

1. **Không dùng Jev API** — giữ nguyên Decision §4 (API đóng, dữ liệu rời công ty, trái ADR-0057). Jev chỉ là mốc tham chiếu trong báo cáo eval.
2. **Nhãn trình cho readout MUST là ký hiệu 1 token (A/B/C…), không phải nhãn thô** (**B-P0-3**). Sự thật đã verify: `services/runtime/ai/llm_decision.py:237-266` (`label_probabilities`) bỏ phiếu cho **mọi nhãn bắt đầu bằng token top-k** (`llm_decision.py:261` dùng `_norm(label).startswith(token)`) ⇒ mọi nhãn `workflow:*` chia chung token đầu "workflow" ⇒ cùng xác suất ⇒ `DecisionProtocolError` hoặc thắng ngẫu nhiên, đúng chỗ cần T1 nhất. Luật:
   - `decide()` trình ứng viên bằng **ký hiệu 1 token**, map ngược về nhãn thật **trong code** (không để model phát âm nhãn).
   - **Assert lúc khởi động**: mỗi ký hiệu là **đúng 1 token** trong tokenizer đang được serve (gọi `/tokenize` của vLLM); không thoả ⇒ **fail-loud**, không chạy T1.
   - Bake-off MUST báo **position bias** (gold ở slot A vs slot C); lệch > 2 điểm ⇒ **trung bình 2 hoán vị vòng**.
   - Test **đỏ-khi-gỡ**: hai nhãn cùng prefix (`workflow:a`, `workflow:b`) phải nhận **xác suất khác nhau**.
3. **Hiệu chỉnh (calibration) đúng cách** (board review §8 dòng 12): fit nhiệt độ **T trên raw mass** (logprob gốc), **không** trên xác suất đã renormalise; áp **một T1 cho toàn bộ golden** (không fit riêng từng subset); **gate ECE chạy trên held-out kèm khoảng tin cậy (CI)**, không trên subset `margin < 0,02` của chính golden.
4. **Tier `decision` là "CI/vLLM only" tới khi verify được** (board review §8 dòng 13): `top_logprobs` của **ollama chưa verify** ⇒ bước golden-2 chạy local trên kind **không được** phụ thuộc T1; T1 chỉ bật ở CI/endpoint vLLM.
5. **GPU 80 GB: CÓ** (B, vòng 3) ⇒ cánh **Quyet-1.0-Large bf16** khả thi, không cần tự lượng tử FP8 chỉ để chạy bake-off. **Nhưng endpoint vLLM trên GPU đó CHƯA có** (OQ còn mở) ⇒ **tới khi có: T1 OFF, Cổng ý định chạy `clarify-only`** (T0 kNN + hỏi lại có lựa chọn, không đoán — ADR-0064), không dùng ngưỡng xác suất.
6. **Gate cứng trước khi bật T1 cho bề mặt thật**: `wrong_route = 0` **và** `rbac_leak = 0` trên held-out, **cộng** ECE đạt ngưỡng kèm CI. Bake-off tiếng Việt không đạt ⇒ **giữ clarify-only** (không hạ ngưỡng để cho qua).

**OQ còn mở:** endpoint vLLM GPU cho bake-off decision tier.

## Cập nhật (B, 2026-10-25 — ADR-0094)

Có hiệu lực theo **ADR-0094** (Accepted, KhoiPD 2026-10-25): phân loại intent dùng model quyết định chuyên dụng / nhỏ; LLM tổng quát chỉ được làm tie-break.
- **Decision §2 thu hẹp cho router intent.** Gemma 4 26B-A4B (cùng model với tier `light`/`standard`) chỉ là **baseline** của bake-off, **không bao giờ** được chọn làm router intent.
  - Ứng viên router: E4B (cỡ guard), lớp Jev, hoặc bộ phân loại fine-tune.
  - Tier `decision` vẫn dùng readout logprob ở trên cho evidence gate / guard.
- **Bật Stage B có 2 lớp.** Cần cả `LLM_DECISION_ENABLED` **và** khoá tenant `intent.decision_enabled` mới (admin UI + audit, mặc định tắt).
- **Chọn model bằng một cổng duy nhất.** Cổng chọn ở `services/runtime/ai/eval/intent_bakeoff.py`, gồm 4 điều kiện của spec capability-registry-orchestrator §Chọn model.
  - Exit ≠ 0 khi không ứng viên nào qua.
  - Kết quả + nhiệt độ calibrate ghi vào ADR này sau lần chạy trên kind/H100. **Chưa chạy** (T-20 offline harness xong 2026-10-25).

## Consequences

### Positive
- Không thêm model, không gửi dữ liệu ra ngoài; chi phí ≈ 0 (self-host); readout tái dùng cho T1, guard, evidence gate, model routing.
- Đánh giá có số (accuracy/ECE) trước khi tin; nếu Quyet thắng rõ ở tiếng Việt thì nâng cấp là đổi config tier.

### Negative
- Phải tự viết và duy trì readout + hiệu chỉnh (fit trên raw mass) + assert tokenizer; phải xây golden tiếng Việt (công sức nghiệp vụ).
- **GPU 80 GB đã có** nên Quyet-1.0-Large bf16 chạy được, nhưng là bản merge LoRA ⇒ bản sao model thứ hai cạnh Gemma 4 nếu chọn; **chưa có endpoint vLLM** ⇒ giai đoạn đầu Cổng ý định chạy `clarify-only`, chất lượng route phụ thuộc T0 kNN.
- Nhãn 1 token thêm một lớp map ngược trong code (và một assert khởi động có thể làm fail-loud lúc deploy nếu tokenizer đổi).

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
- `services/runtime/ai/llm_decision.py` (hiện có; `label_probabilities` ở dòng 237-266) — tổng quát `DecisionRequest`/`DecisionResult` (Choice/Score/Noul); **ký hiệu 1 token A/B/C + map ngược trong code + assert tokenizer lúc khởi động** (B-P0-3); hiệu chỉnh nhiệt độ **fit trên raw mass**, tham số trong Settings; audit `ai_invocations model_tier=decision` (deployment mới: `worker_invocations`, ADR-0058).
- `services/runtime/ai/intent/router.py` (mới) — nối S3 (top-k → Choice), Noul "hỏi/làm", Score đủ tham số; **cờ `T1_ENABLED` mặc định OFF ⇒ `clarify-only`** khi chưa có endpoint vLLM (ADR-0064).
- `services/api/config_llm.py` (hiện có) — tier `decision` trỏ **vLLM** (không ollama: TD-0310, `top_logprobs` ollama `unverified`), `LLM_EXTRA_BODY_DECISION` bật logprobs.

### Eval
- `services/runtime/ai/eval/intent_bakeoff.py` (mới, khuôn `services/runtime/ai/eval/kb_bakeoff.py` hiện có): golden ý định VN + held-out; báo cáo accuracy/**ECE kèm CI**/position-bias/latency/cost per cánh; **runner exit ≠ 0** khi dưới ngưỡng hoặc `wrong_route > 0` / `rbac_leak > 0`.

### Infra
- `infra/helm/vllm` (hiện có) — profile cho cánh EVAL: Quyet-Medium (16 GB), H2O-Lightning-4B (10 GB), **Quyet-Large bf16 trên GPU 80 GB** (không cần FP8 vì GPU đã có).

### Tests
- Đỏ-khi-gỡ: 2 nhãn cùng prefix ⇒ xác suất khác nhau; ký hiệu không phải 1 token ⇒ fail-loud lúc khởi động; T1 OFF ⇒ router trả `clarify`, không đoán.

## References

- Báo cáo nghiên cứu lane D (2026-10-14): BenchmarkHeaven JevBench v1.7.46; HF cards decisio / Mapika/decider-12b / chinhnc/Quyet-1.0-* / h2oai/h2o-lightning-4b; Gemma 4 terms (Apache-2.0); vLLM 0.31.0 structured outputs & pooling docs; docs.typesafe.ai (Choice/Score/Noul).
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 11, 12, 13 · B-P0-3
- ADR-0049, 0057, **0064** (Cổng ý định), **0094** (intent bằng model quyết định chuyên dụng) · spec R-14, OQ-12 · kiến trúc §7.
