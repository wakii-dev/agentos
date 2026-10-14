# ADR-0043: Adaptive Onboarding Architecture

**Status:** Accepted
**Date:** 2026-05-23
**Deciders:** AgentOps Engineering Team
**Context:** CASAN Phase 4, WS 4.5 — Adaptive AI for new domains

## Context

New customers onboarding to AgentOps need to:
1. Upload sample data from their domain
2. Get AI-assisted analysis of their data structure and PII
3. Receive suggestions for existing marketplace packs or custom pack generation
4. Have a domain pack skeleton auto-generated with workflows, redaction policies, and eval sets
5. Submit for human review before activation

This must integrate with existing Phase 2-3 infrastructure: Domain Pack SDK (ws-3.7), Redactor pipeline (ws-2.1), PEC pattern (ws-2.6), Cost optimization (ws-3.5), and Cross-domain DSL v2 (ws-4.4).

## Decision

### Architecture: Multi-step wizard with state machine

1. **State machine** (`review_gate.py`): `created → analyzing → suggested → draft → review_pending → approved | rejected`. Every transition is audit-logged. Rejected sessions can retry from `analyzing`.

2. **Data analyzer** (`data_analyzer.py`): Profiles CSV/JSON/Excel data using rule-based heuristics (dtype inference, PII detection via regex + column name patterns, FK candidate detection). No LLM call needed — fast, deterministic, cost-free.

3. **Pack suggester** (`pack_suggester.py`): Keyword + entity-hint scoring against known verticals. Returns top-K marketplace packs or "create new" recommendation. Uses simple scoring — no LLM needed for v1.

4. **Skeleton generator** (`skeleton_generator.py`): Uses PEC pattern (Phase 2 ws-2.6) with max 2 cycles. Generates `DomainPack` (Phase 3 ws-3.7 SDK) with templates, detectors, transformers, RBAC roles, and redactor config.

5. **Workflow draft generator** (`workflow_draft_generator.py`): Produces DSL v2 (Phase 4 ws-4.4) workflow from skeleton templates. Sequential step nodes with edges.

6. **Redaction suggester** (`redaction_suggester.py`): Maps PII candidates to redaction strategies. Reuses HR redactor patterns (Phase 2 ws-2.1) for HR-flavor packs.

7. **Eval set generator** (`eval_set_generator.py`): Generates synthetic input→output pairs for transform, detect, and validate test types.

### Cost optimization integration

- Data analysis: No LLM (rule-based) — zero cost
- Pack suggestion: No LLM (keyword scoring) — zero cost
- Skeleton generation: Designed for LLM integration via adaptive router (haiku for planning, sonnet for execution, opus on critic-failure escalation). V1 uses deterministic heuristics.
- Workflow generation: Deterministic from skeleton — zero cost

### Human-in-the-loop

Every onboarding session MUST pass through `review_pending` state before activation. Admin endpoints (`approve`/`reject`) are gated behind `platform.admin` role. Full audit trail preserved.

### Per-tenant scoping

Sessions are scoped by `tenant_id`. Review queue can be filtered by tenant. All data is tenant-isolated.

## Consequences

### Positive
- Zero-cost onboarding analysis (no LLM for v1 heuristics)
- Human review gate prevents bad packs from entering production
- Reuses existing SDK/redactor/PEC infrastructure
- Extensible: LLM integration points are clear for v2 enhancement

### Negative
- V1 heuristics are less accurate than LLM-based analysis
- In-memory session store requires DB migration for production persistence

### Risks
- [DEFERRED-INFRA] Production deployment needs DB-backed session store
- [DEFERRED-DATA] Accuracy metrics need real customer data to calibrate

## Alternatives Considered

1. **Full LLM pipeline for all steps**: Rejected — too expensive for initial analysis, unnecessary for structured data profiling.
2. **No human review gate**: Rejected — auto-generated packs could have security/compliance issues.
3. **Separate microservice**: Rejected — adds deployment complexity; FastAPI router is sufficient for v1.
