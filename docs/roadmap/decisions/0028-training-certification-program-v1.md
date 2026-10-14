# ADR-0028: Training Certification Program v1

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** Engineering Manager, Training & Development Lead, VP Engineering
> **Context:** CASAN Phase 2 WS 2.7

## Context

AgentOps platform requires engineers with specialized skills in AI governance, prompt engineering, security, and responsible AI practices. Without formal certification, there is no consistent baseline for engineer competency, no measurable quality gate for production access, and no career development pathway for AI specialization.

Industry benchmarks show organizations with formal AI training programs have 60% fewer AI-related incidents and 40% faster time-to-production for new AI features.

## Decision

Establish a two-tier certification program through FPT Academy:

### Foundation Level (8–16h, self-paced)
- **Target:** All engineers working on AI-enabled projects (mandatory)
- **Modules:** AI tools usage, prompt engineering, ethics, DLP, prompt injection awareness, case studies
- **Cadence:** Monthly cohorts, 50 engineers each
- **Validity:** 12 months with annual recertification

### Professional Level (4–6 weeks, bootcamp)
- **Target:** Specialist roles (Validator Engineers, AgentOps Engineers, AI Builders)
- **Modules:** RAG, MLOps, governance, ISO 42001, agent design, eval harness, observability, cost optimization
- **Cadence:** Quarterly cohorts, 20 engineers each
- **Validity:** 24 months with biennial recertification

### Co-Certification Pathways
- Map internal modules to external vendor certifications (Microsoft AI-900/AI-102, AWS AI Practitioner, Anthropic)
- Reduce additional study time by 30% through curriculum alignment
- Company covers exam fees (first attempt 100%, second 50%)

## Alternatives Considered

1. **External-only certification (Microsoft/AWS):** Rejected — does not cover FPT-specific governance (CASAN, BMAD, policy engine), Vietnamese regulatory context, or internal platform specifics.
2. **Informal mentoring:** Rejected — not scalable, not measurable, no quality gate.
3. **Single-tier certification:** Rejected — Foundation alone is insufficient for specialist roles; Professional alone is too intensive for all engineers.

## Consequences

### Positive
- Consistent baseline competency across all AI engineers
- Measurable quality gate: only certified engineers access production AI systems
- Career development pathway attracts and retains talent
- Reduced AI incidents through security and ethics training
- Co-certification provides external market validation

### Negative
- Significant time investment (8–16h Foundation, 4–6 weeks Professional)
- Annual cost ~₫1.5B for instructor time, infrastructure, materials
- Instructor capacity constraint in early cohorts (2 qualified leads)
- Risk of certification becoming checkbox exercise without continuous reinforcement

### Mitigations
- Practical, project-based assessment (not just MCQ) ensures real competency
- Recertification requirement prevents skill decay
- Post-cohort retrospectives drive continuous curriculum improvement
- Instructor pipeline: Professional graduates become future instructors

## Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Foundation certified (annual) | ≥ 300 | FPT Academy records |
| Professional certified (annual) | ≥ 60 | FPT Academy records |
| Pass rate | ≥ 80% | Per-cohort tracking |
| NPS | ≥ 40 | Post-cohort survey |
| AI incident reduction | ≥ 30% YoY | Incident tracking system |
| Time-to-production for new AI features | ≥ 20% improvement | Sprint velocity data |
