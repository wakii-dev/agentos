# ISO 42001 Management Review

> **Document ID:** AIMS-MR-001
> **Version:** 1.0
> **Owner:** AI Governance Board
> **Last Reviewed:** 2026-05-23

---

## 1. Cadence

**Quarterly** — aligned with fiscal quarters:
- Q2 (Apr–Jun): 2026-06-30
- Q3 (Jul–Sep): 2026-09-30
- Q4 (Oct–Dec): 2026-12-31
- Q1 (Jan–Mar): 2027-03-31

Ad-hoc reviews triggered by:
- Major nonconformity (P0/P1 finding)
- Significant AI incident
- Material change to AI system scope

## 2. Agenda Template

| # | Item | Owner | Time |
|---|------|-------|------|
| 1 | Status of actions from previous review | Secretary | 10 min |
| 2 | Changes in external/internal issues | All | 10 min |
| 3 | AI system performance (CASAN score, outcome KPIs) | Platform Lead | 15 min |
| 4 | Internal audit results & finding trends | Security Lead | 15 min |
| 5 | Risk register changes | Security Lead | 10 min |
| 6 | Nonconformities & corrective actions status | Platform Lead | 10 min |
| 7 | Opportunities for improvement | All | 10 min |
| 8 | Resource needs | All | 5 min |
| 9 | Decisions & actions | Chair | 5 min |

## 3. Inputs (prepared before meeting)

- CASAN self-assessment report (`services/iso42001/self_assess.py --phase=2`)
- Internal audit drill report (latest)
- Risk register (current version)
- Finding closure metrics
- Customer feedback / incident summary
- Resource utilization (LLM cost, infra spend)

## 4. Decision Log Template

| Date | Decision | Rationale | Owner | Due |
|------|----------|-----------|-------|-----|
| YYYY-MM-DD | [Decision text] | [Why] | [Who] | [When] |

## 5. Outputs

Each management review produces:
1. Updated decision log (appended to this document or linked Confluence page)
2. Action items with owners and due dates
3. Risk appetite adjustments (if any)
4. Resource allocation decisions
5. Scope changes to AIMS (if any)

## 6. Attendees

| Role | Required/Optional |
|------|-------------------|
| AI Governance Board Chair | Required |
| Security & Compliance Lead | Required |
| Platform Engineering Lead | Required |
| Domain Owner (Finance) | Required |
| AgentOps Engineer (on-call) | Optional |
| Validator Engineer | Optional |

## 7. Records

- Meeting minutes stored in `docs/governance/management-review-minutes/`
- Decision log maintained in this document (append-only)
- Actions tracked via improvement loop (`docs/governance/iso42001-improvement-loop.md`)
