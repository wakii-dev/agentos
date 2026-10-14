# CASAN Blueprint Design Template (5-Tier)

> **Version:** 1.0
> **Purpose:** Structured template for designing customer AI transformation blueprints aligned with CASAN 5-tier architecture.
> **Usage:** Completed during blueprint design session (2–4 hours) following CASAN diagnostic.
> **Output:** Customer-specific roadmap from current state to target CASAN level.

---

## Customer Context

| Field | Value |
|-------|-------|
| Customer name | `[CUSTOMER]` |
| Industry | `[INDUSTRY]` |
| Current CASAN level | `[X.X]` (from diagnostic) |
| Target CASAN level | `[Y.Y]` |
| Timeline | `[N]` months |
| Budget range | `[RANGE]` |
| Sponsor | `[NAME, TITLE]` |
| FPT engagement lead | `[NAME]` |

---

## Tier 1: Architecture

### Current State (from diagnostic Q1–Q5)
- Platform maturity: `[SCORE]`/5
- Key gaps: `[LIST]`

### Target State
- [ ] Centralized AI platform deployed (Kubernetes-based)
- [ ] API gateway with versioning, auth, rate limiting
- [ ] Component registry enabling >50% reuse
- [ ] Infrastructure sovereignty aligned with data residency requirements
- [ ] Full observability: traces, metrics, logs, cost attribution

### Deliverables
| # | Deliverable | Owner | Timeline | Dependencies |
|---|-------------|-------|----------|--------------|
| A1 | Platform architecture document | FPT Architect | Week 1–2 | None |
| A2 | Infrastructure provisioning (IaC) | FPT DevOps | Week 2–4 | A1 |
| A3 | API gateway configuration | FPT + Customer DevOps | Week 3–5 | A2 |
| A4 | Observability stack deployment | FPT SRE | Week 4–6 | A2 |
| A5 | Component registry setup | FPT Platform | Week 5–7 | A2 |

### Decisions Required
- [ ] Cloud provider selection (AWS / Azure / GCP / on-prem / hybrid)
- [ ] Data residency: which data stays on-prem vs. cloud?
- [ ] Multi-tenant vs. single-tenant deployment model
- [ ] Observability tool selection (Grafana / Datadog / custom)

---

## Tier 2: Data

### Current State (from diagnostic Q6–Q10)
- Data maturity: `[SCORE]`/5
- Key gaps: `[LIST]`

### Target State
- [ ] 6 data quality standards defined and enforced
- [ ] Automated data lineage tracking
- [ ] PII redaction policies for all AI pipelines
- [ ] Data freshness SLAs defined and monitored
- [ ] Business outcomes measurement automated

### Deliverables
| # | Deliverable | Owner | Timeline | Dependencies |
|---|-------------|-------|----------|--------------|
| D1 | Data quality standards definition | FPT + Customer Data | Week 2–3 | None |
| D2 | Data lineage implementation | FPT Data Eng | Week 4–6 | A2 |
| D3 | PII redaction policy design | FPT Security | Week 3–4 | None |
| D4 | Redaction implementation | FPT Platform | Week 5–7 | D3, A2 |
| D5 | Business outcomes dashboard | FPT Analytics | Week 6–8 | A4, D1 |

### Decisions Required
- [ ] Data classification scheme (how many levels?)
- [ ] Retention policies per data type
- [ ] Redaction approach: pre-processing vs. runtime vs. both
- [ ] Business KPIs to track (customer-specific)

---

## Tier 3: Agent & Tool

### Current State (from diagnostic Q11–Q15)
- Agent maturity: `[SCORE]`/5
- Key gaps: `[LIST]`

### Target State
- [ ] Agent types defined with clear delegation levels
- [ ] Tool registry with ≥10 enterprise integrations
- [ ] Automated evaluation harness for all agents
- [ ] Agent lifecycle management (versioning, canary, rollback)
- [ ] Security: adversarial testing, privilege separation

### Deliverables
| # | Deliverable | Owner | Timeline | Dependencies |
|---|-------------|-------|----------|--------------|
| T1 | Agent architecture design | FPT AI Architect | Week 3–4 | A1 |
| T2 | Tool integration (top 5 systems) | FPT + Customer Dev | Week 5–8 | T1, A3 |
| T3 | Evaluation harness setup | FPT Validator Eng | Week 5–7 | T1 |
| T4 | Adversarial test suite | FPT Security | Week 6–8 | T1 |
| T5 | Agent deployment pipeline | FPT DevOps | Week 7–9 | T1, A2 |

### Decisions Required
- [ ] Which enterprise systems to integrate first (priority order)
- [ ] Delegation levels per use case (L0–L5 assignment)
- [ ] Model selection: which LLM providers, on-prem vs. API
- [ ] Security posture: how much adversarial testing is required?

---

## Tier 4: Orchestration & Harness

### Current State (from diagnostic Q16–Q20)
- Orchestration maturity: `[SCORE]`/5
- Key gaps: `[LIST]`

### Target State
- [ ] Workflow engine (Temporal or equivalent) deployed
- [ ] CI/CD pipeline for AI components (<1h deploy)
- [ ] Cost management: per-query attribution, anomaly detection
- [ ] Scalability: tested at 10× current load
- [ ] Evaluation gates in deployment pipeline

### Deliverables
| # | Deliverable | Owner | Timeline | Dependencies |
|---|-------------|-------|----------|--------------|
| O1 | Workflow engine deployment | FPT Platform | Week 4–5 | A2 |
| O2 | CI/CD pipeline for AI | FPT DevOps | Week 5–7 | O1, T5 |
| O3 | Cost tracking implementation | FPT FinOps | Week 6–8 | A4, O1 |
| O4 | Load testing | FPT SRE | Week 8–9 | O1, T2 |
| O5 | Eval gates in CI/CD | FPT Validator | Week 7–9 | O2, T3 |

### Decisions Required
- [ ] Workflow engine selection (Temporal / Airflow / Step Functions)
- [ ] Cost allocation model (per-tenant, per-department, per-use-case)
- [ ] SLA targets per use case
- [ ] Scaling strategy (horizontal / vertical / serverless)

---

## Tier 5: Governance

### Current State (from diagnostic Q21–Q25)
- Governance maturity: `[SCORE]`/5
- Key gaps: `[LIST]`

### Target State
- [ ] AI policy published and enforced
- [ ] Risk register with automated risk indicators
- [ ] Complete audit trail for all AI decisions
- [ ] Human oversight framework (delegation levels operational)
- [ ] Compliance readiness (ISO 42001 gap < 20%)

### Deliverables
| # | Deliverable | Owner | Timeline | Dependencies |
|---|-------------|-------|----------|--------------|
| G1 | AI policy drafting | FPT Governance + Customer Legal | Week 2–4 | None |
| G2 | Risk assessment | FPT + Customer Risk | Week 3–5 | T1 |
| G3 | Audit trail implementation | FPT Platform | Week 5–7 | A2, O1 |
| G4 | Delegation framework deployment | FPT Platform | Week 6–8 | G1, T1 |
| G5 | Compliance gap analysis (ISO 42001) | FPT Governance | Week 8–10 | G1–G4 |

### Decisions Required
- [ ] AI policy scope (all AI or specific high-risk only?)
- [ ] Risk appetite: what level of AI autonomy is acceptable?
- [ ] Audit retention period (regulatory minimum vs. extended)
- [ ] Compliance target: ISO 42001 certification or alignment only?

---

## Cross-Tier Dependencies

```
A1 → A2 → [A3, A4, A5, D2, D4, O1, T5, G3]
D3 → D4
T1 → [T2, T3, T4, T5, G2, O1]
O1 → [O2, O3, O4, G3]
G1 → G4
```

---

## Risk Register (Blueprint-Level)

| # | Risk | Probability | Impact | Mitigation |
|---|------|-------------|--------|-----------|
| R1 | Customer data access delays | High | High | Early data access agreement; synthetic data for initial development |
| R2 | Scope creep beyond pilot | Medium | High | Fixed scope document; change request process |
| R3 | Key personnel unavailable | Medium | Medium | Cross-training; documented handoff procedures |
| R4 | Integration complexity underestimated | High | Medium | POC for top 2 integrations in Week 1; adjust timeline if needed |
| R5 | Regulatory uncertainty | Low | High | Conservative approach; legal review at each gate |

---

## Success Metrics

| Metric | Baseline (diagnostic) | Target (end of engagement) | Measurement |
|--------|----------------------|---------------------------|-------------|
| CASAN score | `[X.X]` | `[Y.Y]` | Re-run diagnostic |
| Time-to-production for AI features | `[N]` weeks | `[M]` weeks | Measured |
| AI incident rate | `[N]`/month | `[M]`/month | Incident tracking |
| Business value delivered | ₫0 | ₫`[TARGET]` | ROI measurement |
| Engineer certification | 0 | ≥`[N]` Foundation | Training records |

---

## Next Steps

1. Customer reviews and approves blueprint (1 week)
2. Pilot scope selection (from blueprint, pick 1–2 use cases)
3. Contract finalization (outcome-based pricing per pilot scope)
4. Kickoff: joint team formation, environment provisioning
5. Execution: 8–12 week pilot per scope template
