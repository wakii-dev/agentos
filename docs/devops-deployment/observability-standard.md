# Observability Standard — HO AgentOps Multi-Agent Platform

| Field | Value |
|-------|-------|
| **Owner** | SRE Lead |
| **Version** | 2.0 |
| **Last reviewed** | 2026-05-20 |
| **Next review** | 2026-08-20 |
| **Companion docs** | [observability-stack.md](./observability-stack.md) (P5), [healthcheck-and-smoke-tests.md](./healthcheck-and-smoke-tests.md) |

---

## 1. Mục đích

Tài liệu này định nghĩa tiêu chuẩn bắt buộc cho:

- **Structured logging** — format, keys, output driver.
- **OpenTelemetry spans & metrics** — naming convention, attributes, namespace.
- **Cross-process correlation** — cách propagate correlation_id giữa các component.
- **Sampling** — head-based vs tail-based, tỷ lệ.
- **Retention & alerting** — thời gian lưu trữ, ngưỡng cảnh báo.

Mục tiêu: mọi request/invocation đều traceable end-to-end từ API gateway → runtime → browser worker → callback, với chi phí storage hợp lý.

**Stack chốt (Decision D3):** Grafana + Tempo (traces) + Loki (logs) + Mimir (metrics).

**Phạm vi áp dụng:** Tất cả services trong monorepo `services/` — bao gồm `agentops-api`, `agentops-runtime` (worker), và các future services.

---

## 2. Required Structured Logging Keys

**Format:** JSON, một object per line.  
**Output driver:** stdout (container log driver thu thập → Loki).  
**Encoding:** UTF-8.  
**Timestamp timezone:** Asia/Ho_Chi_Minh (UTC+7).

| Key | Type | Bắt buộc | Mô tả | Ví dụ |
|-----|------|----------|--------|-------|
| `ts` | string (ISO 8601) | ✅ | Timestamp với timezone | `"2026-05-20T10:30:00+07:00"` |
| `level` | string | ✅ | Log level: debug/info/warn/error | `"info"` |
| `msg` | string | ✅ | Human-readable message | `"agent invocation started"` |
| `service.name` | string | ✅ | Tên service (OTel resource attribute) | `"agentops-api"` |
| `run_id` | string | Khi có | Workflow run identifier | `"run_abc123"` |
| `task_id` | string | Khi có | Step/task within the run | `"fetch_cqt_hni"` |
| `invocation_id` | string | Khi có | Unique invocation (sha256-derived) | `"a1b2c3d4e5f6..."` |
| `agent_id` | string | Khi có | Registered agent identifier | `"automation_browser_fetch_v1"` |
| `capability` | string | Khi có | Capability being exercised | `"browser_fetch"` |
| `correlation_id` | string | Khi có | Cross-process correlation token | `"corr_xyz789"` |
| `attempt` | int | Khi có | Retry attempt number (1-based) | `1` |
| `request_id` | string | HTTP only | Unique HTTP request ID (API gateway) | `"req_8f3a..."` |

### Ví dụ log line

```json
{
  "ts": "2026-05-20T10:30:00+07:00",
  "level": "info",
  "msg": "agent invocation started",
  "service.name": "agentops-runtime",
  "run_id": "run_abc123",
  "task_id": "fetch_cqt_hni",
  "invocation_id": "a1b2c3d4e5f6",
  "agent_id": "automation_browser_fetch_v1",
  "capability": "browser_fetch",
  "correlation_id": "corr_xyz789",
  "attempt": 1
}
```

### Quy tắc bổ sung

- **Không log sensitive data:** passwords, tokens, session cookies, PII phải masked hoặc omit.
- **Error logs** phải kèm `error.type` (exception class) và `error.message` (truncated ≤ 500 chars).
- **Log level guidelines:**
  - `debug` — chi tiết internal state, chỉ bật khi troubleshoot.
  - `info` — business events: invocation start/end, policy decisions.
  - `warn` — recoverable issues: retry, timeout, fallback.
  - `error` — unrecoverable failures: crash, data corruption, auth failure.

---

## 3. OTel Span Naming Convention

Sử dụng OpenTelemetry SDK Python ≥ 1.27 (latest stable). Tracer name: `ho-agentops`.

| Span name | Khi nào | Component |
|-----------|---------|-----------|
| `agentops.api.request` | Mỗi HTTP request vào API | `services/api/app.py` |
| `agent.invoke` | Root span cho `AgentRuntime.invoke()` | `services/runtime/` |
| `agent.adapter.<type>` | Adapter execution (e.g. `agent.adapter.activity`) | Runtime |
| `agent.policy.evaluate` | Policy gate evaluation | Runtime |
| `agent.handoff` | Handoff event giữa agents | Runtime |
| `agent.idempotency.check` | Idempotency key lookup | Runtime |
| `agent.schema.validate` | Input/output schema validation | Runtime |
| `temporal.workflow.run` | Temporal workflow execution | Runtime |
| `temporal.activity.run` | Temporal activity execution | Runtime |
| `cnpg.query` | Database query (CloudNativePG) | API/Runtime |
| `s3.put_object` | MinIO/S3 upload | Runtime |
| `keycloak.token.verify` | Token verification | API |

### Span Attributes

Span attributes PHẢI bao gồm các structured logging keys tương ứng (§2):

```python
from services.runtime.observability import span

with span("agent.invoke", run_id=run_id, agent_id=agent_id, capability=cap):
    result = await adapter.execute(payload)
```

### Span Status Convention

- `OK` — operation succeeded.
- `ERROR` — operation failed (kèm exception event).
- Không set `UNSET` — luôn explicit OK hoặc ERROR.

### Code Reference

`services/runtime/observability.py` — helper `span()` context manager với no-op fallback khi OTel SDK chưa cài. Tracer tự động resolve via `opentelemetry.trace.get_tracer("ho-agentops")`.

---

## 4. Cross-Process Correlation

### 🟢 CURRENT STATE (v1.0 — runtime hiện tại)

> **Browser worker là in-process component** trong cùng process với agentops-worker.  
> **Không có WebSocket server.** Không có HTTP server riêng cho browser worker.

**Kiến trúc thực tế:**

```
┌─────────────────────────────────────────────────────────────┐
│  agentops-worker process                                     │
│                                                              │
│  ┌──────────────┐    asyncio.Queue    ┌──────────────────┐  │
│  │ FetchAgent   │ ──────────────────► │ BrowserWorker    │  │
│  │ (caller)     │                     │ (in-process)     │  │
│  └──────────────┘                     └────────┬─────────┘  │
│                                                │             │
│       correlation_id propagate qua             │             │
│       Python context (constructor param)       │             │
│                                                │             │
└────────────────────────────────────────────────┼─────────────┘
                                                 │
                                    HTTP POST (urllib.request)
                                    Header: X-Correlation-Id
                                    Header: Authorization: Bearer
                                                 │
                                                 ▼
                                    ┌────────────────────────┐
                                    │  agentops-api process  │
                                    │  POST /progress        │
                                    │  POST /finish          │
                                    └────────────────────────┘
```

**Chi tiết flow:**

1. `BrowserWorker` class (`services/runtime/browser_worker.py`) được instantiate trực tiếp bởi FetchAgent **trong cùng process**.
2. Jobs được submit qua `asyncio.Queue` — **không qua network**.
3. `correlation_id` được truyền qua constructor parameter (`BrowserWorker(vault, store, correlation_id=...)`) và Python asyncio context — **không qua WebSocket header**.
4. Sau khi hoàn thành job, worker gọi HTTP POST tới API endpoints:
   - `POST /api/internal/agent-invocations/{invocation_id}/progress` — cập nhật tiến độ
   - `POST /api/internal/agent-invocations/{invocation_id}/finish` — reconcile kết quả
5. Các HTTP POST này mang header `X-Correlation-Id` và `Authorization: Bearer {BROWSER_WORKER_INTERNAL_TOKEN}`.
6. API pod (`services/api/app.py`) verify token và reconcile `agent_invocations` row (set `status='succeeded'`, `finished_at`).

**Auth cho internal endpoints:**

| Config | Giá trị |
|--------|---------|
| Token source | Env var `BROWSER_WORKER_INTERNAL_TOKEN` |
| Header format | `Authorization: Bearer <token>` |
| Failure response | HTTP 401 `"unauthorized — internal token required"` |
| Exposure | Internal only — không expose qua ingress |

---

### 🔵 FUTURE STATE (tech debt — khi tách browser worker thành process riêng)

> ⚠️ **Chưa implement.** Đây là thiết kế dự kiến khi cần scale browser worker independently.  
> Không có timeline cụ thể. Trigger: khi single-process queue trở thành bottleneck.

Khi tách process, kiến trúc sẽ thay đổi:

1. Browser worker chạy như container/process riêng (separate deployment).
2. API → Worker: dispatch job qua WebSocket với header `X-Correlation-Id` trên connection handshake.
3. Worker → API: callback giữ nguyên HTTP POST pattern hiện tại (`/progress`, `/finish`).
4. Cần implement thêm:
   - Service discovery cho WS endpoint.
   - Health check cho worker process.
   - Reconnection logic với exponential backoff.
   - W3C `traceparent` header propagation trên WS frame.
   - Dedicated `BROWSER_WORKER_INTERNAL_TOKEN` rotation mechanism.

**Xem thêm:** [capacity-and-sizing.md](./capacity-and-sizing.md) (P5) cho trigger conditions khi cần tách process.

---

## 5. Metrics Namespace

### Methodology

| Layer | Methodology | Signals |
|-------|-------------|---------|
| API (user-facing) | **RED** — Rate, Errors, Duration | Request throughput, error %, latency percentiles |
| Infrastructure | **USE** — Utilization, Saturation, Errors | CPU/mem usage, queue depth, connection errors |

### Metric Names

| Metric | Type | Mô tả |
|--------|------|--------|
| `agentops_api_requests_total` | Counter | Tổng số HTTP requests vào API |
| `agentops_api_request_duration_seconds` | Histogram | Latency per request (buckets: 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30) |
| `agentops_workflow_runs_total` | Counter | Tổng workflow runs (Temporal) |
| `agentops_agent_invocations_total` | Counter | Tổng agent invocations |
| `agentops_browser_fetch_duration_seconds` | Histogram | Browser fetch job duration |
| `agentops_policy_decisions_total` | Counter | Policy evaluation decisions |

### Labels chuẩn

| Label | Áp dụng cho | Ví dụ |
|-------|-------------|-------|
| `service` | Tất cả metrics | `agentops-api`, `agentops-runtime` |
| `route` | API metrics | `/api/v1/runs`, `/api/v1/agents` |
| `status` | API metrics | `200`, `401`, `500` |
| `agent_id` | Invocation/policy metrics | `automation_browser_fetch_v1` |
| `capability` | Invocation metrics | `browser_fetch`, `llm_chat` |
| `effect` | Policy metrics | `allow`, `deny` |

### Quy tắc đặt tên

- Prefix: `agentops_` cho tất cả custom metrics.
- Suffix convention: `_total` (counter), `_seconds` (duration histogram), `_bytes` (size histogram).
- Không dùng label có high cardinality (e.g. `user_id`, `invocation_id`) — sẽ explode Mimir series.

---

## 6. Sampling

| Strategy | Điều kiện | Tỷ lệ | Ghi chú |
|----------|-----------|--------|---------|
| Head-based | `status >= 400` hoặc exception | **100%** | Mọi error đều được trace đầy đủ |
| Head-based | `agent.invoke` spans | **100%** | Business-critical — luôn trace |
| Tail-based | Normal traffic (2xx/3xx) | **10%** | Giảm storage cost, vẫn đủ statistical sampling |

### Trace Context Propagation

- Standard: **W3C Trace Context** (`traceparent` + `tracestate` headers).
- Áp dụng cho tất cả inter-service HTTP calls (API ↔ Runtime, Runtime → external).
- OTel SDK auto-inject/extract via `opentelemetry-instrumentation-requests` và `opentelemetry-instrumentation-fastapi`.

### Cấu hình

Sampling rules được configure tại OTel Collector level (không hardcode trong application code):

```yaml
# Ví dụ — chi tiết trong observability-stack.md (P5)
processors:
  tail_sampling:
    policies:
      - name: errors-always
        type: status_code
        status_code: { status_codes: [ERROR] }
      - name: baseline
        type: probabilistic
        probabilistic: { sampling_percentage: 10 }
```

---

## 7. Retention & Alert Thresholds

### Retention

| Signal | Hot retention | Cold retention | Storage backend | Ghi chú |
|--------|--------------|----------------|-----------------|---------|
| Structured logs | 30 ngày | 1 năm (S3 Glacier) | Loki → S3 | Queryable qua Grafana |
| Traces | 7 ngày | — | Tempo → S3 | Tail-based sampling giảm volume |
| Metrics (raw) | 30 ngày | — | Mimir | Full resolution |
| Metrics (aggregated) | 1 năm | — | Mimir | Downsampling 5m → 1h sau 30d |
| `agent_invocations` rows | Permanent | — | CloudNativePG | Business audit trail |
| `policy_decisions` rows | 7 năm | — | CloudNativePG | Compliance/audit requirement |

### Alert Thresholds

| Condition | Severity | Channel | Action |
|-----------|----------|---------|--------|
| `agent.invoke` p99 > 30s (5min window) | ⚠️ Warning | PagerDuty + Slack #ops | Investigate latency source |
| Failed invocations > 5/min (5min window) | 🔴 Critical | PagerDuty + Slack #ops | Immediate triage |
| `policy_decisions` effect = `deny` | ℹ️ Info | Slack #security-audit | Review for false positives |
| API error rate > 5% (5min window) | ⚠️ Warning | Slack #ops | Check deployment/infra |
| Browser fetch timeout > 3 consecutive | ⚠️ Warning | Slack #ops | Check target site availability |
| OTel Collector drop rate > 1% | ⚠️ Warning | Slack #ops | Scale collector or adjust sampling |

**Chi tiết alert rules (PromQL/LogQL) + Grafana dashboard config:** xem [observability-stack.md](./observability-stack.md) (P5 — deferred).

---

## 8. Implementation Checklist

### Spans & Traces

- [ ] Tất cả agent adapters emit `agent.adapter.<type>` spans
- [ ] `AgentRuntime.invoke()` emit root `agent.invoke` span với đầy đủ attributes
- [ ] API middleware emit `agentops.api.request` span per request
- [ ] `keycloak.token.verify` span cho auth middleware
- [ ] `cnpg.query` span cho database operations
- [ ] `s3.put_object` span cho MinIO uploads
- [ ] W3C Trace Context headers propagated trên inter-service HTTP calls

### Correlation

- [ ] Browser worker propagate `correlation_id` qua constructor + HTTP callback headers
- [ ] Browser worker POST `/progress` và `/finish` với `X-Correlation-Id`
- [ ] API internal endpoints validate `BROWSER_WORKER_INTERNAL_TOKEN`

### Metrics

- [ ] RED metrics cho API: `agentops_api_requests_total`, `agentops_api_request_duration_seconds`
- [ ] Business metrics: `agentops_agent_invocations_total`, `agentops_workflow_runs_total`
- [ ] Browser metrics: `agentops_browser_fetch_duration_seconds`
- [ ] Policy metrics: `agentops_policy_decisions_total`

### Logging

- [ ] Structured log format JSON với đầy đủ keys theo §2
- [ ] Log output = stdout (không file-based logging)
- [ ] Sensitive data masking in place

### Infrastructure (xem observability-stack.md — P5)

- [ ] OTel Collector deployed + sampling rules configured (§6)
- [ ] Grafana dashboards: invocation latency p50/p95/p99 by agent_id
- [ ] Grafana dashboards: RED overview cho API
- [ ] Alert rules configured theo §7
- [ ] Loki + Tempo + Mimir retention policies applied

---

## 9. Cross-references

| Document | Mô tả |
|----------|--------|
| [DevOps Hub](./README.md) | Index tất cả docs DevOps |
| [Observability Stack](./observability-stack.md) | Backend config: Tempo, Loki, Mimir, Grafana, alert rules, dashboards (P5) |
| [Capacity & Sizing](./capacity-and-sizing.md) | Sizing baseline cho observability storage (P5) |
| [Healthcheck & Smoke Tests](./healthcheck-and-smoke-tests.md) | Query examples cho verification |
| [Production Deployment Runbook](./production-deployment-runbook.md) | Deployment procedures |
| [`services/runtime/observability.py`](../../services/runtime/observability.py) | OTel helper implementation (span context manager) |
| [`services/runtime/browser_worker.py`](../../services/runtime/browser_worker.py) | Browser worker — in-process queue + HTTP callbacks |
| [`services/api/app.py`](../../services/api/app.py) | API endpoints including internal callbacks |
