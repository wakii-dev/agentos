# NIST AI RMF Profile — Finance Vertical

> **Document ID:** GOV-NIST-FIN-001
> **Version:** 1.0
> **Owner:** Finance Domain Owner + Compliance Lead
> **Vertical:** Finance (tax reconciliation, bank reconciliation, loss detection, invoice processing)
> **Last Reviewed:** 2026-05-23
> **Review Cadence:** Quarterly (per `docs/governance/nist-profile-review-schedule.md`)

---

## 1. Profile Overview

This NIST AI Risk Management Framework (AI RMF 1.0) profile defines the governance, mapping, measurement, and management controls specific to AI systems operating in the finance vertical within FPT Retail's AgentOps platform.

Finance AI systems handle sensitive financial data (tax records, bank transactions, revenue figures) and produce outputs that directly affect financial reporting, regulatory compliance, and business decisions. Errors can result in regulatory penalties, financial loss, and reputational damage.

### Applicable Workflows
- `finance.tax_reconciliation.v2` — Tax invoice extraction and matching
- `finance.bank_reconciliation.v1` — Bank statement categorization and matching
- `finance.loss_detection.v1` — Anomaly detection in financial transactions
- `finance.invoice_processing.v1` — Automated invoice data extraction

### Risk Classification
- **EU AI Act:** High-Risk (Annex III, Category 5b — creditworthiness assessment adjacent)
- **CASAN Delegation Level:** L3 (execute-low-risk) with mandatory human approval for amounts > 100M VND
- **Data Sensitivity:** Confidential (financial records, tax IDs, bank account numbers)

---

## 2. GOVERN Function

The GOVERN function establishes accountability structures and policies for finance AI systems.

### GOV-1: Governance Structure

| Control | Implementation | Owner | Evidence |
|---------|---------------|-------|----------|
| GOV-1.1 Accountable roles defined | `finance.tax_lead` role in PolicyEngine; `accountable_role` field in all finance policies | Finance Domain Owner | Policy JSON files in `policies/` |
| GOV-1.2 AI governance integrated into enterprise risk | Finance risks R009, R017–R019 in risk register | Compliance Lead | `docs/governance/risk-register.md` |
| GOV-1.3 Policies reviewed quarterly | Quarterly review schedule with finance stakeholders | Finance Domain Owner | Review meeting minutes |
| GOV-1.4 Regulatory alignment | EU AI Act high-risk controls active; Vietnamese accounting standards (VAS) compliance | Compliance Lead | `services/runtime/eu_ai_act/` |

### GOV-2: Policy Framework

| Control | Implementation | Owner |
|---------|---------------|-------|
| GOV-2.1 Finance-specific policies | `finance_resubmit_v1` policy: unconditional escalation to `finance.tax_lead` | Finance Domain Owner |
| GOV-2.2 Delegation boundaries | L3 max for automated execution; L4+ requires explicit human approval | Platform Lead |
| GOV-2.3 Data retention policies | 7-year retention for tax records (Vietnamese tax law); audit trail immutable | Compliance Lead |
| GOV-2.4 Model selection criteria | Accuracy > 99.5% for financial data extraction; cost secondary | Finance Domain Owner |

---

## 3. MAP Function

The MAP function identifies and documents AI risks specific to finance operations.

### MAP-1: Context Establishment

| Control | Implementation | Owner |
|---------|---------------|-------|
| MAP-1.1 Stakeholder identification | Tax team, bank reconciliation team, CFO office, external auditors, tax authorities | Finance Domain Owner |
| MAP-1.2 Intended use documentation | AI system cards for each finance workflow (`docs/ai-system-cards/`) | Platform Lead |
| MAP-1.3 Deployment context | Production: FPT Retail finance operations; 500+ users; daily batch + real-time | Finance Domain Owner |
| MAP-1.4 Legal requirements | Vietnamese Accounting Law, VAS standards, Tax Administration Law, EU AI Act (if EU expansion) | Compliance Lead |

### MAP-2: Risk Identification

| Risk ID | Risk | Likelihood | Impact | Controls |
|---------|------|-----------|--------|----------|
| R009 | Data tampering in reconciliation results | 2 | 5 | Parameterized queries, soft-delete audit trail, 6 data standards |
| R017 | Incorrect tax classification leading to penalties | 3 | 4 | Human approval for all tax submissions; confidence threshold 99.5% |
| R018 | Bank transaction miscategorization affecting P&L | 3 | 3 | Reconciliation agent cross-check; monthly human audit sample |
| R019 | Fraudulent invoice approval via AI manipulation | 2 | 5 | Multi-agent validation; amount thresholds; supplier allowlist |

### MAP-3: Impact Assessment

- **Financial impact:** Incorrect tax filing → penalties up to 20% of underpaid tax + interest
- **Regulatory impact:** Non-compliance with VAS → audit findings, potential license issues
- **Reputational impact:** Financial misstatement → loss of stakeholder confidence
- **Operational impact:** Reconciliation errors → delayed financial close, manual rework

---

## 4. MEASURE Function

The MEASURE function defines metrics and evaluation criteria for finance AI systems.

### MEASURE-1: Performance Metrics

| Metric | Target | Measurement Method | Frequency |
|--------|--------|-------------------|-----------|
| Tax invoice extraction accuracy | ≥ 99.5% | Eval harness vs human-labeled sample (n=500) | Monthly |
| Bank categorization accuracy | ≥ 98.0% | Eval harness vs accountant-verified sample | Monthly |
| False positive rate (loss detection) | ≤ 5% | Flagged transactions reviewed by human | Weekly |
| Processing latency (P95) | ≤ 30s per document | OTel metrics | Continuous |
| Cost per transaction | ≤ 500 VND | Cost dashboard | Daily |

### MEASURE-2: Fairness & Bias

| Control | Implementation | Owner |
|---------|---------------|-------|
| MEASURE-2.1 Supplier bias check | No systematic preference for specific suppliers in categorization | Finance Domain Owner |
| MEASURE-2.2 Amount bias check | Accuracy consistent across transaction amounts (small vs large) | Platform Lead |
| MEASURE-2.3 Temporal bias check | No degradation over time (concept drift monitoring) | Platform Lead |

### MEASURE-3: Robustness

| Control | Implementation | Owner |
|---------|---------------|-------|
| MEASURE-3.1 Adversarial robustness | ATLAS red-team exercises include finance-specific scenarios | Red Team Lead |
| MEASURE-3.2 Input validation | Schema validation on all financial documents before processing | Platform Lead |
| MEASURE-3.3 Graceful degradation | Fallback to human queue when confidence < threshold | Finance Domain Owner |

---

## 5. MANAGE Function

The MANAGE function defines response procedures and continuous improvement for finance AI systems.

### MANAGE-1: Risk Response

| Scenario | Response | Owner | SLA |
|----------|----------|-------|-----|
| Accuracy drops below 99.5% | Auto-escalate to human queue; alert Finance Domain Owner | Platform Lead | 1 hour |
| Suspected data tampering | Freeze affected workflows; trigger incident response | Security Lead | 30 min |
| Regulatory inquiry | Provide audit trail export; engage legal counsel | Compliance Lead | 24 hours |
| Model degradation detected | Switch to backup model; trigger retraining evaluation | Platform Lead | 4 hours |

### MANAGE-2: Continuous Improvement

| Control | Implementation | Frequency |
|---------|---------------|-----------|
| MANAGE-2.1 Model retraining | Quarterly evaluation of fine-tuned model performance | Quarterly |
| MANAGE-2.2 Policy updates | Review delegation levels and thresholds based on error rates | Quarterly |
| MANAGE-2.3 Stakeholder feedback | Finance team satisfaction survey + error report review | Monthly |
| MANAGE-2.4 Regulatory monitoring | Track changes to VAS, tax law, EU AI Act implementing acts | Continuous |

### MANAGE-3: Incident Management

| Control | Implementation | Owner |
|---------|---------------|-------|
| MANAGE-3.1 Incident classification | Finance-specific severity matrix (amount affected, regulatory impact) | Security Lead |
| MANAGE-3.2 Serious incident reporting | EU AI Act Article 73 compliance (72h notification for serious incidents) | Compliance Lead |
| MANAGE-3.3 Post-incident review | Root cause analysis + control update within 5 business days | Finance Domain Owner |

---

## 6. Control Owners Summary

| Role | Responsibilities |
|------|-----------------|
| Finance Domain Owner | Business requirements, accuracy targets, stakeholder communication |
| Platform Lead | Technical implementation, model performance, infrastructure |
| Compliance Lead | Regulatory alignment, audit readiness, policy framework |
| Security Lead | Adversarial testing, incident response, access control |
| Red Team Lead | Finance-specific attack scenarios, detection validation |

---

## 7. Review & Approval

| Reviewer | Role | Date | Status |
|----------|------|------|--------|
| [HUMAN-FILL] | Finance Domain Owner | | Pending |
| [HUMAN-FILL] | Compliance Lead | | Pending |
| [HUMAN-FILL] | Platform Lead | | Pending |

---

## 8. Regulatory Landscape

### Vietnamese Regulations
- **Accounting Law (2015):** Requires accurate, complete, timely financial records. AI-assisted processing must maintain same standards as manual processing.
- **Tax Administration Law (2019):** Electronic invoices must be verifiable. AI extraction errors that lead to incorrect tax declarations carry penalties of 10-20% of underpaid amount plus interest.
- **Circular 78/2021/TT-BTC:** E-invoice regulations requiring data integrity and audit trail for all invoice processing systems.

### International Standards
- **EU AI Act (2024/1689):** High-risk classification for AI systems used in creditworthiness assessment and financial decision-making. Requires conformity assessment, technical documentation, and post-market monitoring.
- **IFRS/VAS Alignment:** AI outputs feeding into financial statements must comply with Vietnamese Accounting Standards and be auditable by external auditors.

### Compliance Timeline
- Q3 2026: Internal audit of AI-assisted financial processes
- Q4 2026: External auditor review of AI system documentation
- Q1 2027: EU AI Act full application — conformity assessment due for high-risk systems
- Ongoing: Quarterly compliance reviews per this profile

---

## 9. Integration with AgentOps Infrastructure

### Policy Engine Integration
- Finance workflows trigger `finance_resubmit_v1` policy: unconditional escalation to `finance.tax_lead`
- `vertical_profile_gate()` enforces L3 maximum delegation for all finance workflows
- Amount-based thresholds (>100M VND) trigger additional human approval via PolicyEngine

### Monitoring & Alerting
- OTel metrics: `finance.accuracy`, `finance.latency_p95`, `finance.cost_per_tx`
- Grafana dashboard: `infra/grafana/dashboards/finance-ai-performance.json`
- Alert thresholds: accuracy < 99.5% → P1 alert; latency > 60s → P2 alert

### Audit Trail
- All AI decisions logged to `ai_invocations` table with immutable audit trail
- 7-year retention per Vietnamese tax law requirements
- Export capability for external auditor access (read-only API endpoint)
