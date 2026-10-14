# Capacity & Sizing

| Field | Value |
|-------|-------|
| **Owner** | SRE Lead |
| **Status** | Draft |
| **Created** | 2026-05-20 |
| **Companion docs** | [observability-stack.md](./observability-stack.md), [production-readiness-checklist.md](./production-readiness-checklist.md), [database-operations.md](./database-operations.md) |

---

## 1. Mục đích

Tài liệu này định nghĩa **capacity model** và **sizing baseline** cho hệ thống AgentOps trên Kubernetes (single-AZ — Decision D9). Mục tiêu:

- Xác lập resource requests/limits chuẩn cho từng workload.
- Cung cấp công thức tính HPA (Horizontal Pod Autoscaler).
- Định nghĩa throughput target và latency SLO.
- Lập kế hoạch load test và cadence review capacity.

Tài liệu phục vụ SRE team khi sizing cluster, planning budget, và troubleshooting performance.

---

## 2. Workload Model

### 2.1 Phân loại request

| Loại | Mô tả | Latency Target (p99) |
|------|--------|---------------------|
| API — healthz + simple read | GET /healthz, GET /runs, GET /agents | < 500ms |
| API — upload-preview | POST /runs/{id}/preview (file upload + parse) | < 2s |
| API — run start | POST /runs (trigger Temporal workflow) | < 5s |
| Workflow run | Temporal workflow execution end-to-end | N/A (throughput-based) |
| Browser fetch | Playwright page fetch trong browser-worker | 30–60s per fetch |

### 2.2 Throughput targets

| Metric | Baseline | Peak |
|--------|----------|------|
| Workflow runs/hour | 60 | 200 |
| API requests/second (sustained) | 10 | 40 |
| Browser fetches concurrent (cluster) | 5 | 20 |

### 2.3 Traffic pattern

- **Business hours** (08:00–18:00 VN): 80% traffic.
- **Off-hours**: cron jobs, scheduled runs — ~20% traffic.
- **Spike events**: batch import, demo, training — peak burst lên 3–4x baseline trong 15–30 phút.

---

## 3. Resource Baseline per Workload

### 3.1 Bảng sizing khuyến nghị

| Workload | CPU Request | Memory Request | CPU Limit | Memory Limit | Ghi chú |
|----------|-------------|----------------|-----------|--------------|---------|
| **agentops-api** | 200m | 512Mi | 1000m | 1Gi | gunicorn workers = (2×CPU)+1; uvicorn 4 workers default |
| **agentops-worker** (Temporal) | 200m | 512Mi | 2000m | 2Gi | Temporal activity worker; cần RAM cao nếu Playwright in-process |
| **agentops-browser-worker** (sandbox) | 200m | 1Gi | 2000m | 4Gi | Playwright + Chromium headless; memory-intensive |
| **agentops-ui** (nginx) | 50m | 64Mi | 200m | 128Mi | Static SPA serving |
| **CNPG primary** | 1000m | 2Gi | 4000m | 8Gi | PostgreSQL primary (D5); tune shared_buffers = 25% RAM |
| **CNPG replica** (×2) | 500m | 1Gi | 2000m | 4Gi | Read replicas cho query offload |
| **Temporal server** (per service) | 200m | 512Mi | 1000m | 2Gi | frontend/history/matching/worker — mỗi service 2+ replicas (D6) |

### 3.2 Tech Debt Flag

> ⚠️ **TECH DEBT**: Helm charts hiện tại dùng baseline quá thấp:
> - agentops-api: `100m/256Mi` request, `500m/512Mi` limit
> - agentops-worker: `100m/256Mi` request, `1000m/1Gi` limit
> - agentops-browser-worker: `100m/512Mi` request, `1000m/2Gi` limit
>
> **Action required**: Update `values.yaml` theo bảng §3.1 trước khi go-live production.
> Tracking: backlog item `INFRA-XXX` (tạo sau khi approve document).

### 3.3 Tuning notes

**agentops-api (gunicorn/uvicorn)**:
```
# Số workers tối ưu
WORKERS = (2 * CPU_CORES) + 1

# Với CPU limit 1000m (1 core):
# workers = (2 * 1) + 1 = 3
# Hiện tại default: 4 workers (uvicorn) — acceptable cho burst
```

**agentops-browser-worker (Playwright)**:
```
# Mỗi Chromium instance ~200-400MB RAM
# Max 5 concurrent tabs/fetches per pod
# Memory budget: 5 * 400MB = 2GB + overhead = ~3GB working set
# Limit 4Gi cho safety margin
```

---

## 4. HPA Derivation

### 4.1 Công thức chung

```
minReplicas = max(2, ceil(baseline_load / per_pod_capacity))
maxReplicas = ceil(peak_load / per_pod_capacity × 1.5)
```

Trong đó:
- `baseline_load`: throughput trung bình giờ cao điểm bình thường.
- `peak_load`: throughput peak (burst event).
- `per_pod_capacity`: số request/workflow mà 1 pod xử lý được ở CPU target.
- `1.5`: buffer factor cho headroom.

### 4.2 Metric targets

| Metric | Scale-up threshold | Scale-down threshold | Stabilization |
|--------|-------------------|---------------------|---------------|
| CPU | > 70% average | < 50% average | 300s cooldown |
| Memory | > 80% average | < 60% average | 300s cooldown |

### 4.3 HPA per workload

| Workload | minReplicas | maxReplicas | Primary Metric | Target |
|----------|-------------|-------------|----------------|--------|
| **agentops-api** | 2 | 5 | CPU utilization | 70% |
| **agentops-worker** | 2 | 5 | CPU utilization | 70% |
| **agentops-browser-worker** | 1 | 4 | Custom: `agentops_browser_fetch_active` | 4 (per pod) |
| **agentops-ui** | 2 | 3 | CPU utilization | 70% |

### 4.4 Derivation example — agentops-api

```
# Baseline: 10 RPS sustained
# Per pod capacity: 4 workers × ~5 req/s/worker = 20 req/s (at 70% CPU)
# minReplicas = max(2, ceil(10/20)) = max(2, 1) = 2
# Peak: 40 RPS
# maxReplicas = ceil(40/20 × 1.5) = ceil(3) = 3 → round up to 5 for safety
```

### 4.5 Derivation example — agentops-worker

```
# Baseline: 60 runs/h = 1 run/min
# Per pod capacity: 1 concurrent workflow (Temporal poller single-thread)
# Average workflow duration: ~2 min → per pod ~30 runs/h
# minReplicas = max(2, ceil(60/30)) = max(2, 2) = 2
# Peak: 200 runs/h
# maxReplicas = ceil(200/30 × 1.5) = ceil(10) = 10 → capped at 5 (cluster budget)
# NOTE: nếu peak thực tế > 5 pods capacity → cần tăng maxReplicas hoặc optimize workflow duration
```

---

## 5. Browser Worker HPA

### 5.1 Hiện trạng

> ⚠️ **GAP**: Browser worker hiện **KHÔNG có HPA**. Deployment dùng fixed `replicaCount: 1`.
> File: `infra/helm/agentops-worker/templates/browser-deployment.yaml`

### 5.2 Vấn đề

- Mỗi pod chỉ handle **5 concurrent fetches** (Playwright tab limit).
- Khi queue > 5 → request bị block, workflow timeout.
- Không có auto-scale → manual intervention required.

### 5.3 Recommendation: Custom Metric HPA

```yaml
# infra/helm/agentops-worker/templates/browser-hpa.yaml (TO BE CREATED)
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {{ .Release.Name }}-browser
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: {{ .Release.Name }}-browser
  minReplicas: 1
  maxReplicas: 4
  metrics:
    - type: Pods
      pods:
        metric:
          name: agentops_browser_fetch_active
        target:
          type: AverageValue
          averageValue: "4"  # scale khi avg > 4 active fetches/pod (80% of 5 max)
```

### 5.4 Prerequisites

1. **Expose metric** từ browser-worker process:
   ```python
   # Prometheus gauge trong browser_worker
   from prometheus_client import Gauge
   BROWSER_FETCH_ACTIVE = Gauge(
       'agentops_browser_fetch_active',
       'Number of active browser fetch operations'
   )
   ```

2. **Prometheus Adapter** để expose custom metric cho HPA:
   ```yaml
   # prometheus-adapter config
   rules:
     - seriesQuery: 'agentops_browser_fetch_active{namespace!=""}'
       resources:
         overrides:
           namespace: {resource: "namespace"}
           pod: {resource: "pod"}
       name:
         matches: "^(.*)$"
         as: "${1}"
       metricsQuery: 'avg(<<.Series>>{<<.LabelMatchers>>}) by (<<.GroupBy>>)'
   ```

3. **ServiceMonitor** cho browser-worker pod (scrape /metrics endpoint).

### 5.5 Action items

| # | Action | Priority | Tracking |
|---|--------|----------|----------|
| 1 | Add Prometheus metrics endpoint to browser-worker | P1 | `INFRA-XXX` |
| 2 | Deploy prometheus-adapter | P1 | `INFRA-XXX` |
| 3 | Create browser-hpa.yaml template | P1 | `INFRA-XXX` |
| 4 | Load test to validate scale behavior | P2 | `INFRA-XXX` |

---

## 6. Metrics-server Requirement

### 6.1 Tại sao cần

HPA (autoscaling/v2) yêu cầu **metrics-server** để đọc CPU/memory utilization từ kubelet. Không có metrics-server → HPA không hoạt động.

### 6.2 Verification

```bash
# Kiểm tra metrics-server đã cài chưa
kubectl get deployment metrics-server -n kube-system

# Verify metrics available
kubectl top pods -n ho-agentops
kubectl top nodes

# Nếu output trống hoặc error → metrics-server chưa hoạt động
```

### 6.3 Installation (nếu chưa có)

```bash
# Option 1: Helm (recommended cho production)
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/
helm upgrade --install metrics-server metrics-server/metrics-server \
  --namespace kube-system \
  --set args[0]="--kubelet-insecure-tls" \
  # ↑ chỉ dùng cho self-signed cert; production nên dùng proper CA

# Option 2: kubectl apply (quick)
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
```

### 6.4 Readiness checklist item

> 🔲 **G1**: Verify `kubectl top pod` returns data cho tất cả namespace trước khi enable HPA.
> Cross-ref: [production-readiness-checklist.md](./production-readiness-checklist.md)

---

## 7. Concurrency & Throughput

### 7.1 Bảng capacity hiện tại

| Workload | Concurrency/Pod | Replicas (min) | Total Concurrent | Burst (max replicas) |
|----------|----------------|----------------|-----------------|---------------------|
| **agentops-api** | 4 workers | 2 | 8 requests | 20 (5 pods × 4) |
| **agentops-worker** | 1 workflow | 2 | 2 workflows | 5 (5 pods × 1) |
| **agentops-browser-worker** | 5 fetches | 1 | 5 fetches | 5 (no HPA currently) |
| **agentops-ui** | N/A (static) | 2 | ~1000 conn | ~1500 (nginx) |

### 7.2 Bottleneck analysis

```
Request flow: Client → nginx-ingress → api → Temporal → worker → browser-worker
                                                                      ↑
                                                              BOTTLENECK: 5 concurrent
```

- **Primary bottleneck**: Browser-worker (5 concurrent, no HPA).
- **Secondary**: Worker pods (1 workflow/pod, max 5 pods = 5 concurrent workflows).
- **API layer**: Adequate cho current load (8–20 concurrent).

### 7.3 Throughput math

```
# Sustained throughput (baseline)
Workflows/hour = worker_pods × workflows_per_pod_per_hour
               = 2 × 30 = 60 runs/h ✓ (matches target)

# Peak throughput
               = 5 × 30 = 150 runs/h
# ⚠️ Peak target 200 runs/h → KHÔNG đạt với maxReplicas=5
# Options: tăng maxReplicas hoặc optimize workflow duration
```

---

## 8. PodDisruptionBudget

### 8.1 Cấu hình hiện tại

| Workload | minAvailable | maxUnavailable | Ghi chú |
|----------|-------------|----------------|---------|
| agentops-api | 1 | — | Đảm bảo ≥1 pod luôn sẵn sàng |
| agentops-worker | 1 | — | Đảm bảo ≥1 workflow poller active |
| agentops-browser-worker | — | — | ⚠️ Chưa có PDB |

### 8.2 Single-AZ tradeoff (D9)

> **Lưu ý quan trọng**: Với single-AZ deployment:
> - PDB `minAvailable: 1` chỉ bảo vệ **voluntary disruption** (node drain, rolling update).
> - **AZ-level failure** (AZ outage) → toàn bộ pods down, PDB không giúp được.
> - Đây là accepted risk của D9 (cost vs availability tradeoff).

### 8.3 Recommendation

```yaml
# Cho browser-worker (TO BE ADDED)
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: agentops-worker-browser
spec:
  minAvailable: 1
  selector:
    matchLabels:
      app: agentops-worker-browser
```

---

## 9. Load Test Plan

### 9.1 Test tiers

| Tier | RPS | Duration | Khi nào chạy | Mục đích |
|------|-----|----------|-------------|----------|
| **Smoke** | 5 | 5 min | Trước go-live, sau mỗi deploy | Verify basic functionality under load |
| **Baseline** | 60 | 30 min | Sau go-live, monthly | Establish performance baseline |
| **Peak** | 200 | 15 min | Quarterly, trước scale event | Validate HPA + find breaking point |

### 9.2 Tool: k6

Chọn k6 vì:
- Lightweight, single binary.
- JavaScript scripting (team familiar).
- Built-in Prometheus remote write (integrate với observability stack).
- Threshold-based pass/fail.

### 9.3 Sample k6 script

```javascript
// load-tests/smoke.js
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate } from 'k6/metrics';

const errorRate = new Rate('errors');

// --- Configuration ---
const BASE_URL = __ENV.BASE_URL || 'https://agentops.example.com';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || '';

export const options = {
  scenarios: {
    smoke: {
      executor: 'constant-arrival-rate',
      rate: 5,
      timeUnit: '1s',
      duration: '5m',
      preAllocatedVUs: 10,
      maxVUs: 20,
    },
  },
  thresholds: {
    http_req_duration: ['p(99)<500'],  // p99 < 500ms
    errors: ['rate<0.01'],              // error rate < 1%
  },
};

const headers = {
  'Authorization': `Bearer ${AUTH_TOKEN}`,
  'Content-Type': 'application/json',
};

// --- Scenarios ---

export default function () {
  // 1. Health check
  const healthRes = http.get(`${BASE_URL}/healthz`);
  check(healthRes, {
    'healthz status 200': (r) => r.status === 200,
    'healthz latency < 500ms': (r) => r.timings.duration < 500,
  }) || errorRate.add(1);

  sleep(0.5);

  // 2. List runs (authenticated)
  const runsRes = http.get(`${BASE_URL}/api/v1/runs?limit=10`, { headers });
  check(runsRes, {
    'list runs status 200': (r) => r.status === 200,
    'list runs latency < 500ms': (r) => r.timings.duration < 500,
  }) || errorRate.add(1);

  sleep(0.5);

  // 3. Start workflow (authenticated) — only 10% of iterations
  if (Math.random() < 0.1) {
    const payload = JSON.stringify({
      agent_id: 'load-test-agent',
      input: { url: 'https://example.com', task: 'smoke-test' },
    });
    const runRes = http.post(`${BASE_URL}/api/v1/runs`, payload, { headers });
    check(runRes, {
      'start run status 201/202': (r) => [201, 202].includes(r.status),
      'start run latency < 5s': (r) => r.timings.duration < 5000,
    }) || errorRate.add(1);
  }

  sleep(1);
}
```

### 9.4 Chạy load test

```bash
# Smoke test
k6 run --env BASE_URL=https://agentops.internal --env AUTH_TOKEN=$TOKEN load-tests/smoke.js

# Baseline test (override options)
k6 run --env BASE_URL=https://agentops.internal --env AUTH_TOKEN=$TOKEN \
  --vus 20 --duration 30m load-tests/smoke.js

# Peak test
k6 run --env BASE_URL=https://agentops.internal --env AUTH_TOKEN=$TOKEN \
  -e SCENARIO=peak load-tests/peak.js

# Output to Prometheus
k6 run --out experimental-prometheus-rw \
  --env K6_PROMETHEUS_RW_SERVER_URL=http://prometheus:9090/api/v1/write \
  load-tests/smoke.js
```

### 9.5 Pass/Fail criteria

| Tier | p99 Latency | Error Rate | HPA Triggered |
|------|-------------|------------|---------------|
| Smoke | < 500ms (healthz) | < 1% | No (should not) |
| Baseline | < 2s (all endpoints) | < 2% | Minimal |
| Peak | < 5s (workflow start) | < 5% | Yes (verify scale-up) |

---

## 10. Capacity Review Cadence

### 10.1 Schedule

| Event | Frequency | Action |
|-------|-----------|--------|
| **Quarterly review** | Q1, Q2, Q3, Q4 | Review metrics, adjust sizing, run peak test |
| **Post-scale event** | Ad-hoc | Sau bất kỳ event nào trigger HPA > 80% maxReplicas |
| **Post-incident** | Ad-hoc | Sau capacity-related incident (OOM, throttle, timeout) |
| **Pre-launch** | One-time | Trước mỗi major feature launch có impact traffic |

### 10.2 Review checklist

1. [ ] Thu thập metrics 30 ngày: CPU/memory p50, p95, p99 per workload.
2. [ ] So sánh actual vs baseline trong document này.
3. [ ] Kiểm tra HPA events: số lần scale-up/down, thời gian stabilize.
4. [ ] Review cost: actual spend vs budget.
5. [ ] Update bảng §3.1 nếu sizing thay đổi.
6. [ ] Chạy peak load test nếu quarterly.
7. [ ] Update document version + date.

### 10.3 Escalation triggers

- CPU sustained > 80% cho > 30 min → immediate review.
- Memory > 90% → risk OOMKill → immediate action.
- HPA at maxReplicas > 1 hour → capacity insufficient → tăng max hoặc optimize.
- Workflow queue depth > 50 pending → worker capacity insufficient.

---

## 11. Cross-references

| Document | Liên quan |
|----------|-----------|
| [observability-stack.md](./observability-stack.md) | Metrics collection, dashboards, alerting cho capacity metrics |
| [production-readiness-checklist.md](./production-readiness-checklist.md) | G1 metrics-server, pre-launch verification |
| [database-operations.md](./database-operations.md) | CNPG sizing, connection pooling, vacuum tuning |
| [gitlab-runner-and-pages-setup.md](./gitlab-runner-and-pages-setup.md) | CI/CD runner sizing (separate concern) |

### Helm chart files (source of truth cho current values)

| File | Content |
|------|---------|
| `infra/helm/agentops-api/values.yaml` | API resource + HPA config |
| `infra/helm/agentops-worker/values.yaml` | Worker + browser-worker resource config |
| `infra/helm/agentops-api/templates/hpa.yaml` | API HPA template |
| `infra/helm/agentops-worker/templates/hpa.yaml` | Worker HPA template |
| `infra/helm/agentops-worker/templates/browser-deployment.yaml` | Browser worker (no HPA) |
| `infra/helm/agentops-api/templates/pdb.yaml` | API PDB |
| `infra/helm/agentops-worker/templates/pdb.yaml` | Worker PDB |

---

## Appendix A: Quick Reference Card

```
┌─────────────────────────────────────────────────────────────────┐
│                    AgentOps Capacity Summary                      │
├─────────────────────────────────────────────────────────────────┤
│ Workload          │ Pods │ CPU Req │ Mem Req │ Concurrent       │
│───────────────────│──────│─────────│─────────│──────────────────│
│ api               │ 2–5  │ 200m    │ 512Mi   │ 8–20 requests    │
│ worker            │ 2–5  │ 200m    │ 512Mi   │ 2–5 workflows    │
│ browser-worker    │ 1(!) │ 200m    │ 1Gi     │ 5 fetches        │
│ ui                │ 2–3  │ 50m     │ 64Mi    │ ~1000 conn       │
│ CNPG primary      │ 1    │ 1000m   │ 2Gi     │ ~100 connections │
│ CNPG replica      │ 2    │ 500m    │ 1Gi     │ read offload     │
├─────────────────────────────────────────────────────────────────┤
│ Total cluster minimum: ~4.5 CPU, ~9Gi RAM (app workloads only)  │
│ With Temporal + infra: ~8 CPU, ~20Gi RAM                        │
└─────────────────────────────────────────────────────────────────┘
```

---

*Document version: 1.0 | Last updated: 2026-05-20 | Next review: 2026-08-20 (Q3)*
