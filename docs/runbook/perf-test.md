# Perf test runbook — enterprise scale 25k (platform tiers)

> Spec: `docs/specs/enterprise-scale-25k.html` (SLOs R-1…R-6, perf plan S1–S5 / F1–F5).
> Owner: `KhoiPD@fpt.com`. Scope: the **platform** under load (API pods, SSE bus,
> rate-limit/quota, admission/backpressure, PgBouncer/PG, Redis), **not** the model.

## ⚠️ Perf only — never functional E2E

These runs drive the platform with the **LLM simulator** (`tools/llm_sim`), an
OpenAI-compatible server with configurable latency/concurrency. It is **not a model** —
its KB answers are deterministic verbatim echoes of the retrieved context (citation-valid
so the real verifier passes, proven by `services/tests/test_llm_sim.py`). Correctness,
golden runs and Playwright **always** use the real self-hosted model (rules.md §5.1, §7.1).
The sim is wired **only** by the `values-perf.yaml` overlays and is reachable only
in-cluster. **After a perf run, restore the real model** (see the last section).

## Two measurement layers (complementary — spec §Verification)

| Tool | Model | Measures | Why |
|------|-------|----------|-----|
| `services/runtime/ai/eval/kb_load_test.py` | closed-loop (N users wait) | **TTFT (R-1)**, verdict/tier/citation quality under load, `/healthz` + inflight signals | SSE + Keycloak + first-frame stopwatch already built; the only lane that sees **time-to-first-token** |
| **k6 v2** (`perf/k6/*.js`) | open-model (`*-arrival-rate`) | **full-answer p95 (R-2), error rate (R-4), 503/busy (R-6)**, fairness (R-5) | 25k traffic is open-model; k6 arrival-rate models it and `thresholds` are the pass/fail gate |

k6 native `http` is **not** streaming-native, so the k6 scripts read the **full SSE
response** (total latency + final verdict); TTFT comes from the closed-loop lane. (A true
per-event timing needs `xk6-sse` + a custom k6 binary, which would break `k6 inspect` on
the vanilla binary — intentionally avoided.)

## 0. Prerequisites

- kind cluster `ho-agentops` up; infra (PG, Redis, Keycloak, MinIO, OTel) in
  `ho-agentops-infra`; `k6 v2.x` on the host (`k6 version`).
- `AGENTOPS_DEV_AUTH=0` on the API (real Keycloak login — rules.md §5.8). Seed users
  (password `demo`), e.g. `finance.lead` (fptshop), `finance.staff` (long_chau).

## 1. Deploy the simulator + point the LLM tiers at it

```bash
# build + load the sim image
docker build -f tools/llm_sim/Dockerfile -t llm-sim:dev .
kind load docker-image llm-sim:dev --name ho-agentops
kubectl apply -f infra/kind/llm-sim.yaml
kubectl rollout status deploy/llm-sim -n ho-agentops

# deploy fresh code FIRST (rules.md §5.8), then point the LLM tiers at the sim
./scripts/deploy-fast.sh api worker
helm upgrade --install agentops-api infra/helm/agentops-api \
  -f infra/helm/agentops-api/values.yaml -f infra/helm/agentops-api/values-perf.yaml \
  -f secret.yaml --wait --timeout 180s
helm upgrade --install agentops-worker infra/helm/agentops-worker \
  -f infra/helm/agentops-worker/values.yaml -f infra/helm/agentops-worker/values-perf.yaml \
  -f secret.yaml --wait --timeout 180s
```

Verify the API talks to the sim (not a GPU):

```bash
kubectl exec deploy/agentops-api -n ho-agentops -- sh -c 'echo $LLM_BASE_URL_STANDARD'
#   → http://llm-sim.ho-agentops.svc.cluster.local:8000/v1
kubectl logs deploy/llm-sim -n ho-agentops --tail=5          # requests arriving
curl -sk https://agentops.test/api/healthz                   # platform reachable (200)
```

## 2. Arrival-rate derivation (document with every run)

B fixed the **design** point at **5% CCU = 1,250** concurrent users, **stress** at
**10% = 2,500** (OQ-1). Traffic is open-model, so k6 drives a **rate** (turns/s):

```
per-user turn rate  r = 1 / (W_turn + Z)          W_turn ≈ 1.3 s, Z ≈ 50 s (think time)
DESIGN  λ = 1250 · r ≈ 24 turns/s                 (sensitivity Z=45→27, Z=60→20)
STRESS  λ = 2500 · r ≈ 49 turns/s
```

Defaults live in `perf/k6/lib/config.js` (`DESIGN_RATE=24`, `STRESS_RATE=49`), all
env-overridable. Re-derive after 2 weeks of real traffic (OQ-1).

## 3. Scenarios (all through the ingress)

Run from the repo root. Export a run dir and the summary for each:

```bash
mkdir -p perf/k6/out
run(){ k6 run --summary-export="perf/k6/out/$1-$(date +%Y%m%d-%H%M%S).json" "perf/k6/$1.js"; }
```

| # | Command | Pass gate (SLO) |
|---|---------|-----------------|
| **S1** ramp→saturation | `run s1-ramp` (or `-e S1_MAX_RATE=80`) | records the knee (first stage p95 > 2× baseline **or** err > 1%); no abort — read per-stage output + `/metrics` (`agentops_llm_inflight_calls`, `..._concurrency_rejected_total`) |
| **S2** steady peak (design) | `run s2-steady-peak` | **thresholds gate**: `kb_full_latency p95<8000` (R-2), `kb_error_rate<0.5%` (R-4), `kb_5xx<0.1%` + `kb_busy<1%` (R-6) |
| **S2** stress (2,500 CCU) | `k6 run -e RATE=49 perf/k6/s2-steady-peak.js` | no 503, no pod restart; busy may rise (expected under stress) |
| **S3** spike 3× / 2 min | `run s3-spike` | `kb_5xx<0.1%` (0 503), `kb_busy<1%`; **+ compute dedup**: `kubectl exec deploy/agentops-api -- ...` count `ai_invocations` composer calls ≪ turns (cache+singleflight) |
| **S4** soak (local 30 min) | `run s4-soak` | p95 flat, 0 restart; RSS flat (`kubectl top pod -n ho-agentops`) |
| **S4** soak (full 4h) | `k6 run -e DURATION=4h perf/k6/s4-soak.js` | same, over 4h |
| **S5** fairness | baseline: `k6 run -e ONLY_B=1 perf/k6/s5-fairness.js` → then `run s5-fairness` | tenant B p95 rises **≤ 20%** vs its baseline (R-5); compare `kb_full_latency{tenant:long_chau}` p95 across the two runs |

TTFT (R-1) lane, in parallel with S2:

```bash
kubectl port-forward -n ho-agentops-infra pod/postgres-postgresql-0 5433:5432 &  # if needed
python -m services.runtime.ai.eval.kb_load_test \
  --base-url https://agentops.test/api --levels 1,2,4,8,12 --duration-s 60 \
  --questions data/knowledge-base/golden/conversations.jsonl \
  --out data/knowledge-base/load/runs/$(date +%Y%m%d-%H%M%S)/
#   → load_test.json + load_test.html (TTFF p50/p95 per level)
```

## 4. Failure injection (F1–F5 — degrade-to-resolvable, never silent-wrong)

Run **S2 steady in one terminal** while injecting, and watch
`curl -sk https://agentops.test/api/healthz` + `kubectl get pods -n ho-agentops -w`.

### F1 — model slow / down (via the sim)

```bash
# slow: TTFT ×20, token rate ÷20 (rollout stall)
kubectl set env deploy/llm-sim -n ho-agentops SIM_SLOW_MODE=1
kubectl rollout status deploy/llm-sim -n ho-agentops
# … run S2/S3 … expect: admission queue + "Em đang bận" (R-13), /healthz < timeout,
#    0 503-storm, 0 pod restart. Then restore:
kubectl set env deploy/llm-sim -n ho-agentops SIM_SLOW_MODE-

# down: no replicas (connection refused → gateway fail-closed, guard blocks)
kubectl scale deploy/llm-sim -n ho-agentops --replicas=0
# … expect: guard fail-closed, no crash, recovers on scale-up …
kubectl scale deploy/llm-sim -n ho-agentops --replicas=1
```
Alternative (error injection instead of slow): `kubectl set env deploy/llm-sim -n
ho-agentops SIM_ERROR_RATE=0.3` (30% HTTP 500) → `SIM_ERROR_RATE-` to restore.

### F2 — Redis down (F2 pass gate: degrade to PG, 0 leak)

```bash
# HA target (after E1-data Redis Sentinel): kill the master, Sentinel promotes a replica
kubectl delete pod -n ho-agentops-infra -l app.kubernetes.io/name=redis,role=master
# current single-instance Redis (Deployment "redis"): delete the pod
kubectl delete pod -n ho-agentops-infra -l app=redis
```
Expect: cache/singleflight/quota degrade safely to PG; **verifier/ACL/guard still run
(0 leak)**; no crash. (Single-instance = a short gap until the pod restarts; HA = failover.)

### F3 — PostgreSQL failover

```bash
# HA target (after E1-data primary+replica): delete the primary, replica promotes
kubectl delete pod -n ho-agentops-infra postgres-postgresql-0
```
Expect: retrieval reads continue on the replica during failover; recover < R-10 budget;
0 committed-data loss. (Current single PG = restart gap; the HA replica lands with E1-data.)

### F4 — lose one API pod / AZ (drain)

```bash
kubectl delete pod -n ho-agentops -l app.kubernetes.io/name=agentops-api   # one pod
# multi-node only (AZ drain): kubectl cordon <node> && kubectl drain <node> \
#   --ignore-daemonsets --delete-emptydir-data
```
Expect: HPA/anti-affinity keep service in SLO (R-15); SSE reconnects to another pod with
no lost events (R-7). (On single-node kind the API is pinned to 1 replica — this validates
restart recovery; true multi-pod SSE is validated on the multi-node cluster, Stage 2.)

### F5 — SSO login storm (Keycloak burst)

```bash
k6 run -e LOGIN_PEAK=120 --summary-export=perf/k6/out/f5-$(date +%H%M%S).json \
  perf/k6/f5-login-storm.js
```
Expect: `sso_login_latency p95 < 2000ms` (R-16); the API's JWKS cache means a protected
call does **not** re-hit Keycloak per request — confirm with Keycloak logs
(`kubectl logs -n ho-agentops-infra deploy/keycloak | grep token` stays flat during the
protected-call load).

## 5. Login handling (all scripts)

S1–S5 call `/auth/login` (password grant) **once per user in `setup()`** and reuse the
bearer across VUs (`perf/k6/lib/kb.js::login`) — the morning login peak is isolated to
**F5**, which deliberately logs in every iteration to stress Keycloak.

## 6. Report collection

- **k6**: `--summary-export=perf/k6/out/<scenario>-<ts>.json` (threshold pass/fail +
  p50/p90/p95/p99 per metric, tagged by tenant). Add `K6_WEB_DASHBOARD=true
  K6_WEB_DASHBOARD_EXPORT=perf/k6/out/<scenario>.html` for an HTML report.
- **kb_load_test**: `--out <dir>` → `load_test.json` + `load_test.html` (TTFF per level,
  saturation point, `/healthz` + inflight signals).
- **platform**: `kubectl top pod -n ho-agentops` (CPU/RAM per tier → capacity model),
  `/metrics` deltas (`agentops_llm_inflight_calls`, `..._concurrency_rejected_total`,
  guard/rewrite counters), `kubectl get pods` restart counts (must be 0).

Feed pod/CPU/RAM-per-tier back into the spec capacity model (Stage 2, E2-perf).

## 7. Restore the real model (MANDATORY after a perf run)

```bash
# redeploy WITHOUT values-perf.yaml (local kind uses host-ollama via values-local.yaml)
helm upgrade --install agentops-api infra/helm/agentops-api \
  -f infra/helm/agentops-api/values.yaml -f infra/helm/agentops-api/values-local.yaml \
  -f secret.yaml --wait
helm upgrade --install agentops-worker infra/helm/agentops-worker \
  -f infra/helm/agentops-worker/values.yaml -f infra/helm/agentops-worker/values-local.yaml \
  -f secret.yaml --wait
kubectl delete -f infra/kind/llm-sim.yaml           # remove the sim
kubectl exec deploy/agentops-api -n ho-agentops -- sh -c 'echo $LLM_BASE_URL_STANDARD'
#   → http://host-ollama... (real model restored). Re-run golden to confirm no regression.
```
