# Pricing Calculator — AgentOps Services

> **[DEFERRED-XLSX]** — Excel version deferred; pricing models documented below
> **Aligned with:** FPT IS/AI Services 2026 rate card
> **Last updated:** 2026-05-23

---

## Pricing Models

### Model A: Platform Subscription

Fixed monthly fee based on usage tier.

| Tier | Agents | Workflows | Tenants | Monthly Fee | Annual (10% discount) |
|------|--------|-----------|---------|-------------|----------------------|
| Starter | ≤5 | ≤10 | 1 | ₫20,000,000 | ₫216,000,000 |
| Professional | ≤15 | ≤30 | ≤3 | ₫50,000,000 | ₫540,000,000 |
| Enterprise | ≤50 | ≤100 | ≤10 | ₫120,000,000 | ₫1,296,000,000 |
| Custom | Unlimited | Unlimited | Unlimited | Negotiated | Negotiated |

**Includes:** Platform hosting, standard support (business hours), monthly reports, quarterly reviews.

### Model B: Outcome-Based

Pay based on verified business outcomes.

```
Monthly_fee = Base_fee + (Verified_savings × Share_percentage)

Base_fee: ₫10-30M/month (covers platform + minimum support)
Share_percentage: 10-20% of verified monthly savings
Cap: 3× base_fee per month (protects customer from runaway costs)
```

**Example (Customer Zero):**
- Base: ₫20M/month
- Savings: ₫175M/month verified
- Share: 15% × ₫175M = ₫26.25M
- Total: ₫46.25M/month (capped at ₫60M = 3× base)
- Customer keeps: ₫175M - ₫46.25M = **₫128.75M/month net savings**

### Model C: Per-Transaction

For high-volume, predictable workloads.

| Transaction Type | Unit Price | Volume Discount |
|-----------------|------------|-----------------|
| Simple (fetch + validate) | ₫500/tx | >100K: ₫400 |
| Standard (fetch + transform + validate) | ₫2,000/tx | >50K: ₫1,600 |
| Complex (multi-agent + HITL) | ₫10,000/tx | >10K: ₫8,000 |
| AI inference call | ₫1,000/call | >100K: ₫800 |

**Minimum monthly commitment:** ₫15,000,000

---

## Add-on Services

| Service | One-time | Monthly | Notes |
|---------|----------|---------|-------|
| Implementation (per use case) | ₫100-300M | — | Depends on complexity |
| Dedicated tenant | — | +₫30M | Isolated namespace + resources |
| 24×7 support | — | +₫20M | vs business hours default |
| Custom domain pack development | ₫200-500M | — | New industry vertical |
| Training (Foundation, per cohort) | ₫50M | — | Up to 20 participants |
| Training (Professional, per person) | ₫30M | — | 4-6 week bootcamp |
| CASAN Diagnostic Workshop | ₫0 (free) | — | Included in pre-sales |
| Annual CASAN Re-assessment | ₫20M | — | With recommendations |

---

## Pilot Pricing (Special)

| Component | Standard | Promotional |
|-----------|----------|-------------|
| Diagnostic + Blueprint | ₫50M | **Free** (included) |
| Implementation (1 use case) | ₫200M | ₫150M |
| Platform (3 months) | ₫60M | ₫45M (25% off) |
| **Total pilot** | **₫310M** | **₫195M** |
| Success bonus | ₫50M if KPIs met | Same |

**Conversion offer:** If pilot converts to annual subscription within 30 days, pilot implementation fee credited toward Year 1.

---

## Comparison: Build vs Buy

| Factor | Build In-house | AgentOps (Buy) |
|--------|---------------|----------------|
| Time to first workflow | 6-12 months | 8-12 weeks |
| Team required | 5-8 engineers | 0 (FPT manages) |
| Annual team cost | ₫3-5B | ₫0 |
| Platform cost | ₫0 (but hidden in team) | ₫240M-1.4B/year |
| Governance/compliance | Build from scratch | Included (ISO 42001 ready) |
| Maintenance burden | 100% customer | 0% (managed service) |
| Scale new use cases | 2-4 months each | 2-4 weeks each |
| **5-year TCO** | **₫15-25B** | **₫3-7B** |

---

## Discount Schedule

| Condition | Discount |
|-----------|----------|
| Annual prepay | 10% |
| 3-year commitment | 20% |
| Multi-tenant (≥3 BUs) | 15% |
| Reference customer (case study rights) | 10% |
| FPT Group company | 25% |
| Early adopter (first 10 customers) | 15% |

*Discounts stackable up to max 35%*

---

*See `09-pricing-models-doc.md` for detailed pricing rationale and margin analysis*
