# ADR-0025: AI Builder Copilot v3 — Architecture

**Status:** Accepted  
**Date:** 2026-05-23  
**Deciders:** AgentOps Engineering  
**Context:** WS 2.3 CASAN Phase 2

## Context

The Builder v2 copilot provides single-turn NL→workflow generation. Users need:
- Multi-turn refinement (feedback → revise cycle)
- Knowledge-grounded suggestions (RAG citations)
- BMAD-strict quality (Planner/Executor/Critic pattern)
- Pre-save validation, synthetic test runs, schedule suggestions

## Decision

### 1. Multi-turn via Agent Memory (WS 2.5)

Conversation state persisted in `agent_memory` table:
- `kind=short_term`, `key=builder_session.<session_id>`
- TTL 1 hour (builder sessions are ephemeral)
- Per-tenant isolation via `tenant_id` column
- Max 20 messages retained per session (sliding window)

### 2. Knowledge Grounding via RAG (WS 2.4)

Every AI suggestion queries the knowledge layer:
- Vector search (top-k=20) → cross-encoder re-rank (top-n=3)
- Citations attached to every response
- Sources: workflow templates, domain docs, past successful runs

### 3. BMAD-strict via PEC Pattern (WS 2.6)

All draft generation routed through Planner/Executor/Critic:
- **Planner** (sonnet): generates workflow plan from NL + context
- **Executor** (sonnet): converts plan to DSL
- **Critic** (haiku, cheaper): validates structure + business rules
- Max 2 cycles; if critic rejects twice → return best-effort with warnings

### 4. Endpoint Design

| Endpoint | Purpose | PEC? |
|----------|---------|------|
| `POST /api/ai/draft-workflow-v3` | Multi-turn draft | Yes |
| `POST /api/ai/explain-step` | Step explanation | No (single LLM call) |
| `POST /api/ai/validate-dsl-pre-save` | Pre-save validation | No (deterministic + AI) |
| `POST /api/ai/test-run-synthetic` | Dry-run with synthetic data | No (deterministic) |
| `POST /api/ai/suggest-schedule` | Schedule + retry suggestion | No (single LLM call) |

### 5. Backwards Compatibility

- Builder v2 (`/api/ai/draft-workflow`) unchanged
- New v3 endpoints coexist; FE routes to v3 via `Builder.v3.tsx`
- `CopilotPanel.tsx` (v2) remains for existing users
- `CopilotPanelV3.tsx` adds multi-turn chat UI

### 6. Stub Mode for Dev/Test

When LLM API unavailable:
- `services/runtime/ai/llm_stub.py` provides deterministic responses
- Tests use stubs by default (no external API dependency)
- Production swaps to real LLM via `LLMService`

## Consequences

- Multi-turn state adds memory table writes (1-2ms overhead per turn)
- PEC pattern adds ~2x latency vs single-call (acceptable for builder UX)
- Citations require knowledge layer to be seeded (graceful degradation: empty list)
- Stub mode means synthetic benchmarks are deterministic (real-user research deferred)

## Alternatives Considered

1. **Stateless multi-turn (pass full history in request)**: Rejected — history grows unbounded, token cost increases per turn
2. **Redis for session state**: Rejected — agent_memory already exists with TTL + tenant isolation
3. **Skip PEC for v3**: Rejected — BMAD charter requires structured quality gate on AI outputs
