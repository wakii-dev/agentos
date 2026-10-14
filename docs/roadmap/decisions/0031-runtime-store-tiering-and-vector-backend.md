# ADR-0031: Runtime Store Tiering + Vector Backend (Qdrant over Milvus)

## Status
**Accepted** — 2026-05-31
**Supersedes**: the Migration Path section of [ADR-0021](0021-vector-store-pgvector-vs-qdrant.md) (extends it from "Phase 4 someday" into a concrete, code-first abstraction now).

## Context
Wave B shipped the knowledge layer (RAG) and 4 agent-memory types. All vector
search and hot key-value reads currently run **directly on the primary OLTP
PostgreSQL**:

- Knowledge retrieval: pgvector inline SQL (`<=>`) — `services/runtime/knowledge/retrieve.py:130-174`
- Semantic-memory recall: **Python brute-force** cosine over fetched rows — `services/runtime/memory/typed_store.py:212-247`
- Short-term memory: a Postgres table — `services/runtime/memory/store.py:70`

This violates the separation of **system-of-record** (persistent, transactional)
from **serving tier** (low-latency runtime reads). At enterprise scale the
primary DB overloads: HNSW index build is RAM-heavy, vector scans contend for
CPU/IO with transactional traffic, and the workload cannot scale horizontally.

ADR-0021 chose pgvector and *documented* a migration path ("abstract retrieval
behind an interface, swap to Qdrant without changing callers") — but **that
interface was never built**. Today the SQL is inline and callers receive a raw
`psycopg` connection, so separating the tier means a rewrite, not a config swap.

## Decision

### 1. Two-tier store architecture
- **PostgreSQL = system-of-record only**: runs, audit, metadata, and the durable
  copy of memory + knowledge chunks (source text + persisted vectors). It is the
  write path and source of truth. It does **not** serve vector-scan hot-path
  reads by default.
- **Serving tier (low-latency reads, independently scalable)**:
  - Vector search (knowledge + semantic memory) behind a **`VectorBackend`**
    interface.
  - Hot KV / short-term memory on **Redis** (already deployed for rate-limiting).

### 2. Vector backend: **Qdrant** (target), pgvector-on-dedicated-instance first
Behind the `VectorBackend` interface:
- **Nhịp 1 (now, code-only / cache)**: `PgVectorBackend` + `InMemoryBackend`
  (test) implementations; pgvector runs on a **dedicated Postgres instance**
  separated from OLTP. Short-term memory moves to Redis (write-through to
  Postgres for durability).
- **Nhịp 2 (gated by metrics)**: `QdrantBackend` implementation, dual-write
  migration, config cutover (`AGENTOPS_VECTOR_BACKEND`).

### 3. Qdrant chosen over Milvus
Evaluated for our context: **few large tenants** (FPTShop, Long Châu) with hard
isolation, **local k8s via Helm**, goal of avoiding premature operational
complexity, vector tier behind an interface (so reversible).

| Criterion | Qdrant | Milvus |
|-----------|--------|--------|
| Architecture / new ops | Single Rust binary, one service | Distributed: etcd + object store + message queue (3–5 components) |
| Multi-tenancy | Payload index `is_tenant=true` on `group_id` (co-locates per tenant) — fits "few large tenants" | 4 strategies: database (≤64, RBAC) / collection (≤65k, RBAC) / partition (≤1024) / partition-key (millions, **no RBAC, rigid schema**) |
| Very-large scale | ~billions of vectors, sharding | Purpose-built billions-of-vectors / millions-of-tenants, GPU indexing |
| Fit for FPT Retail shape | Few large tenants, lean ops | Over-engineered ops for a handful of tenants |

**Qdrant** wins for our scale/ops profile. **Milvus rejected** because: (a) its
distributed mode pulls in etcd + a message queue as *new* operational surface
(MinIO is present, but etcd/queue are not), which is exactly the premature-infra
trap this work avoids; (b) its strength — millions of small tenants — does not
match our shape, and its million-tenant tier loses RBAC + schema flexibility.

Verified via Context7: Qdrant runs on k8s/Helm (gRPC :6334) with payload-based
multitenancy (`is_tenant` keyword index on `group_id`), mapping directly to our
`tenant_id`. Milvus multitenancy strategies verified via Context7
(`/websites/milvus_io_v2_6_x`).

## Tradeoffs Accepted
- Qdrant is eventually consistent vs the serving tier; Postgres remains the
  durable source of truth, so the serving copy is rebuildable.
- We run an additional service (Qdrant) at Nhịp 2 — accepted only when metrics
  justify it (see Trigger).
- pgvector-on-dedicated-instance (Nhịp 1) still needs a pgvector-enabled image
  (tracked in spec §infra alongside the B1 pgvector image gap).

## Trigger for Nhịp 2 (metric-gated)
Deploy the dedicated vector store only when retrieval SLO / volume crosses a
threshold (e.g. p95 retrieval latency, vectors-per-tenant). Exact numbers are an
open question in the spec (Q3) pending enterprise SLO targets — Nhịp 2 is **not**
started before that.

## Reversibility
Because all vector ops go through `VectorBackend`, swapping pgvector → Qdrant →
(if scale shape ever changes) Milvus is an added implementation + config swap,
not a caller rewrite. No choice here is one-way.

## Consequences
- New interface `services/runtime/knowledge/vector_backend.py` (Protocol +
  `PgVectorBackend` / `InMemoryBackend`; `QdrantBackend` at Nhịp 2).
- `retrieve.py` and `typed_store.recall_semantic` refactored to call the backend
  (removes the Python brute-force path).
- Short-term memory gains a Redis read-through / write-through layer with
  Postgres fallback.
- New config: `AGENTOPS_VECTOR_BACKEND`, `AGENTOPS_STORE_TIERING_ENABLED`
  (kill-switch, fail-safe degrade).
- Per-backend latency/error metrics with bounded labels (backend/path/op — never
  tenant/agent/run), consistent with ADR-style R-10 observability.
- Tenant isolation preserved across every backend (pgvector WHERE/RLS, Qdrant
  `is_tenant` payload, Redis tenant key-prefix); tenant always from identity.

## References
- Spec: `docs/specs/runtime-store-tiering.html`
- ADR-0021 (vector store pgvector vs Qdrant), ADR-0023 (agent memory), ADR-0019 (multi-tenant)
- Context7: `/websites/qdrant_tech` (multitenancy), `/websites/milvus_io_v2_6_x` (multitenancy strategies)
