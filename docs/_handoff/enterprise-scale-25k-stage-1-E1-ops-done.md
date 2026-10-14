# enterprise-scale-25k — Stage 1 · E1-ops — DONE

Agent **E1-ops** (T-8 SLO observability · T-9 multi-AZ · T-10 JWKS cache). Branch
`feat/khoipd-kb-policy-chatbot`. No commit (per orchestrator). All work verified by
command on the live kind cluster + real test Postgres.

## Deliverables (all ✅)

### T-8 — SLO metrics + Prometheus/Grafana observability
- **`services/runtime/knowledge/metrics.py`** (+124 lines, now 419 ≤ 500): three
  per-tenant SLO series at the SSE boundary + Stage-2 wiring helpers. Additive only
  (`record_answer`/`ANSWER_*` untouched). Families register on the default REGISTRY →
  auto-exposed by the API `/metrics` (prometheus-fastapi-instrumentator).
- **`infra/observability/**`** (new): install script, minimal values, monitors, rules,
  dashboard, README.

### T-9 — multi-AZ manifests
- `infra/helm/agentops-{api,worker}/templates/deployment.yaml`: soft `podAntiAffinity`
  (preferred, hostname) + `topologySpreadConstraints` (zone + hostname, **ScheduleAnyway**).
- `infra/helm/vllm/templates/deployment.yaml`: `topologySpreadConstraints` only
  (preserves the operator-owned `.Values.affinity` passthrough; GPU pods are 1-per-node).
- `infra/helm/agentops-{api,worker,vllm}/templates/pdb.yaml`: **`maxUnavailable: 1`**
  (overridable via `pdb.maxUnavailable`). **Fixes the wave-3 vLLM P3** (`minAvailable:1`
  with `replicaCount:1` made the GPU pod undrainable). Single-replica stays drainable;
  multi-replica caps voluntary disruptions at 1.

### T-10 — JWKS cache
- `services/api/auth.py`: `_get_jwks_client()` now sets `cache_jwk_set=True` +
  `lifespan=_JWKS_CACHE_TTL_S` (300s) **explicitly**. VERIFIED (PyJWT 2.12.1): the
  default already caches + refreshes-on-kid-miss, so this makes the behaviour pinned/
  visible and testable — it does NOT add a second cache (canonical path, rules §13).

### Tests (new)
- `services/tests/test_kb_slo_metrics.py`, `services/tests/test_jwks_cache.py`.

## Contracts / shapes

**New metrics (bounded labels):**
| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `agentops_kb_first_frame_seconds` | Histogram | `tenant,tier` | R-1 TTFT (time to first user-visible SSE frame) |
| `agentops_kb_turn_seconds` | Histogram | `tenant,tier` | R-2 full user-visible turn latency |
| `agentops_kb_turn_errors_total` | Counter | `tenant,code` | R-4 transport/stream errors |

`tenant` ∈ `{fptshop, long_chau, other}` (unknown→`other`); `tier` ∈ `ANSWER_TIERS`+`other`;
`code` = short code (`STREAM_FAILED`/error-frame). Buckets include le=`"1.0"/"2.0"/"8.0"`
(verified exact — SLI rules depend on it).

**Stage-2 wiring (E2-int, into `routes_kb_chat` — DO NOT let me edit routes):**
```python
from services.runtime.knowledge import metrics as kb_metrics
timer = kb_metrics.KbTurnTimer(tenant_of(p))     # at turn start (tenant from verified principal)
# in _event_stream, on the first yielded SSE frame:
timer.mark_first_frame()                          # idempotent (records the FIRST frame only)
# on the `done` frame (tier known):
timer.finish(done_data["tier"])                   # observes first_frame + turn with the tier
# on an `error` frame / torn stream (STREAM_FAILED):
timer.error("STREAM_FAILED")
```
The timer defers the first-frame histogram observation to `finish()` because the tier is
only known at `done`. Discrete `record_first_frame/record_turn/record_turn_error(tenant,…)`
are also exported if a non-timer call site needs them.

## Observability bundle (`infra/observability/`)
- `install-kube-prometheus-stack.sh` — explicit installer, ns `ho-agentops-obs`, chart
  pinned **92.3.0** (appVersion v0.94.1), Alertmanager **disabled**, discovers monitors/
  rules cross-namespace (`*SelectorNilUsesHelmValues: false`). NOT auto-run.
- `servicemonitors/`: `agentops-api` (PodMonitor, `portNumber: 8000`), `agentops-worker`
  (PodMonitor, named port `metrics` 9100), `vllm` (ServiceMonitor, composer+guard).
- `rules/`: `slo-recording-rules.yaml` (SLIs + per-tenant/tier p95) + `slo-burn-rate-alerts.yaml`
  (multi-window multi-burn-rate, fast-burn page / slow-burn ticket, R-1..R-6). 25 rules, promtool-clean.
- `dashboards/slo-overview.json` — 12 panels (per-tenant TTFT/full p95, availability,
  error-rate, LLM inflight/rejected, DB pool, admission queue, Redis errors, cache hit).

**Dashboard cross-deps (panels show No-Data until the owning agent lands the metric; update
the one-line expr if the name differs):**
- Admission queue (R-13): expects `agentops_admission_queue_depth`, `agentops_admission_wait_seconds_bucket` — **E1-bp / T-7**.
- Redis errors (R-11/R-17): expects `agentops_redis_errors_total{op}` — **E1-redis / T-15**.
Everything else uses already-existing series (`agentops_kb_*`, `agentops_llm_*`, `agentops_db_pool_*`).

## Notes for orchestrator / Stage 2
1. **vLLM scrape** needs the vLLM chart deployed with `networkPolicy.monitoring.enabled=true`
   + `networkPolicy.monitoring.namespace=ho-agentops-obs` (/metrics shares the inference port).
   GPU-gated (TD-0306), so prepared-not-active.
2. **Dead values key:** `pdb.minAvailable` in `agentops-{api,worker}/values.yaml` and
   `vllm/values*.yaml` is now unreferenced (templates use `pdb.maxUnavailable|default 1`).
   Benign; drop when convenient (api values owned by E1-bus).
3. **No new config file edited** (per rule): JWKS TTL is a module constant
   (`auth._JWKS_CACHE_TTL_S`), not an env var. If you want it tunable, add a setting to
   `kb_serving_settings.py` (orchestrator-owned) and I'll read it.

## Verification (by command)
- `helm template` api/worker/vllm: render OK. `kubectl apply --dry-run=server` on live
  kind for Deployment+PDB (all three): **accepted** (soft constraints never block → kind schedules).
- `helm template` kube-prometheus-stack 92.3.0 + my values: 103 objects, **0 Alertmanager**.
- `promtool check rules` (docker prom/prometheus v3.1.0) on extracted PrometheusRule specs: **SUCCESS, 25 rules**.
- `pytest`: **19 passed** (new) + **45 passed** (affected: production_hardening,
  knowledge_memory_observability, worker_metrics_endpoint, ws_auth_client_roles). ruff clean. secret-scan CLEAN.
- JWKS test proves 1 fetch across 10 verifications + exactly 1 refresh on kid rotation (real PyJWKClient, network mocked).

## Context7 (2026-10-11)
- kube-prometheus-stack **92.3.0** / Prometheus Operator **v0.94.1** (verified via live
  `helm search repo`; Context7 index was stale at 45.7.1). PodMonitor `portNumber` + `ruleSelectorNilUsesHelmValues` semantics confirmed from the pulled chart CRD/values.
- Prometheus recording-rule + multi-window multi-burn-rate pattern (prometheus.io docs).
- k8s topologySpreadConstraints / PDB (policy/v1) — validated by server-side admission on live kind.

## ⚠ Cross-agent finding (NOT an E1-ops regression — needs E1-stream)
`services/tests/test_kb_answer_cascade.py::test_mock_mode_answer_is_grounded` FAILS in the
**shared** working tree (`verdict == verify_failed`, expected `answered`), order-dependent
(passes in isolation, fails after earlier tests in the file; serial, deterministic 4/4).
**Proven NOT caused by E1-ops:** clean HEAD + ONLY my `metrics.py`+`auth.py` → **40 passed**.
In the shared tree `kb_answer_verify.py` **and** `test_kb_answer_cascade.py` DIFFER from HEAD
(E1-stream's T-14 per-sentence progressive verifier). → owner **E1-stream**: the per-sentence
verifier change appears to make the multi-sentence mock answer fail grounding under some
in-file ordering. Recommend E1-stream reproduce with `pytest services/tests/test_kb_answer_cascade.py -p no:randomly -n0`.
