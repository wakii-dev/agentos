# ADR-0015: Validator Engineer Team Formalization

## Status

Accepted

## Date

2026-05-23

## Context

CASAN requires dedicated Validator Engineers to own golden dataset curation, adversarial testing, eval harness development, and LLM-as-judge methodology. Without this role, AI quality validation depends on ad-hoc developer effort, creating gaps in coverage and consistency.

## Decision

1. Define three-level career ladder: L1 (junior, 1–2 yr), L2 (mid, 3–5 yr), L3 (lead, 6+ yr).
2. Team composition: 1 L3 Lead + 2 L2 Mid = 3 FTE total.
3. Golden dataset standard: ≥300 cases per domain pack, 5 categories (positive, boundary, adversarial, regression, drift), 100% pass rate as deploy gate.
4. LLM-as-judge framework for scoring open-ended outputs with inter-rater agreement protocol.
5. Onboarding playbook: 90-day structured ramp with mentor pairing.

## Consequences

- Quality validation becomes a dedicated function with clear ownership.
- Golden datasets provide reproducible, auditable quality evidence for ISO 42001.
- LLM-as-judge enables evaluation of open-ended outputs without manual scoring at scale.
- Hiring is `[DEFERRED-HUMAN]` — artifacts ready, physical recruitment pending HR action.
- Cost: 3 FTE salary + LLM-as-judge API costs (~$30/domain/month).
