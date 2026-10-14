# ADR-0012: Six Data Standards and Lineage Tool Selection

## Status
Accepted

## Date
2026-05-23

## Context
CASAN mandates 6 data standards for all domain packs:
1. **Đúng** (Accuracy) — data matches source of truth
2. **Đủ** (Completeness) — no missing required fields/records
3. **Sạch** (Clean) — dedup, format validation, entity resolution
4. **Sống** (Freshness) — data updated within SLA window
5. **Thống nhất** (Consistency) — single source of truth per entity
6. **Dùng chung** (Shared) — cross-domain typed contracts

Additionally, CASAN requires data lineage tracking ("dòng lịch sử dữ liệu").

## Decision

### Data Standards Gate
- Created `scripts/check-6-data-standards.py` as CI-ready audit gate
- Each domain pack declares standards in `data_standards.yaml`
- Template at `services/domain/_template/data_standards.yaml`
- Declarative checks: source comparison, required fields, dedup, format validation, freshness SLA, contract existence
- Exit code 0/1 for CI integration
- Grafana panel in `casan-outcomes.json` shows pass/fail per standard

### Lineage Tool Selection (POC)
Evaluated three options:
- **OpenLineage** (selected for POC): Open standard, lightweight, integrates with Temporal activities via custom emitter
- **Marquez**: Full server, heavier infra footprint than needed for Phase 1
- **DataHub**: Enterprise-grade but overkill for current scale

**Decision**: Feature-flag OpenLineage integration behind `AGENTOPS_LINEAGE_ENABLED=0`. Phase 1 implements the gate + config; Phase 2 activates lineage emission from Temporal activities.

### Rationale
- OpenLineage is a spec, not a server — minimal infra overhead
- Supports "Sống" (freshness) and "Thống nhất" (consistency) standards via lineage graph
- Can upgrade to Marquez server in Phase 3 if visualization needed
- Feature flag allows safe rollout without impacting production

## Consequences
- All domain packs must have `data_standards.yaml` to pass the gate
- CI pipeline should run `check-6-data-standards.py` on PRs touching domain packs
- OpenLineage integration deferred to Phase 2 (flag off by default)
- Grafana dashboard shows real-time standard compliance
