# ADR-0021: Vector Store — pgvector vs Qdrant

## Status
**Accepted** — 2026-05-23

## Context
WS 2.4 Knowledge Layer requires vector similarity search for RAG retrieval.
Two candidates evaluated: pgvector (PostgreSQL extension) and Qdrant (dedicated vector DB).

## Evaluation Matrix

| Criterion | pgvector | Qdrant | Weight |
|-----------|----------|--------|--------|
| Ops complexity | ✅ Same Postgres cluster | ❌ New service to deploy/monitor | 30% |
| Per-tenant isolation | ✅ SQL WHERE tenant_id= | ⚠️ Requires collection-per-tenant or payload filter | 25% |
| Performance (10k chunks) | ✅ HNSW index, p95 < 50ms | ✅ HNSW, p95 < 20ms | 15% |
| Performance (1M+ chunks) | ⚠️ Degrades without partitioning | ✅ Purpose-built sharding | 10% |
| Transactional consistency | ✅ Same ACID transaction as metadata | ❌ Eventually consistent | 10% |
| Ecosystem maturity | ✅ PostgreSQL 16+ native | ✅ Mature, active development | 5% |
| Cost | ✅ No additional infra | ❌ Separate compute/memory | 5% |

**Weighted score**: pgvector 87/100, Qdrant 68/100.

## Decision
**Choose pgvector.** We already run PostgreSQL for all runtime state. Adding pgvector:
- Zero new infrastructure (extension on existing cluster)
- Per-tenant isolation via standard SQL WHERE clause (consistent with ws-2.2 pattern)
- ACID guarantees: chunk insert + metadata update in single transaction
- Sufficient for our scale (< 100k chunks per tenant in Phase 2)

## Tradeoffs Accepted
- At >1M chunks per tenant, may need table partitioning or migration to dedicated vector DB
- pgvector HNSW recall slightly lower than Qdrant at extreme scale (99.5% vs 99.9%)
- No built-in quantization (can add later with halfvec type in pgvector 0.7+)

## Migration Path
If scale exceeds pgvector capacity (Phase 4+):
1. Abstract retrieval behind `services/runtime/knowledge/retrieve.py` interface
2. Swap implementation to Qdrant client without changing callers
3. Dual-write during migration period

## Consequences
- Add `pgvector` to PostgreSQL extensions (Helm chart / init SQL)
- Tests use in-memory cosine similarity fallback when pgvector unavailable
- Mark pgvector-dependent tests with `@pytest.mark.requires_pgvector`
