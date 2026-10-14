# Reference Case Study 04: External Financial Services Customer — Risk & Compliance Automation

> **Customer:** `[HUMAN-FILL: Customer name — Vietnamese bank or insurance company]`
> **Industry:** Financial Services (Banking / Insurance / Securities)
> **Use case:** AI-powered risk assessment, regulatory compliance, and fraud detection
> **Deployment:** Sovereign stack (mandatory for financial services in Vietnam)
> **Contract model:** `[HUMAN-FILL: Outcome-based / Hybrid]` (recommended: outcome-based with compliance bonus)
> **Status:** `[DEFERRED-SALES: Customer engagement pending]`

---

## 1. Customer Profile

| Attribute | Detail |
|-----------|--------|
| Company | `[HUMAN-FILL]` |
| Industry | `[HUMAN-FILL: Banking / Insurance / Securities]` |
| Total assets | `[HUMAN-FILL]` VND |
| Branches | `[HUMAN-FILL]` |
| Employees | `[HUMAN-FILL]` |
| Regulatory body | State Bank of Vietnam (SBV) / Ministry of Finance (MOF) |
| Transaction volume | `[HUMAN-FILL]` transactions/day |
| Compliance filings | `[HUMAN-FILL]` reports/year to SBV/MOF |

---

## 2. Business Challenge

### 2.1 Pain Points
- **Regulatory compliance burden:** `[HUMAN-FILL]` compliance reports/year; `[HUMAN-FILL]` FTE dedicated to compliance
- **Risk assessment speed:** Credit risk assessment takes `[HUMAN-FILL]` days; market demands < 24 hours
- **Fraud detection:** Current rule-based system catches `[HUMAN-FILL]`% of fraud; `[HUMAN-FILL]`% false positive rate
- **AML/KYC processing:** `[HUMAN-FILL]` hours per customer onboarding; regulatory deadline pressure
- **Audit preparation:** `[HUMAN-FILL]` weeks to prepare for SBV inspection; manual evidence gathering
- **Capital adequacy reporting:** Basel III/IV calculations require `[HUMAN-FILL]` days; errors risk regulatory action

### 2.2 Regulatory Context (Vietnam Financial Services)
- SBV Circular 09/2020/TT-NHNN (operational risk management)
- SBV Circular 41/2016/TT-NHNN (capital adequacy)
- Anti-Money Laundering Law (07/2012/QH13)
- Vietnam Cybersecurity Law (data localization for financial data)
- Upcoming: Digital banking framework (SBV draft 2026)

---

## 3. Solution Design

### 3.1 AgentOps Blueprint

| Component | Implementation |
|-----------|---------------|
| Domain pack | Financial Risk & Compliance (custom for Vietnamese banking regulations) |
| AI agents | Risk scorer, compliance reporter, fraud detector, AML screener, audit assembler, capital calculator |
| Data sources | Core banking, transaction systems, credit bureaus, SBV databases, market data feeds |
| Workflow | Continuous monitoring → risk scoring → compliance reporting → human approval (L4) |
| Delegation level | L4 (all regulatory submissions require human approval); L3 (risk decisions) |
| Deployment | Sovereign stack (mandatory — SBV data localization requirement) |

### 3.2 Expected Outcomes

| KPI | Baseline | Target | Regulatory Requirement |
|-----|----------|--------|----------------------|
| Compliance report accuracy | `[HUMAN-FILL]`% | > 99.9% | SBV zero-tolerance for errors |
| Risk assessment time | `[HUMAN-FILL]` days | < 4 hours | Market competitiveness |
| Fraud detection rate | `[HUMAN-FILL]`% | > 95% | SBV expects continuous improvement |
| False positive rate | `[HUMAN-FILL]`% | < 5% | Operational efficiency |
| AML/KYC processing | `[HUMAN-FILL]` hours | < 30 minutes | Customer experience |
| Audit preparation | `[HUMAN-FILL]` weeks | < 3 days | SBV inspection readiness |
| Capital adequacy reporting | `[HUMAN-FILL]` days | < 4 hours | Basel III/IV compliance |

---

## 4. Projected ROI

| Metric | Projected Value |
|--------|----------------|
| Compliance labor savings | ₫`[HUMAN-FILL]`B/year |
| Fraud loss reduction | ₫`[HUMAN-FILL]`B/year |
| Regulatory penalty avoidance | ₫`[HUMAN-FILL]`B/year |
| Revenue acceleration (faster risk decisions) | ₫`[HUMAN-FILL]`B/year |
| Operational efficiency (AML/KYC) | ₫`[HUMAN-FILL]`B/year |
| **Total annual value** | **₫`[HUMAN-FILL]`B** |
| AgentOps annual cost | ₫`[HUMAN-FILL]`B |
| **ROI** | **`[HUMAN-FILL]`%** |

---

## 5. Sovereign Stack (Mandatory for Financial Services)

| Layer | Implementation |
|-------|---------------|
| Infrastructure | Dedicated FPT Cloud partition (SBV-certified data center) |
| Data residency | All financial data in Vietnam (no cross-border transfer) |
| Encryption | AES-256 at rest; TLS 1.3 in transit; HSM for key management |
| Access control | Multi-factor authentication; role-based access; audit logging |
| Model hosting | On-premise fine-tuned models (no data sent to external AI APIs) |
| Compliance | SBV Circular 09 + 41; AML Law; Cybersecurity Law; Basel III/IV |
| Audit trail | 10-year retention (SBV requirement for financial records) |
| Disaster recovery | Active-active across 2 Vietnamese data centers (RPO < 1 min) |

---

## 6. Customer Testimonial

> `[HUMAN-FILL: Quote from customer's CRO, CCO, or CTO]`

---

## 7. Replicability

This use case is replicable across:
- All Vietnamese commercial banks (31 banks)
- All Vietnamese insurance companies (70+ companies)
- Securities firms (100+ firms)
- Fintech companies subject to SBV regulation
- Microfinance institutions

**Estimated addressable market:** 200+ financial institutions in Vietnam; ₫500B+ TAM.

---

*`[DEFERRED-SALES]` — requires sales team to identify target financial institution and navigate SBV regulatory approval for AI deployment in banking.*
