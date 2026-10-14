# UC10-Succeed — Stage 3 (R3) DONE

> Helm-only worker resource + liveness hardening. Verified by `helm template`; deploy in Stage 4.
> Reads: docs/_handoff/uc10-stage-2-done.md.

## Root cause (live-verified)
Worker restarts were `exitCode=137` (SIGKILL): `/health` (:9101) answered 200 every 5s until a ~65s gap during
bootstrap → 6 liveness failures → SIGKILL. Compounding causes:
1. Startup loop-starvation: one-time bootstrap (Store migrations + seed_and_load_registry + agent/tool/persona
   registration ~60s) + the **20-orphan thundering herd** (R1) starved the `/health` coroutine past the 60s liveness grace.
2. Resource divergence: a prior `kubectl set resources` bumped the LIVE pod to request 1Gi/limit 4Gi, but the chart
   still said request 256Mi/limit 1Gi → `helm upgrade` would REVERT to OOM-prone 1Gi; 256Mi request also put HPA
   memory 80% at 205Mi → thrash.

Already-in-code mitigations (NOT changed): all CPU activities use `await asyncio.to_thread(...)`
(tax.transform_cqt/transform_bi/detect/reconcile/write_reports); `/health` is an independent asyncio.gather task →
a real-volume transform does NOT block the loop at runtime.

## Deliverables (helm only — no kubectl set)
- **R3a** `infra/helm/agentops-worker/templates/deployment.yaml`: added a `startupProbe` (httpGet /health:9101,
  periodSeconds 5, failureThreshold 30 = **150s startup grace**) fronting liveness. Liveness keeps 60s runtime grace
  (failureThreshold 6 × 10s, timeout 5s). k8s-idiomatic (Context7 kubernetes.io) — once startup succeeds, liveness takes over.
- **R3b** `infra/helm/agentops-worker/values.yaml`: worker `resources` → request cpu 250m/mem **1Gi**, limit cpu **2**/mem **4Gi**.
  Fixes OOM (35MB CSV transform ~625Mi spike) + HPA memory thrash + ends the throwaway divergence (helm = source of truth).
- **R3c** `hpa.yaml`: unchanged (targetCPU 70%/targetMemory 80%, min 2/max 5) — the request bump alone fixes memory thrash.

## Verification
- `helm template agentops-worker infra/helm/agentops-worker` → RENDER OK. Main worker container:
  `requests {cpu:250m, mem:1Gi}, limits {cpu:2, mem:4Gi}`, `startupProbe {period:5,timeout:5,failureThreshold:30}`,
  `livenessProbe {failureThreshold:6,timeout:5}`.
- Worker stability since Stage-1 purge: 0 new restarts (p4qpz=1, xmkg5=2 unchanged @ 21:26), 0 flood lines.

## For Stage 4
- Deploy worker with **`./scripts/deploy-fast.sh --helm worker`** (values + template changed → must use --helm, not rollout-restart).
- After deploy: confirm the worker pods come up Ready (startupProbe passes within 150s), live resources show 1Gi/4Gi
  (helm now matches), and a real-volume transform does NOT OOM (`kubectl top pod` < 4Gi) or trip liveness (0 restarts).
- Also `--helm api` (Stage-2 persist-on-start is in routes_runs.py → API image must be rebuilt) and worker (Stage-1 shim + Stage-2 materialize → worker image rebuilt).
