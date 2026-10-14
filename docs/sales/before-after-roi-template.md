# Before/After Metrics & ROI Report Template

> **Version:** 1.0
> **Purpose:** Standardized template for measuring and reporting pilot outcomes.
> **Anchored to:** Customer Zero baseline methodology (Tax Reconciliation case study)

---

## Report Header

| Field | Value |
|-------|-------|
| Customer | `[CUSTOMER]` |
| Pilot ID | `PILOT-[YYYY]-[NNN]` |
| Use case | `[USE CASE NAME]` |
| Pilot duration | `[N]` weeks |
| Report date | `[DATE]` |
| Prepared by | `[FPT ENGAGEMENT LEAD]` |
| Reviewed by | `[CUSTOMER SPONSOR]` |

---

## 1. KPI Definitions

| KPI ID | Name | Unit | Measurement Method | Tool | Frequency |
|--------|------|------|-------------------|------|-----------|
| K1 | `[e.g., Processing time]` | `[hours/day]` | `[Automated timer]` | `[Dashboard]` | `[Daily]` |
| K2 | `[e.g., Error rate]` | `[%]` | `[Error count / total]` | `[Monitoring]` | `[Daily]` |
| K3 | `[e.g., FTE effort]` | `[FTE-days/month]` | `[Time tracking]` | `[HR system]` | `[Monthly]` |
| K4 | `[e.g., Cost per transaction]` | `[VND/txn]` | `[Total cost / volume]` | `[FinOps]` | `[Monthly]` |
| K5 | `[e.g., Customer satisfaction]` | `[NPS]` | `[Survey]` | `[Survey tool]` | `[Monthly]` |

---

## 2. Baseline Capture

### Methodology
- **Capture window:** `[N]` weeks (start: `[DATE]`, end: `[DATE]`)
- **Data source:** `[SYSTEM/TOOL]`
- **Sample size:** `[N]` observations
- **Exclusions:** `[Any periods excluded and why — holidays, outages, etc.]`
- **Validation:** Both parties reviewed and signed off on `[DATE]`

### Baseline Values

| KPI | Mean | Median | P95 | Min | Max | Std Dev | Confidence |
|-----|------|--------|-----|-----|-----|---------|-----------|
| K1 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K2 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K3 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K4 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K5 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |

---

## 3. After-State Measurement

### Methodology
- **Measurement window:** `[N]` weeks (start: `[DATE]`, end: `[DATE]`)
- **Steady-state criterion:** System operating ≥ 2 weeks without major changes
- **Data source:** Same as baseline (ensures comparability)
- **Sample size:** `[N]` observations

### After Values

| KPI | Mean | Median | P95 | Min | Max | Std Dev | Confidence |
|-----|------|--------|-----|-----|-----|---------|-----------|
| K1 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K2 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K3 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K4 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |
| K5 | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[V]` | `[H/M/L]` |

---

## 4. Improvement Summary

| KPI | Baseline (Mean) | After (Mean) | Δ Absolute | Δ Percentage | Target Met? |
|-----|----------------|-------------|-----------|-------------|-------------|
| K1 | `[V]` | `[V]` | `[V]` | `[X]`% | ✅ / ❌ |
| K2 | `[V]` | `[V]` | `[V]` | `[X]`% | ✅ / ❌ |
| K3 | `[V]` | `[V]` | `[V]` | `[X]`% | ✅ / ❌ |
| K4 | `[V]` | `[V]` | `[V]` | `[X]`% | ✅ / ❌ |
| K5 | `[V]` | `[V]` | `[V]` | `[X]`% | ✅ / ❌ |

**Overall:** `[N]`/`[N]` KPIs met target. Pilot verdict: **`[SUCCESSFUL / PARTIALLY / UNSUCCESSFUL]`**

---

## 5. ROI Calculation

### Cost of Solution (Annual Projection)

| Cost Item | Monthly (VND) | Annual (VND) | Notes |
|-----------|--------------|-------------|-------|
| Platform subscription | `[V]` | `[V]` | Per pricing tier |
| Implementation (amortized) | `[V]` | `[V]` | One-time cost ÷ 36 months |
| Customer team time | `[V]` | `[V]` | FTE allocation for AI ops |
| Training | `[V]` | `[V]` | Certification costs |
| **Total cost** | **`[V]`** | **`[V]`** | |

### Value Delivered (Annual Projection)

| Value Item | Monthly (VND) | Annual (VND) | Calculation |
|-----------|--------------|-------------|-------------|
| Labor savings | `[V]` | `[V]` | `[N]` FTE × avg salary × `[X]`% freed |
| Error reduction savings | `[V]` | `[V]` | `[N]` errors/month × ₫`[V]`/error avoided |
| Speed improvement value | `[V]` | `[V]` | `[N]` days saved × ₫`[V]`/day opportunity cost |
| Penalty avoidance | `[V]` | `[V]` | Historical penalty × reduction % |
| Revenue uplift (if applicable) | `[V]` | `[V]` | `[METHODOLOGY]` |
| **Total value** | **`[V]`** | **`[V]`** | |

### ROI Formula

```
ROI = (Annual Value - Annual Cost) / Annual Cost × 100%

Net Annual Benefit = Annual Value - Annual Cost = ₫[V]
ROI = [X]%
Payback Period = Total Implementation Cost / Monthly Net Benefit = [N] months
```

### ROI Summary

| Metric | Value |
|--------|-------|
| Annual cost of solution | ₫`[V]` |
| Annual value delivered | ₫`[V]` |
| Net annual benefit | ₫`[V]` |
| ROI | `[X]`% |
| Payback period | `[N]` months |
| 3-year NPV (discount rate 10%) | ₫`[V]` |

---

## 6. Qualitative Benefits (Not Quantified)

| Benefit | Evidence | Impact |
|---------|----------|--------|
| `[e.g., Improved audit readiness]` | `[Evidence]` | `[H/M/L]` |
| `[e.g., Employee satisfaction]` | `[Evidence]` | `[H/M/L]` |
| `[e.g., Scalability for growth]` | `[Evidence]` | `[H/M/L]` |
| `[e.g., Regulatory compliance]` | `[Evidence]` | `[H/M/L]` |

---

## 7. Assumptions and Limitations

| # | Assumption | Risk if Wrong | Mitigation |
|---|-----------|---------------|-----------|
| 1 | Baseline is representative of normal operations | ROI overstated/understated | Extended baseline window |
| 2 | Improvements sustained beyond pilot period | Value decays over time | Monitoring + optimization reviews |
| 3 | No major business changes during measurement | External factors confound results | Control group if possible |
| 4 | Cost projections based on current pricing | Price changes affect ROI | Contract locks pricing for term |

---

## 8. Recommendation

Based on the measured outcomes:

- [ ] **Proceed to production** — All KPIs met, ROI positive, recommend full deployment
- [ ] **Extend pilot** — Partial success, need more data or scope adjustment
- [ ] **Pivot** — Use case not viable as designed; recommend alternative approach
- [ ] **Terminate** — Insufficient value; recommend discontinuation

**Rationale:** `[2–3 sentences explaining recommendation]`

**Next steps:** `[Specific actions with owners and timelines]`

---

## Approvals

| Role | Name | Date | Signature |
|------|------|------|-----------|
| FPT Engagement Lead | `[NAME]` | `[DATE]` | _________ |
| Customer Sponsor | `[NAME]` | `[DATE]` | _________ |
| FPT Director | `[NAME]` | `[DATE]` | _________ |
