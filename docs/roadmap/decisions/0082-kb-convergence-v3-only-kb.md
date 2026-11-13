# ADR-0082 — Hội tụ KB: **v3 là KB duy nhất**, KB v2 đóng băng rồi nghỉ; **card H100 #2 chạy nhiều tiến trình vLLM** (guard + reranker + embedding, chia `--gpu-memory-utilization`); **luật bake-off embedding** (giữ `multilingual-e5-base` trừ khi thua rõ)

**Status:** Proposed — B duyệt hướng qua `approve spec kb-v2-port` (2026-10-21, "OK các đề xuất"); ADR này codify hình dạng kỹ thuật
**Date:** 2026-10-21
**Decider:** KhoiPD@fpt.com (B — Builder)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge (rules §11)
**BMAD Delegation Level:** **L3** — đổi hệ trả lời chính sách cho toàn bộ nhân viên (một KB thay hai), đổi phần cứng phục vụ guard, và đặt luật chọn model embedding cho mọi truy vấn KB
**Affected pillars / streams:** Pillar 04 (`services/runtime/knowledge/*`, `services/runtime/ai/kb_*`, `services/runtime/etl_v2/`) · Pillar 05 (`infra/helm/vllm/values-{guard,reranker,embedding-*}.yaml`, `docs/devops-deployment/agentos-v3-environment.{md,html}`) · Pillar 06 (cutover, golden gate)
**Related plan(s):** spec `docs/specs/kb-v2-port.html` (R-5, R-6, R-7, R-31, R-32; OQ-1, OQ-2, OQ-3, OQ-5) · handoff `docs/_handoff/kb-v2-port.md` · diff `docs/_handoff/kb-v2-v3-diff-{code,data}.md`
**Related ADRs:** ADR-0057 (model tự host, golden gate) · ADR-0064 (Intent Gateway) · ADR-0069 (deployment mới + ETL từ v2) · ADR-0074…ADR-0081 (8 ADR KB port từ v2 0067, 0068, 0070–0075)
**Reuse strategy:** **ADOPT** chart `infra/helm/vllm` (một chart, mỗi vai trò một release) · vLLM pooling runner cho `/v1/rerank` + `/v1/embeddings` (Context7 `/vllm-project/vllm`, 2026-10-21) · ETL `services/runtime/etl_v2/` (ADR-0069) · **AVOID** chạy song song hai KB lâu dài; AVOID card GPU thứ ba cho hai model < 1 GB; AVOID đổi model embedding như đổi biến môi trường

---

## Context

- Hai KB đang sống: v2 (`frt-aix-bo` @ `a51e47ba`) có ~3 tuần việc KB sau lần tách v3 (OCR, lớp bảng, rerank, chuỗi duyệt, đồng nghĩa nhóm, golden mới), v3 có Intent Gateway, BFF, ACL một fragment. Hai bản sửa cùng triệu chứng theo hai cách (diff code §c.4). Giữ hai KB ⇒ mọi lỗi phải vá hai lần, và hai bộ golden trôi nhau.
- Rerank: v2 đo `bge-reranker-base` trên CPU p50 2.855 ms (trượt ngân sách 800 ms); `bge-reranker-v2-m3` trên CPU p50 ~36 s ⇒ phải lên GPU.
- GPU: 2 card H100 80 GB. Tài liệu môi trường (2026-10-21, sáng) ghi "mỗi card đúng 1 model"; card #2 chỉ chạy `google/gemma-4-E4B-it` (~16 GB bf16) ở `--gpu-memory-utilization 0.90` — phần lớn card để trống.
- Embedding: cả hai bên dùng `intfloat/multilingual-e5-base` (768 chiều, rev `d128750…`, in-process CPU). Vector v2 mang sang v3 được nguyên nếu model không đổi.

## Decision

1. **v3 là KB duy nhất.** Toàn bộ code + dữ liệu KB v2 port sang v3 (spec `kb-v2-port`, T-1…T-26). Code KB v2 **đóng băng** từ lúc duyệt spec: chỉ sửa lỗi, và mỗi bản sửa phải được mirror sang v3. Cutover sau cổng CI của v3: cửa sổ **read-only ngắn** trên KB v2 → ETL delta cuối (idempotent, `--retire-missing` chỉ soft-delete) → chuyển người dùng → **nghỉ KB v2 sau 14 ngày** (OQ-3). Nợ KB v2 (TD-0518…0588) nạp lại vào ledger v3.
2. **Card #2 = nhiều tiến trình vLLM** (thay luật "mỗi card đúng 1 model" cho card #2; card #1 không đổi). Mỗi model một Helm release / Service riêng của chart `infra/helm/vllm`, mỗi release đặt một **phần của cả card** qua `--gpu-memory-utilization`:

   | Release | Model | Phần card | Pha |
   |---|---|---|---|
   | `agentos-vllm-guard` | `google/gemma-4-E4B-it` | **0.45** (từ 0.90) | có sẵn |
   | `agentos-vllm-reranker` | `BAAI/bge-reranker-v2-m3` @ `953dc6f6…` | **0.08** | pha 1 — cài ngay |
   | `agentos-vllm-embedding-bge-m3` | `BAAI/bge-m3` @ `5617a9f6…` | **0.08** | pha 2 — bake-off |
   | `agentos-vllm-embedding-qwen3-0-6b` | `Qwen/Qwen3-Embedding-0.6B` @ `97b0c614…` | **0.08** | pha 2 — bake-off |
   | **Tổng** | | **0.69** (≤ 0.80) | sau bake-off giữ 1 hoặc 0 release embedding ⇒ 0.61 / 0.53 |

   Số là **ước tính**, đo lại khi deploy (log boot của vLLM). Phần còn lại ~0.31 là headroom cho CUDA context của từng tiến trình + phân mảnh.
3. **Ba điều kiện vận hành bắt buộc của card #2:**
   - **Chia sẻ GPU ở tầng Kubernetes.** Mỗi pod xin `nvidia.com/gpu: 1`; device plugin mặc định cấp nguyên card cho **một** pod ⇒ node của card #2 phải bật **chia sẻ của NVIDIA device plugin** (time-slicing hoặc MPS) đủ cho số release đang chạy. Cô lập bộ nhớ đến từ `--gpu-memory-utilization` của vLLM, **không** phải từ phần cứng (không MIG).
   - **Khởi động tuần tự.** vLLM đo bộ nhớ trống lúc boot để dựng KV cache; boot song song làm các tiến trình đo sai lẫn nhau. Thứ tự: guard → (Ready) → reranker → (Ready) → embedding. `helm install --wait` từng release.
   - **Chia compute khi tải.** Rerank/embedding tranh compute với guard (đường latency-critical). Cổng R-31: **guard p95 khi có tải rerank + embed đồng thời ≤ 1,1 × p95 khi chạy một mình**. Re-embed hàng loạt (`reembed.py`, backfill ingest) chạy **ngoài giờ cao điểm**; `--max-num-seqs` của embedding/reranker là núm hạ tải. Trượt cổng ⇒ hạ batch cap trước, rồi mới hỏi B về card #3.
4. **Rerank tự host** qua `/v1/rerank` của vLLM (adapter `vllm` của v2). Timeout ⇒ degrade về thứ tự RRF + `agentos_kb_rerank_degraded_total`; backend lạ ⇒ fail loud; **không** có nhà cung cấp ngoài. Golden đo rerank bật và tắt; cái tốt hơn là mặc định (ghi lại).
5. **Luật bake-off embedding (OQ-2).** Ứng viên: baseline `multilingual-e5-base` (768, **giữ in-process CPU**, không deploy lên card #2) vs `BAAI/bge-m3` vs `Qwen/Qwen3-Embedding-0.6B` (MRL, phát được 768). **Giữ e5-base trừ khi** một ứng viên thắng **strict KB golden** (`overall` và `excl_qa_sheet`, strict/lenient tách riêng) **và** recall@k của retrieval bench **vượt nhiễu run (±1 điểm)** — vì e5-base dùng lại vector v2, không cần migration cột. B chọn người thắng. Đổi chiều vector đi đường migration của spec §Design-3 (cột mới + re-embed toàn bộ + swap, giữ cột cũ một bản phát hành, không RENAME). Model embedding **không phải công tắc runtime**: UI quản trị chỉ hiển thị read-only. Qwen3-Embedding-4B/8B ngoài phạm vi (2560/4096 chiều vượt giới hạn HNSW 2.000 chiều của pgvector — từ trí nhớ, *unverified*; 8B không vừa ngân sách card #2).
6. **Đánh số ADR (OQ-5).** v2 ADR 0067–0075 trùng số với v3 ⇒ port thành v3 **0074–0081**; v2 ADR-0069 (nghỉ phép trực tiếp Inside) **không** port. 0072 (CASAN crosswalk) và 0073 (MCP action/tool-call) đã có chủ trên các nhánh khác.

## Consequences

### Positive
- Một KB, một bộ golden, một chỗ vá; nợ v2 KB khép về một ledger.
- Rerank thật trên GPU mà không mua thêm card: card #2 từ ~0.20 dùng thật lên ~0.69 phân bổ.
- Embedding lên GPU là **lựa chọn đo được** (bake-off qua golden), không phải mặc định; baseline giữ nguyên vector v2.

### Negative
- Guard không còn một mình trên card: rủi ro p95 khi tải đồng thời (giảm bằng cổng R-31 + batch cap + re-embed ngoài giờ).
- Không có cô lập bộ nhớ bằng phần cứng: một tiến trình cấu hình sai (`gpuMemoryUtilization` lớn) làm tiến trình khác không boot được — fail loud lúc boot, không âm thầm.
- Phải bật chia sẻ GPU của device plugin trên node card #2 — việc DevOps mới, mở lại câu hỏi "chia card #2" đã đóng trong tài liệu môi trường.
- Cửa sổ read-only của KB v2 lúc cutover là gián đoạn ngắn cho người sửa nội dung.

### Neutral
- Card #1 (`gemma-4-26B-A4B-it`, tier `light`/`standard`/`vision`/`decision`/`heavy`) không đổi; OCR dùng tier `vision` sẵn có, không thêm model.
- Kind local dùng cùng endpoint H100 của CI (R-31) — không có GPU trong kind.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|---|---|
| A1 | Giữ hai KB song song, đồng bộ dần | Mọi lỗi vá hai lần; hai bản sửa cùng triệu chứng đã lệch nhau (diff §c.4). |
| A2 | Reranker CPU (`bge-reranker-base`) trong image | Đo trên v2: p50 2.855 ms, trượt ngân sách 800 ms. |
| A3 | Card #3 cho reranker/embedding | Hai model < 1,2 GB không đáng một card 80 GB; mở lại chỉ khi cổng R-31 trượt sau khi hạ batch cap. |
| A4 | MIG trên card #2 | Cắt cứng card thành lát cố định, mất linh hoạt khi bake-off bật/tắt release; vLLM chia theo phần bộ nhớ đã đủ cho 3–4 tiến trình nhỏ. |
| A5 | Đổi embedding ngay sang bge-m3/Qwen3 | Không có số đo; đổi chiều ⇒ migration + re-embed toàn KB. Bake-off trước, giữ e5-base nếu không thắng rõ. |

## Implementation Tasks

| Task | Nội dung | Trạng thái |
|---|---|---|
| T-4 | `infra/helm/vllm/values-{reranker,embedding-bge-m3,embedding-qwen3-0-6b}.yaml`; guard 0.90 → 0.45; placeholder URL rerank/embedding trong `values-local.yaml` | ✅ render bằng `helm template` (chưa chạy trên GPU) |
| T-4b | `docs/devops-deployment/agentos-v3-environment.{md,html}` §5 / §8 + Sơ đồ 3 | ✅ |
| T-5 | ADR-0074…0081 (port) + ADR-0082 | ✅ (chờ A) |
| T-8 | Backend embedding `openai_compat`, adapter rerank, `reembed --check` / `--target` | ⬜ |
| T-19 | Bake-off embedding + rerank bật/tắt, đo bộ nhớ thật card #2, guard p95 solo vs tải | ⬜ |
| T-25 | Cutover (read-only window, ETL delta, nghỉ v2 sau 14 ngày) | ⬜ |

## Responsible AI Checklist

L3 ⇒ A hoàn tất `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001) trước merge MR `kb-v2-port`. Trọng tâm: không rò chéo tenant sau hội tụ (golden chéo tenant 8 ca, 0 rò); guard held-out R-7 vẫn đạt khi card #2 có tải; golden KB trên H100 qua ingress kind ≥ v2 ±1 điểm (ADR-0057).

## References

- Spec `docs/specs/kb-v2-port.html` (§Design 3–4, 9–10; R-5…R-7, R-31, R-32) · handoff `docs/_handoff/kb-v2-port.md`
- vLLM (Context7 `/vllm-project/vllm`, 2026-10-21): `--runner pooling`, `/v1/rerank` (Cohere-compatible), `/v1/embeddings`, `--revision`, `--gpu-memory-utilization`
- HF revision (API `huggingface.co/api/models/<id>/revision/main`, 2026-10-21): `bge-reranker-v2-m3` `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` · `bge-m3` `5617a9f61b028005a4858fdac845db406aefb181` · `Qwen3-Embedding-0.6B` `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` · `multilingual-e5-base` `d128750597153bb5987e10b1c3493a34e5a4502a` (khớp `infra/docker/api.Dockerfile`)
