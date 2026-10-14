# SLA Template — AgentOps Self-running Services

> **Service:** [Service Name / SKU ID]
> **Customer:** [Tên khách hàng]
> **Effective Date:** [DD/MM/YYYY]
> **Review Cycle:** Quarterly

---

## 1. Service Description

| Attribute | Value |
|-----------|-------|
| Service Name | [e.g., Đối soát tài chính tự động] |
| SKU | [S1/S2/S3/S4/S5] |
| Domain | [Finance/HR/Operations/Customer Service] |
| Deployment | [Shared tenant / Dedicated tenant] |
| Support Hours | [Business hours / 24×7] |

---

## 2. Service Level Objectives (SLO)

### 2.1 Availability

| Metric | Target | Measurement | Penalty |
|--------|--------|-------------|---------|
| Platform uptime | ≥ 99.5% monthly | OTel health checks (5-min intervals) | 5% credit per 0.1% below |
| Scheduled maintenance | ≤ 4 hours/month | Pre-announced 48h in advance | Excluded from uptime calc |
| Unplanned downtime | ≤ 2 hours/month | Incident tracking system | 10% credit per hour over |

### 2.2 Performance

| Metric | Target | Measurement | Penalty |
|--------|--------|-------------|---------|
| Workflow execution time (p95) | ≤ [X] seconds | OTel traces | Warning at 1.5×; credit at 2× |
| API response time (p95) | ≤ 500ms | OTel metrics | N/A (internal) |
| Throughput | ≥ [X] transactions/hour | Platform metrics | Credit if sustained <80% target |

### 2.3 Accuracy

| Metric | Target | Measurement | Penalty |
|--------|--------|-------------|---------|
| Processing accuracy | ≥ [X]% | Validation reports (sampled) | Remediation + credit |
| False positive rate | ≤ [X]% | Exception queue analysis | Tuning commitment |
| Data quality (output) | ≥ 99% schema compliance | Automated validation | Bug fix SLA applies |

### 2.4 Incident Response

| Severity | Response Time | Resolution Time | Escalation |
|----------|--------------|-----------------|------------|
| P1 (Critical — service down) | 15 min | 4 hours | Immediate to VP |
| P2 (High — degraded) | 30 min | 8 hours | 2h to Manager |
| P3 (Medium — workaround exists) | 2 hours | 24 hours | Next business day |
| P4 (Low — cosmetic/minor) | 8 hours | 5 business days | Weekly review |

---

## 3. Exclusions

SLA does NOT apply during:
- Force majeure events (natural disaster, government action)
- Customer-caused issues (incorrect input data, unauthorized changes)
- Scheduled maintenance windows (pre-announced)
- Third-party service outages (cloud provider, LLM API) beyond FPT control
- Customer infrastructure failures (network, compute, storage)

---

## 4. Service Credits

### 4.1 Credit Calculation

```
Monthly_credit = Sum of all penalty triggers in the month
Max_credit_per_month = 30% of monthly service fee
```

### 4.2 Credit Request Process

1. Customer submits credit request within 10 business days of incident
2. FPT validates against monitoring data (OTel + incident log)
3. Credit applied to next invoice within 5 business days of approval
4. Disputes escalated to Engagement Manager

---

## 5. Customer Responsibilities

| # | Responsibility | Impact if Not Met |
|---|---------------|-------------------|
| 1 | Provide stable API access to source systems | SLA paused for affected workflows |
| 2 | Maintain data quality at input (≥90% valid) | Accuracy SLO excluded |
| 3 | Respond to HITL approval requests within [X] hours | Processing time SLO excluded |
| 4 | Report issues via designated channel | Response time starts at report |
| 5 | Participate in quarterly review meetings | SLA auto-renewed without changes |

---

## 6. Reporting

| Report | Frequency | Content | Delivery |
|--------|-----------|---------|----------|
| Uptime report | Monthly | Availability %, incidents, credits | Email + dashboard |
| Performance report | Monthly | p95 latency, throughput, accuracy | Dashboard |
| Executive summary | Quarterly | KPIs, ROI, recommendations | Meeting + PDF |
| Incident post-mortem | Per P1/P2 | Root cause, remediation, prevention | Within 5 business days |

---

## 7. Change Management

| Change Type | Notice Period | Approval Required |
|-------------|--------------|-------------------|
| Emergency fix (P1) | Immediate | Post-hoc notification |
| Bug fix (P2-P3) | 24 hours | Customer IT liaison |
| Feature update | 1 week | Customer PM |
| Breaking change | 30 days | Customer sponsor |
| SLA revision | 60 days | Both parties written |

---

## 8. Term & Termination

- **Initial term:** [12] months from Effective Date
- **Auto-renewal:** 12-month periods unless 60-day written notice
- **Early termination:** 90-day notice + remaining term fees (prorated)
- **For-cause termination:** Material breach unremedied after 30-day cure period
- **Data return:** Customer data exported within 30 days of termination

---

## 9. Signatures

| Party | Name | Title | Date |
|-------|------|-------|------|
| FPT IS | [Name] | [Title] | ___/___/2026 |
| [Customer] | [Name] | [Title] | ___/___/2026 |

---

*Appendix: Detailed metric definitions and measurement methodology available upon request*
