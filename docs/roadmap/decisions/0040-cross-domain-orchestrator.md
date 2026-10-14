# ADR-0040: Cross-domain Orchestrator Architecture

**Status:** Accepted
**Date:** 2026-05-23
**Work Stream:** WS 4.4 (CASAN Phase 4)
**Deciders:** AgentOps Engineering

## Context

AgentOps workflows have been single-domain: each workflow operates within one business domain (tax, bank, HR, etc.). Real enterprise operations require cross-domain orchestration — e.g., "Đối soát tổng quan FPTShop" needs tax reconciliation + bank reconciliation + revenue aggregation running in parallel, then aggregating results.

Phase 3 delivered the Domain Pack SDK (ws-3.7) and NIST vertical profiles (ws-3.8). Phase 4 extends these with cross-domain capabilities.

## Decision

### 1. DSL v2 Extension (backwards-compatible)

Extend workflow DSL with:
- `version: 2` field (v1 workflows still parse)
- `domains: [{id, version, inputs, outputs}]` array declaring domain dependencies
- `cross_domain_aggregate` step type that merges outputs from multiple domain steps
- `entity_hints` on nodes for cross-domain identity resolution

### 2. Inter-domain Data Contracts

Typed Pydantic models (`TaxRecord`, `BankTransaction`, `RevenueLine`, `EntityRef`, `CrossDomainResult`) with versioning. Domains produce/consume these contracts for type-safe data exchange.

### 3. Dependency Resolution

Topological sort with deadlock detection. Steps declare `depends_on` relationships; resolver groups independent steps for parallel execution and detects cycles.

### 4. Cross-domain RBAC (Additive)

Composes per-domain roles into `effective_roles_required` set. Does NOT bypass single-domain RBAC — additive layer that ensures users hold roles for ALL domains in a workflow. Integrates with Phase 3 `vertical_profile_gate`.

### 5. Entity Resolution

Deterministic (exact ID match) + fuzzy fallback (SequenceMatcher). Per-tenant scoped. Resolves customer/merchant/employee IDs across domain boundaries.

### 6. Audit Trail Aggregation

Joins per-domain audit events into unified cross-domain run trace. Per-tenant isolation. Plugs into existing `store.py` audit pattern.

## Alternatives Considered

1. **Microservice choreography (event-driven):** Too complex for current scale; orchestration is simpler and auditable.
2. **Single monolithic workflow engine:** Doesn't respect domain boundaries; violates domain pack isolation.
3. **External orchestrator (Temporal/Airflow):** Over-engineering; our DSL engine handles the complexity with less infra.

## Consequences

- Workflows can now span multiple domains with type-safe contracts
- RBAC is strictly additive — no security regression
- Entity resolution enables cross-domain analytics
- Backwards-compatible: existing v1 workflows unaffected
- Demo workflow "Đối soát tổng quan FPTShop" validates the architecture end-to-end
