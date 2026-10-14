# ADR-0017: BMAD Operating Model Adoption

## Status

Accepted

## Date

2026-05-23

## Context

CASAN §4.5 and §12.6 define the BMAD (Builder–Maker–Approver–Driver) operating model for AI-augmented teams. AgentOps needs a formal adoption of this model to maximize AI leverage while maintaining human oversight, particularly for L3+ delegation levels where autonomous AI execution requires governance gates.

## Decision

1. Adopt BMAD roles: B (human architect), M (AI maker), A (human approver), D (AgentOps operator).
2. AI-first for 5 processes: sprint planning, code review, documentation, incident postmortem, ADR drafting — each with mandatory human checkpoint.
3. KPI: ≥60% of tasks where AI is first-pass executor, measured via `scripts/measure-bmad-kpi.py` (git log heuristics over 30-day rolling window).
4. L3+ changes require A (Approver) to complete Responsible AI Checklist before merge.
5. D (Driver) verifies deploy readiness via `casan-assess.py --floor 3.5` + RAI checklist.
6. Steering file at `.kiro/steering/bmad.md` for daily workflow integration.

## Consequences

- Clear role separation prevents AI from making unchecked architecture decisions.
- Measurable KPI drives AI adoption while maintaining quality gates.
- Integration with existing DelegationLevel enforcement provides automated guardrails.
- Charter requires sign-off from CAIXO + Engineering Manager (`[PENDING]`).
- KPI measurement is heuristic-based; may undercount AI assistance that doesn't leave commit-level traces.
