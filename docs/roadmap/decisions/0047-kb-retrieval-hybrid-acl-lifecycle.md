# ADR-0047 — KB retrieval: nâng cấp knowledge layer hiện có, hybrid vector + full-text, ACL + vòng đời văn bản

**Status:** Proposed
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro), theo yêu cầu KhoiPD@fpt.com
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** L2 (read-only retrieval; thay đổi schema có migration idempotent)
**Affected pillars / streams:** Pillar 04 (BE platform) — Harness component **Context** (`services/runtime/knowledge/`)
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-01…R-05, R-11; D-1…D-6) · sơ đồ `docs/architecture/kb-policy-chatbot-architecture.html`

---

## Context

Chatbot hỏi đáp quy trình/quy định FRT cần một knowledge base trả về đúng đoạn văn bản, đúng phiên bản đang hiệu lực, đúng quyền xem. Repo đã có knowledge layer (Wave B1): `services/runtime/knowledge/{ingest,retrieve,embedding,vector_backend,rls,citations,freshness,metrics}.py` + migration `services/runtime/migrations/knowledge_layer.py` (pgvector HNSW, RLS ENABLE, tenant fail-closed).

Gap đã đọc trong code ở `ci@d81bf451`:
- `ingest.py` nhận chuỗi text, cắt cứng 512 ký tự (`_chunk_text`) → citation không chỉ ra được "Điều/Khoản".
- `kb_document.version` luôn = 1, không có hiệu lực/thay thế/soft-delete; không có ACL dưới mức tenant.
- `retrieve.py::_cross_encoder_rerank` thực chất là heuristic overlap từ khoá, không phải cross-encoder.
- Không có full-text → câu hỏi theo mã văn bản/số điều ("QĐ-2026-015", "Điều 5") dễ trượt với vector thuần.
- `embedding.py` dùng `multilingual-e5-base` nhưng không thêm tiền tố `query: `/`passage: ` mà model card yêu cầu; `sentence-transformers` không có trong `services/requirements.txt`/Dockerfile.

## Decision

1. **MUST nâng cấp** `services/runtime/knowledge/` (canonical path của component Context), **không** tạo module KB thứ hai.
2. **Retrieval hybrid trong PostgreSQL:** vector (pgvector HNSW cosine) ∪ full-text (`tsvector` config `simple` + `unaccent`, GIN), gộp bằng **Reciprocal Rank Fusion** (k = 60). Khi có filter, bật `SET LOCAL hnsw.iterative_scan = relaxed_order` (pgvector ≥ 0.8.0). Bỏ heuristic "cross-encoder"; cross-encoder thật chỉ thêm khi đo thấy cần.
3. **Embedding:** giữ `multilingual-e5-base` (768) in-process; MUST thêm tiền tố `passage: ` khi ingest, `query: ` khi hỏi; pin `sentence-transformers==6.1.0`, model tải sẵn vào image (readOnlyRootFilesystem). Sau khi đổi tiền tố MUST chạy `reembed_all()`.
4. **Chunk theo cấu trúc** (Chương/Mục/Điều/Khoản, heading DOCX/MD) qua `onboarding/doc_parser.py`; mỗi chunk mang `section_path`, `page_from`; chia nhỏ theo token khi quá dài.
5. **Vòng đời:** `kb_document.status ∈ {processing, ready, failed, superseded, archived}`, `effective_from/to`, `supersedes_id`. Chỉ `ready` + đang hiệu lực được retrieve. Soft-delete, không hard delete.
6. **Quyền xem (ACL):** bảng `kb_document_audience(kind ∈ {all, group, role}, value)`; lọc trong **cùng câu SQL** với vector/FTS theo `Principal.groups/roles`. Văn bản không có dòng audience ⇒ không ai thấy (fail-closed).
6b. **Phạm vi áp dụng** (tenant/BU) là trục riêng — xem **ADR-0054**; retrieval lọc cả hai trục và trả kèm phạm vi áp dụng của mỗi kết quả. Nguồn/đồng bộ/tri thức sinh ra — xem **ADR-0055**.
7. Retrieval expose thành tool `knowledge.search` trong `ToolRegistry` (MCP descriptor, `risk_level=low`, L0) — chatbot và MCP dùng chung một hàm.
8. File gốc lưu MinIO với object key gắn tenant, MUST validate key theo tenant khi đọc (không lặp lỗi TD-0198).
9. **Postgres-first, read-heavy.** KB là tải **đọc nhiều — ghi ít** (ingest là batch thưa; truy vấn là mọi lượt chat), đúng hình dạng mà PostgreSQL mở rộng tốt nhất. Vì vậy KB **ở lại trong Postgres**: khi retrieval chạm trần, bậc mở rộng tiếp theo là **thêm read replica** (và tách truy vấn đọc sang replica), **không** phải thêm một store mới. **KHÔNG** đưa OpenSearch / ParadeDB / `pg_trgm` vào cho tới khi **golden set** đo được recall@5/nDCG@5 chứng minh hybrid hiện tại (vector ∪ FTS OR-semantics + RRF) không đủ — quyết định phải dựa trên số đo, không dựa trên cảm giác. Bằng chứng hậu thuẫn: OpenAI phục vụ 800 triệu người dùng ChatGPT bằng **một primary PostgreSQL duy nhất + ~50 read replica, không sharding**, và chính họ **chuyển các workload GHI-nhiều sang hệ khác** (Azure Cosmos DB) để dành Postgres cho phần quan hệ cần nhất quán mạnh — tức giới hạn thực tế của Postgres nằm ở phía **ghi**, không phải phía **đọc**, nên một KB đọc-nhiều còn rất nhiều dư địa trước khi cần hạ tầng mới (xem §References).

## Consequences

### Positive
- Câu hỏi theo mã văn bản/số điều tìm đúng nhờ FTS; câu hỏi diễn đạt tự do tìm đúng nhờ vector.
- Không bao giờ trích văn bản đã hết hiệu lực hoặc ngoài quyền xem; không lọt chunk vào prompt rồi mới lọc.
- Không thêm hạ tầng (Postgres-only, ADR-0021/0031 giữ nguyên).

### Negative
- Đổi tiền tố e5 làm vector cũ không còn so được → bắt buộc re-embed.
- Image API/worker to thêm (sentence-transformers + torch + model ~1 GB).
- Postgres không có từ điển tiếng Việt; `simple + unaccent` không tách từ ghép — chấp nhận, RRF bù bằng vector.

### Neutral
- RLS vẫn ENABLE chưa FORCE; bảo đảm chính vẫn là `WHERE tenant_id` + ACL trong SQL.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Viết module KB mới cho chatbot | Trùng lặp component Context, vi phạm DRY + canonical path (harness-first §1.3) |
| A2 | Elasticsearch/OpenSearch cho full-text | Thêm hạ tầng; infra rule Postgres-only; pgvector README khuyến nghị FTS + RRF |
| A3 | Qdrant làm vector store | Đã cân nhắc ở ADR-0021/0031; giữ pgvector, VectorBackend vẫn cho phép đổi sau |
| A4 | Lọc ACL sau ở Python | Chunk ngoài quyền có thể lọt vào prompt khi bug; fail-open |

## Implementation Tasks

### Backend (`services/runtime/`, `services/api/`)
- `services/runtime/migrations/knowledge_layer.py` — thêm cột `kb_document`/`kb_chunk`, bảng audience, GIN `tsv`, `CREATE EXTENSION IF NOT EXISTS unaccent` (spec T-1).
- `services/runtime/knowledge/embedding.py` — tiền tố query/passage (T-2).
- `services/runtime/knowledge/ingest.py` — nối `onboarding/doc_parser.py`, chunk cấu trúc, supersede (T-3).
- `services/runtime/knowledge/vector_backend.py`, `retrieve.py` — hybrid + RRF + ACL + iterative scan; bỏ `_cross_encoder_rerank` (T-4).
- `services/runtime/tools/registry.py` — đăng ký `knowledge.search` (T-4).

### Infra
- `infra/postgres/pgvector.Dockerfile` — bump `PGVECTOR_VERSION` v0.8.2 → v0.8.7.
- `services/requirements.txt`, `infra/docker/{api,worker}.Dockerfile` — `sentence-transformers==6.1.0` + model tải sẵn.

### Tests
- PG thật: lifecycle (superseded/hết hiệu lực không retrieve), ACL 2 group + 1 tenant khác, FTS theo mã văn bản, migration chạy 2 lần.
- `ai/eval/run_retrieval_eval.py` trên golden FRT synthetic (recall@5, nDCG@5).

## References

- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0021 (pgvector vs Qdrant), ADR-0031 (store tiering), ADR-0022 (MCP tool protocol), ADR-0048, ADR-0050
- External: pgvector README (hybrid search, iterative index scans) — Context7 `/pgvector/pgvector`; model card `intfloat/multilingual-e5-base` (FAQ tiền tố query/passage)
- External (Decision §9): OpenAI — "Scaling PostgreSQL to power 800 million ChatGPT users", https://openai.com/index/scaling-postgresql/ (một primary + ~50 read replica, không sharding; workload ghi-nhiều được chuyển sang hệ sharded khác)
