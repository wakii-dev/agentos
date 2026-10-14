# Pilot Proposal Template — AgentOps

> **Customer:** [Tên khách hàng]
> **Proposal Date:** [DD/MM/YYYY]
> **Valid Until:** [DD/MM/YYYY] (30 ngày)
> **Prepared by:** [SE Name], FPT IS — AI Transformation Division

---

## 1. Executive Summary

FPT IS đề xuất triển khai pilot AgentOps cho [Tên khách hàng] với scope [1-2] use cases trong [8-12] tuần. Mục tiêu: chứng minh ROI ≥ [X]× và nâng CASAN score từ [current] lên [target] trên các trục được chọn.

**Pilot model:** Outcome-based — phí nền cố định + bonus theo kết quả đạt được.

---

## 2. Scope

### 2.1 Use Cases

| # | Use Case | Domain | Priority | Expected ROI |
|---|----------|--------|----------|--------------|
| 1 | [Mô tả use case chính] | [Finance/HR/Ops] | P0 | [X]× |
| 2 | [Mô tả use case phụ] | [Finance/HR/Ops] | P1 | [X]× |

### 2.2 In-Scope

- Diagnostic workshop + CASAN assessment
- Blueprint design cho use cases được chọn
- Platform deployment (dedicated tenant)
- Workflow development + testing
- Integration với [X] source systems
- Training cho [X] users
- 4 tuần production support post go-live

### 2.3 Out-of-Scope

- Infrastructure procurement (customer provides compute/cloud)
- Source system modifications (API access required, no changes)
- Data migration (existing data stays in source systems)
- Use cases ngoài scope đã thống nhất
- 24/7 support (business hours only during pilot)

---

## 3. Timeline

```
Week 1-2:   Discovery & Diagnostic
            - CASAN 40-question assessment
            - Process mapping + data inventory
            - Integration requirements

Week 3-4:   Blueprint & Setup
            - Architecture design
            - Environment provisioning
            - API integration development

Week 5-8:   Build & Test
            - Workflow development
            - Agent configuration + training
            - Integration testing
            - UAT with customer team

Week 9-10:  Go-Live & Stabilize
            - Production deployment
            - Parallel run (manual + automated)
            - Performance tuning

Week 11-12: Validate & Report
            - KPI measurement (before/after)
            - ROI calculation
            - CASAN re-assessment
            - Expansion proposal
```

---

## 4. Success Criteria (KPI)

| # | KPI | Baseline | Target | Measurement |
|---|-----|----------|--------|-------------|
| 1 | Processing time | [X] days | [Y] days | Platform metrics |
| 2 | Error rate | [X]% | <[Y]% | Validation reports |
| 3 | Automation rate | 0% | ≥[X]% | Workflow analytics |
| 4 | FTE freed | 0 | [X] FTE | Time tracking |
| 5 | ROI | N/A | ≥[X]× | ROI calculator |

**Pilot success = ≥4/5 KPIs met**

---

## 5. Team Structure

### FPT Team

| Role | Name | Allocation |
|------|------|------------|
| Engagement Manager | [Name] | 50% |
| Solution Architect | [Name] | 100% |
| AI Engineer | [Name] | 100% |
| DevOps Engineer | [Name] | 50% |

### Customer Team (Required)

| Role | Responsibility | Allocation |
|------|---------------|------------|
| Project Sponsor | Decision making, escalation | 10% |
| Domain Expert | Process knowledge, validation | 50% |
| IT Liaison | System access, integration support | 30% |
| UAT Testers | Testing, feedback | 20% (Week 5-10) |

---

## 6. Pricing

### 6.1 Pilot Fee Structure

| Component | Amount | Payment |
|-----------|--------|---------|
| **Platform fee (fixed)** | ₫[X]/tháng × 3 tháng | Monthly |
| **Implementation fee** | ₫[X] (one-time) | 50% upfront, 50% at go-live |
| **Outcome bonus** | ₫[X] if all KPIs met | At pilot end |
| **Total pilot investment** | **₫[X]** | |

### 6.2 Post-Pilot Conversion

Nếu pilot thành công (≥4/5 KPIs met):
- Chuyển sang subscription: ₫[X]/tháng (platform + support)
- Thêm use cases: ₫[X]/use case (implementation)
- Outcome-based option: [X]% of verified savings

### 6.3 No-Success Guarantee

Nếu pilot KHÔNG đạt KPIs (≤2/5 met):
- Không thu outcome bonus
- Giảm [X]% implementation fee
- Free 1 tháng extension để đạt targets

---

## 7. Assumptions & Dependencies

### Assumptions
- Customer provides API access to source systems within Week 1
- Dedicated environment (cloud/on-prem) available by Week 2
- Domain expert available ≥50% allocation
- Data quality sufficient for automation (≥90% structured)

### Dependencies
- [System A] API documentation and credentials
- [System B] read access for data extraction
- VPN/network access for FPT team
- UAT environment separate from production

---

## 8. Risk Management

| Risk | Probability | Impact | Mitigation | Owner |
|------|-------------|--------|------------|-------|
| API access delayed | Medium | High | Start with mock data; parallel track | Customer IT |
| Data quality issues | Medium | Medium | Data quality sprint in Week 1-2 | Joint |
| Scope creep | High | Medium | Strict change control; defer to Phase 2 | PM |
| Key person unavailable | Low | High | Cross-training; documentation | Both |

---

## 9. Governance

- **Weekly status meeting:** Every [Day], [Time] (30 min)
- **Bi-weekly steering:** Every 2 weeks (1 hour, with sponsors)
- **Escalation path:** PM → Engagement Manager → VP
- **Change request process:** Written CR → impact assessment → approval → execute
- **Communication:** Slack/Teams channel + weekly email digest

---

## 10. Next Steps

| # | Action | Owner | Deadline |
|---|--------|-------|----------|
| 1 | Review & approve proposal | Customer | [Date] |
| 2 | Sign pilot agreement | Both | [Date] |
| 3 | Kick-off meeting | FPT | [Date] |
| 4 | Provide system access | Customer | [Date] |
| 5 | Begin diagnostic workshop | FPT | [Date] |

---

## Acceptance

| Party | Name | Title | Signature | Date |
|-------|------|-------|-----------|------|
| FPT IS | [Name] | [Title] | _________ | ___/___/2026 |
| [Customer] | [Name] | [Title] | _________ | ___/___/2026 |

---

*This proposal is confidential and intended solely for [Customer Name]*
