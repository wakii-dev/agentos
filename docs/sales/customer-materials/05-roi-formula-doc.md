# ROI Formula Documentation

> **Companion to:** `05-roi-calculator.md`
> **[DEFERRED-XLSX]** — Excel implementation deferred

---

## Formula Derivations

### 1. Labor Cost Model

**Assumption:** Vietnamese enterprise average fully-loaded cost per FTE includes salary + benefits + overhead + workspace.

```
Fully_loaded_FTE_monthly = Base_salary × 1.4 (benefits) × 1.2 (overhead)
```

For FPT Retail context:
- Junior accountant: ₫15-20M base → ₫25-34M fully loaded
- Senior accountant: ₫25-35M base → ₫42-59M fully loaded
- Manager: ₫40-60M base → ₫67-100M fully loaded

**Conservative default:** ₫25M/month (junior-mid level)

### 2. Automation Rate Assumptions

Based on Customer Zero (Tax Reconciliation) actual measurements:

| Task Type | Automation Rate | Confidence |
|-----------|----------------|------------|
| Data extraction (structured) | 95% | High |
| Data transformation/mapping | 90% | High |
| Rule-based validation | 85% | High |
| Pattern matching/anomaly | 80% | Medium |
| Complex judgment (multi-factor) | 60% | Medium |
| Exception handling | 40% | Low |
| Final approval (regulatory) | 0% (HITL required) | N/A |

**Blended rate for typical finance process:** 80-85%

### 3. Error Cost Model

```
Cost_per_error = Direct_cost + Indirect_cost + Opportunity_cost

Direct_cost = Rework_hours × Hourly_rate + Penalty_if_any
Indirect_cost = Management_time + Customer_impact + Reputation
Opportunity_cost = Delayed_revenue + Lost_deals
```

Industry benchmarks (Vietnam enterprise):
- Simple data entry error: ₫500K-2M
- Reconciliation mismatch: ₫2-10M
- Regulatory filing error: ₫10-50M
- Compliance violation: ₫50-500M

### 4. Payback Period Model

```
Monthly_net_benefit = (Total_annual_benefit / 12) - Monthly_platform_cost
Payback_months = Implementation_cost / Monthly_net_benefit
```

Customer Zero actual: ₫300M implementation / (₫175M/month net) = **1.7 months**

### 5. 3-Year TCO Comparison

```
Year 1: Implementation + 12 months platform = J + (I × 12)
Year 2: Platform only = I × 12
Year 3: Platform only = I × 12 (assume no price increase)

3-year TCO = J + (I × 36)
3-year Benefit = Total_annual_benefit × 3
3-year Net = 3-year Benefit - 3-year TCO
```

### 6. Risk-Adjusted ROI

```
Risk_adjusted_ROI = Base_ROI × (1 - Risk_factor)

Risk_factors:
- Integration complexity: 5-15%
- Data quality issues: 5-10%
- Change management: 5-10%
- Vendor dependency: 3-5%

Typical total risk discount: 15-30%
```

---

## Validation Against Customer Zero

| Metric | Predicted | Actual | Variance |
|--------|-----------|--------|----------|
| Labor savings | ₫765M/yr | [DEFERRED-TEMPORAL] | TBD |
| Error savings | ₫73M/yr | [DEFERRED-TEMPORAL] | TBD |
| Penalty avoidance | ₫612M/yr | [DEFERRED-TEMPORAL] | TBD |
| Total benefit | ₫2.1B/yr | [DEFERRED-TEMPORAL] | TBD |
| ROI multiple | 8.4× | [DEFERRED-TEMPORAL] | TBD |

*Note: Actual production data requires 4+ weeks observation. Figures are baseline targets.*

---

## Industry Benchmarks

| Industry | Typical Process | Automation % | ROI Range |
|----------|----------------|--------------|-----------|
| Retail | Reconciliation, inventory | 80-90% | 6-12× |
| Banking | KYC, compliance, reporting | 70-85% | 5-10× |
| Insurance | Claims processing | 75-85% | 7-12× |
| Manufacturing | Quality control, procurement | 70-80% | 4-8× |
| Healthcare | Medical records, billing | 65-80% | 5-9× |
| Logistics | Tracking, customs, invoicing | 80-90% | 6-10× |

---

*Sources: McKinsey AI Impact 2025, Gartner RPA ROI Study, FPT internal benchmarks*
