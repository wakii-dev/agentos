# ADR-0035: Self-Healing Architecture

**Status**: Accepted
**Date**: 2026-05-23
**Context**: CASAN Phase 3 WS 3.4

## Decision

Implement 7 self-healing automations as independent modules under `services/runtime/self_healing/`, each subscribing to events via the EventBus and emitting audit-logged decisions.

## Architecture Principles

1. **Event-driven**: Each automation reacts to metrics/events, not polling
2. **Cost-aware**: All scaling/failover decisions respect token_budget (Stage 1b)
3. **Blast-radius limited**: Chaos experiments scoped to single tenant
4. **Audit-first**: Every automated action logged before execution
5. **Dry-run default**: Chaos and runbook execution default to dry-run mode
6. **Graceful degradation**: Failover chain with warm-pool providers

## Automations

| Module | Trigger | Action |
|--------|---------|--------|
| retry_tuner | Per-agent success rate | Adjust max_retries/backoff |
| auto_scaler | Queue depth + cost budget | Scale workers up/down |
| quality_rollback | Eval score drop > threshold | Revert model/template version |
| model_failover | Provider 5xx rate > 50% | Switch to fallback provider |
| anomaly_detector | Z-score > 2.0/3.0 | Emit Grafana alert event |
| chaos | Weekly CI schedule | Inject faults (dry-run) |
| runbook_executor | Anomaly/failover events | Execute auto-runbook steps |

## MTTR Target

Phase 2 baseline P50=14min → Phase 3 target P50≤7min (≥50% reduction).
Auto-recovery rate: 19% → ≥70%.

## Deferred

- `[DEFERRED-INFRA]` K8s HPA wiring for auto_scaler (spec at `infra/k8s/hpa-template.yaml`)
- `[DEFERRED-DATA]` Real MTTR numbers from production audit log
- `[DEFERRED-TEMPORAL]` 4-week observation window for baseline refresh

## Alternatives Considered

1. **External AIOps platform** (PagerDuty/Datadog AI): Rejected — vendor lock-in, no cost-budget integration
2. **Single monolithic healer**: Rejected — blast radius too large, harder to test
3. **ML-based anomaly detection**: Deferred — z-score sufficient for Phase 3; ML upgrade in Phase 4
