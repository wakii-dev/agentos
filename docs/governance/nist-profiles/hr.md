# NIST AI RMF Profile — HR Vertical

> **Document ID:** GOV-NIST-HR-001
> **Version:** 1.0
> **Owner:** HR Domain Owner + Compliance Lead
> **Vertical:** HR (recruitment screening, payroll anomaly detection, performance review, employee onboarding)
> **Last Reviewed:** 2026-05-23
> **Review Cadence:** Quarterly (per `docs/governance/nist-profile-review-schedule.md`)

---

## 1. Profile Overview

This NIST AI Risk Management Framework (AI RMF 1.0) profile defines the governance, mapping, measurement, and management controls specific to AI systems operating in the HR vertical within FPT Retail's AgentOps platform.

HR AI systems process highly sensitive personal data (employee records, salary information, performance evaluations, recruitment data) and produce outputs that directly affect individuals' employment, compensation, and career progression. Errors or biases can result in discrimination, legal liability, regulatory penalties, and significant harm to individuals.

### Applicable Workflows
- `hr.recruitment_screening.v1` — CV screening and candidate shortlisting
- `hr.payroll_anomaly.v1` — Payroll discrepancy detection
- `hr.performance_review.v1` — Performance data aggregation and analysis
- `hr.onboarding.v1` — Employee onboarding document processing

### Risk Classification
- **EU AI Act:** High-Risk (Annex III, Category 4a — recruitment and selection of natural persons)
- **CASAN Delegation Level:** L2 (suggest) for recruitment; L3 for payroll anomaly with human approval
- **Data Sensitivity:** Highly Confidential (PII, salary data, health information, performance records)

---

## 2. GOVERN Function

The GOVERN function establishes accountability structures and policies for HR AI systems.

### GOV-1: Governance Structure

| Control | Implementation | Owner | Evidence |
|---------|---------------|-------|----------|
| GOV-1.1 Accountable roles defined | `hr.manager` and `hr.director` roles in PolicyEngine; dual-approval for recruitment decisions | HR Domain Owner | Policy JSON files |
| GOV-1.2 AI governance integrated into HR risk | HR risks R020–R021 in risk register; DPIA completed | Compliance Lead | `docs/governance/risk-register.md` |
| GOV-1.3 Ethical AI committee oversight | Quarterly review of HR AI fairness metrics by ethics committee | HR Domain Owner | Committee meeting minutes |
| GOV-1.4 Employee notification | All employees informed of AI use in HR processes; opt-out for non-mandatory uses | Compliance Lead | Employee handbook update |

### GOV-2: Policy Framework

| Control | Implementation | Owner |
|---------|---------------|-------|
| GOV-2.1 Anti-discrimination policy | AI outputs must not correlate with protected characteristics (gender, age, ethnicity, disability) | HR Domain Owner |
| GOV-2.2 Human-in-the-loop mandate | ALL recruitment decisions require human approval; AI provides recommendations only | HR Domain Owner |
| GOV-2.3 Data minimization | Only job-relevant data processed; no social media scraping; no photo/video analysis | Compliance Lead |
| GOV-2.4 Right to explanation | Candidates can request explanation of AI-assisted decisions (GDPR Article 22) | Compliance Lead |
| GOV-2.5 Retention limits | Recruitment data: 6 months post-decision; payroll: 10 years (labor law); performance: 3 years | Compliance Lead |

---

## 3. MAP Function

The MAP function identifies and documents AI risks specific to HR operations.

### MAP-1: Context Establishment

| Control | Implementation | Owner |
|---------|---------------|-------|
| MAP-1.1 Stakeholder identification | HR team, employees, candidates, labor unions, labor inspectorate, data protection authority | HR Domain Owner |
| MAP-1.2 Intended use documentation | AI system cards for each HR workflow; explicit "AI assists, human decides" framing | Platform Lead |
| MAP-1.3 Deployment context | Internal HR operations; 15,000+ employees; 500+ recruitment decisions/year | HR Domain Owner |
| MAP-1.4 Legal requirements | Vietnamese Labor Code, GDPR (EU employees), Employment Equality Directive, EU AI Act Annex III | Compliance Lead |

### MAP-2: Risk Identification

| Risk ID | Risk | Likelihood | Impact | Controls |
|---------|------|-----------|--------|----------|
| R020 | Algorithmic bias in recruitment screening (gender, age, ethnicity) | 3 | 5 | Bias audit quarterly; protected attribute exclusion; disparate impact testing | 
| R021 | PII leakage of employee data through AI processing | 2 | 5 | Redactor, per-tenant isolation, data minimization, access logging |
| R022 | Unfair performance evaluation influenced by AI bias | 2 | 4 | Human review mandatory; multi-source data; appeal process |

### MAP-3: Impact Assessment

- **Individual impact:** Discrimination in hiring → career harm, psychological distress, legal claims
- **Legal impact:** Employment discrimination → labor tribunal, fines up to 200M VND per violation
- **Regulatory impact:** GDPR violation → up to 4% global turnover; EU AI Act non-compliance → up to 35M EUR
- **Reputational impact:** Public discrimination case → employer brand damage, recruitment difficulty
- **Operational impact:** Biased screening → homogeneous workforce, reduced innovation

---

## 4. MEASURE Function

The MEASURE function defines metrics and evaluation criteria for HR AI systems.

### MEASURE-1: Performance Metrics

| Metric | Target | Measurement Method | Frequency |
|--------|--------|-------------------|-----------|
| Recruitment screening accuracy | ≥ 90% agreement with human panel | Blind comparison study (n=100 candidates) | Quarterly |
| Payroll anomaly detection precision | ≥ 95% true positive rate | Verified anomalies vs flagged | Monthly |
| False positive rate (payroll) | ≤ 10% | Human-verified false flags | Monthly |
| Processing latency (CV screening) | ≤ 60s per candidate | OTel metrics | Continuous |
| Candidate experience score | ≥ 4.0/5.0 | Post-process survey | Quarterly |

### MEASURE-2: Fairness & Bias (CRITICAL for HR)

| Control | Implementation | Owner | Frequency |
|---------|---------------|-------|-----------|
| MEASURE-2.1 Gender parity | Selection rate ratio (female/male) within 80% (4/5ths rule) | HR Domain Owner | Monthly |
| MEASURE-2.2 Age neutrality | No statistical correlation between age and screening score | HR Domain Owner | Monthly |
| MEASURE-2.3 Ethnicity neutrality | No disparate impact across ethnic groups | HR Domain Owner | Quarterly |
| MEASURE-2.4 Disability accommodation | Screening process accessible; no penalty for accommodation needs | HR Domain Owner | Quarterly |
| MEASURE-2.5 Intersectional analysis | Check combinations (e.g., older women, young minorities) | Compliance Lead | Quarterly |
| MEASURE-2.6 Historical bias detection | Training data audited for historical discrimination patterns | Platform Lead | Before each retrain |

### MEASURE-3: Robustness

| Control | Implementation | Owner |
|---------|---------------|-------|
| MEASURE-3.1 Adversarial robustness | Red-team exercises include HR-specific bias injection scenarios | Red Team Lead |
| MEASURE-3.2 Input validation | CV format validation; reject manipulated documents | Platform Lead |
| MEASURE-3.3 Graceful degradation | Fallback to fully manual process when AI confidence < 70% | HR Domain Owner |
| MEASURE-3.4 Concept drift | Monitor screening patterns monthly; alert on distribution shift | Platform Lead |

---

## 5. MANAGE Function

The MANAGE function defines response procedures and continuous improvement for HR AI systems.

### MANAGE-1: Risk Response

| Scenario | Response | Owner | SLA |
|----------|----------|-------|-----|
| Bias detected (4/5ths rule violation) | Immediately suspend AI screening; revert to manual; root cause analysis | HR Domain Owner | 4 hours |
| PII breach | Freeze affected workflows; notify DPO; GDPR 72h notification if applicable | Compliance Lead | 1 hour |
| Candidate complaint (discrimination) | Human review of decision; provide explanation; escalate to ethics committee | HR Domain Owner | 48 hours |
| Model degradation | Switch to conservative mode (higher human involvement); evaluate retrain | Platform Lead | 24 hours |

### MANAGE-2: Continuous Improvement

| Control | Implementation | Frequency |
|---------|---------------|-----------|
| MANAGE-2.1 Bias audit | Independent third-party bias audit of recruitment AI | Annual |
| MANAGE-2.2 DPIA update | Data Protection Impact Assessment refresh | Annual |
| MANAGE-2.3 Employee feedback | Anonymous survey on AI-assisted HR processes | Semi-annual |
| MANAGE-2.4 Regulatory monitoring | Track changes to labor law, GDPR guidance, EU AI Act implementing acts | Continuous |
| MANAGE-2.5 Appeal process review | Review outcomes of candidate/employee appeals against AI decisions | Quarterly |

### MANAGE-3: Transparency & Explainability

| Control | Implementation | Owner |
|---------|---------------|-------|
| MANAGE-3.1 Candidate notification | Clear disclosure that AI assists in screening; human makes final decision | HR Domain Owner |
| MANAGE-3.2 Right to explanation | Meaningful explanation of factors influencing AI recommendation | Platform Lead |
| MANAGE-3.3 Right to human review | Any candidate can request fully human review (no AI involvement) | HR Domain Owner |
| MANAGE-3.4 Audit trail | Complete decision trail: AI recommendation + human decision + reasoning | Platform Lead |

---

## 6. Control Owners Summary

| Role | Responsibilities |
|------|-----------------|
| HR Domain Owner | Business requirements, fairness targets, candidate/employee communication, appeal process |
| Platform Lead | Technical implementation, model performance, bias detection tooling |
| Compliance Lead | GDPR/labor law alignment, DPIA, regulatory notifications, data retention |
| Security Lead | PII protection, access control, incident response |
| Red Team Lead | HR-specific adversarial scenarios, bias injection testing |
| Ethics Committee | Quarterly oversight, policy approval, escalation decisions |

---

## 7. Review & Approval

| Reviewer | Role | Date | Status |
|----------|------|------|--------|
| [HUMAN-FILL] | HR Domain Owner | | Pending |
| [HUMAN-FILL] | Compliance Lead (DPO) | | Pending |
| [HUMAN-FILL] | Ethics Committee Chair | | Pending |

---

## 8. Integration Notes

The HR vertical profile integrates with `vertical_profile_gate()` in the PolicyEngine, enforcing L2 maximum delegation for all HR workflows. This ensures no HR AI decision executes autonomously without human review and approval.
