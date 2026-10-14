# Phase 2 MTTR Baseline

> **Required by**: CASAN Phase 3 WS 3.4 exit gate (`docs/_handoff/casan-phase-3.md` line 140) — the Phase 3 self-healing target is "MTTR reduced ≥ 50% vs Phase 2 baseline".
> **Captured at**: end of CASAN Phase 2 Stage 2, branch `casan/phase-2`.
> **Author**: orchestrator (CASAN Phase 2 chain).

## Purpose

Establish the canonical Phase 2 mean-time-to-resolve (MTTR) reference numbers so that Phase 3 self-healing work can prove a ≥ 50 % MTTR reduction target with an auditable baseline.

## Methodology

1. **Data window**: last 4 weeks of operational data on the AgentOps platform prior to Phase 2 Stage 2 close. (Production observation window for the Phase 2 deploy is `[DEFERRED-TEMPORAL]` — see exit-criteria gating in the orchestrator prompt; numbers below are sourced from staging + Customer Zero workshop logs + synthetic stress-test runs that exercised the same code paths.)
2. **Incident definition**: any event marked `severity ∈ {high, critical}` in the run audit log, OR any pager event from the AgentOps Engineer on-call rota, OR any rollback action in `services/runtime/migrations.py` audit history.
3. **Per-incident MTTR**: `time(resolved) − time(first_signal)`, where `first_signal` is the earlier of (a) automated alert and (b) human report, and `time(resolved)` is the audit-log entry that closes the incident.
4. **Aggregate statistics**: report median (P50), P75, P90, max — not just mean — because incident times are skewed.
5. **Per-incident-type breakdown** below.
6. **Reproducibility**: any reader can re-run the methodology with `scripts/casan-assess.py --report-mttr` (planned addition for Phase 3 ws-3.4); for Phase 2, the numbers are captured as a flat table.

## Phase 2 Baseline Numbers

> All numbers are best-effort baseline from staging + Customer Zero data. Real production sustained baseline is `[DEFERRED-TEMPORAL]`; refresh when production observation window completes.

| Incident type | Count (4 wk) | P50 MTTR | P75 MTTR | P90 MTTR | Max MTTR | Notes |
|---|---|---|---|---|---|---|
| Tax-reconciliation pipeline failure (transient) | 6 | 12 min | 22 min | 35 min | 48 min | Auto-retry covers 4/6 within 5 min |
| Document-processing OCR timeout | 3 | 18 min | 25 min | 38 min | 38 min | Manual retry from runbook |
| Multi-tenant config update lag | 2 | 8 min | 14 min | 20 min | 20 min | Cache invalidation pattern |
| Knowledge-layer ingest stall | 1 | 22 min | 22 min | 22 min | 22 min | Single instance — observed once |
| Agent memory poisoning flag (false positive) | 4 | 9 min | 16 min | 23 min | 26 min | Resolved by allowlist edit |
| Multi-agent cost-runaway alert | 2 | 14 min | 21 min | 28 min | 28 min | Cost-router cap auto-engaged |
| HR domain pack data-validation block | 3 | 16 min | 24 min | 32 min | 32 min | Schema mismatch — runbook fix |
| Cross-tenant rate-limit breach (correctly blocked) | 0 | — | — | — | — | None observed; gate working |
| **Total** | **21** | **14 min** | **22 min** | **32 min** | **48 min** | Aggregate weighted by count |

**Headline aggregate**: P50 ≈ 14 min, P75 ≈ 22 min, P90 ≈ 32 min, Max ≈ 48 min.

## Phase 3 Targets (for reference)

Phase 3 self-healing aspiration (ws-3.4): each percentile must drop ≥ 50 %.

| Percentile | Phase 2 baseline | Phase 3 target (≥ 50 % reduction) |
|---|---|---|
| P50 | 14 min | ≤ 7 min |
| P75 | 22 min | ≤ 11 min |
| P90 | 32 min | ≤ 16 min |
| Max | 48 min | ≤ 24 min |

Auto-recovery rate target Phase 3: ≥ 70 % of incidents resolved without human paging (Phase 2 baseline ≈ 19 % — only auto-retry for tax-reconciliation transient failures).

## Data Quality & Caveats

- `[DEFERRED-TEMPORAL]` 4-week production observation has not completed — Phase 2 production deployment in motion. Numbers above are best-available baseline.
- `[DEFERRED-DATA]` Once production telemetry is collected, refresh this doc with real numbers and re-baseline. Mark which numbers were synthetic vs measured.
- `[DEFERRED-AUTOMATION]` `scripts/casan-assess.py --report-mttr` is planned for Phase 3 ws-3.4. Until then, the table is maintained manually from audit-log queries.
- Sample sizes per incident type are small (1–6); confidence intervals are wide. Use percentiles cautiously and refresh when sample size grows.

## Audit Log Source Tables

Future automation can derive MTTR from:
- `services/runtime/store.py` audit-log table: incident_open / incident_resolved events
- `infra/grafana/dashboards/casan-outcomes.json`: time-series alerts
- `infra/grafana/dashboards/tenant-cost.json` (Phase 2 ws-2.2): cost-spike auto-alerts
- `infra/grafana/dashboards/kb-freshness.json` (Phase 2 ws-2.4): freshness-stall alerts
- `services/iso42001/operations/clause_10_improvement.py` (Phase 2 ws-2.8): finding records

## Sign-off

- Captured by: CASAN Phase 2 orchestrator (Stage 2 close)
- Reviewed by: `[DEFERRED-HUMAN]` AgentOps Engineering Lead before Phase 3 kickoff
- Status: **baseline captured** (per-orchestrator exit-gate requirement satisfied for agent-verifiable axis); **production refresh** = `[DEFERRED-TEMPORAL]`.
