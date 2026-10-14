# Pricing Model 01: Subscription Tier

> **Model type:** Fixed monthly subscription with feature-gated tiers
> **Best for:** Customers wanting predictable costs; early-stage AI adoption; departments with fixed budgets
> **Revenue predictability:** High (recurring, predictable MRR)
> **Customer risk:** Low (fixed cost regardless of usage)
> **FPT IS risk:** Medium (must deliver value regardless of customer utilization)

---

## 1. Model Overview

The Subscription Tier model provides access to the AgentOps Platform at fixed monthly rates, differentiated by feature set, capacity limits, and support level. This is the simplest pricing model and serves as the entry point for most customers.

### 1.1 Philosophy
- **Predictability first:** Customer knows exact monthly cost upfront
- **Growth path:** Clear upgrade triggers as usage grows
- **No surprises:** Overage charges are optional (hard cap available)
- **Value demonstration:** Free tier or trial period to prove value before commitment

### 1.2 When to Recommend
- Customer has fixed IT budget with annual planning cycles
- Customer is new to AI automation (risk-averse, wants to "try before scaling")
- Use case has predictable, steady-state volume (e.g., monthly reconciliation)
- Customer prefers OpEx simplicity over outcome-based complexity
- Department-level purchase (not C-suite strategic initiative)

---

## 2. Tier Structure

### 2.1 Tier Definitions

| Tier | Monthly Fee (VND) | Target Customer | Key Differentiators |
|------|------------------|-----------------|---------------------|
| **Starter** | 15,000,000 – 25,000,000 | SME, single department | 1 domain, basic agents, email support |
| **Professional** | 45,000,000 – 80,000,000 | Mid-market, 2-3 departments | 3 domains, advanced agents, 8×5 support |
| **Enterprise** | 150,000,000 – 300,000,000 | Large enterprise, org-wide | Unlimited domains, custom agents, 24×7, dedicated CSM |
| **Sovereign** | Custom (≥ 500,000,000) | Government, regulated industries | On-premise option, data residency, compliance package |

### 2.2 Feature Matrix

| Feature | Starter | Professional | Enterprise | Sovereign |
|---------|---------|--------------|------------|-----------|
| Domains (business areas) | 1 | 3 | Unlimited | Unlimited |
| Users | 5 | 20 | Unlimited | Unlimited |
| AI agent types | Basic (5) | Advanced (12) | All + custom | All + custom + fine-tuned |
| Workflow executions/month | 5,000 | 50,000 | 500,000 | Unlimited |
| Document processing/month | 1,000 | 10,000 | 100,000 | Unlimited |
| Token budget/month | 5M | 50M | 500M | Unlimited |
| Storage | 10 GB | 100 GB | 1 TB | Custom |
| Marketplace access | Browse only | Install (10 agents) | Install (unlimited) | Install + publish |
| Multi-region | No | No | Yes (2 regions) | Yes (4 regions) |
| Data residency choice | Vietnam only | Vietnam only | VN + 1 additional | Any combination |
| Self-healing automation | Basic | Standard | Advanced | Advanced + custom |
| Knowledge base (RAG) | 1 KB, 1K docs | 3 KBs, 10K docs | Unlimited | Unlimited |
| AI Builder Copilot | No | Basic | Advanced | Advanced + custom training |
| Cross-domain orchestration | No | No | Yes | Yes |
| Custom model fine-tuning | No | No | Optional add-on | Included |
| Delegation levels | L0–L2 | L0–L3 | L0–L5 | L0–L5 |
| Audit trail retention | 30 days | 90 days | 365 days | Custom (up to 7 years) |
| Support | Email (24h) | 8×5 (4h P1) | 24×7 (1h P1) | 24×7 (15min P1) + dedicated |
| SLA | 99.0% | 99.5% | 99.9% | 99.95% per-region |
| Training included | 2 Foundation | 5 Foundation + 2 Pro | 10 Foundation + 5 Pro | Unlimited |
| Quarterly review | No | Yes | Yes + optimization | Yes + strategic advisory |

### 2.3 Add-ons (available for any tier)

| Add-on | Monthly Fee (VND) | Description |
|--------|------------------|-------------|
| Additional domain | 5,000,000 | +1 business domain |
| Additional 10 users | 3,000,000 | +10 named users |
| Token budget boost (50M) | 8,000,000 | +50M tokens/month |
| Additional region | 20,000,000 | +1 data residency region |
| Custom model fine-tuning | 30,000,000 | Quarterly fine-tuning cycle |
| Dedicated CSM | 15,000,000 | Named Customer Success Manager |
| Premium support upgrade | 10,000,000 | Upgrade to next support tier |
| Compliance package | 25,000,000 | EU AI Act + industry-specific compliance docs |

---

## 3. Pricing Formula

### 3.1 Monthly Recurring Revenue (MRR)

```
MRR = Base_Tier_Fee + Σ(Add-on_Fees) + Overage_Charges
```

### 3.2 Overage Handling Options

Customer chooses one at contract signing:

| Option | Behavior | Risk |
|--------|----------|------|
| **Hard cap** | Service throttled at limit (no overage charge) | Customer may experience degraded service |
| **Soft cap** | Service continues; overage billed at 1.5× per-unit rate | Customer may get unexpected charges |
| **Auto-upgrade** | Automatically upgrade to next tier when 80% utilized for 2 consecutive months | Smooth but higher base cost |

### 3.3 Discount Structure

| Commitment | Discount |
|-----------|----------|
| Monthly (no commitment) | 0% |
| Annual prepay | 10% |
| 2-year prepay | 15% |
| 3-year prepay | 20% |
| Volume (3+ departments) | Additional 5% |
| FPT Group company | Additional 10% |

---

## 4. Worked Example

### 4.1 Scenario: Mid-size Retailer (Long Châu Pharmacy)

**Profile:** 200 stores, 3 departments (Finance, Operations, Customer Service), 15 users initially

**Tier selection:** Professional (₫65,000,000/month)

**Add-ons:**
- Additional domain (Operations → already included) = ₫0
- Token budget boost (high document volume) = ₫8,000,000
- Dedicated CSM = ₫15,000,000

**Monthly total:** ₫88,000,000

**Annual (with 10% prepay discount):** ₫88,000,000 × 12 × 0.90 = ₫950,400,000/year

**Upgrade trigger:** When workflow executions consistently exceed 40,000/month (80% of 50,000 limit) for 2 months → recommend Enterprise tier.

### 4.2 Scenario: Government Agency (Provincial Tax Office)

**Profile:** Sovereign requirements, 50 users, 2 domains (Tax Processing, Citizen Services)

**Tier selection:** Sovereign (custom — ₫600,000,000/month)

**Includes:**
- 2 domains, unlimited users, on-premise deployment
- Vietnam + backup region (FPT Cloud Hanoi + HCM)
- Full compliance package (Vietnam Cybersecurity Law + data localization)
- 24×7 dedicated support team (3 engineers)
- Quarterly security audit + pen test

**Annual:** ₫7,200,000,000/year (3-year commitment with 20% discount = ₫5,760,000,000/year)

---

## 5. Customer-Fit Guidance

### 5.1 Ideal Customer Profile per Tier

| Tier | Revenue Range | Employee Count | AI Maturity | Decision Maker |
|------|--------------|----------------|-------------|----------------|
| Starter | < ₫500B/year | < 500 | Exploring | Department head |
| Professional | ₫500B – ₫5T/year | 500 – 5,000 | Piloting | VP/Director |
| Enterprise | ₫5T – ₫50T/year | 5,000 – 50,000 | Scaling | CTO/CDO |
| Sovereign | > ₫50T/year or government | > 50,000 | Strategic | CEO/Minister |

### 5.2 Upgrade Signals

Monitor these signals to proactively recommend tier upgrades:

1. **Usage approaching limits** (>80% for 2+ months)
2. **New department requesting access** (domain expansion)
3. **Compliance requirements emerging** (regulation change, audit finding)
4. **Customer requesting features in higher tier** (cross-domain, fine-tuning)
5. **Customer's business growing** (M&A, new markets, headcount growth)

### 5.3 Downgrade Prevention

If customer considers downgrading:
1. Review actual usage — are they utilizing current tier features?
2. Calculate cost-per-outcome — show value delivered vs. fee paid
3. Offer annual commitment discount instead of downgrade
4. Propose feature-specific add-on removal instead of full tier change
5. Escalate to Customer Success for retention conversation

---

## 6. Competitive Positioning

| Competitor Model | Our Advantage |
|-----------------|---------------|
| Hyperscaler pay-per-use (AWS/Azure/GCP) | Predictable cost; no bill shock; managed service (not DIY) |
| SaaS flat-rate (generic AI tools) | Domain-specific; outcome-aligned; Vietnamese market expertise |
| Consulting time & materials | Fixed cost; continuous improvement; no project end-date |
| In-house build | Faster time-to-value; lower TCO; continuous updates; no hiring burden |

---

## 7. Contract Terms Specific to This Model

- **Minimum term:** 3 months (Starter), 6 months (Professional), 12 months (Enterprise/Sovereign)
- **Billing:** Monthly in advance; annual prepay option with discount
- **Price lock:** Prices locked for commitment period; annual CPI adjustment (capped at 5%) for renewals
- **Tier change:** Upgrade effective immediately; downgrade effective at next billing cycle (30-day notice)
- **Cancellation:** Per minimum term; early termination fee = remaining months × 50% of base fee

---

## 8. Internal Guidance (Sales Team)

### 8.1 Margin Targets

| Tier | Target Gross Margin | Floor (walk-away) |
|------|--------------------|--------------------|
| Starter | 70% | 55% |
| Professional | 65% | 50% |
| Enterprise | 60% | 45% |
| Sovereign | 55% | 40% |

### 8.2 Discount Authority

| Discount Level | Approver |
|---------------|----------|
| ≤ 10% | Account Executive |
| 11–20% | Sales Director |
| 21–30% | VP Sales |
| > 30% | CEO (exceptional, strategic accounts only) |

### 8.3 Upsell Path

```
Starter → Professional (avg 6 months)
Professional → Enterprise (avg 12 months)
Enterprise → Sovereign (avg 18 months, triggered by compliance/scale)
Any tier → Outcome-based hybrid (when customer sees consistent value)
```

The subscription model is the **landing zone**; the goal is to demonstrate value and migrate customers toward outcome-based pricing (Model 02) within 12–18 months for maximum revenue potential and customer alignment.
