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

## 12. AgentOS v3 xưởng — số đo 2026-10-25 + sizing 25.000 người

> Nguồn: E2E-4b trên kind `kind-agentos` (1 node 15 vCPU / 24 GiB), nhánh `feat/digital-worker-factory-lib` @ `f1507907` + bản vá E2E-4b, mock MCP thật qua gateway nội bộ, LLM thật trên H100 công ty (vLLM: 2 engine `gemma-4-26B-A4B-it` mỗi engine 0,5 GPU + 2 engine `gemma-4-E4B-it` mỗi engine 0,25 GPU). Chi tiết bảng + bằng chứng: `docs/_handoff/digital-worker-factory-e2e-4b.md`. Mục §1–§11 ở trên là baseline AgentOps v2 (2026-05) — **không** dùng cho v3 xưởng.

### 12.1 Cách đo

- Lượt chạy thật qua ingress → BFF (Bearer) → api → Temporal → worker → gateway MCP → mock, lấy đầu vào + kịch bản duyệt từ các bộ golden (8 workflow: đọc, ghi có duyệt, LLM trích xuất, OCR + nạp tệp HR, tải tệp HR, duyệt HR, hand-off, nạp tệp hệ thống). Không đặt fixture cho mock (đo tải, không đo đúng/sai).
- Chat: `POST /bff/api/kb/chat` (SSE) với 522 câu khác nhau của bộ intent golden/factory, 5 người dùng.
- Mẫu mỗi 30 s: CPU/RAM container (`crictl stats` trên node), VmRSS PID 1 của worker, kết nối + số dòng/bytes PG; histogram Prometheus của BFF/gateway/worker trước–sau mỗi bước; độ trễ lịch→bắt đầu (schedule-to-start) đọc từ lịch sử Temporal của 20 lượt/bước; token từ bảng `ai_invocations`; `/metrics` của vLLM (không xác thực) trước–sau bước.
- Giới hạn kind lúc đo: api 1 core / 3 GiB, worker 1 core / 2 GiB, 4 slot activity (`AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES=4`), pool PG 10/tiến trình, `GRANIAN_WORKERS=1`.

### 12.2 Bộ nhớ worker (soak)

| Chỉ số | Kết quả |
|---|---|
| Lượt chạy | soak 440 lượt (10 phút, đồng thời 4, ticket-poll BẬT) + 1 550 lượt các bước tải ⇒ 2 443 lượt trong DB |
| VmRSS | 959 MB lúc bắt đầu → 1 078 MB sau soak → 1 316 MB sau toàn phiên; không tăng khi rảnh |
| Độ dốc sau khởi động | **0,166 MB/lượt** (soak, sau 100 lượt) · **0,129 MB/lượt** (toàn phiên, sau 150 lượt) — ĐẠT ngưỡng < 0,5 |
| So với trước bản vá AD-S5-5 | ≈ 6 MB/lượt (S5-oom biến thể A) ⇒ giảm ~40 lần |
| Còn lại | vẫn tăng tuyến tính chậm: với limit 2 GiB còn ~700 MB ≈ 4 000–5 000 lượt/pod; với 3 GiB ≈ 10 000 lượt/pod. Chưa tách được phần do lượt chạy và phần do poll start |

### 12.3 Tải theo bậc (4 phút/bậc, chat = C/2 luồng)

| Bậc | Lượt/phút | Worker cores (TB / đỉnh) | api cores | PG cores | Kết nối PG đỉnh | Activity schedule-to-start p95 | `POST /runs` p95 (qua BFF) | Chat ttff p50/p95 | Ghi chú |
|---|---|---|---|---|---|---|---|---|---|
| C=1 | 10,7 | 0,08 / 0,10 | 0,10 | 0,04 | 37 | 0,003 s | 0,063 s | 0,30 / 0,42 s | |
| C=5 | 52,8 | 0,29 / 0,38 | 0,19 | 0,12 | 41 | 0,027 s | 0,115 s | 0,27 / 0,48 s | |
| C=10 | 102,4 | 0,58 / 0,73 | 0,39 | 0,25 | 43 | 0,069 s | 0,149 s | 0,32 / 0,68 s | 83/488 lượt chat bị 429 (hạn mức theo người) |
| C=20, pool 10 | 77,8 | 0,54 / 0,97 | — (pod bị giết) | 0,21 | 43 | — | 10,5 s | 502 cả 10 lượt | **api chết**: pool cạn → `/health` > 5 s → liveness kill (exit 137) → BFF 502 `core_unavailable` |
| Chỉ chat C=10, pool 10 | — | — | — (pod bị giết) | 0,03 | 45 | — | — | 13/25 lượt 502 | tái hiện: bão hoà do chat, không do lượt chạy |
| Chỉ chat C=10, pool 30 | — | — | 0,53 | 0,08 | 60 | — | — | 1,05 / 2,35 s | 0 lần cạn pool, không restart |
| C=20, pool 30 | 131,5 | 0,78 / **0,97** | 0,45 | 0,32 | 61 | **0,92 s** (max 2,4 s) | 0,553 s | 0,43 / 1,59 s | worker chạm trần 1 core |

Chi phí đơn vị (ổn định từ C=5 đến C=20):

| Thành phần | Đo được |
|---|---|
| Worker | 0,41–0,48 cpu-s/lượt; RSS đỉnh 1,3 GB |
| api | 0,25 cpu-s/lượt (≈ 5 lời gọi/lượt, phần lớn `GET /runs/{id}`); ~0,3 cpu-s/lượt chat thành công; working set 1,0–1,7 GB |
| BFF | 0,03 cpu-s/lượt; p50 0,02 s / p95 0,35–0,49 s (gần như toàn bộ là thời gian api: core p95 0,28–0,43 s); RAM ≤ 110 MB |
| Gateway MCP | ≈ 0,002 cpu-s/lượt; p50 0,003–0,004 s / p95 0,007–0,013 s; RAM 28 MB. Lời gọi MCP đầy đủ từ worker: p50 0,03–0,10 s / p95 0,09–0,25 s |
| PG | 0,14–0,18 cpu-s/lượt; **≈ 53 KB/lượt**; dòng/lượt: `runs` 1,2 · `run_steps` 8–11 · `audit_events` 28 · `run_stream_events` 24 · `tool_invocations` 2,8 · `approvals` 1,2 · `ai_invocations` 0,4–1,1 |
| Temporal | history 0,12 cpu-s/lượt; workflow-task schedule-to-start p95 ≤ 0,044 s ở mọi bậc |
| LLM | `extract_fields` (26B): 1 820 token vào / 370 ra, p50 0,46 s / p95 1,5 s · `guard.input` (E4B): 809/10, p50 0,12 s · `kb_answer` (26B): 2 650–3 100/150–220, p50 0,33–0,56 s. Trung bình lượt chạy ≈ 2 200 token; lượt chat ≈ 1 100 token (định tuyến ý định tầng decision đang TẮT) |
| H100 | ở C=20: 2 engine 26B nhận ≈ 2 830 token prompt/s + 356 token sinh/s, bận ≈ 35 % thời gian (tổng thời gian suy luận/giây). Năng lực ước lượng ≈ 8 000 token/s ≈ 29 triệu token/giờ cho cặp 26B — **unverified** (chưa đẩy tới bão hoà; GPU dùng chung với CI) |

### 12.4 Thành phần bão hoà (theo thứ tự)

1. **api — pool PG theo tiến trình** (đo được): 10 lượt chat đồng thời trên 1 pod pool 10 ⇒ pool cạn ⇒ `/health` quá hạn ⇒ liveness giết pod ⇒ toàn bộ Portal 502. Pool 30 chịu 10 lượt. Một lượt chat vẫn giữ ≥ 1 kết nối pool trong lúc chạy (dù có "parking connection") — nợ cần sửa ở tầng api (§12.7).
2. **worker — CPU 1 core + 4 slot** (đo được): ~130 lượt nhẹ/phút/pod; schedule-to-start p95 0,92 s ở C=20.
3. Chưa bão hoà: BFF (≤ 0,06 core), gateway (≤ 0,006 core), PG (≤ 0,32 core, 61 kết nối), Temporal history (≤ 0,22 core), H100 (≈ 35 % bận).

### 12.5 Mô hình sizing (tham số sửa được)

Giả định (sửa trực tiếp; mọi số ở đây là GIẢ ĐỊNH, không phải số đo):

| Tham số | ci | uat | prod |
|---|---|---|---|
| Người dùng | 30 tester | 300 | 25 000 nhân viên |
| Tỷ lệ hoạt động/ngày | 100 % | 50 % | 10 % (DAU 2 500) |
| Chat/người/ngày | 40 | 15 | 10 |
| Lượt chạy do người/người/ngày | 20 | 6 | 3 |
| Tỷ lệ của giờ cao điểm | 30 % | 20 % | 20 % |
| Ticket-poll (1 lần/phút mỗi poll) | 4 | 30 | 200 |
| Lượt chạy do poll sinh/giờ | 4 | 20 | 300 |
| Lịch chạy/ngày | 20 | 100 | 2 000 |
| Hệ số phút đỉnh so với TB giờ đỉnh | 5 | 5 | 5 |
| Thời gian lượt giữ slot (hệ thống thật) | 15 s | 15 s | 15 s (kind/mock: 4 s) |
| Lượt chat đồng thời an toàn/pod api | 8 | 8 | 8 |
| Mục tiêu CPU (HPA) | 60 % limit | 60 % | 60 % |
| Lưu trữ online | 90 ngày | 90 ngày | 90 ngày |

Công thức:

```
lượt_giờ_đỉnh   = DAU × lượt/người/ngày × tỷ_lệ_giờ_đỉnh + lượt_poll/giờ + lịch/ngày ÷ 24
poll_start/giờ  = số_poll × 60
chat_giờ_đỉnh   = DAU × chat/người/ngày × tỷ_lệ_giờ_đỉnh
lượt_đồng_thời  = lượt_giờ_đỉnh ÷ 3600 × giây_giữ_slot × hệ_số_phút_đỉnh
chat_đồng_thời  = chat_giờ_đỉnh ÷ 3600 × 3 s × hệ_số_phút_đỉnh
pod_worker      = max(2, ⌈cores_worker × hệ_số ÷ (limit × 0,6)⌉, ⌈lượt_đồng_thời ÷ slot⌉)
pod_api         = max(2, ⌈cores_api × hệ_số ÷ (limit × 0,6)⌉, ⌈chat_đồng_thời ÷ 8⌉)
PG_GB           = (lượt/ngày × 53 KB + chat/ngày × 10 KB*) × 90 ngày      (* 10 KB/chat: giả định)
kết_nối_trần    = (pod_api + pod_worker) × pool + 30
token_giờ       = lượt_giờ_đỉnh × 2 200 + chat_giờ_đỉnh × 1 100
```

Kết quả (worker limit 2 core, api limit 1 core, pool 20 cho công thức trần):

| | ci | uat | prod |
|---|---|---|---|
| Lượt chạy giờ đỉnh / poll start giờ / chat giờ đỉnh | 185 / 240 / 360 | 204 / 1 800 / 450 | 1 883 / 12 000 / 5 000 |
| Lượt đồng thời (phút đỉnh) / chat đồng thời | 3,9 / 1,5 | 4,3 / 1,9 | 39 / 21 |
| **worker**: bản × (req/limit) | 3 × (250m–2 core, 1–3 GiB) | 2 × (250m–2, 1–3 GiB) | **10** × (500m–2, 1–3 GiB), HPA 10–14 |
| **api**: bản × (req/limit), pool | 2 × (500m–2, 1–3 GiB), pool 30 | 2 × (500m–2, 1–3 GiB), pool 30 | **5** × (500m–2, 1–3 GiB), pool 30, HPA 5–8 |
| **BFF** | 2 × (25m–500m, 80–320 MiB) | 2 | 2 (HPA tới 4) |
| **gateway MCP** | 2 × (50m–500m, 64–256 MiB) | 2 | 2 (tải ≤ 0,05 core) |
| **PG** | 1 primary 2 core/4 GiB, ~5 GB | 1 primary + 1 replica, ~10 GB | **HA** primary + 2 replica, 4–8 core/16 GiB, **~100 GB/90 ngày**, phân vùng theo tháng cho `audit_events` + `run_stream_events` |
| Kết nối PG (trần pool) | ~110 ⇒ kiểm `max_connections` | ~110 | ~330 ⇒ **cần pgbouncer** (transaction mode) |
| **Redis** | 1 × 100m/256 MiB (đo: 13 MB, ≤ 0,01 core) | 1 | HA (sentinel) 2 × 500m/1 GiB — luồng SSE + cache |
| **Temporal** | 1 bản mỗi dịch vụ | 1 | ≥ 2 bản mỗi dịch vụ; history ~0,12 cpu-s/lượt ⇒ 2 bản × 1 core đủ cho ~15 000 start/giờ; persistence PG riêng |
| **GPU** token/giờ đỉnh | 0,8 triệu (≈ 3 % ước lượng năng lực) | 0,9 triệu (≈ 3 %) | **9,6 triệu (≈ 33 % ước lượng; unverified)** — bật tầng decision cho chat sẽ cộng thêm ~1 lời gọi 26B/lượt chat |

### 12.6 Điểm phải đổi kiến trúc (ngưỡng)

| Điểm nghẽn | Ngưỡng đo được / suy ra | Đổi kiến trúc |
|---|---|---|
| **Pool PG theo tiến trình api** | Đo: 10 lượt chat đồng thời/pod ở pool 10 ⇒ pod chết | Chat không giữ kết nối trong lúc chờ LLM/định tuyến (sửa `kb_turn_connection`/intent gateway); trước khi có: pool 30 + ≤ 8 lượt/pod |
| **Tổng kết nối PG** | Suy ra: > ~3 pod api × pool 30 vượt `max_connections` 100 | pgbouncer (transaction mode) trước PG cho prod |
| **Ticket-poll thay vì sự kiện** | Suy ra: 200 poll ⇒ 12 000 workflow start/giờ (gấp 6 lần lượt chạy thật) + 200 request/phút vào Jira/SSC; RSS worker còn tăng ~0,13–0,17 MB/start ⇒ với 10 pod 3 GiB ≈ restart mỗi ~10 giờ | Event bus (webhook → hàng đợi → start workflow) khi poll > ~50/tenant hoặc hệ thống nguồn có rate limit; tối thiểu gộp poll theo (tenant, hệ thống) |
| **Hàng đợi Temporal chung** | Đo: 4 slot/1 core ⇒ schedule-to-start p95 0,92 s ở ~130 lượt/phút/pod; activity LLM/OCR giữ slot hàng giây (`extract_fields` p95 1,5 s, OCR nhiều trang lâu hơn) | Tách task-queue LLM/OCR khỏi activity ngắn (MCP, rule) khi p95 schedule-to-start > 1 s |
| **Bảng audit/stream** | Suy ra: 28 + 24 dòng/lượt ⇒ prod ~0,9 triệu dòng/ngày ⇒ > 50 triệu dòng sau ~55 ngày | Phân vùng theo tháng + chuyển lạnh sau 90 ngày; PG HA |
| **Cache đọc trạng thái lượt chạy** | Đo: `GET /runs/{id}` = 60 % lời gọi api; api ≈ 36 rps/core | Portal dùng SSE (`/runs/stream`) thay poll; cache Redis cho trạng thái lượt khi api > ~4 pod |
| **H100** | Đo: ≈ 35 % bận ở C=20 trên kind; prod ước 33 % năng lực (unverified) | Hàng đợi/ưu tiên theo tầng (chat > lượt nền) + đo bão hoà riêng trước UAT |

### 12.7 Nợ mở từ số đo (đưa vào ledger)

- P1 — lượt chat giữ kết nối pool trong lúc chạy; 10 lượt/pod (pool 10) giết api. Sửa tầng api, thêm test tải.
- P2 — `ai_invocations.model_tier` ghi `auto` thay vì tầng đã chọn ⇒ không tách độ trễ theo tầng từ bảng audit (phải ghép theo `model`).
- P2 — RSS worker còn tăng ~0,13–0,17 MB/lượt; cần A/B tách poll start và lượt chạy, và giới hạn `max_cached_workflows` qua cấu hình.
- P3 — đo lại sau khi đổi: worker 2 core + 6–8 slot; pool 20 (mặc định chart) ở 10–20 lượt chat; H100 tới bão hoà.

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
