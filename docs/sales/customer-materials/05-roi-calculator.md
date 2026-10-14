# ROI Calculator — AgentOps Implementation

> **[DEFERRED-XLSX]** — Excel version deferred; formulas documented below
> **Baseline:** Customer Zero (FPT Retail Tax Reconciliation) — ₫2.1B/year, 8.4× payback

---

## Input Parameters

| # | Parameter | Unit | Example (Customer Zero) |
|---|-----------|------|-------------------------|
| A | Số nhân sự hiện tại cho process | FTE | 3 |
| B | Số ngày/tháng cho process | days | 5 |
| C | Chi phí trung bình 1 FTE/tháng | ₫ | ₫25,000,000 |
| D | Tỷ lệ sai sót hiện tại | % | 3.2% |
| E | Chi phí trung bình 1 sai sót | ₫ | ₫5,000,000 |
| F | Số transactions/tháng | count | 50,000 |
| G | Phạt/penalty exposure per quý | ₫ | ₫180,000,000 |
| H | Tỷ lệ automation kỳ vọng | % | 85% |
| I | Chi phí platform/tháng | ₫ | ₫20,000,000 |
| J | Chi phí implementation (one-time) | ₫ | ₫300,000,000 |

---

## Formulas

### Annual Labor Savings

```
FTE_freed = A × H
Labor_savings_annual = FTE_freed × C × 12
```

Example: 3 × 85% × ₫25M × 12 = **₫765,000,000/năm**

### Annual Error Reduction Savings

```
Errors_before = F × 12 × D
Errors_after = F × 12 × D × (1 - H × 0.9)  // 90% of errors caught by automation
Errors_eliminated = Errors_before - Errors_after
Error_savings_annual = Errors_eliminated × E
```

Example: (50K×12×3.2%) - (50K×12×3.2%×23.5%) = 14,688 errors eliminated × ₫5M = **₫73,440,000** (simplified)

### Annual Penalty Avoidance

```
Penalty_savings_annual = G × 4 × H
```

Example: ₫180M × 4 × 85% = **₫612,000,000/năm**

### Time-to-Value Savings

```
Days_saved = B × H
Opportunity_cost_per_day = (monthly_revenue / 30) × margin_impact
Time_savings_annual = Days_saved × Opportunity_cost_per_day × 12
```

### Total Annual Benefit

```
Total_benefit = Labor_savings + Error_savings + Penalty_savings + Time_savings
```

### Total Annual Cost

```
Total_cost = (I × 12) + (J / 3)  // amortize implementation over 3 years
```

Example: (₫20M × 12) + (₫300M / 3) = **₫340,000,000/năm**

### ROI Metrics

```
Net_savings = Total_benefit - Total_cost
ROI_multiple = Total_benefit / Total_cost
Payback_months = J / (Total_benefit / 12 - I)
```

---

## Quick Estimate Table

| Process Complexity | FTE | Automation % | Typical Annual Savings | ROI Multiple |
|-------------------|-----|--------------|----------------------|--------------|
| Simple (1 domain, <10K tx/mo) | 1-2 | 70-80% | ₫200-500M | 3-5× |
| Medium (2-3 domains, 10-50K tx/mo) | 3-5 | 75-85% | ₫500M-2B | 5-8× |
| Complex (multi-domain, >50K tx/mo) | 5-10 | 80-90% | ₫2-5B | 8-15× |
| Enterprise (cross-BU, >100K tx/mo) | 10+ | 85-95% | ₫5-20B | 10-20× |

---

## Sensitivity Analysis

| Scenario | Automation % | Error Reduction | ROI |
|----------|-------------|-----------------|-----|
| Conservative | 60% | 70% | 4-5× |
| Base case | 80% | 85% | 7-9× |
| Optimistic | 90% | 95% | 12-15× |

---

## Non-quantifiable Benefits

- Audit trail compliance (avoid regulatory risk)
- Employee satisfaction (freed from repetitive work)
- Scalability (grow without proportional headcount)
- Speed-to-market (faster process changes)
- Knowledge retention (codified in workflows, not in people's heads)

---

## How to Use

1. Fill in Input Parameters (Section 1) with customer's actual numbers
2. Apply formulas to compute savings
3. Present conservative + base case scenarios
4. Compare with customer's current annual spend on the process
5. Highlight payback period (typically 3-6 months for medium complexity)

---

*See `05-roi-formula-doc.md` for detailed formula derivations and assumptions*
