# ADR-0024: Multi-Agent Patterns

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** AIX Chief Architect, Engineering Lead
> **Context:** CASAN Phase 2 WS 2.6

## Context

Single-agent execution has limitations for complex tasks requiring multiple perspectives, iterative refinement, or high-stakes decisions. CASAN Level 4+ requires multi-agent orchestration patterns with cost optimization.

## Decision

Implement two multi-agent patterns with cost-optimized model routing:

### Pattern 1: Planner/Executor/Critic (PEC)

- **Planner** (sonnet): Decomposes task into plan
- **Executor** (sonnet): Executes plan steps
- **Critic** (haiku): Reviews output quality
- **Loop**: If critic rejects → planner revises with feedback (max 2 cycles)
- **Use case**: Complex multi-step tasks (workflow generation, document analysis)

### Pattern 2: Debate

- **Debater Pro** (sonnet): Argues for a position
- **Debater Con** (sonnet): Argues against
- **Judge** (haiku): Decides based on arguments + confidence score
- **Use case**: High-uncertainty decisions (risk assessment, policy evaluation)

### Model Routing

- Default: critic/judge → haiku (cheap, fast); planner/executor/debater → sonnet
- Escalation: `risk_level=high` → all roles use opus
- Cost tracked per-call in audit log with model, tokens, latency

## Consequences

### Positive
- ≥10% accuracy improvement on complex tasks (eval validated)
- Cost increase ≤30% vs single-agent (haiku for review roles)
- Structured patterns reduce hallucination risk
- Audit trail shows multi-agent reasoning chain

### Negative
- Increased latency (2-3× for PEC with retry, 3× for debate)
- More complex debugging (multi-agent traces)
- Cost tracking overhead (minimal — in-memory ledger)

### Risks
- Infinite loop: mitigated by max_cycles=2 hard limit
- Cost explosion: mitigated by model routing (haiku for cheap roles) + per-run budget cap
- Critic always rejects: monitored via eval metrics; tune critic prompt if >50% rejection rate

## Alternatives Considered

1. **Single-agent with self-reflection**: Simpler but less effective (same model reviewing itself)
2. **Ensemble voting**: Multiple agents vote — higher cost, marginal accuracy gain
3. **Human-in-the-loop only**: Doesn't scale; defeats automation purpose

## Implementation

- `services/runtime/agents/patterns/planner_executor_critic.py`
- `services/runtime/agents/patterns/debate.py`
- `services/runtime/agents/patterns/model_router.py`
- Tests: `services/tests/test_multiagent_patterns.py`
