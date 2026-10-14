# Load-Test Runbook — HPA Validation

> **Owner:** SRE Lead
> **Audience:** SRE on-call · DevOps Lead · Capacity reviewer · PM (D2 sign-off)
> **Pre-requisites:** `kubectl` access vào target cluster + namespace; k6 v0.50+ (recommended v1.7.x) installed locally hoặc on jump host; Grafana + Prometheus read access cho cluster nơi load-test chạy.
> **Version:** 1.0
> **Last reviewed:** 2026-05-21
> **Next review:** 2026-08-21
> **Companion docs:** [`capacity-and-sizing.md`](./capacity-and-sizing.md), [`production-readiness-checklist.md`](./production-readiness-checklist.md), [`production-deployment-runbook.md`](./production-deployment-runbook.md)

---

## 1. Purpose

Validate HPA defaults pinned trong `infra/helm/agentops-api/values.yaml` (CPU 70 % / mem 80 % / min 2 / max 5; PDB `minAvailable: 1`) **trước khi cutover production**.

PM cần ký off D2 (PM Action Board) dựa trên output của runbook này. Verdict yêu cầu:

- ✅ HPA scale-up trigger đúng ngưỡng dưới spike load.
- ✅ Latency p99 trong SLO trong cả 3 profile.
- ✅ Không có PDB violation khi rolling restart song song với traffic.

Runbook là **document + script**, không phải lệnh chạy tự động. SRE on-call execute trong change window staging hoặc UAT cluster; **không bao giờ chạy trực tiếp lên production**.

---

## 2. Prerequisites

### 2.1 Tooling

| Tool | Version | Cài đặt |
|---|---|---|
| `k6` | ≥ v0.50 (rec. v1.7.x) | `brew install k6` · [official install](https://grafana.com/docs/k6/latest/set-up/install-k6/) · Linux: `gpg --no-default-keyring --keyring /usr/share/keyrings/k6-archive-keyring.gpg --keyserver hkp://keyserver.ubuntu.com:80 --recv-keys C5AD17C747E3415A3642D57D77C6C491D6AC1D69 && echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" \| sudo tee /etc/apt/sources.list.d/k6.list && sudo apt-get update && sudo apt-get install k6` |
| `kubectl` | matching cluster minor | `brew install kubectl` |
| `metrics-server` | installed in cluster | xem [`capacity-and-sizing.md §6`](./capacity-and-sizing.md) |

Verify k6 version:

```bash
k6 version
# k6 v1.7.0 (commit/<sha>, go1.23.x, darwin/arm64)
```

### 2.2 Access

| Asset | Required |
|---|---|
| `kubectl` context | `agentops-staging` (default) hoặc `agentops-uat` |
| Namespace | `ho-agentops` |
| Bearer token | Keycloak service account `loadtest-runner` với scope `read:runs read:agents write:dry-run` |
| Grafana | Folder `AgentOps / Production` — dashboard `agentops-api-hpa` |
| Prometheus | Datasource `mimir-prod` — query access |

### 2.3 Safety guardrails

- **NEVER** target a `BASE_URL` that resolves to a production ingress unless:
  1. Change window đã được approve (CR ticket linked).
  2. SRE on-call paged in (Slack `#sre-oncall`).
  3. Customer-facing maintenance banner đã bật.
- Tất cả write traffic dùng **dry-run endpoint** — không bao giờ trigger real Temporal workflow trong load test.
- Set `kubectl config use-context agentops-staging` trước khi chạy bất kỳ profile nào; verify bằng `kubectl config current-context`.

---

## 3. Test profiles

Ba profile chạy tuần tự, mỗi profile có script k6 riêng tại `scripts/load-test/`.

### 3.1 Profile A — Baseline (read-only smoke)

| Field | Value |
|---|---|
| Script | [`scripts/load-test/k6-baseline.js`](../../scripts/load-test/k6-baseline.js) |
| Load | 50 RPS sustained |
| Duration | 5 min |
| Endpoints | `GET /healthz`, `GET /api/v1/agents`, `GET /api/v1/runs?limit=10` |
| **Expectation** | HPA **does not** scale (replicas stay at `minReplicas=2`); p99 < 500 ms; error rate < 0.1 %; CPU < 50 % avg. |

Mục đích: confirm baseline latency và verify HPA không over-reactive (false-positive scale-up khi load thấp).

### 3.2 Profile B — Spike (HPA scale-up trigger)

| Field | Value |
|---|---|
| Script | [`scripts/load-test/k6-spike.js`](../../scripts/load-test/k6-spike.js) |
| Load | ramp 0 → 300 RPS in 60 s, hold 5 min, ramp down 30 s |
| Duration | ~6.5 min |
| Endpoints | `GET /healthz`, `GET /api/v1/runs?limit=10` |
| **Expectation** | HPA scale-up triggered **within 2 min** of hitting 300 RPS; replicas reach 3–5 within 3 min; steady-state p99 < 1 s; error rate < 0.1 %; no `503` from ingress. |

Mục đích: validate HPA reaction time + max replica cap.

### 3.3 Profile C — Sustained mixed (PDB + rolling restart)

| Field | Value |
|---|---|
| Script | [`scripts/load-test/k6-sustained.js`](../../scripts/load-test/k6-sustained.js) |
| Load | 200 RPS sustained, 80 % GET / 20 % dry-run POST |
| Duration | 30 min |
| Endpoints | `GET /api/v1/runs?limit=20`, `POST /api/v1/workflows/dry-run` |
| Operator action | At **t = 15 min** run `kubectl rollout restart deployment/agentops-api -n ho-agentops` |
| **Expectation** | HPA stable at 3 replicas; rolling restart respects PDB `minAvailable: 1` (always ≥ 1 ready pod); zero 5xx during restart; read p99 < 800 ms; write p99 < 2 s. |

Mục đích: validate steady-state capacity + PDB không bị vi phạm khi rolling update song song với traffic.

---

## 4. Acceptance thresholds

| Profile | RPS | p50 | p95 | p99 | Error rate | Replica count (end) | HPA events |
|---|---|---|---|---|---|---|---|
| A — Baseline | 50 | < 100 ms | < 300 ms | < 500 ms | < 0.1 % | 2 (no scale) | 0 scale-up |
| B — Spike | 300 (peak) | < 200 ms | < 600 ms | < 1 s | < 0.1 % | 3–5 | ≥ 1 scale-up within 2 min |
| C — Sustained | 200 | < 150 ms read / < 500 ms write | < 400 ms / < 1.2 s | < 800 ms / < 2 s | < 0.1 % | 3 (stable) | 0 PDB violation events |

Bất kỳ row nào **fail** ≥ 1 cột → block production cutover; open follow-up ticket trước khi retry.

---

## 5. Execution

Mỗi profile chạy độc lập. Mở **3 terminal**:

- **Term 1**: chạy k6.
- **Term 2**: watch HPA + pods.
- **Term 3**: watch events + describe HPA on demand.

### 5.1 Pre-flight (5 min trước mỗi profile)

```bash
# Confirm context
kubectl config current-context
# → agentops-staging

# Confirm metrics-server alive
kubectl top pods -n ho-agentops | head -5

# Snapshot current state (baseline for delta comparison)
kubectl get hpa -n ho-agentops -o wide > /tmp/hpa-before.txt
kubectl get pods -n ho-agentops -l app=agentops-api -o wide > /tmp/pods-before.txt

# Confirm SLO dashboard open in Grafana
open "https://grafana.<env>.fpt.com.vn/d/agentops-api-hpa"
```

### 5.2 Run Profile A

**Term 1** — start k6:

```bash
export BASE_URL=https://agentops.staging.fpt.com.vn
export AUTH_TOKEN=$(./scripts/get-loadtest-token.sh)  # fetches Keycloak SA token

k6 run \
  --env BASE_URL="$BASE_URL" \
  --env AUTH_TOKEN="$AUTH_TOKEN" \
  scripts/load-test/k6-baseline.js
```

**Term 2** — watch HPA + pods:

```bash
kubectl get hpa agentops-api -n ho-agentops -w
# Expected: TARGETS column stays low (~5–15 % CPU); REPLICAS stays at 2.

# In parallel pane:
kubectl top pods -n ho-agentops -l app=agentops-api -w
```

**Term 3** — describe on demand:

```bash
kubectl describe hpa agentops-api -n ho-agentops
kubectl get events -n ho-agentops --sort-by='.lastTimestamp' | tail -20
```

### 5.3 Run Profile B

Same terminal layout. Replace script:

```bash
k6 run \
  --env BASE_URL="$BASE_URL" \
  --env AUTH_TOKEN="$AUTH_TOKEN" \
  scripts/load-test/k6-spike.js
```

**Expected timeline**:

| t (min) | Phase | Observation |
|---|---|---|
| 0:00 | ramp start | RPS climbs 0 → 300 |
| 1:00 | hold start | CPU on existing 2 pods climbs > 70 % |
| 1:30–2:00 | HPA decision | `kubectl get hpa` shows `TARGETS` > 70 %, replicas event log shows `SuccessfulRescale` |
| 2:00–3:00 | scale-up complete | replicas reach 3–4; CPU drops back toward 60 % |
| 6:00 | ramp down | scale-down stabilization (5 min cooldown by default) — replicas remain at peak |

### 5.4 Run Profile C

```bash
k6 run \
  --env BASE_URL="$BASE_URL" \
  --env AUTH_TOKEN="$AUTH_TOKEN" \
  --env DRY_RUN=1 \
  scripts/load-test/k6-sustained.js
```

**At t = 15:00** (mid-test) trigger rolling restart in **Term 3**:

```bash
date +%H:%M:%S
kubectl rollout restart deployment/agentops-api -n ho-agentops
kubectl rollout status deployment/agentops-api -n ho-agentops --timeout=5m
```

Observe in Term 2: ≥ 1 pod stays `Ready` at all times (PDB enforced). Observe k6 in Term 1: zero spike trong error rate.

---

## 6. Observation commands (cheat sheet)

```bash
# Live HPA state
kubectl get hpa agentops-api -n ho-agentops -w

# Live pod state (replica count + CPU/mem)
kubectl top pods -n ho-agentops -l app=agentops-api -w

# Why did HPA decide what it decided?
kubectl describe hpa agentops-api -n ho-agentops

# Cluster events ordered by time (catches PDB violations, OOMKill, FailedScheduling)
kubectl get events -n ho-agentops --sort-by='.lastTimestamp' | tail -30

# PDB status
kubectl get pdb -n ho-agentops
# DESIRED ≥ ALLOWED-DISRUPTIONS at all times. If ALLOWED = 0 during rollout → PDB held.

# Deployment rollout history (useful post-test)
kubectl rollout history deployment/agentops-api -n ho-agentops

# Recent scale events from API server audit
kubectl get events -n ho-agentops \
  --field-selector reason=SuccessfulRescale,involvedObject.kind=HorizontalPodAutoscaler
```

---

## 7. Pass / fail decision matrix

| Outcome | Verdict | Action |
|---|---|---|
| All 3 profiles meet §4 thresholds; HPA events as expected; no PDB violation; no 5xx | ✅ **PASS** | PM ký D2; cutover to prod approved |
| Profile A scales up (false positive) | ❌ FAIL | Raise `targetCPUUtilization` to 80 % hoặc `minReplicas` to 3; rerun A |
| Profile B does not scale within 2 min | ❌ FAIL | Check metrics-server lag; consider lowering `targetCPUUtilization` to 60 %; rerun B |
| Profile B replicas hit cap (5) and still p99 > 1 s | ⚠ WARN | Raise `maxReplicas` to 7; rerun B; if still fail → investigate DB / Temporal bottleneck |
| Profile C 5xx > 0.1 % during rolling restart | ❌ FAIL | PDB misconfigured or readinessProbe too lax — gate prod cutover |
| Profile C HPA flaps (scale up→down→up within 5 min) | ⚠ WARN | Tune `behavior.scaleDown.stabilizationWindowSeconds` (default 300 s usually OK; raise to 600 s) |

---

## 8. Sample run log (simulated PASS for Profile B)

> Bản dưới đây là **simulated expected output** — copy/paste vào morning report làm reference, KHÔNG phải log thật.

### 8.1 k6 stdout (last 40 lines)

```
running (6m30.0s), 000/200 VUs, 116241 complete and 0 interrupted iterations
spike_read ↓ [============================================] 000/200 VUs  6m30s

  █ THRESHOLDS

    http_req_failed
    ✓ 'rate<0.001' rate=0.04%

    http_req_duration{phase:steady}
    ✓ 'p(99)<1000' p(99)=812.43ms

  █ TOTAL RESULTS

    checks_total.......................: 232482  595.34/s
    checks_succeeded...................: 99.96%  232389 out of 232482
    checks_failed......................: 0.04%   93 out of 232482

    HTTP
    http_req_duration..................: avg=147.21ms min=22.4ms med=128.9ms p(95)=412.6ms p(99)=812.4ms
      { expected_response:true }.......: avg=146.88ms min=22.4ms med=128.7ms p(95)=411.9ms p(99)=809.1ms
      { phase:steady }.................: avg=153.6ms  min=24.1ms med=134.2ms p(95)=448.7ms p(99)=812.4ms
      { phase:ramp }...................: avg=98.4ms   min=22.4ms med=89.1ms  p(95)=204.8ms p(99)=387.2ms
    http_req_failed....................: 0.04%   46 out of 116241
    http_reqs..........................: 116241  297.95/s

    EXECUTION
    iterations.........................: 116241  297.95/s
    vus................................: 1       min=1       max=147
    vus_max............................: 200     min=200     max=200
```

### 8.2 `kubectl get hpa -w` delta

```
NAME            REFERENCE                  TARGETS                       MINPODS  MAXPODS  REPLICAS  AGE
agentops-api    Deployment/agentops-api    cpu: 12%/70%, mem: 34%/80%    2        5        2         3d
# ─── t=0:30 (ramp progressing)
agentops-api    Deployment/agentops-api    cpu: 48%/70%, mem: 41%/80%    2        5        2         3d
# ─── t=1:15 (CPU exceeds threshold)
agentops-api    Deployment/agentops-api    cpu: 87%/70%, mem: 52%/80%    2        5        2         3d
# ─── t=1:45 (HPA decides scale-up)
agentops-api    Deployment/agentops-api    cpu: 92%/70%, mem: 54%/80%    2        5        4         3d
# ─── t=2:30 (new pods Ready, load redistributed)
agentops-api    Deployment/agentops-api    cpu: 61%/70%, mem: 49%/80%    2        5        4         3d
# ─── t=6:00 (ramp-down complete, stabilization window holding)
agentops-api    Deployment/agentops-api    cpu: 18%/70%, mem: 36%/80%    2        5        4         3d
```

### 8.3 `kubectl describe hpa agentops-api` (relevant excerpt)

```
Events:
  Type    Reason             Age   From                       Message
  ----    ------             ----  ----                       -------
  Normal  SuccessfulRescale  4m    horizontal-pod-autoscaler  New size: 4; reason: cpu resource utilization (percentage of request) above target
```

### 8.4 `kubectl top pods -l app=agentops-api` snapshots

```
# t=0:00 (baseline)
NAME                              CPU(cores)   MEMORY(bytes)
agentops-api-7f4c9b9b-abcd1       18m          184Mi
agentops-api-7f4c9b9b-efgh2       21m          192Mi

# t=2:00 (peak before scale-up takes effect)
NAME                              CPU(cores)   MEMORY(bytes)
agentops-api-7f4c9b9b-abcd1       862m         421Mi
agentops-api-7f4c9b9b-efgh2       891m         437Mi

# t=3:00 (post scale-up, load redistributed)
NAME                              CPU(cores)   MEMORY(bytes)
agentops-api-7f4c9b9b-abcd1       614m         398Mi
agentops-api-7f4c9b9b-efgh2       598m         402Mi
agentops-api-7f4c9b9b-ijkl3       587m         312Mi
agentops-api-7f4c9b9b-mnop4       602m         318Mi
```

### 8.5 Verdict bloc cho morning report

```
Profile B (spike) — PASS
  • HPA scale-up triggered at t=1:45 (within 2 min ✓)
  • Replicas reached 4 within 3 min ✓
  • Steady-state p99 = 812 ms < 1 s ✓
  • Error rate 0.04 % < 0.1 % ✓
  • No 5xx from ingress
```

---

## 9. Rollback procedure

Nếu HPA thrashes (scale up → down → up trong < 5 min) HOẶC load test gây outage staging:

### 9.1 Immediate stop

```bash
# 1. Halt k6 — Ctrl+C in Term 1
# 2. Pin replicas to current count to stop HPA decisions (temporary)
kubectl scale deployment/agentops-api -n ho-agentops --replicas=3

# 3. Disable HPA (NOT delete — preserve config for post-mortem)
kubectl patch hpa agentops-api -n ho-agentops \
  --type='json' \
  -p='[{"op":"replace","path":"/spec/minReplicas","value":3},{"op":"replace","path":"/spec/maxReplicas","value":3}]'

# 4. Watch for stabilization
kubectl get pods -n ho-agentops -l app=agentops-api -w
```

### 9.2 Restore after fix

```bash
# Re-apply chart defaults (uses values.yaml)
helm upgrade agentops-api infra/helm/agentops-api \
  -n ho-agentops \
  --reuse-values

# Verify HPA back to min=2 max=5
kubectl get hpa agentops-api -n ho-agentops
```

### 9.3 Post-mortem template

Tạo issue `INFRA-HPA-<date>` ghi:

- Profile gây fail + RPS đạt được.
- Replica count timeline.
- CPU/mem timeline (Grafana screenshot).
- Root cause hypothesis (slow DB query? probe timeout? HPA threshold quá thấp?).
- Threshold mới đề xuất (CPU %, min/max replicas).
- Action items + owner.

---

## 10. PM sign-off (D2)

PM ký off D2 ("SRE load-test confirm HPA thresholds before production rollout") khi:

1. Cả 3 profile PASS theo §4.
2. Sample run log (§8 style) attached to ticket.
3. Verdict bloc trong morning report.
4. SRE Lead + DevOps Lead co-sign trong ticket comment.

Sign-off format (copy vào D2 ticket):

```
D2 SRE LOAD-TEST — SIGN-OFF
  Cluster:        agentops-staging
  Chart version:  agentops-api-<helm chart version>
  Profile A:      PASS — log: <link to k6 stdout>
  Profile B:      PASS — log: <link>
  Profile C:      PASS — log: <link>
  HPA config:     min=2 max=5 cpu=70% mem=80%   (unchanged)
  PDB config:     minAvailable=1                (unchanged)
  Reviewer:       <SRE name>, <DevOps name>
  Date:           YYYY-MM-DD
```

---

## 11. Cross-references

| Doc | Liên quan |
|---|---|
| [`capacity-and-sizing.md`](./capacity-and-sizing.md) | HPA derivation math, throughput targets, k6 tier definitions |
| [`production-readiness-checklist.md`](./production-readiness-checklist.md) | G1 metrics-server verification, pre-launch capacity gate |
| [`production-deployment-runbook.md`](./production-deployment-runbook.md) | G6 health gate post-deploy (uses same k6-baseline.js smoke) |
| [`observability-stack.md`](./observability-stack.md) | Grafana dashboard `agentops-api-hpa`, Prometheus query patterns |
| [`disaster-recovery.md`](./disaster-recovery.md) | RTO during rolling restart (relates to Profile C) |

### Script files (source)

| File | Purpose |
|---|---|
| [`../../scripts/load-test/k6-baseline.js`](../../scripts/load-test/k6-baseline.js) | Profile A — read-only baseline |
| [`../../scripts/load-test/k6-spike.js`](../../scripts/load-test/k6-spike.js) | Profile B — spike scale-up |
| [`../../scripts/load-test/k6-sustained.js`](../../scripts/load-test/k6-sustained.js) | Profile C — sustained + rolling restart |

### Helm chart files (HPA + PDB source of truth)

| File | Content |
|---|---|
| `infra/helm/agentops-api/values.yaml` | `hpa.minReplicas=2 maxReplicas=5 targetCPUUtilization=70 targetMemoryUtilization=80`; `pdb.minAvailable=1` |
| `infra/helm/agentops-api/templates/hpa.yaml` | HPA manifest template (autoscaling/v2) |
| `infra/helm/agentops-api/templates/pdb.yaml` | PDB manifest template |

---

*Document version: 1.0 | Last updated: 2026-05-21 | Next review: 2026-08-21*
