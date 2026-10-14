# Self-Healing AgentOps Overview

> WS 3.4 — 7 automations for autonomous incident resolution.

## Automations

| # | Module | Trigger | Blast Radius | Audit Signature |
|---|--------|---------|--------------|-----------------|
| 1 | `retry_tuner` | Per-agent success rate < 60% or > 95% | Single agent | `self_healing.retry_tuned` |
| 2 | `auto_scaler` | Queue depth > threshold × workers | Cluster-wide (cost-capped) | `self_healing.scale_decision` |
| 3 | `quality_rollback` | Eval score moving avg drops > 15% for 3 runs | Model/template version | `self_healing.quality_rollback` |
| 4 | `model_failover` | Provider 5xx rate > 50% in window of 10 | Active model provider | `self_healing.failover` |
| 5 | `anomaly_detector` | Z-score > 2.0 (warning) or > 3.0 (critical) | Alert only (Grafana event) | `self_healing.anomaly` |
| 6 | `chaos` | Weekly CI schedule (dry-run default) | Single tenant (blast-radius limited) | `self_healing.chaos_run` |
| 7 | `runbook_executor` | Triggered by anomaly/failover events | Per-runbook scope | `self_healing.runbook_exec` |

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                  Event Bus (v2)                       │
├─────────────────────────────────────────────────────┤
│  anomaly_detector ──→ runbook_executor              │
│  model_failover   ──→ adaptive_router (Stage 1b)    │
│  quality_rollback ──→ model version registry        │
│  auto_scaler      ──→ [DEFERRED-INFRA] K8s HPA     │
│  retry_tuner      ──→ per-agent policy store        │
│  chaos            ──→ weekly CI (dry-run)           │
└─────────────────────────────────────────────────────┘
```

## Integration Points

- **token_budget.py** (Stage 1b): auto_scaler respects cost budget remaining %
- **adaptive_router.py** (Stage 1b): model_failover updates active provider
- **event_bus.py**: all automations emit events for audit trail
- **services/runtime/ai/eval/**: quality_rollback reads eval scores

## MTTR Target

Phase 2 baseline: P50=14min, P75=22min, P90=32min.
Phase 3 target: ≥50% reduction (P50≤7min, P75≤11min, P90≤16min).
Auto-recovery rate target: ≥70% (Phase 2 baseline: 19%).

## Runbooks

Auto-executable runbooks in `docs/runbook/auto/`:
- `kb-stale-refresh.md` — Knowledge base freshness stall recovery
- `tenant-cost-overrun-throttle.md` — Cost overrun mitigation
- `model-timeout-restart.md` — Model API timeout recovery

## Chaos Engineering

Weekly schedule in `.gitlab-ci.yml` (`chaos-weekly` job).
Scenarios: model-API-timeout, KB-down, store-down, redactor-fail, multi-tenant-context-loss.
All scoped to single test tenant. `--dry-run` by default in CI.
