# Customer Zero ROI Calculation — Tax Reconciliation FPTShop

> **Document ID:** CASAN-CZ-ROI-001
> **Version:** 1.0
> **Date:** 2026-05-23
> **Status:** Baseline methodology — actuals `[DEFERRED-TEMPORAL]`

---

## 1. Methodology

### Formula

```
Monthly Net Savings = Σ(Cost Reductions) - Σ(New Costs)

Where:
  Cost Reductions = FTE_savings + Penalty_reduction + Audit_savings + Opportunity_value
  New Costs = AI_API_cost + Compute_cost + Maintenance_FTE_cost
```

### Data Sources

| Input | Source | Confidence |
|-------|--------|-----------|
| FTE workload | Process mapping + team interviews | Medium (ESTIMATE) |
| Hourly rate | FPT Retail HR band (mid-level accountant) | High |
| Penalty history | Finance team quarterly reports | Medium (ESTIMATE) |
| API pricing | Anthropic published pricing (May 2026) | High |
| Compute cost | K8s cluster sizing estimate | Medium |
| Automation rate | Industry benchmark (Gartner 2025) + architecture analysis | Medium (ESTIMATE) |

---

## 2. Detailed Calculation

### 2.1 Cost Reductions (Monthly)

#### FTE Savings

```
Before: 12 FTE-days/month
After:   4 FTE-days/month (exceptions + review only)
Saved:   8 FTE-days/month

Value = 8 days × 8 hours × ₫312,500/hour = ₫20,000,000/month
```

#### Penalty Reduction

```
Before: ₫720,000,000/year = ₫60,000,000/month
Reduction rate: 90% (conservative — target 100%)
Value = ₫60,000,000 × 0.90 = ₫54,000,000/month
```

#### Audit Preparation Savings

```
Before: 10 days/year (2 weeks × 1 FTE)
After:   2 days/year (automated audit trail export)
Saved:   8 days/year

Value = 8 days × ₫2,500,000/day ÷ 12 months = ₫1,667,000/month
```

#### Opportunity Value (not included in conservative estimate)

```
Freed accountants can perform:
- Tax planning optimization (estimated ₫50M/year additional savings)
- Proactive compliance monitoring
- Cross-store variance analysis

Not included in ROI to keep estimate conservative.
```

### 2.2 New Costs (Monthly)

#### AI API Cost

```
Runs/day: 50 (700 stores ÷ 14 batches)
Tokens/run: 15,000 average
Model mix: 70% Haiku ($0.25/MTok) + 25% Sonnet ($3/MTok) + 5% Opus ($15/MTok)

Weighted cost/MTok = 0.70×$0.25 + 0.25×$3 + 0.05×$15 = $1.675/MTok
Daily tokens = 50 × 15,000 = 750,000
Daily cost = 0.75 MTok × $1.675 = $1.26/day
Monthly cost = $1.26 × 30 = $37.73 ≈ $38/month

In VND: $38 × 25,000 = ₫950,000/month
```

#### Compute Cost

```
Shared K8s cluster (3 worker nodes):
- AgentOps API pod: 0.5 vCPU, 1GB RAM
- Worker pod: 1 vCPU, 2GB RAM (Playwright)
- Temporal: shared infra

Allocated cost for tax_reconciliation: ~$150/month
In VND: $150 × 25,000 = ₫3,750,000/month
```

#### Maintenance (included in existing team — no incremental cost)

```
Platform team maintains all domain packs.
No incremental FTE for tax_reconciliation specifically.
Maintenance cost: ₫0 incremental/month
```

### 2.3 Net Monthly Savings

```
Savings:  ₫20,000,000 + ₫54,000,000 + ₫1,667,000 = ₫75,667,000
Costs:    ₫950,000 + ₫3,750,000                    = ₫4,700,000
Net:      ₫75,667,000 - ₫4,700,000                 = ₫70,967,000/month
Annual:   ₫70,967,000 × 12                          = ₫851,604,000/year
```

---

## 3. Sensitivity Analysis

### 3.1 Three Scenarios

| Parameter | Low (Pessimistic) | Mid (Base) | High (Optimistic) |
|-----------|-------------------|------------|-------------------|
| Automation rate | 60% | 85% | 95% |
| FTE-days saved | 5 | 8 | 10 |
| Penalty reduction | 70% | 90% | 100% |
| API cost multiplier | 2× (more Sonnet) | 1× | 0.7× (more Haiku) |
| Compute cost | $250/mo | $150/mo | $100/mo |

### 3.2 Scenario Outcomes

| Scenario | Monthly Savings | Monthly Cost | Net Monthly | Annual Net | Payback |
|----------|----------------|--------------|-------------|------------|---------|
| **Low** | ₫54,500,000 | ₫7,150,000 | ₫47,350,000 | ₫568,200,000 | 11 months |
| **Mid (Base)** | ₫75,667,000 | ₫4,700,000 | ₫70,967,000 | ₫851,604,000 | 7 months |
| **High** | ₫89,167,000 | ₫3,500,000 | ₫85,667,000 | ₫1,028,004,000 | 6 months |

### 3.3 Low Scenario Breakdown

```
FTE saved: 5 days × 8h × ₫312,500 = ₫12,500,000
Penalty: ₫60M × 70% = ₫42,000,000
Audit: same ₫1,667,000 (not sensitive to automation rate)
Total savings: ₫56,167,000

API cost: $38 × 2 = $76 → ₫1,900,000
Compute: $250 → ₫6,250,000
Total cost: ₫8,150,000

Net: ₫48,017,000/month = ₫576,204,000/year
```

### 3.4 Break-Even Analysis

```
Fixed investment: ₫500,000,000
Monthly net (worst case): ₫47,350,000

Break-even = ₫500M ÷ ₫47.35M = 10.6 months (worst case)
Break-even = ₫500M ÷ ₫70.97M = 7.0 months (base case)
Break-even = ₫500M ÷ ₫85.67M = 5.8 months (best case)
```

---

## 4. Payback Period

| Scenario | Initial Investment | Monthly Net | Payback Period |
|----------|-------------------|-------------|----------------|
| Low | ₫500M | ₫47.4M | 10.6 months |
| **Mid (Base)** | **₫500M** | **₫71.0M** | **7.0 months** |
| High | ₫500M | ₫85.7M | 5.8 months |

### NPV Analysis (3-year horizon, 12% discount rate)

```
NPV = -Investment + Σ(Monthly_Net / (1 + r/12)^n) for n=1..36

Low:  NPV = -500M + 47.35M × 30.11 (annuity factor) = ₫925M
Mid:  NPV = -500M + 70.97M × 30.11 = ₫1,637M
High: NPV = -500M + 85.67M × 30.11 = ₫2,079M
```

---

## 5. Assumptions (Clearly Marked)

| # | Assumption | Basis | Risk if Wrong |
|---|-----------|-------|---------------|
| A1 | 85% automation rate achievable | Architecture analysis + Gartner benchmark | If 60%: payback extends to 11 months |
| A2 | ₫2.5M/day accountant cost | FPT Retail HR mid-band | ±20% doesn't materially change ROI |
| A3 | 90% penalty reduction | Assumes timely filing with AI assistance | If only 70%: -₫18M/year impact |
| A4 | Claude API pricing stable | Anthropic May 2026 published rates | Historical trend: prices decrease |
| A5 | No incremental maintenance FTE | Shared platform team | If dedicated 0.5 FTE: -₫75M/year |
| A6 | 700 stores constant | Current store count | Growth increases ROI (more volume, same fixed cost) |
| A7 | Exchange rate ₫25,000/$ | Current rate | ±10% affects only AI cost line (minor) |
| A8 | Initial investment ₫500M | 2 engineers × 3 months fully loaded | If 4 months: payback extends 1 month |

---

## 6. Comparison with Alternatives

| Alternative | Annual Cost | Capability | vs. AgentOps |
|-------------|-------------|-----------|--------------|
| Hire 3 more accountants | ₫900M/year | Linear scaling only | AgentOps: -₫60M/year + better accuracy |
| RPA (UiPath/AA) | ₫400M/year (license + dev) | Brittle; no AI matching | AgentOps: handles fuzzy matching |
| Custom ETL + rules engine | ₫600M (one-time) + ₫200M/year | No learning; high maintenance | AgentOps: adapts to new patterns |
| **AgentOps (this proposal)** | **₫68M/year (infra only)** | **AI matching + governance** | **Best ROI** |

---

## 7. Risk-Adjusted ROI

Applying probability-weighted scenarios:

```
Expected Value = P(low) × Low + P(mid) × Mid + P(high) × High
             = 0.20 × ₫568M + 0.60 × ₫852M + 0.20 × ₫1,028M
             = ₫113.6M + ₫511.2M + ₫205.6M
             = ₫830.4M/year (risk-adjusted annual net savings)
```

**Risk-adjusted payback: 7.2 months**

---

## Appendix: Validation Plan

Once production data is available (`[DEFERRED-TEMPORAL]`):

1. **Week 4:** Compare actual runs/day vs. 50 target
2. **Week 4:** Measure actual tokens/run vs. 15K estimate
3. **Week 8:** Calculate actual auto-reconciliation rate vs. 85% target
4. **Week 8:** Measure actual time-to-close vs. 1.5 day target
5. **Week 12:** First penalty cycle — verify ₫0 penalties
6. **Week 16:** Full ROI recalculation with actuals → update this document
