# ADR-0026: ISO 42001 Operational Maturity

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** AI Governance Board, Platform Engineering Lead
> **Context:** CASAN Phase 2 WS 2.8

## Context

Phase 1 (WS 1.3) established the ISO 42001 system readiness skeleton achieving 92.9% self-assessment score. Phase 2 requires operationalizing the 9 ISO 42001 clauses in daily operations with evidence collectors, internal audit programme, and continuous improvement loop.

## Decision

1. **Evidence collectors per clause** — 9 Python modules in `services/iso42001/operations/` that programmatically verify control implementation and emit structured evidence.
2. **Self-assessment tool** — Extended with `--phase=2` flag to score Phase 2 maturity including multi-tenant, knowledge layer, and service catalog controls.
3. **Internal audit programme** — 4 quarterly drill plans with standardized finding templates, 2 internal auditor training slots, and automated finding-to-ticket pipeline.
4. **Continuous improvement loop** — Closed-loop process: Finding → Ticket → Fix → Verify → Close → Re-audit.
5. **Management review cadence** — Quarterly with defined agenda, decision log, and action tracking.
6. **Surveillance audit prep** — 3 templates (evidence index, control test record, non-conformance log) ready for external auditor.

## Consequences

### Positive
- Automated evidence collection reduces audit preparation effort by ~70%
- Continuous scoring enables early detection of control degradation
- Structured improvement loop prevents findings from being forgotten
- Ready for external surveillance audit within 6 months

### Negative
- Maintenance overhead: clause modules must be updated when controls change
- Training investment: 2 auditors × 16h curriculum

### Risks
- Evidence collectors may give false confidence if not regularly validated against actual control effectiveness
- Mitigation: quarterly drill includes manual verification of automated scores

## Alternatives Considered

1. **Manual-only audit** — Rejected: doesn't scale, no continuous monitoring
2. **Third-party audit tool** — Rejected: no ISO 42001-specific tools mature enough; custom fits our architecture
3. **Defer to Phase 3** — Rejected: operational maturity is prerequisite for customer pilot confidence
