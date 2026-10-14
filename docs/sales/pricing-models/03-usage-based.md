# Pricing Model 03: Usage-Based

> **Model type:** Pay-per-use with granular metering (per-token, per-run, per-document)
> **Best for:** Variable workloads; seasonal businesses; customers wanting to start small and scale; R&D/innovation teams
> **Revenue predictability:** Low (varies with customer usage patterns)
> **Customer risk:** Medium (costs scale with usage; potential bill shock)
> **FPT IS risk:** Low (revenue directly tied to resource consumption)

---

## 1. Model Overview

The Usage-Based model charges customers based on actual consumption of platform resources. Every AI inference, workflow execution, document processed, and byte stored is metered and billed. This model offers maximum flexibility and zero waste — customers pay only for what they use.

### 1.1 Philosophy
- **Zero waste:** No paying for unused capacity
- **Perfect scalability:** Costs scale linearly with value received
- **Low barrier to entry:** Start with ₫0 commitment; pay as you grow
- **Transparency:** Every cost item traceable to specific usage

### 1.2 When to Recommend
- Customer has highly variable or seasonal workloads (retail peak seasons, tax filing periods)
- R&D or innovation teams experimenting with AI (unpredictable usage)
- Customer wants to start with minimal commitment and scale based on results
- Multiple departments want to try independently (per-department billing)
- Customer already comfortable with cloud pay-per-use models (AWS/Azure/GCP users)
- Use cases with burst patterns (month-end reconciliation, quarterly reporting)

---

## 2. Metering Dimensions

### 2.1 Compute & AI Inference

| Metric | Unit | Rate (VND) | Description |
|--------|------|-----------|-------------|
| AI tokens (input) | per 1K tokens | 15 – 150 | Varies by model tier (see §2.2) |
| AI tokens (output) | per 1K tokens | 45 – 450 | Varies by model tier |
| Workflow execution | per run | 500 – 5,000 | Varies by complexity class |
| Agent invocation | per call | 200 – 2,000 | Varies by agent type |
| Embedding generation | per 1K tokens | 5 | Vector embedding for RAG |
| Fine-tuning (training) | per 1K tokens | 300 | Custom model training |

### 2.2 Model Tier Pricing

| Model Tier | Input (per 1K tokens) | Output (per 1K tokens) | Use Case |
|-----------|----------------------|------------------------|----------|
| **Fast** (Haiku-class) | 15 | 45 | Simple classification, extraction, routing |
| **Standard** (Sonnet-class) | 50 | 150 | Complex reasoning, multi-step workflows |
| **Premium** (Opus-class) | 150 | 450 | Critical decisions, creative generation, complex analysis |
| **Custom** (fine-tuned) | 30 | 90 | Domain-specific models (after training) |

### 2.3 Document Processing

| Metric | Unit | Rate (VND) | Description |
|--------|------|-----------|-------------|
| Document ingestion | per page | 500 | OCR + extraction + validation |
| Document classification | per document | 200 | Type detection + routing |
| Data extraction (structured) | per field | 100 | Named entity / field extraction |
| Document comparison | per pair | 1,000 | Diff analysis between versions |
| PDF generation | per page | 300 | Report / output generation |

### 2.4 Storage & Data

| Metric | Unit | Rate (VND) | Description |
|--------|------|-----------|-------------|
| Object storage | per GB/month | 5,000 | Documents, artifacts, exports |
| Vector storage (RAG) | per 1K vectors/month | 2,000 | Knowledge base embeddings |
| Database storage | per GB/month | 15,000 | Structured data, audit logs |
| Data transfer (intra-region) | per GB | 1,000 | Between services |
| Data transfer (cross-region) | per GB | 5,000 | Multi-region replication |
| Backup storage | per GB/month | 2,000 | Point-in-time recovery |

### 2.5 Platform Services

| Metric | Unit | Rate (VND) | Description |
|--------|------|-----------|-------------|
| API calls | per 1K calls | 500 | REST/GraphQL API invocations |
| Webhook deliveries | per 1K events | 300 | Event notifications |
| Scheduled jobs | per execution | 100 | Cron-triggered workflows |
| Real-time streaming | per hour | 5,000 | SSE/WebSocket connections |
| Marketplace agent (installed) | per agent/month | varies | Per marketplace listing price |

---

## 3. Pricing Formula

### 3.1 Monthly Bill Calculation

```
Monthly_Bill = Platform_Fee + Σ(Usage_Metric_i × Rate_i) + Marketplace_Fees

Where:
- Platform_Fee = ₫5,000,000 (minimum monthly platform access fee)
- Usage_Metric_i = Metered consumption for dimension i
- Rate_i = Per-unit rate for dimension i (from tables above)
- Marketplace_Fees = Sum of installed marketplace agent subscription fees
```

### 3.2 Volume Discounts (automatic)

| Monthly Spend (VND) | Discount |
|---------------------|----------|
| < ₫20,000,000 | 0% |
| ₫20M – ₫50M | 5% |
| ₫50M – ₫100M | 10% |
| ₫100M – ₫200M | 15% |
| ₫200M – ₫500M | 20% |
| > ₫500M | 25% (+ negotiated enterprise agreement) |

### 3.3 Committed Use Discounts (CUD)

Customers can pre-commit to minimum monthly spend for additional discounts:

| Commitment Period | Minimum Monthly Spend | Additional Discount |
|------------------|----------------------|---------------------|
| 6 months | ₫30M+ | 10% |
| 12 months | ₫50M+ | 15% |
| 24 months | ₫100M+ | 20% |
| 36 months | ₫200M+ | 25% |

CUD discount stacks with volume discount (multiplicative, not additive).

---

## 4. Billing & Cost Controls

### 4.1 Billing Mechanics

- **Billing cycle:** Monthly (calendar month)
- **Invoice delivery:** 5th business day of following month
- **Payment terms:** Net 30
- **Currency:** VND (USD available for international customers)
- **Minimum bill:** ₫5,000,000/month (platform access fee)

### 4.2 Cost Control Features

| Feature | Description | Default |
|---------|-------------|---------|
| **Budget alerts** | Email/webhook at 50%, 75%, 90%, 100% of budget | Enabled |
| **Hard budget cap** | Stop non-critical processing at budget limit | Disabled (opt-in) |
| **Soft budget cap** | Alert but continue; overage billed normally | Enabled |
| **Per-department budgets** | Allocate budget per business unit | Available |
| **Rate limiting** | Max requests per second per tenant | Configured per tier |
| **Cost anomaly detection** | AI-powered spend anomaly alerts | Enabled |
| **Usage forecasting** | 30-day spend projection based on trends | Dashboard |

### 4.3 Bill Shock Prevention

- **Daily spend alerts:** If daily spend > 3× average daily spend, immediate alert
- **Weekly summary:** Email digest with spend breakdown and forecast
- **Budget guardrails:** Customer sets monthly budget; platform enforces (hard or soft cap)
- **Spend optimization recommendations:** AI suggests cost-saving opportunities (model downgrade, caching, batching)

---

## 5. Worked Examples

### 5.1 Scenario: Seasonal Retailer (Month-end Reconciliation)

**Profile:** 1,000 stores; heavy processing at month-end; light usage mid-month

**Typical month:**
- Week 1–3 (light): 5K workflow runs × ₫1,000 = ₫5,000,000
- Week 4 (month-end): 50K workflow runs × ₫1,000 = ₫50,000,000
- Documents: 30K pages × ₫500 = ₫15,000,000
- AI tokens: 100M input × ₫50/1K + 30M output × ₫150/1K = ₫5,000,000 + ₫4,500,000 = ₫9,500,000
- Storage: 50GB × ₫5,000 = ₫250,000
- Platform fee: ₫5,000,000

**Monthly total:** ₫84,750,000
**Volume discount (₫50M–₫100M tier):** 10% → ₫76,275,000
**With 12-month CUD (₫50M+):** additional 15% → ₫64,834,000

**Peak month (Tết):** 3× normal = ~₫195M (volume discount 20% → ₫156M)
**Low month (Feb post-Tết):** 0.3× normal = ~₫25M (volume discount 5% → ₫24M)

### 5.2 Scenario: R&D Team Experimenting

**Profile:** 5-person innovation team; testing 3 use cases; unpredictable usage

**Month 1 (exploration):**
- AI tokens: 10M input + 3M output (Standard tier) = ₫500K + ₫450K = ₫950,000
- Workflow runs: 500 × ₫2,000 = ₫1,000,000
- Storage: 5GB × ₫5,000 = ₫25,000
- Platform fee: ₫5,000,000

**Monthly total:** ₫6,975,000 (minimal — perfect for experimentation)

**Month 6 (one use case proven, scaling):**
- AI tokens: 80M input + 25M output = ₫4M + ₫3.75M = ₫7,750,000
- Workflow runs: 20K × ₫1,500 = ₫30,000,000
- Documents: 10K pages × ₫500 = ₫5,000,000
- Storage: 30GB = ₫150,000
- Platform fee: ₫5,000,000

**Monthly total:** ₫47,900,000 → recommend CUD or transition to subscription

---

## 6. Customer-Fit Guidance

### 6.1 Ideal Customer Profile

- Variable or unpredictable workloads (seasonal, event-driven)
- Multiple teams wanting independent experimentation
- Cloud-native mindset (comfortable with pay-per-use)
- Strong FinOps capability (can monitor and optimize spend)
- Use cases still being validated (not yet ready for commitment)

### 6.2 Transition Triggers (to other models)

| Signal | Recommended Transition |
|--------|----------------------|
| Consistent monthly spend > ₫80M for 3+ months | Subscription tier (save 20–30%) |
| Clear measurable outcomes demonstrated | Outcome-based (align incentives) |
| Customer requests cost predictability | Subscription or hybrid |
| Usage growing > 20% month-over-month | CUD + volume discount negotiation |
| Multiple departments scaling simultaneously | Enterprise subscription |

### 6.3 Anti-patterns (when NOT to recommend)

- Customer has fixed budget and cannot tolerate variability
- Use case has steady-state volume (subscription is cheaper)
- Customer lacks FinOps maturity (risk of bill shock and churn)
- Low-volume use case where platform fee dominates (₫5M floor > actual usage)

---

## 7. Contract Terms Specific to This Model

- **Minimum term:** None (month-to-month)
- **Minimum monthly spend:** ₫5,000,000 (platform access fee)
- **Billing:** Monthly in arrears (usage-based portion); platform fee in advance
- **Rate changes:** 60-day advance notice; CUD rates locked for commitment period
- **Cancellation:** 30-day notice; no early termination fee (unless CUD commitment)
- **CUD early termination:** Remaining commitment × 50% of minimum monthly spend

---

## 8. Internal Guidance (Sales Team)

### 8.1 Margin Targets

| Monthly Spend Level | Target Gross Margin | Notes |
|--------------------|--------------------|----|
| < ₫20M | 75% | High margin, low volume |
| ₫20M – ₫100M | 65% | Standard |
| ₫100M – ₫500M | 55% | Volume discount impact |
| > ₫500M | 50% | Enterprise negotiated |

### 8.2 Competitive Rates

Our rates are positioned at 60–70% of equivalent hyperscaler pricing (AWS Bedrock, Azure OpenAI, GCP Vertex) for comparable model quality, with the added value of:
- Managed workflows (not just raw API)
- Domain-specific optimization (lower token usage for same outcome)
- Vietnamese language optimization (better accuracy per token)
- Integrated platform (no glue code needed)

### 8.3 Revenue Forecasting

For pipeline forecasting, use:
```
Expected_Monthly_Revenue = Platform_Fee + (Estimated_Volume × Blended_Rate × 0.7)

Where 0.7 = conservative utilization factor (customers rarely hit 100% of estimated volume)
```

Usage-based is the **experimentation gateway**. Low barrier to entry means more customers try the platform. Goal: convert 60% of usage-based customers to subscription or outcome-based within 12 months once value is proven.
