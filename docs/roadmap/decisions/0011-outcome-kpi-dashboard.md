# ADR-0011: Outcome-based KPI Dashboard

## Status
Accepted

## Date
2026-05-23

## Context
CASAN requires outcome-based pricing and measurement. AgentOps had operational SLOs (latency, error rate) but lacked business outcome metrics per domain pack. Need to track:
- Tax reconciliation: records/day, accuracy %, time-to-close
- Bank reconciliation: auto-match %, FP rate
- Cash management: variance found, closing speed
- AI cost: tokens/run, $/transaction, model mix

## Decision

1. Created `business_outcomes` table (PostgreSQL) with schema: id, tenant_id, domain_pack, metric_name, metric_value (numeric), unit, period_start, period_end, captured_at, captured_by_agent_id, source_run_id, metadata (jsonb).
2. Created Grafana dashboard `infra/grafana/dashboards/casan-outcomes.json` with 4 sections:
   - Operations (runs/day, p95 latency, error rate)
   - Business (per-domain KPIs)
   - AI Cost (tokens/run, $/txn, model mix)
   - Data Standards (pass/fail per standard — WS 1.9 integration)
3. Created `scripts/generate_weekly_outcome_report.py` for Confluence-ready markdown output.
4. Dashboard uses `$tenant` template variable for multi-tenant filtering.

## Consequences
- Domain packs must emit business outcome metrics to the `business_outcomes` table
- Prometheus metrics (`agentops_business_outcome_*`) need to be exposed by the API service
- Weekly report generation can be automated via cron/Temporal schedule
- Dashboard provides baseline for Customer Zero case study (WS 1.10)
