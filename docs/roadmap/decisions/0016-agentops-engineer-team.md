# ADR-0016: AgentOps Engineer Team Formalization

## Status

Accepted

## Date

2026-05-23

## Context

CASAN requires dedicated AgentOps Engineers to own production reliability, observability, cost tracking, incident response, and chaos engineering for the AI agent platform. Without this role, operational concerns are handled reactively by developers, leading to SLA breaches and uncontrolled AI spend.

## Decision

1. Team composition: 1 Senior (5+ yr) + 1 Mid (3–5 yr) = 2 FTE total.
2. 24/7 on-call rotation (week-on/week-off) with severity-based SLAs (P0: 5 min, P1: 15 min).
3. Cost tracking dashboard extending existing `casan-outcomes.json` with per-tenant, per-model, per-agent metrics.
4. Chaos engineering program: hypothesis-driven, lab-first, 5 initial experiment types.
5. Escalation path: AgentOps → Validator Lead → Engineering Manager → CAIXO.

## Consequences

- Production reliability becomes a dedicated function with clear SLAs.
- AI cost visibility enables budget control and anomaly detection.
- Chaos engineering proactively identifies failure modes before production incidents.
- Hiring is `[DEFERRED-HUMAN]` — artifacts ready, physical recruitment pending HR action.
- On-call rotation requires minimum 2 FTE to be sustainable (no single-person rotation).
