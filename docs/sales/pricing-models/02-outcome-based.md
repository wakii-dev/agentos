# Pricing Model 02: Outcome-Based

> **Model type:** Fee floor (minimum subscription) + outcome bonus (% of demonstrated value)
> **Best for:** Customers wanting aligned incentives; C-suite strategic initiatives; high-value use cases with measurable ROI
> **Revenue predictability:** Medium (base is predictable; bonus varies quarterly)
> **Customer risk:** Very low (pays more only when getting more value)
> **FPT IS risk:** High (must deliver measurable outcomes to earn full revenue)

---

## 1. Model Overview

The Outcome-Based model is AgentOps's signature AI-native pricing approach. It fundamentally aligns FPT IS incentives with customer success: we earn more only when the customer demonstrably achieves measurable business outcomes.

### 1.1 Philosophy
- **Skin in the game:** FPT IS revenue directly tied to customer outcomes
- **Trust builder:** Demonstrates confidence in our platform's ability to deliver
- **Long-term alignment:** Both parties benefit from continuous improvement
- **Transparency:** All measurements independently verifiable

### 1.2 Structure

```
Total Monthly Fee = Fee Floor (guaranteed minimum) + Outcome Bonus (variable, quarterly)
```

The Fee Floor covers infrastructure and operational costs, ensuring FPT IS sustainability regardless of outcome timing. The Outcome Bonus rewards actual value delivery.

### 1.3 When to Recommend
- Customer has clear, measurable KPIs (cost savings, error reduction, speed improvement, revenue uplift)
- C-suite sponsor who thinks in business outcomes, not technology features
- Use case with established baseline (can measure before/after)
- Customer willing to share outcome data transparently
- High-value use case where 10–20% of savings still represents significant FPT IS revenue
- Customer has been on subscription tier for 3+ months and value is proven

---

## 2. Fee Floor Design

### 2.1 Fee Floor Calculation

The fee floor is set at 40–60% of equivalent subscription tier pricing, ensuring FPT IS covers operational costs even if outcome measurement is delayed.

```
Fee_Floor = Equivalent_Subscription_Tier × Floor_Percentage

Where:
- Floor_Percentage = 40% (aggressive, high-confidence use case)
                   = 50% (standard)
                   = 60% (conservative, new use case type)
```

### 2.2 Fee Floor Components

| Component | Included in Floor | Notes |
|-----------|------------------|-------|
| Platform infrastructure | Yes | Compute, storage, networking |
| AI model inference | Yes | Token consumption up to agreed budget |
| Monitoring & alerting | Yes | 24×7 observability |
| Basic support (8×5) | Yes | Standard response times |
| Self-healing automation | Yes | Auto-recovery, auto-scaling |
| Quarterly optimization | Yes | Performance tuning |
| Premium support (24×7) | Optional add-on | Not in floor |
| Dedicated CSM | Optional add-on | Not in floor |

### 2.3 Fee Floor Examples

| Use Case | Equivalent Subscription | Floor % | Monthly Fee Floor (VND) |
|----------|------------------------|---------|------------------------|
| Financial reconciliation (500K txn) | Professional ₫65M | 50% | ₫32,500,000 |
| Document processing (50K docs) | Professional ₫55M | 50% | ₫27,500,000 |
| Loss detection (200 stores) | Enterprise ₫180M | 45% | ₫81,000,000 |
| Cross-domain orchestration | Enterprise ₫250M | 55% | ₫137,500,000 |

---

## 3. Outcome Bonus Design

### 3.1 Bonus Formula

```
Quarterly_Bonus = Σ(KPI_i_Value × Bonus_Rate_i), capped at Bonus_Cap

Where:
- KPI_i_Value = Measured improvement for KPI i (in VND or units)
- Bonus_Rate_i = Agreed percentage or per-unit rate for KPI i
- Bonus_Cap = Maximum bonus per quarter (typically 2–4× monthly fee floor)
```

### 3.2 Common KPI Types & Bonus Rates

| KPI Category | Measurement | Typical Bonus Rate | Typical Cap |
|-------------|-------------|-------------------|-------------|
| **Cost savings** (labor, error correction, manual processing) | Before/after FTE hours × hourly rate | 10–20% of savings | 3× monthly floor |
| **Error reduction** (reconciliation errors, document errors) | Error count baseline vs current | ₫500K–₫2M per percentage point | 2× monthly floor |
| **Speed improvement** (processing time, cycle time) | P95 time reduction | ₫1M–₫5M per hour saved (aggregate) | 2× monthly floor |
| **Revenue uplift** (cross-sell, upsell, retention) | Incremental revenue attributable to AI | 3–8% of incremental revenue | 4× monthly floor |
| **Compliance improvement** (audit findings, penalties avoided) | Penalty cost avoided | 5–15% of penalties avoided | 3× monthly floor |
| **Customer satisfaction** (NPS, CSAT, resolution time) | Score improvement × customer base | ₫200K–₫1M per point × 1000 customers | 2× monthly floor |

### 3.3 Bonus Calculation Example

**Scenario:** Financial reconciliation for FPT Shop (500K transactions/month)

**Baseline (established in first 30 days):**
- Manual reconciliation: 12 FTE × ₫15M/month = ₫180M/month labor cost
- Error rate: 2.3% (11,500 errors/month requiring manual correction)
- Processing time: 5 business days end-to-end

**After 1 quarter of AgentOps operation:**
- Manual reconciliation: 3 FTE × ₫15M/month = ₫45M/month (₫135M/month savings)
- Error rate: 0.4% (2,000 errors/month) — 82% reduction
- Processing time: 4 hours end-to-end

**Bonus calculation:**
```
Cost savings bonus = ₫135M × 3 months × 15% = ₫60,750,000
Error reduction bonus = (2.3% - 0.4%) × 100 × ₫1M = ₫19,000,000 (per quarter)
Speed bonus = (5 days - 0.5 days) × ₫3M per day saved = ₫13,500,000 (per quarter)

Total quarterly bonus = ₫93,250,000
Cap check: 3× monthly floor = 3 × ₫32,500,000 = ₫97,500,000
Final bonus: ₫93,250,000 (within cap) ✓
```

**Total quarterly revenue:** ₫32,500,000 × 3 + ₫93,250,000 = ₫190,750,000
**Annualized:** ~₫763,000,000/year (vs. ₫390M/year on pure subscription)

---

## 4. Measurement Protocol

### 4.1 Baseline Establishment

| Step | Timeline | Deliverable | Owner |
|------|----------|-------------|-------|
| Data collection setup | Week 1–2 | Automated metrics pipeline | FPT IS |
| Historical data import | Week 2–3 | 6-month historical baseline | Customer provides |
| Baseline calculation | Week 3–4 | Baseline Report (signed) | Joint |
| KPI agreement | Week 4 | KPI Appendix (signed) | Joint |

### 4.2 Ongoing Measurement

- **Automated collection:** Platform captures all relevant metrics continuously
- **Dashboard:** Real-time outcome dashboard accessible to both parties
- **Monthly snapshot:** Informal progress check (no billing impact)
- **Quarterly formal report:** Official measurement for bonus calculation
- **Annual recalibration:** Baseline reset if business conditions materially change (>30%)

### 4.3 Dispute Resolution

| Disagreement Level | Resolution | Timeline |
|-------------------|------------|----------|
| < 5% variance | Accept higher number (benefit of doubt to Customer) | Immediate |
| 5–15% variance | Joint review of measurement methodology | 5 business days |
| 15–25% variance | Independent auditor (cost split 50/50) | 15 business days |
| > 25% variance | Escalate to Steering Committee; auditor binding | 30 business days |

---

## 5. Risk Mitigation

### 5.1 FPT IS Risk Controls

| Risk | Mitigation |
|------|-----------|
| Customer doesn't adopt (low utilization) | Minimum 80% adoption rate clause; CSM-driven enablement |
| Baseline inflated (makes improvement look smaller) | Independent baseline verification; historical data audit |
| External factors improve metrics (not AI-driven) | Control group methodology; attribution model agreed upfront |
| Customer churns after bonus period | 12-month minimum term; bonus clawback if churn within 6 months |
| Measurement gaming | Automated collection (not self-reported); audit rights |

### 5.2 Customer Risk Controls

| Risk | Mitigation |
|------|-----------|
| FPT IS under-invests (collects floor, ignores outcomes) | Quarterly review with improvement targets; termination right if no improvement in 2 quarters |
| Bonus calculation opaque | Full transparency; Customer dashboard access; audit rights |
| Costs escalate unexpectedly | Bonus cap per quarter; total annual cap option |
| Lock-in (hard to switch if outcome-dependent) | Data portability; workflow export; 90-day transition assistance |

---

## 6. Transition from Subscription

### 6.1 Migration Path

```
Month 1–3: Subscription tier (prove value, establish baseline)
Month 4: Propose outcome-based model (show projected savings)
Month 5: Baseline establishment period (30 days)
Month 6+: Outcome-based pricing active
```

### 6.2 Conversion Incentive

Offer customers migrating from subscription to outcome-based:
- **First quarter:** Bonus cap reduced to 1× floor (limits FPT IS upside while proving model)
- **Fee floor discount:** 10% below calculated floor for first 6 months
- **Guarantee:** If outcome-based total < subscription equivalent in first 2 quarters, Customer pays only outcome-based amount (no penalty)

---

## 7. Contract Terms Specific to This Model

- **Minimum term:** 12 months (outcome measurement needs time)
- **Billing:** Fee floor monthly in advance; bonus quarterly in arrears
- **Baseline lock:** Baseline locked for 12 months; annual recalibration thereafter
- **KPI changes:** By mutual written agreement only; 30-day notice
- **Audit rights:** Customer may audit measurement once per year (at own cost); FPT IS provides full data access
- **Termination:** 90-day notice; no early termination fee after month 12; bonus earned through termination date paid in full

---

## 8. Internal Guidance (Sales Team)

### 8.1 Qualification Criteria (must meet ALL)

- [ ] Customer has measurable KPIs with clear before/after
- [ ] C-suite or VP-level sponsor (budget authority for variable spend)
- [ ] Customer willing to share outcome data (transparency requirement)
- [ ] Use case has proven value in similar deployments (or 3-month subscription pilot first)
- [ ] Estimated annual bonus potential ≥ ₫200M (worth the measurement overhead)

### 8.2 Pricing Authority

| Decision | Approver |
|----------|----------|
| Floor percentage (40–60%) | Sales Director |
| Bonus rate (within standard range) | Account Executive |
| Bonus rate (above standard range) | VP Sales |
| Custom KPI definition | Solution Architect + Sales Director |
| Bonus cap > 4× floor | CEO |

### 8.3 Revenue Recognition

- Fee floor: recognized monthly (standard SaaS recognition)
- Outcome bonus: recognized quarterly when measurement confirmed and Customer accepts report
- Disputed bonus: deferred until resolution

The outcome-based model is AgentOps's **strategic differentiator**. It demonstrates confidence, builds trust, and typically yields 50–100% higher total revenue than equivalent subscription pricing when outcomes are achieved. Prioritize this model for strategic accounts.
