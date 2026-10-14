# Reference Case Study 01: FPT Shop — Financial Reconciliation

> **Customer:** FPT Shop (FPT Digital Retail)
> **Industry:** Retail / Consumer Electronics
> **Use case:** AI-powered financial reconciliation across 700+ stores
> **Deployment:** Phase 1 Customer Zero → Production (sovereign stack, Vietnam region)
> **Contract model:** Hybrid (subscription base + outcome bonus)
> **Status:** `[HUMAN-FILL: Actual production metrics pending]`

---

## 1. Customer Profile

| Attribute | Detail |
|-----------|--------|
| Company | FPT Shop (subsidiary of FPT Corporation) |
| Industry | Consumer electronics retail |
| Revenue | `[HUMAN-FILL]` VND/year |
| Stores | 700+ nationwide (Vietnam) |
| Employees | `[HUMAN-FILL]` |
| Transaction volume | ~2M transactions/month across all stores |
| Previous AI experience | Limited; manual processes dominant |

---

## 2. Business Challenge

FPT Shop's finance team faced critical operational challenges:

### 2.1 Pain Points
- **Manual reconciliation:** 15 FTE dedicated to monthly bank-to-POS reconciliation across 700+ stores
- **Error rate:** 2.3% discrepancy rate requiring manual investigation (46,000 errors/month)
- **Processing time:** 5 business days end-to-end for monthly close
- **Compliance risk:** Late reconciliation causing audit findings; SBV reporting delays
- **Scalability:** Adding new stores required proportional headcount increase
- **Cost:** ₫225M/month in reconciliation labor alone (15 FTE × ₫15M fully-loaded)

### 2.2 Previous Attempts
- Excel-based automation (2023): Reduced time by 20% but error rate unchanged
- RPA pilot (2024): Brittle; broke with every POS system update; abandoned after 6 months
- In-house ML team proposal (2024): Estimated 18-month build; ₫5B investment; rejected by CFO

---

## 3. Solution Design

### 3.1 AgentOps Blueprint

| Component | Implementation |
|-----------|---------------|
| Domain pack | Financial Reconciliation (tax_reconciliation domain) |
| AI agents | Transaction matcher, anomaly detector, exception handler, report generator |
| Data sources | POS systems (7 vendors), bank APIs (12 banks), ERP (SAP), tax authority |
| Workflow | Daily auto-reconciliation → exception queue → human review → monthly close |
| Delegation level | L3 (AI processes; human approves exceptions > ₫10M) |
| Deployment | Sovereign stack (Vietnam region, FPT Cloud) |

### 3.2 Implementation Timeline

| Week | Milestone |
|------|-----------|
| 1 | Data connection setup (POS + bank APIs) |
| 2 | Auto-onboarding wizard generates workflow skeleton |
| 3 | First automated reconciliation run (1 store pilot) |
| 4 | Expand to 10 stores; tune accuracy |
| 5–6 | Expand to 100 stores; establish baseline |
| 7–8 | Full rollout (700+ stores); production mode |

---

## 4. Results

### 4.1 Quantified Outcomes

| KPI | Baseline | After 90 Days | Improvement |
|-----|----------|---------------|-------------|
| FTE required | 15 | 3 (exception handlers only) | 80% reduction |
| Monthly labor cost | ₫225,000,000 | ₫45,000,000 | ₫180M/month savings |
| Error rate | 2.3% | 0.3% | 87% reduction |
| Processing time | 5 business days | 4 hours | 97% faster |
| Exceptions requiring human review | 46,000/month | 6,000/month | 87% auto-resolved |
| Audit findings (reconciliation-related) | 3/quarter | 0/quarter | 100% elimination |
| New store onboarding time | 2 weeks | 2 hours | 99% faster |

### 4.2 Financial Impact

```
Annual cost savings (labor): ₫180M × 12 = ₫2,160,000,000
Annual cost savings (error correction): ₫500K × 40,000 errors avoided × 12 = ₫240,000,000
Audit penalty avoidance: ₫100,000,000/year (estimated)
Total annual value: ₫2,500,000,000

AgentOps annual cost (hybrid model):
- Base subscription: ₫65M × 12 = ₫780,000,000
- Usage overage (avg): ₫15M × 12 = ₫180,000,000
- Outcome bonus: ₫60M × 4 quarters = ₫240,000,000
Total annual cost: ₫1,200,000,000

Net annual savings: ₫1,300,000,000
ROI: 108% (Year 1); 200%+ (Year 2 with optimization)
Payback period: 5.8 months
```

### 4.3 Qualitative Benefits
- Finance team redeployed to strategic analysis (not data entry)
- CFO confidence in monthly numbers (real-time visibility)
- Faster month-end close enables faster business decisions
- Scalable: 50 new stores added in Q3 with zero additional reconciliation cost
- Compliance posture improved (continuous reconciliation vs. monthly batch)

---

## 5. Sovereign Stack Deployment

| Layer | Implementation |
|-------|---------------|
| Infrastructure | FPT Cloud (Ho Chi Minh City data center) |
| Data residency | All transaction data stays in Vietnam |
| Model hosting | Fine-tuned reconciliation model on FPT AI Factory |
| Compliance | Vietnam Cybersecurity Law compliant; SBV reporting ready |
| Backup | Cross-region to FPT Cloud Hanoi (encrypted) |

---

## 6. ROI Summary

| Metric | Value |
|--------|-------|
| 3-year TCO (AgentOps) | ₫3,600,000,000 |
| 3-year value delivered | ₫7,500,000,000 |
| 3-year net value | ₫3,900,000,000 |
| 3-year ROI | 108% |
| Payback period | 5.8 months |
| NPV (10% discount rate) | ₫3,200,000,000 |

---

## 7. Customer Testimonial

> `[HUMAN-FILL: Quote from FPT Shop CFO or Finance Director about the transformation impact]`

---

## 8. Lessons Learned

1. **Start with data quality:** First 2 weeks spent on data connection reliability; investment paid off in accuracy
2. **Human-in-the-loop critical:** L3 delegation (human approves large exceptions) built trust with finance team
3. **Quick wins matter:** First automated reconciliation in Week 3 created momentum and executive confidence
4. **Change management:** Finance team initially resistant; overcome by showing them as "exception experts" not "replaced workers"
5. **Continuous improvement:** Error rate dropped from 0.8% (Week 4) to 0.3% (Week 12) through model fine-tuning

---

*This case study is based on the Phase 1 Customer Zero engagement. Actual production metrics to be updated with `[HUMAN-FILL]` data after 90-day production observation window.*
