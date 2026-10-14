# Pricing Models Documentation

> **Companion to:** `09-pricing-calculator.md`
> **[DEFERRED-XLSX]** — Excel model deferred
> **Internal use:** Sales Engineering + Finance

---

## Pricing Philosophy

1. **Value-based:** Price reflects customer value captured, not our cost
2. **Land & expand:** Low barrier pilot → subscription → outcome-based
3. **Predictable for customer:** No surprise bills; caps and commitments
4. **Aligned incentives:** Outcome-based = we succeed when customer succeeds

---

## Cost Structure (Internal — Do Not Share)

### Platform Costs (per tenant/month)

| Component | Cost | Notes |
|-----------|------|-------|
| Compute (K8s) | ₫3-8M | Depends on workload |
| LLM API (Anthropic/OpenAI) | ₫5-20M | Volume-dependent |
| Storage (PostgreSQL + MinIO) | ₫1-3M | Data volume |
| Observability (OTel + Grafana) | ₫1-2M | Fixed |
| Support labor | ₫5-10M | Allocation |
| **Total COGS** | **₫15-43M** | |

### Target Margins

| Model | Target Gross Margin | Rationale |
|-------|--------------------:|-----------|
| Subscription (Starter) | 25-35% | Volume play, low touch |
| Subscription (Enterprise) | 50-60% | High value, dedicated |
| Outcome-based | 40-50% | Risk-adjusted |
| Per-transaction | 60-70% | Scale economics |
| Implementation | 30-40% | Labor-intensive |

---

## Model Selection Guide

| Customer Profile | Recommended Model | Why |
|-----------------|-------------------|-----|
| Risk-averse, fixed budget | Subscription | Predictable costs |
| Confident in ROI, wants alignment | Outcome-based | Shared upside |
| High-volume, simple workflows | Per-transaction | Cost-efficient at scale |
| Exploring, not committed | Pilot (fixed fee) | Low commitment |
| Large enterprise, multiple BUs | Enterprise subscription + outcome bonus | Best of both |

---

## Competitive Pricing Benchmarks

| Competitor | Model | Price Range | Our Position |
|-----------|-------|-------------|--------------|
| UiPath (RPA) | Per-robot license | $5-15K/robot/year | Lower cost, more capable |
| Automation Anywhere | Subscription | $10-50K/year | Similar range, more AI-native |
| Microsoft Copilot Studio | Per-message | $0.01-0.05/msg | Different model; we're workflow-level |
| Custom development | Time & materials | ₫3-5B/year (team) | 5-10× cheaper TCO |
| Consulting firms (Big 4) | Project-based | ₫500M-2B/project | We include platform; they don't |

---

## Escalation Pricing (for Sales)

| Scenario | Action |
|----------|--------|
| Customer wants >35% discount | VP approval required |
| Custom pricing model | Finance + VP approval |
| Free pilot (no fee) | VP + GM approval |
| Outcome-based >20% share | Finance review (margin check) |
| Multi-year (>3 years) | Legal + Finance review |

---

## Revenue Recognition

| Model | Recognition Method |
|-------|-------------------|
| Subscription | Monthly, as service delivered |
| Implementation | Milestone-based (50/50 or 30/30/40) |
| Outcome-based: base | Monthly |
| Outcome-based: bonus | When verified (quarterly) |
| Per-transaction | Monthly in arrears |

---

*Internal document — do not share with customers. Use `09-pricing-calculator.md` for customer-facing pricing.*
