# ADR-0034: Cost Optimization Architecture

**Status**: Accepted
**Date**: 2026-05-23
**Deciders**: AgentOps Platform Team
**Context**: WS 3.5 — Cost Optimization Automation (CASAN Phase 3)

## Context

AgentOps multi-agent workflows incur significant LLM API costs. Phase 2 introduced basic model routing (role → model) and cost ledger tracking. Phase 3 requires:
- Adaptive routing based on task characteristics (not just role)
- Hard budget enforcement to prevent runaway costs
- Caching and batching to reduce redundant API calls
- Context compression to minimize token usage

Target: ≥40% cost reduction per workflow [DEFERRED-DATA — requires production traffic baseline].

## Decision

### 1. Adaptive Model Routing (Decision Matrix)

**Chosen**: 3-dimensional decision matrix `(task_complexity × risk_level × latency_budget) → model_tier`

**Alternatives considered**:
- ML-based router (reinforcement learning) — rejected: cold-start problem, needs production data first
- Simple role-based (Phase 2 approach) — insufficient: same role can have varying complexity

**Rationale**: Deterministic matrix is auditable, testable, and can be tuned without retraining. Upgrade path to ML-based once production data available.

### 2. Token Budget Enforcement (Cascade Model)

**Chosen**: 3-level cascade: agent < user < tenant. Hard limit blocks; soft limit warns.

**Alternatives considered**:
- Single-level (tenant only) — insufficient granularity for multi-agent scenarios
- Rate limiting only (requests/sec) — doesn't account for varying token usage per request

**Rationale**: Cascade allows fine-grained control. A single runaway agent can be capped without affecting other agents under the same user/tenant.

### 3. Prompt Caching (LRU + Content-Hash)

**Chosen**: In-memory LRU with SHA-256 content hash, per-tenant namespace, PII opt-out.

**Alternatives considered**:
- Redis-based distributed cache — deferred to [DEFERRED-INFRA] when multi-instance deployment needed
- Semantic similarity cache — too complex for Phase 3; exact-match sufficient for repetitive workflows

**Rationale**: In-memory LRU is zero-dependency, fast, and sufficient for single-process deployment. PII opt-out ensures compliance with data protection requirements.

### 4. Batch Processing

**Chosen**: Queue with threshold + interval flush, backpressure via max_queue_size.

**Alternatives considered**:
- Temporal workflow batching — over-engineered for this use case
- External queue (Redis/RabbitMQ) — deferred to [DEFERRED-INFRA]

**Rationale**: Simple in-process queue with configurable thresholds. Integrates with existing event_bus for lifecycle notifications.

### 5. Context Compression

**Chosen**: Sliding-window summarization with truncation fallback.

**Alternatives considered**:
- Always truncate — loses important context from older messages
- Always summarize via LLM — adds latency and cost (recursive cost problem)

**Rationale**: Hybrid approach: summarize older messages (cheap, one-time), keep recent messages verbatim. Fallback to truncation when summarization budget insufficient.

## Consequences

### Positive
- Deterministic routing is fully testable and auditable
- Budget enforcement prevents cost overruns at multiple granularity levels
- Caching reduces redundant API calls for repetitive workflows
- Compression reduces token count without losing critical context

### Negative
- Decision matrix requires manual tuning (no auto-learning yet)
- In-memory cache lost on restart (acceptable for Phase 3; Redis upgrade path exists)
- Batch processing adds latency for queued requests (only for urgency=low)

### Risks
- [DEFERRED-DATA] Real cost savings % unknown until production traffic
- [DEFERRED-INFRA] Distributed cache needed for multi-instance deployment
- Fine-tuned model availability affects routing effectiveness

## References

- Phase 2 model router: `services/runtime/agents/patterns/model_router.py`
- Phase 2 cost ledger: `services/runtime/migrations/multi_tenant.py`
- A/B router: `services/runtime/finetuning/ab_router.py`
- Grafana dashboard: `infra/grafana/dashboards/cost-optimization.json`
