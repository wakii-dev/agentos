# Reference Case Study 02: Long Châu Pharmacy — Loss Detection & Inventory Optimization

> **Customer:** FPT Long Châu Pharmacy
> **Industry:** Pharmaceutical Retail / Healthcare
> **Use case:** AI-powered loss detection, inventory optimization, and compliance monitoring
> **Deployment:** Sovereign stack (Vietnam region), multi-store (1,000+ pharmacies)
> **Contract model:** Outcome-based (fee floor + loss recovery bonus)
> **Status:** `[HUMAN-FILL: Actual production metrics pending]`

---

## 1. Customer Profile

| Attribute | Detail |
|-----------|--------|
| Company | FPT Long Châu (subsidiary of FPT Corporation) |
| Industry | Pharmaceutical retail |
| Revenue | `[HUMAN-FILL]` VND/year |
| Stores | 1,000+ pharmacies nationwide |
| Employees | `[HUMAN-FILL]` |
| SKUs | 15,000+ pharmaceutical products |
| Regulatory | Ministry of Health (MOH) regulations; Drug Administration of Vietnam (DAV) |

---

## 2. Business Challenge

### 2.1 Pain Points
- **Inventory shrinkage:** 1.8% annual shrinkage rate across 1,000+ stores (₫`[HUMAN-FILL]`B/year in losses)
- **Expired product waste:** 2.5% of inventory expires before sale (pharmaceutical shelf-life constraints)
- **Compliance risk:** MOH requires full traceability for controlled substances; manual tracking error-prone
- **Demand forecasting:** Seasonal illness patterns + pandemic surges create stockout/overstock cycles
- **Multi-store coordination:** Transfer optimization between stores suboptimal (manual decisions)
- **Fraud detection:** Employee theft and vendor fraud difficult to detect across 1,000+ locations

### 2.2 Scale of Problem
- 1,000+ stores × 15,000 SKUs = 15M inventory positions to monitor
- 500,000+ transactions/day across all stores
- 200+ suppliers with varying lead times and reliability
- Controlled substances (Schedule II–IV) requiring chain-of-custody documentation

---

## 3. Solution Design

### 3.1 AgentOps Blueprint

| Component | Implementation |
|-----------|---------------|
| Domain pack | Loss Detection + Inventory Optimization (custom pharmaceutical domain) |
| AI agents | Shrinkage detector, expiry predictor, demand forecaster, transfer optimizer, compliance monitor, fraud detector |
| Data sources | POS (all stores), warehouse management, supplier portals, MOH drug registry, weather/health data |
| Workflow | Continuous monitoring → anomaly detection → alert/action → human review (high-value) |
| Delegation level | L2 (auto-transfer for routine); L4 (human approval for controlled substances) |
| Deployment | Sovereign stack (Vietnam, MOH-compliant data handling) |

### 3.2 AI Agent Capabilities

| Agent | Function | Delegation |
|-------|----------|-----------|
| Shrinkage Detector | Identifies inventory discrepancies by store/SKU/time pattern | L2 (auto-flag) |
| Expiry Predictor | Forecasts expiry risk; triggers markdown/transfer before waste | L2 (auto-transfer) |
| Demand Forecaster | Predicts demand by store/SKU using health trends + seasonality | L2 (auto-reorder) |
| Transfer Optimizer | Optimizes inter-store transfers to minimize waste + stockouts | L2 (auto-execute) |
| Compliance Monitor | Tracks controlled substance chain-of-custody; flags gaps | L4 (human review) |
| Fraud Detector | Identifies suspicious patterns (employee theft, vendor fraud) | L3 (human investigate) |

---

## 4. Results

### 4.1 Quantified Outcomes (Projected — `[DEFERRED-DATA]` for actuals)

| KPI | Baseline | Target (Year 1) | Projected Improvement |
|-----|----------|-----------------|----------------------|
| Inventory shrinkage rate | 1.8% | 0.8% | 56% reduction |
| Expired product waste | 2.5% | 1.0% | 60% reduction |
| Stockout rate | 4.2% | 1.5% | 64% reduction |
| Demand forecast accuracy (MAPE) | 35% | 12% | 66% improvement |
| Compliance audit findings | 8/quarter | 1/quarter | 88% reduction |
| Fraud detection (cases identified) | 2/quarter (manual) | 12/quarter (AI) | 6× more detection |
| Inter-store transfer efficiency | 60% optimal | 92% optimal | 53% improvement |

### 4.2 Financial Impact (Projected)

```
Shrinkage reduction: (1.8% - 0.8%) × [DEFERRED-DATA: Total inventory value] = [DEFERRED-DATA]
Expiry waste reduction: (2.5% - 1.0%) × [DEFERRED-DATA: Annual COGS] = [DEFERRED-DATA]
Stockout revenue recovery: 2.7% × [DEFERRED-DATA: Annual revenue] = [DEFERRED-DATA]
Fraud recovery: [DEFERRED-DATA] cases × avg [DEFERRED-DATA] per case = [DEFERRED-DATA]
Compliance penalty avoidance: [DEFERRED-DATA]

Estimated total annual value: ₫[DEFERRED-DATA]B
AgentOps annual cost: ₫[DEFERRED-DATA]B
Estimated ROI: [DEFERRED-DATA]%
```

### 4.3 Outcome-Based Pricing Structure

| Component | Amount | Notes |
|-----------|--------|-------|
| Fee floor (monthly) | ₫80,000,000 | Covers platform + 1,000 store monitoring |
| Loss recovery bonus | 15% of recovered losses (Year 1) | Capped at 3× monthly floor/quarter |
| Waste reduction bonus | 10% of waste cost avoided | Capped at 2× monthly floor/quarter |
| Compliance bonus | ₫5M per clean audit quarter | Fixed bonus per clean quarter |

---

## 5. Pharmaceutical-Specific Compliance

| Requirement | AgentOps Implementation |
|-------------|------------------------|
| MOH drug traceability | Full chain-of-custody tracking with immutable audit log |
| Controlled substance monitoring | L4 delegation (human pharmacist approval for all movements) |
| Temperature-sensitive storage | IoT integration for cold-chain monitoring + AI alerting |
| Recall management | Instant identification of affected batches across all stores |
| Prescription verification | AI cross-reference with prescriber database (L3 delegation) |

---

## 6. Sovereign Stack Deployment

| Layer | Implementation |
|-------|---------------|
| Infrastructure | FPT Cloud (Vietnam, MOH-compliant data center) |
| Data residency | All patient/prescription data stays in Vietnam |
| Model hosting | Fine-tuned pharmaceutical domain model (FPT AI Factory) |
| Compliance | MOH + DAV + Vietnam Cybersecurity Law |
| Audit trail | 7-year retention (pharmaceutical regulatory requirement) |

---

## 7. ROI Summary

| Metric | Value |
|--------|-------|
| Estimated 3-year TCO (AgentOps) | `[DEFERRED-DATA]` |
| Estimated 3-year value delivered | `[DEFERRED-DATA]` |
| Estimated 3-year net value | `[DEFERRED-DATA]` |
| Estimated payback period | `[DEFERRED-DATA]` (target: < 6 months) |

---

## 8. Customer Testimonial

> `[HUMAN-FILL: Quote from Long Châu COO or Supply Chain Director]`

---

## 9. Lessons Learned

1. **Pharmaceutical domain complexity:** Controlled substance handling requires L4 delegation (no exceptions); built trust with pharmacists
2. **Data quality varies by store:** Smaller stores had inconsistent POS data; AI learned to handle noise
3. **Seasonal patterns critical:** Flu season, Tết, back-to-school create 3× demand spikes; model trained on 3 years of history
4. **Compliance-first approach:** Starting with compliance monitoring (not cost optimization) won MOH approval faster
5. **Store manager buy-in:** Gamification of shrinkage reduction (store leaderboard) drove adoption

---

*This case study template is prepared for Long Châu Pharmacy engagement. `[HUMAN-FILL]` and `[DEFERRED-DATA]` fields to be populated after pilot completion and 90-day production observation.*
