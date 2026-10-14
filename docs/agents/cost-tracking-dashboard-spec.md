# Cost Tracking Dashboard Specification

> **Document ID:** CASAN-OPS-002
> **Version:** 1.0
> **Created:** 2026-05-23
> **Owner:** Senior AgentOps Engineer
> **Extends:** `infra/grafana/dashboards/casan-outcomes.json` (AI Cost section)

---

## Metrics

### Core Metrics

| Metric | Source | Unit | Labels |
|--------|--------|------|--------|
| `ai_tokens_input_total` | OTel counter | tokens | `agent_type`, `model`, `tenant_id` |
| `ai_tokens_output_total` | OTel counter | tokens | `agent_type`, `model`, `tenant_id` |
| `ai_cost_usd` | Computed | USD | `agent_type`, `model`, `tenant_id` |
| `ai_requests_total` | OTel counter | count | `agent_type`, `model`, `tenant_id`, `status` |
| `ai_latency_seconds` | OTel histogram | seconds | `agent_type`, `model` |

### Derived Metrics

| Metric | Formula | Purpose |
|--------|---------|---------|
| Cost per transaction | `sum(ai_cost_usd) / count(ai_requests_total{status="success"})` | Unit economics |
| Cost per tenant | `sum(ai_cost_usd) by (tenant_id)` | Tenant billing |
| Cost per agent type | `sum(ai_cost_usd) by (agent_type)` | Agent efficiency |
| Cost per model | `sum(ai_cost_usd) by (model)` | Model cost comparison |
| Tokens per run | `(ai_tokens_input_total + ai_tokens_output_total) / ai_requests_total` | Prompt efficiency |
| Monthly burn rate | `sum(increase(ai_cost_usd[30d]))` | Budget tracking |
| Daily run rate | `sum(rate(ai_cost_usd[1h])) * 24` | Projection |

---

## Visualization Spec

Extends the "AI Cost" section in `infra/grafana/dashboards/casan-outcomes.json`.

### Panel Layout

| Row | Panel | Type | Query |
|-----|-------|------|-------|
| 1 | Total Spend (MTD) | Stat | `sum(increase(ai_cost_usd[${__range}]))` |
| 1 | Daily Burn Rate | Stat | `sum(rate(ai_cost_usd[1h])) * 24` |
| 1 | Avg Cost/Transaction | Stat | `sum(rate(ai_cost_usd[1h])) / sum(rate(ai_requests_total{status="success"}[1h]))` |
| 2 | Cost Over Time | Time series | `sum(rate(ai_cost_usd[5m])) by (agent_type)` |
| 2 | Cost by Model | Pie chart | `sum(increase(ai_cost_usd[24h])) by (model)` |
| 3 | Cost by Tenant (Top 10) | Bar gauge | `topk(10, sum(increase(ai_cost_usd[24h])) by (tenant_id))` |
| 3 | Cost by Agent Type | Bar gauge | `sum(increase(ai_cost_usd[24h])) by (agent_type)` |
| 4 | Token Efficiency | Time series | `sum(rate(ai_tokens_input_total[5m])) by (agent_type)` |
| 4 | Budget Burn (30d projection) | Gauge | `sum(increase(ai_cost_usd[7d])) * 4.3` vs budget |

---

## Alerts

### Spike Detection (>2σ over 7-day rolling)

```yaml
alert: AITokenCostSpike
expr: |
  sum(rate(ai_cost_usd[5m])) >
  (avg_over_time(sum(rate(ai_cost_usd[5m]))[7d:1h]) +
   2 * stddev_over_time(sum(rate(ai_cost_usd[5m]))[7d:1h]))
for: 10m
labels:
  severity: warning
annotations:
  summary: "AI cost spike detected (>2σ above 7-day average)"
  runbook: "docs/agents/agentops-oncall-runbook.md#2-token-cost-spike"
```

### Monthly Budget Burn-Rate

```yaml
alert: AIBudgetBurnHigh
expr: |
  sum(increase(ai_cost_usd[7d])) * 4.3 > ${MONTHLY_BUDGET} * 1.2
for: 1h
labels:
  severity: critical
annotations:
  summary: "Projected monthly AI spend exceeds 120% of budget"
  runbook: "docs/agents/agentops-oncall-runbook.md#2-token-cost-spike"
```

### Per-Tenant Anomaly

```yaml
alert: TenantCostAnomaly
expr: |
  sum(rate(ai_cost_usd[1h])) by (tenant_id) >
  3 * avg_over_time(sum(rate(ai_cost_usd[1h])) by (tenant_id)[7d:1h])
for: 30m
labels:
  severity: warning
annotations:
  summary: "Tenant {{ $labels.tenant_id }} cost 3x above their 7-day average"
```

---

## Cost Calculation

Model pricing table (configurable via ConfigMap):

```yaml
# infra/helm/agentops-api/values.yaml (cost section)
ai_cost:
  models:
    gpt-4o:
      input_per_1k: 0.0025
      output_per_1k: 0.01
    gpt-4o-mini:
      input_per_1k: 0.00015
      output_per_1k: 0.0006
    claude-sonnet-4:
      input_per_1k: 0.003
      output_per_1k: 0.015
    claude-haiku:
      input_per_1k: 0.00025
      output_per_1k: 0.00125
```

Cost computed at request completion:
```
cost = (input_tokens / 1000 * input_rate) + (output_tokens / 1000 * output_rate)
```

---

## Implementation Notes

- Metrics emitted via OpenTelemetry SDK in `services/runtime/ai/llm_service.py`
- Dashboard JSON stored in `infra/grafana/dashboards/casan-outcomes.json` (extend existing)
- Budget thresholds configured via environment variable `AGENTOPS_AI_MONTHLY_BUDGET_USD`
- Historical data retention: 90 days in Prometheus; aggregated monthly in PostgreSQL `business_outcomes` table
