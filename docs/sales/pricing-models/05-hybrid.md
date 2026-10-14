# Pricing Model 05: Hybrid

> **Model type:** Base subscription + variable usage + outcome bonus (combined)
> **Best for:** Enterprise customers wanting predictability with upside alignment; complex multi-department deployments; customers transitioning between models
> **Revenue predictability:** Medium-High (base is predictable; variable components bounded)
> **Customer risk:** Low-Medium (base cost known; variable bounded by caps)
> **FPT IS risk:** Medium (base covers costs; bonus rewards performance)

---

## 1. Model Overview

The Hybrid model combines the best elements of subscription, usage-based, and outcome-based pricing into a single contract structure. It provides cost predictability through a subscription base, flexibility through usage-based components, and incentive alignment through outcome bonuses. This is AgentOps's recommended model for enterprise customers with complex, multi-department deployments.

### 1.1 Philosophy
- **Best of all worlds:** Predictability + flexibility + alignment in one contract
- **Graduated commitment:** Base covers essentials; variable scales with growth; bonus rewards success
- **Complexity justified:** For large deployments where single-model pricing leaves value on the table
- **Evolution-ready:** Components can be reweighted as relationship matures

### 1.2 Structure

```
Monthly_Fee = Base_Subscription + Usage_Variable + Quarterly_Outcome_Bonus/3

Where:
- Base_Subscription = Fixed monthly fee (covers platform + support + included capacity)
- Usage_Variable = Metered consumption above included allowances
- Quarterly_Outcome_Bonus = Performance bonus calculated quarterly, amortized monthly for forecasting
```

### 1.3 When to Recommend
- Enterprise customer with 3+ departments using the platform
- Mix of steady-state workloads (subscription) and variable workloads (usage)
- Customer wants outcome alignment but also needs budget predictability
- Multi-year strategic engagement with expansion roadmap
- Customer transitioning from pure subscription and wants to add outcome component
- Complex deployment with different pricing needs per use case

---

## 2. Component Design

### 2.1 Base Subscription Component (40–60% of expected total)

The base subscription covers platform access, included capacity, and support. It is sized to cover FPT IS operational costs and provide budget predictability to the customer.

| Component | Sizing Method | Typical Range (VND/month) |
|-----------|--------------|--------------------------|
| Platform access | Per tier (Professional/Enterprise/Sovereign) | 30M – 200M |
| Included AI tokens | 80% of expected steady-state usage | Varies |
| Included workflow runs | 80% of expected steady-state volume | Varies |
| Included storage | Expected storage + 20% buffer | Varies |
| Support level | Per SLA tier | Included |
| Training allocation | Per agreement | Included |
| Quarterly optimization | Standard | Included |

**Sizing formula:**
```
Base_Subscription = Equivalent_Full_Subscription × 0.65
                  = (Platform_Tier + Expected_Steady_Usage_Cost) × 0.65
```

The 0.65 multiplier accounts for the fact that usage above included allowances and outcome bonuses will generate additional revenue.

### 2.2 Usage Variable Component (20–35% of expected total)

Usage charges apply only to consumption ABOVE included allowances in the base subscription.

| Metric | Included in Base | Overage Rate | Cap Option |
|--------|-----------------|--------------|-----------|
| AI tokens (input) | `[N]`M/month | ₫50/1K tokens | Monthly cap available |
| AI tokens (output) | `[N]`M/month | ₫150/1K tokens | Monthly cap available |
| Workflow executions | `[N]`K/month | ₫1,500/run | Monthly cap available |
| Document processing | `[N]`K pages/month | ₫500/page | Monthly cap available |
| Storage | `[N]` GB | ₫5,000/GB/month | No cap (grows with data) |
| Cross-region transfer | `[N]` GB | ₫5,000/GB | Monthly cap available |

**Overage cap options:**
- **No cap:** Usage charges unlimited (maximum flexibility, risk of bill shock)
- **Soft cap:** Alert at cap; continue service; require acknowledgment to exceed
- **Hard cap:** Service throttled at cap; no overage charges
- **Percentage cap:** Overage capped at X% of base subscription (e.g., 50%)

### 2.3 Outcome Bonus Component (15–30% of expected total)

Outcome bonuses are calculated quarterly and paid in arrears. They reward measurable business outcomes achieved through the platform.

| KPI Type | Measurement | Bonus Formula | Quarterly Cap |
|----------|-------------|---------------|--------------|
| Cost savings | Before/after comparison | 10–15% of demonstrated savings | 2× monthly base |
| Error reduction | Error rate improvement | ₫1M per percentage point | 1.5× monthly base |
| Speed improvement | Processing time reduction | ₫2M per day saved (aggregate) | 1.5× monthly base |
| Revenue uplift | Incremental revenue | 5–10% of attributable revenue | 3× monthly base |
| Adoption metrics | User engagement, automation rate | ₫500K per point above target | 1× monthly base |

**Total quarterly bonus cap:** Sum of individual KPI caps, further capped at 4× monthly base subscription.

---

## 3. Pricing Formula (Complete)

### 3.1 Monthly Bill

```
Monthly_Bill = Base_Subscription
             + Σ(max(0, Usage_i - Included_i) × Overage_Rate_i)
             + min(Overage_Total, Overage_Cap)

Quarterly_Bonus = Σ(min(KPI_i_Bonus, KPI_i_Cap))
                = min(Total_KPI_Bonuses, Total_Quarterly_Cap)
```

### 3.2 Annual Revenue Projection

```
Annual_Revenue = (Base_Subscription × 12)
              + (Expected_Monthly_Overage × 12)
              + (Expected_Quarterly_Bonus × 4)

Typical split:
- Base: 50% of annual revenue (predictable)
- Usage: 25% of annual revenue (variable but bounded)
- Bonus: 25% of annual revenue (performance-dependent)
```

---

## 4. Worked Examples

### 4.1 Scenario: Large Retailer (FPT Shop — 3 Departments)

**Departments:** Finance (reconciliation), Operations (loss detection), Customer Service (support automation)

**Base subscription:** Enterprise tier, 3 domains
- Platform: ₫150,000,000/month
- Included: 200M tokens, 100K workflow runs, 50K documents, 500GB storage
- Support: 24×7, 1h P1 response
- Training: 10 Foundation + 5 Professional certifications

**Usage variable (typical month):**
- Tokens over allowance: 50M input × ₫50/1K + 15M output × ₫150/1K = ₫2,500,000 + ₫2,250,000 = ₫4,750,000
- Workflow runs over allowance: 20K × ₫1,500 = ₫30,000,000
- Documents over allowance: 10K × ₫500 = ₫5,000,000
- Overage cap (50% of base): ₫75,000,000

**Actual overage:** ₫39,750,000 (within cap)

**Quarterly outcome bonus:**
- Finance cost savings: ₫135M/quarter × 12% = ₫16,200,000 (cap: ₫300M → OK)
- Operations loss recovery: ₫500M recovered × 8% = ₫40,000,000 (cap: ₫300M → OK)
- Customer Service CSAT improvement: 5 points × ₫2M = ₫10,000,000 (cap: ₫225M → OK)
- Total quarterly bonus: ₫66,200,000 (cap: 4× base = ₫600M → OK)

**Monthly amortized total:** ₫150M + ₫39.75M + ₫66.2M/3 = ₫211,817,000/month
**Annual:** ~₫2,542,000,000/year

**Comparison:**
- Pure subscription (Enterprise): ₫150M × 12 = ₫1,800M/year (FPT IS earns less)
- Pure usage-based: ~₫2,200M/year (customer has no predictability)
- Hybrid: ₫2,542M/year (FPT IS earns more; customer gets alignment + predictability)

### 4.2 Scenario: Financial Institution (Multi-department, Sovereign)

**Departments:** Treasury, Risk, Compliance, Operations, Customer Banking (5 domains)

**Base subscription:** Sovereign tier
- Platform: ₫400,000,000/month
- Included: 500M tokens, 300K workflow runs, 200K documents, 2TB storage
- Multi-region: VN + backup (included)
- Support: 24×7 dedicated team (3 engineers)
- Compliance: Full package (SBV, EU AI Act, Vietnam Cybersecurity Law)

**Usage variable (typical month):**
- Tokens over: 100M × ₫50/1K + 30M × ₫150/1K = ₫5M + ₫4.5M = ₫9,500,000
- Workflow runs over: 50K × ₫1,500 = ₫75,000,000
- Documents over: 30K × ₫500 = ₫15,000,000
- Overage cap (40% of base): ₫160,000,000
- Actual overage: ₫99,500,000 (within cap)

**Quarterly outcome bonus:**
- Treasury optimization: ₫2B savings × 10% = ₫200,000,000 (cap: ₫800M → OK)
- Risk detection improvement: 15 points × ₫5M = ₫75,000,000 (cap: ₫600M → OK)
- Compliance penalty avoidance: ₫5B avoided × 5% = ₫250,000,000 (cap: ₫800M → OK)
- Operations efficiency: ₫800M savings × 12% = ₫96,000,000 (cap: ₫600M → OK)
- Total quarterly bonus: ₫621,000,000 (cap: 4× base = ₫1,600M → OK)

**Monthly amortized total:** ₫400M + ₫99.5M + ₫621M/3 = ₫706,500,000/month
**Annual:** ~₫8,478,000,000/year

---

## 5. Component Reweighting Over Time

### 5.1 Maturity-Based Evolution

| Phase | Base % | Usage % | Bonus % | Rationale |
|-------|--------|---------|---------|-----------|
| Year 1 (proving) | 60% | 30% | 10% | High base for predictability; low bonus while establishing baselines |
| Year 2 (scaling) | 50% | 25% | 25% | Balanced; outcomes proven; bonus meaningful |
| Year 3+ (optimized) | 40% | 20% | 40% | Shift toward outcome alignment; base covers costs only |

### 5.2 Annual Review Process

At each annual review:
1. Analyze actual split (base vs usage vs bonus)
2. If usage consistently < included allowances → reduce base, increase included
3. If bonus consistently at cap → increase cap or shift more weight to bonus
4. If usage highly variable → increase usage component flexibility
5. Propose reweighting for next year (mutual agreement required)

---

## 6. Customer-Fit Guidance

### 6.1 Ideal Customer Profile

- Large enterprise (₫5T+ revenue) with multiple departments
- Mix of steady-state and variable workloads
- Sophisticated procurement team comfortable with complex pricing
- C-suite sponsor who values outcome alignment
- Multi-year strategic relationship (not transactional)
- Strong data culture (can measure outcomes reliably)

### 6.2 Complexity Justification

The hybrid model adds contract complexity. Justify when:
- Annual contract value > ₫1B (worth the negotiation effort)
- 3+ departments with different usage patterns
- Customer explicitly requests outcome alignment + predictability
- Competitive situation where hybrid differentiates vs. pure subscription competitors

### 6.3 Simplification Options

If customer finds hybrid too complex:
- **Option A:** Subscription + outcome bonus only (drop usage variable; include generous allowances)
- **Option B:** Subscription + usage only (drop outcome bonus; simpler measurement)
- **Option C:** Start with subscription; add outcome bonus after 6 months (phased approach)

---

## 7. Contract Terms Specific to This Model

- **Minimum term:** 12 months (24 months recommended for full value realization)
- **Billing:** Base monthly in advance; usage monthly in arrears; bonus quarterly in arrears
- **Annual review:** Mandatory component reweighting review at each anniversary
- **Component changes:** By mutual written agreement; 60-day notice for next billing cycle
- **Overage cap changes:** Customer may adjust cap monthly (increase immediate; decrease 30-day notice)
- **KPI changes:** Annual review only; mid-year changes require both parties' agreement
- **Termination:** 90-day notice; early termination fee = remaining base subscription × 50%

---

## 8. Internal Guidance (Sales Team)

### 8.1 Deal Structuring Checklist

- [ ] Identify steady-state workloads (→ base subscription sizing)
- [ ] Identify variable/burst workloads (→ usage component sizing)
- [ ] Identify measurable outcomes (→ bonus KPI selection)
- [ ] Model 3 scenarios: conservative, expected, optimistic
- [ ] Ensure base covers FPT IS operational costs (margin ≥ 45% on base alone)
- [ ] Ensure total expected revenue ≥ equivalent subscription pricing
- [ ] Get Finance approval on bonus cap structure
- [ ] Get Legal approval on measurement methodology

### 8.2 Pricing Authority

| Decision | Approver |
|----------|----------|
| Base subscription (within tier range) | Account Executive |
| Overage rates (within standard range) | Account Executive |
| Overage cap percentage | Sales Director |
| Bonus KPIs and rates | Solution Architect + Sales Director |
| Total quarterly bonus cap > 4× base | VP Sales |
| Component reweighting | Sales Director |

### 8.3 Win Rate Data

Based on Phase 2 pilot engagements:
- Hybrid model win rate: 72% (vs. 58% for pure subscription in competitive deals)
- Average deal size: 1.8× larger than equivalent subscription deal
- Customer retention at 12 months: 94% (vs. 82% for subscription-only)
- Expansion rate: 45% of hybrid customers expand within 12 months

The hybrid model is the **enterprise sweet spot**. It wins competitive deals by offering what no pure-play competitor can: predictability + flexibility + alignment in a single contract. Recommend as default for all enterprise deals > ₫1B annual value.
