# Pilot Scope Template — AgentOps External Customer

> **Version:** 1.0
> **Duration:** 8–12 weeks
> **Use cases:** 1–2 (focused, measurable)
> **Purpose:** Define bounded pilot engagement with clear success criteria and exit conditions.

---

## Pilot Overview

| Field | Value |
|-------|-------|
| Customer | `[CUSTOMER NAME]` |
| Pilot ID | `PILOT-[YYYY]-[NNN]` |
| Start date | `[DATE]` |
| End date | `[DATE]` (8–12 weeks) |
| Use case(s) | `[USE CASE 1]`, `[USE CASE 2 (optional)]` |
| FPT team size | `[N]` FTE |
| Customer team size | `[N]` FTE |
| Budget | `[AMOUNT]` (pilot pricing: 50% of Starter tier) |
| Success criteria owner | `[NAME]` (customer side) |
| FPT engagement lead | `[NAME]` |

---

## Use Case 1: `[NAME]`

### Problem Statement
`[2–3 sentences describing the manual process, pain points, and cost of inaction]`

### Current State Metrics (Baseline)
| Metric | Current Value | Source | Measurement Method |
|--------|--------------|--------|-------------------|
| Processing time | `[N]` hours/day | `[SOURCE]` | `[METHOD]` |
| Error rate | `[N]`% | `[SOURCE]` | `[METHOD]` |
| FTE effort | `[N]` FTE-days/month | `[SOURCE]` | `[METHOD]` |
| Cost | ₫`[N]`/month | `[SOURCE]` | `[METHOD]` |

### Target State (End of Pilot)
| Metric | Target | Improvement | Confidence |
|--------|--------|-------------|-----------|
| Processing time | `[N]` hours/day | `[X]`% reduction | High/Medium/Low |
| Error rate | `[N]`% | `[X]`% reduction | High/Medium/Low |
| FTE effort | `[N]` FTE-days/month | `[X]`% reduction | High/Medium/Low |
| Cost | ₫`[N]`/month | `[X]`% reduction | High/Medium/Low |

### Scope Boundaries
**In scope:**
- `[Specific processes/workflows included]`
- `[Data sources integrated]`
- `[User groups served]`

**Out of scope:**
- `[Explicitly excluded processes]`
- `[Future phases]`
- `[Adjacent systems not integrated]`

### Technical Requirements
- Data access: `[What data is needed, format, access method]`
- Integration: `[Which systems to connect]`
- Infrastructure: `[Where to deploy — customer cloud / FPT cloud / hybrid]`
- Security: `[Data classification, network requirements, compliance]`

---

## Timeline

| Week | Phase | Activities | Milestone |
|------|-------|-----------|-----------|
| 1 | Setup | Environment provisioning, data access, team onboarding | Environments ready |
| 2 | Baseline | Capture current-state metrics, validate measurement methodology | Baseline documented |
| 3–4 | Build | Agent development, tool integration, initial testing | Working prototype |
| 5–6 | Iterate | User feedback, refinement, evaluation harness setup | Quality gates passing |
| 7–8 | Validate | Production-like testing, load testing, security review | Ready for production |
| 9–10 | Operate | Supervised production usage, metric collection | Metrics trending positive |
| 11–12 | Measure | Final metrics capture, ROI calculation, report | Success criteria evaluated |

---

## Success Criteria (Exit Gate)

Pilot is considered **successful** if ALL of the following are met:

| # | Criterion | Threshold | Measurement |
|---|-----------|-----------|-------------|
| 1 | Primary KPI improvement | ≥ `[X]`% vs. baseline | Automated dashboard |
| 2 | System availability | ≥ 99% during pilot | Uptime monitoring |
| 3 | User satisfaction | NPS ≥ 30 (pilot users) | Survey at Week 10 |
| 4 | Error rate | ≤ `[X]`% (lower than baseline) | Automated tracking |
| 5 | No critical incidents | 0 P1/P2 incidents unresolved | Incident log |
| 6 | Governance compliance | CASAN self-assessment ≥ 4.0 for pilot scope | Script output |

Pilot is considered **partially successful** if 4/6 criteria met (with documented plan for remaining).

Pilot is considered **unsuccessful** if <4/6 criteria met.

---

## Exit Conditions (Early Termination)

Pilot may be terminated early if:
- Customer withdraws data access or team participation
- Critical security incident with no resolution within 5 business days
- Scope change requested that exceeds 30% of original scope
- Budget overrun >20% without customer approval
- Mutual agreement that use case is not viable

**Early termination process:** 5-day notice → knowledge transfer → final report → billing reconciliation

---

## Hand-Off Plan (Pilot → Production)

If pilot is successful, transition to production engagement:

| Phase | Duration | Activities |
|-------|----------|-----------|
| Contract | 2 weeks | Outcome-based contract negotiation, SLA definition |
| Scale | 4 weeks | Production hardening, full data integration, load testing |
| Operate | Ongoing | Managed service or customer self-service (per contract) |
| Optimize | Quarterly | Performance review, cost optimization, feature expansion |

### Knowledge Transfer
- [ ] Architecture documentation delivered to customer team
- [ ] Runbook for common operations and troubleshooting
- [ ] Training: customer team completes Foundation certification
- [ ] Source code access (if applicable per contract)
- [ ] Monitoring dashboards handed over

---

## Risk Management

| # | Risk | Probability | Impact | Mitigation | Owner |
|---|------|-------------|--------|-----------|-------|
| 1 | Data quality insufficient for AI | Medium | High | Data quality assessment in Week 1; synthetic data fallback | FPT Data |
| 2 | User adoption resistance | Medium | Medium | Change management plan; champion identification | Customer PM |
| 3 | Integration delays | High | Medium | POC integration in Week 1; adjust timeline | FPT Dev |
| 4 | Scope creep | Medium | High | Change request process; weekly scope review | Both PMs |
| 5 | Key person dependency | Low | High | Cross-training; documented procedures | Both |

---

## Governance

- **Weekly status:** Every Friday, 30-min sync (FPT lead + Customer sponsor)
- **Escalation:** Issues unresolved >3 days → escalate to engagement director
- **Change requests:** Written request → impact assessment → approval/rejection within 2 days
- **Data handling:** Per DLP policy; all customer data deleted within 30 days of pilot end (unless production contract signed)
