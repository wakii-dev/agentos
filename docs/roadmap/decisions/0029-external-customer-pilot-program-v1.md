# ADR-0029: External Customer Pilot Program v1

> **Status:** Accepted
> **Date:** 2026-05-23
> **Deciders:** VP Sales, VP Engineering, Product Lead
> **Context:** CASAN Phase 2 WS 2.9

## Context

AgentOps platform has been validated internally (Customer Zero: FPT Retail tax reconciliation). To prove commercial viability and build a reference pipeline, we need a structured approach to engaging external customers. The pilot program must balance speed-to-value with governance rigor, and align pricing with customer outcomes.

## Decision

Establish a structured external customer pilot program with the following components:

### Engagement Flow
1. **Customer selection** — criteria-based qualification (revenue, IT maturity, pain point, budget)
2. **CASAN diagnostic** — 40-question assessment across 8 axes; produces maturity score and gap analysis
3. **Blueprint design** — 5-tier architecture blueprint customized to customer context
4. **Pilot scope** — 1–2 use cases, 8–12 weeks, measurable KPIs with baseline capture
5. **Execution** — joint team (FPT + customer), weekly cadence, knowledge transfer
6. **Measurement** — before/after metrics, ROI calculation, success criteria evaluation
7. **Decision** — proceed to production, extend, pivot, or terminate

### Pricing Model
- **Hybrid:** subscription base (fee floor) + outcome-based bonus
- **Pilot pricing:** 50% of Starter tier for first 4 weeks (de-risk for customer)
- **No lock-in:** monthly billing, 30-day notice, full data portability
- **Outcome bonus:** percentage of demonstrated savings/value (capped)

### Governance
- CASAN compliance from day one (minimum Level 4 for pilot scope)
- Human oversight preserved for all high-risk decisions
- Full audit trail for regulatory compliance
- Data handling per Vietnamese PDPD and customer-specific requirements

## Alternatives Considered

1. **Free pilot (no charge):** Rejected — devalues service, attracts non-serious customers, unsustainable.
2. **Fixed-price project:** Rejected — misaligns incentives (FPT paid regardless of outcome), no skin in the game.
3. **Pure outcome-based (no base fee):** Rejected — too risky for FPT (customer may not provide data/access, blocking value delivery).
4. **Partner-led (reseller model):** Rejected for Phase 2 — need direct customer relationship to learn and iterate; consider for Phase 3 scale.

## Consequences

### Positive
- Validates commercial model with real external revenue
- Builds reference pipeline for future sales
- Outcome-based pricing differentiates from competitors
- Structured templates reduce engagement setup time from weeks to days
- Knowledge transfer ensures customer independence (reduces churn risk)

### Negative
- First pilot carries high execution risk (no external track record)
- Outcome-based pricing requires robust measurement (disputes possible)
- Joint team model requires significant FPT engineer time allocation
- Customer data handling adds compliance complexity

### Mitigations
- Customer Zero case study provides proof point for sales conversations
- Contract template includes dispute resolution mechanism (third-party audit)
- Joint team playbook with clear RACI reduces coordination overhead
- Pre-cleared legal language in templates reduces legal review cycles

## Templates Delivered

| Template | Path | Purpose |
|----------|------|---------|
| CASAN Diagnostic (40Q) | `docs/sales/casan-diagnostic-40q.md` | Customer maturity assessment |
| Blueprint Template | `docs/sales/blueprint-template.md` | Architecture design |
| Pilot Scope Template | `docs/sales/pilot-scope-template.md` | Engagement scoping |
| Outcome-Based Contract | `docs/sales/outcome-based-contract-template.md` | Commercial terms |
| Joint Team Playbook | `docs/sales/joint-team-playbook.md` | Operating model |
| Before/After ROI Template | `docs/sales/before-after-roi-template.md` | Results measurement |
| Customer Reference Template | `docs/sales/customer-reference-template.md` | Marketing reuse |

## Success Metrics

| Metric | Target | Timeline |
|--------|--------|----------|
| First external pilot started | 1 customer | Q3 2026 |
| Pilot success rate | ≥ 70% (4/6 KPIs met) | Per pilot |
| Customer-to-production conversion | ≥ 50% | Within 3 months of pilot end |
| Reference customers (publishable) | ≥ 2 | By end 2026 |
| Revenue from external customers | ≥ ₫1B ARR | By Q2 2027 |
