# Observability Stack — HO AgentOps Multi-Agent Platform

| Field | Value |
|-------|-------|
| **Owner** | SRE Lead |
| **Version** | 1.0 |
| **Last reviewed** | 2026-05-20 |
| **Next review** | 2026-08-20 |
| **Companion docs** | [observability-standard.md](./observability-standard.md), [capacity-and-sizing.md](./capacity-and-sizing.md), [healthcheck-and-smoke-tests.md](./healthcheck-and-smoke-tests.md), [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) |

---

## 1. Mục đích

Tài liệu này mô tả **backend implementation** của observability stack cho HO AgentOps platform:

- Cấu hình production cho OpenTelemetry Collector (thay thế debug exporter hiện tại).
- Deploy Tempo (traces), Loki (logs), Mimir (metrics) với Ceph S3 backend.
- Grafana UI với Keycloak SSO, dashboard provisioning, alert rules.
- SLO definitions và error budget.
- Query cookbooks cho troubleshooting hàng ngày.

**Decisions áp dụng:**
- **D3:** Tempo + Loki + Mimir + Grafana, self-host trong cluster.
- **D7:** Ceph S3 cho object storage backend.
- **D9:** Single-AZ deployment.

**Tiêu chuẩn logging/tracing/metrics:** xem [observability-standard.md](./observability-standard.md) — doc này chỉ cover infrastructure layer.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Kubernetes Cluster (single-AZ)                                             │
│                                                                             │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────┐              │
│  │ agentops-api │  │ agentops-worker  │  │ future services  │              │
│  └──────┬───────┘  └────────┬─────────┘  └────────┬─────────┘              │
│         │ OTLP (gRPC/HTTP)  │                      │                        │
│         └───────────────────┼──────────────────────┘                        │
│                             ▼                                               │
│              ┌──────────────────────────────┐                               │
│              │   OTel Collector (Deployment) │                               │
│              │   - k8s_attributes processor  │                               │
│              │   - batch processor           │                               │
│              │   - tail_sampling processor   │                               │
│              └──┬──────────────┬─────────┬──┘                               │
│                 │              │         │                                   │
│        OTLP/gRPC      Loki push    Prometheus Remote Write                  │
│                 │              │         │                                   │
│                 ▼              ▼         ▼                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐                      │
│  │    Tempo     │  │     Loki     │  │    Mimir     │                      │
│  │   (traces)   │  │    (logs)    │  │  (metrics)   │                      │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘                      │
│         │                  │                  │                              │
│         └──────────────────┼──────────────────┘                             │
│                            │ S3 API                                         │
│                            ▼                                                │
│              ┌──────────────────────────────┐                               │
│              │        Ceph S3 (RGW)         │                               │
│              │  agentops-tempo-prod         │                               │
│              │  agentops-loki-prod          │                               │
│              │  agentops-mimir-prod         │                               │
│              └──────────────────────────────┘                               │
│                                                                             │
│              ┌──────────────────────────────┐                               │
│              │         Grafana              │                               │
│              │  - Datasources: Tempo/Loki/  │                               │
│              │    Mimir                      │                               │
│              │  - Auth: Keycloak SSO        │                               │
│              │  - DB: CNPG Postgres         │                               │
│              └──────────────────────────────┘                               │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Data flow:**
1. Applications emit telemetry qua OTLP (gRPC :4317 / HTTP :4318).
2. OTel Collector nhận, enrich (k8s attributes), batch, sampling, rồi fan-out.
3. Traces → Tempo, Logs → Loki, Metrics → Mimir.
4. Tất cả backend storage = Ceph S3 buckets.
5. Grafana query cả 3 datasources, serve dashboards + alerts.

---

## 3. OTel Collector Configuration (Production)

> ⚠️ **Hiện tại** `infra/otel-config.yaml` và `bootstrap/values/otel.values.yaml` chỉ có `debug` exporter.
> Config dưới đây là **target production state** — thay thế hoàn toàn debug exporter.

### Helm Chart

- Chart: `open-telemetry/opentelemetry-collector`
- Mode: `deployment` (stateless, HPA-able)
- Replicas: 2 (HA baseline)

### Production Config (`otel-collector-config.yaml`)

```yaml
receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    send_batch_size: 1024
    send_batch_max_size: 2048
    timeout: 5s

  resource:
    attributes:
      - key: cluster
        value: "agentops-prod"
        action: upsert
      - key: environment
        value: "production"
        action: upsert

  k8sattributes:
    auth_type: "serviceAccount"
    extract:
      metadata:
        - k8s.namespace.name
        - k8s.deployment.name
        - k8s.pod.name
        - k8s.node.name
    pod_association:
      - sources:
          - from: resource_attribute
            name: k8s.pod.ip

  tail_sampling:
    decision_wait: 10s
    num_traces: 100000
    policies:
      - name: errors-always
        type: status_code
        status_code:
          status_codes: [ERROR]
      - name: agent-invoke-always
        type: string_attribute
        string_attribute:
          key: otel.span.name
          values: ["agent.invoke"]
      - name: baseline-10pct
        type: probabilistic
        probabilistic:
          sampling_percentage: 10

exporters:
  otlp/tempo:
    endpoint: tempo-distributor.observability.svc.cluster.local:4317
    tls:
      insecure: true

  loki:
    endpoint: http://loki-gateway.observability.svc.cluster.local:3100/loki/api/v1/push
    default_labels_enabled:
      exporter: false
      job: true

  prometheusremotewrite:
    endpoint: http://mimir-distributor.observability.svc.cluster.local:8080/api/v1/push
    resource_to_telemetry_conversion:
      enabled: true

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [k8sattributes, resource, batch, tail_sampling]
      exporters: [otlp/tempo]
    logs:
      receivers: [otlp]
      processors: [k8sattributes, resource, batch]
      exporters: [loki]
    metrics:
      receivers: [otlp]
      processors: [k8sattributes, resource, batch]
      exporters: [prometheusremotewrite]

  telemetry:
    metrics:
      address: 0.0.0.0:8888
    logs:
      level: info
```

### Helm Values (`otel.values.yaml` — production)

```yaml
mode: deployment
replicaCount: 2

presets:
  logsCollection:
    enabled: false
  kubernetesAttributes:
    enabled: true
  kubeletMetrics:
    enabled: false

service:
  type: ClusterIP

ports:
  otlp-grpc:
    enabled: true
    containerPort: 4317
    servicePort: 4317
  otlp-http:
    enabled: true
    containerPort: 4318
    servicePort: 4318
  metrics:
    enabled: true
    containerPort: 8888
    servicePort: 8888

resources:
  requests:
    cpu: 200m
    memory: 256Mi
  limits:
    cpu: "1"
    memory: 512Mi

autoscaling:
  enabled: true
  minReplicas: 2
  maxReplicas: 5
  targetCPUUtilizationPercentage: 70
```

---

## 4. Tempo (Traces)

### Helm Chart

- Chart: `grafana/tempo-distributed`
- Namespace: `observability`
- Storage backend: Ceph S3 bucket `agentops-tempo-prod`
- Retention: **7 ngày**

### Mẫu `tempo.values.yaml`

```yaml
global:
  clusterDomain: cluster.local

tempo:
  storage:
    trace:
      backend: s3
      s3:
        bucket: agentops-tempo-prod
        endpoint: rook-ceph-rgw-store.rook-ceph.svc.cluster.local:80
        access_key: ${TEMPO_S3_ACCESS_KEY}
        secret_key: ${TEMPO_S3_SECRET_KEY}
        insecure: true
  retention: 168h  # 7 days

distributor:
  replicas: 2
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

ingester:
  replicas: 2
  resources:
    requests:
      cpu: 200m
      memory: 512Mi
    limits:
      cpu: "1"
      memory: 1Gi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block

querier:
  replicas: 2
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

queryFrontend:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 128Mi

compactor:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 256Mi

metricsGenerator:
  enabled: true
  remoteWriteUrl: http://mimir-distributor.observability.svc.cluster.local:8080/api/v1/push
```

### Sample TraceQL Queries

```
# Tìm traces có lỗi trong 1 giờ qua
{ status = error } | duration > 5s

# Tìm traces theo run_id
{ resource.service.name = "agentops-runtime" && span.run_id = "run_abc123" }

# Tìm agent invocations chậm (> 10s)
{ name = "agent.invoke" } | duration > 10s

# Tìm browser fetch timeout
{ name = "agent.adapter.activity" && span.capability = "browser_fetch" } | duration > 30s
```

Xem thêm: [healthcheck-and-smoke-tests.md](./healthcheck-and-smoke-tests.md) cho verification queries.

---

## 5. Loki (Logs)

### Helm Chart

- Chart: `grafana/loki`
- Namespace: `observability`
- Mode: `SimpleScalable` (read/write/backend separation)
- Storage backend: Ceph S3 bucket `agentops-loki-prod`
- Retention: **30 ngày hot** + **365 ngày cold** (S3 lifecycle policy)

### Log Collection Agent

- Agent: **Grafana Alloy** (thay thế Promtail — modern, unified collector)
- Deploy mode: DaemonSet
- Thu thập: container stdout/stderr từ tất cả pods trong cluster

### Mẫu `loki.values.yaml`

```yaml
deploymentMode: SimpleScalable

loki:
  auth_enabled: false
  schemaConfig:
    configs:
      - from: "2026-01-01"
        store: tsdb
        object_store: s3
        schema: v13
        index:
          prefix: loki_index_
          period: 24h
  storage:
    type: s3
    s3:
      endpoint: rook-ceph-rgw-store.rook-ceph.svc.cluster.local:80
      bucketnames: agentops-loki-prod
      access_key_id: ${LOKI_S3_ACCESS_KEY}
      secret_access_key: ${LOKI_S3_SECRET_KEY}
      insecure: true
      s3ForcePathStyle: true
  limits_config:
    retention_period: 720h  # 30 days hot
    max_query_length: 721h
    max_query_parallelism: 32

read:
  replicas: 2
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

write:
  replicas: 2
  resources:
    requests:
      cpu: 200m
      memory: 512Mi
    limits:
      cpu: "1"
      memory: 1Gi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block

backend:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block

gateway:
  replicas: 1
  resources:
    requests:
      cpu: 50m
      memory: 64Mi
```

### S3 Lifecycle Policy (Cold Retention)

```json
{
  "Rules": [
    {
      "ID": "loki-cold-transition",
      "Status": "Enabled",
      "Filter": { "Prefix": "chunks/" },
      "Transitions": [
        {
          "Days": 30,
          "StorageClass": "GLACIER"
        }
      ],
      "Expiration": {
        "Days": 365
      }
    }
  ]
}
```

### Sample LogQL Queries

```logql
# Logs theo run_id
{service_name="agentops-runtime"} | json | run_id="run_abc123"

# Error logs trong 1 giờ
{service_name=~"agentops-.+"} | json | level="error"

# Browser fetch failures
{service_name="agentops-runtime"} | json | capability="browser_fetch" | level="error"

# Audit events (policy decisions)
{service_name="agentops-api"} | json | msg=~"policy.*"

# Filter theo correlation_id
{service_name=~"agentops-.+"} | json | correlation_id="corr_xyz789"
```

---

## 6. Mimir (Metrics)

### Helm Chart

- Chart: `grafana/mimir-distributed`
- Namespace: `observability`
- Storage backend: Ceph S3 bucket `agentops-mimir-prod`
- Retention: **30 ngày raw** + **1 năm aggregated** (downsampling 5m → 1h sau 30 ngày)

### Mẫu `mimir.values.yaml`

```yaml
mimir:
  structuredConfig:
    common:
      storage:
        backend: s3
        s3:
          endpoint: rook-ceph-rgw-store.rook-ceph.svc.cluster.local:80
          bucket_name: agentops-mimir-prod
          access_key_id: ${MIMIR_S3_ACCESS_KEY}
          secret_access_key: ${MIMIR_S3_SECRET_KEY}
          insecure: true
    limits:
      max_global_series_per_user: 1000000
      compactor_blocks_retention_period: 8760h  # 1 year
    compactor:
      deletion_delay: 2h

distributor:
  replicas: 2
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

ingester:
  replicas: 2
  resources:
    requests:
      cpu: 200m
      memory: 512Mi
    limits:
      cpu: "1"
      memory: 1Gi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block
  zoneAwareReplication:
    enabled: false  # single-AZ (D9)

querier:
  replicas: 2
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

query_frontend:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 128Mi

compactor:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block

store_gateway:
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
  persistence:
    enabled: true
    size: 10Gi
    storageClass: ceph-block
  zoneAwareReplication:
    enabled: false  # single-AZ (D9)

ruler:
  enabled: true
  replicas: 1
  resources:
    requests:
      cpu: 100m
      memory: 128Mi
```

### Sample PromQL Queries (RED/USE)

```promql
# RED — Request Rate (API)
sum(rate(agentops_api_requests_total[5m])) by (route)

# RED — Error Rate (API)
sum(rate(agentops_api_requests_total{status=~"5.."}[5m]))
  / sum(rate(agentops_api_requests_total[5m])) * 100

# RED — Duration p99 (API)
histogram_quantile(0.99, sum(rate(agentops_api_request_duration_seconds_bucket[5m])) by (le, route))

# USE — CPU Utilization (pods)
sum(rate(container_cpu_usage_seconds_total{namespace="agentops"}[5m])) by (pod)
  / sum(kube_pod_container_resource_limits{resource="cpu", namespace="agentops"}) by (pod)

# USE — Memory Saturation
sum(container_memory_working_set_bytes{namespace="agentops"}) by (pod)
  / sum(kube_pod_container_resource_limits{resource="memory", namespace="agentops"}) by (pod)

# Workflow runs per hour
sum(increase(agentops_workflow_runs_total[1h]))

# Browser fetch duration p95
histogram_quantile(0.95, sum(rate(agentops_browser_fetch_duration_seconds_bucket[5m])) by (le))
```

---

## 7. Grafana

### Helm Chart

- Chart: `grafana/grafana`
- Namespace: `observability`
- Database: PostgreSQL via CNPG (database name: `grafana`) — xem [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md)
- Authentication: Keycloak SSO (OAuth2/OIDC)

### Mẫu `grafana.values.yaml`

```yaml
replicas: 1

persistence:
  enabled: false  # stateless — DB in CNPG

database:
  type: postgres
  host: cnpg-cluster-rw.database.svc.cluster.local:5432
  name: grafana
  user: grafana
  password: ${GRAFANA_DB_PASSWORD}
  ssl_mode: require

grafana.ini:
  server:
    root_url: https://grafana.agentops.internal
  auth.generic_oauth:
    enabled: true
    name: Keycloak
    allow_sign_up: true
    client_id: grafana
    client_secret: ${GRAFANA_OAUTH_CLIENT_SECRET}
    scopes: openid profile email
    auth_url: https://keycloak.agentops.internal/realms/agentops/protocol/openid-connect/auth
    token_url: https://keycloak.agentops.internal/realms/agentops/protocol/openid-connect/token
    api_url: https://keycloak.agentops.internal/realms/agentops/protocol/openid-connect/userinfo
    role_attribute_path: contains(realm_access.roles[*], 'admin') && 'Admin' || 'Viewer'
  auth:
    disable_login_form: false  # fallback cho emergency access

datasources:
  datasources.yaml:
    apiVersion: 1
    datasources:
      - name: Mimir
        type: prometheus
        url: http://mimir-query-frontend.observability.svc.cluster.local:8080/prometheus
        isDefault: true
        access: proxy
      - name: Loki
        type: loki
        url: http://loki-gateway.observability.svc.cluster.local:3100
        access: proxy
      - name: Tempo
        type: tempo
        url: http://tempo-query-frontend.observability.svc.cluster.local:3200
        access: proxy
        jsonData:
          tracesToLogsV2:
            datasourceUid: loki
            filterByTraceID: true
          tracesToMetrics:
            datasourceUid: mimir

dashboardProviders:
  dashboardproviders.yaml:
    apiVersion: 1
    providers:
      - name: default
        orgId: 1
        folder: AgentOps
        type: file
        disableDeletion: false
        editable: true
        options:
          path: /var/lib/grafana/dashboards/default

dashboardsConfigMaps:
  default: grafana-dashboards

resources:
  requests:
    cpu: 100m
    memory: 256Mi
  limits:
    cpu: 500m
    memory: 512Mi
```

### Dashboard Provisioning

Dashboards được quản lý qua ConfigMap `grafana-dashboards` trong namespace `observability`. Mỗi dashboard là 1 JSON file mount vào `/var/lib/grafana/dashboards/default/`.

---

## 8. Dashboards

### Dashboard List

| Dashboard | Mô tả | Panels chính |
|-----------|--------|--------------|
| **agentops-api** | RED metrics cho API layer | Request rate by route, p50/p95/p99 latency, error rate %, top 5 slowest routes |
| **agentops-worker** | Worker/runtime metrics | Workflow runs/h, activity duration heatmap, browser fetch duration, retry rate |
| **agentops-business** | Business KPIs | Workflow success rate, approval pending count, audit events timeline, agent utilization |
| **infrastructure** | Cluster health | Pod CPU/mem/disk usage, HPA current vs max replicas, CNPG replica lag, PVC usage |
| **observability** | Observability self-monitoring | OTel collector throughput, drop rate, exporter queue length, Loki/Tempo/Mimir health |

### Mẫu Dashboard JSON (agentops-api — 2 panels)

```json
{
  "dashboard": {
    "title": "AgentOps API — RED Metrics",
    "uid": "agentops-api-red",
    "tags": ["agentops", "api", "red"],
    "timezone": "Asia/Ho_Chi_Minh",
    "panels": [
      {
        "id": 1,
        "title": "Request Rate by Route",
        "type": "timeseries",
        "gridPos": { "h": 8, "w": 12, "x": 0, "y": 0 },
        "datasource": { "type": "prometheus", "uid": "mimir" },
        "targets": [
          {
            "expr": "sum(rate(agentops_api_requests_total[5m])) by (route)",
            "legendFormat": "{{ route }}"
          }
        ],
        "fieldConfig": {
          "defaults": {
            "unit": "reqps",
            "custom": { "drawStyle": "line", "fillOpacity": 10 }
          }
        }
      },
      {
        "id": 2,
        "title": "Latency Percentiles (p50/p95/p99)",
        "type": "timeseries",
        "gridPos": { "h": 8, "w": 12, "x": 12, "y": 0 },
        "datasource": { "type": "prometheus", "uid": "mimir" },
        "targets": [
          {
            "expr": "histogram_quantile(0.50, sum(rate(agentops_api_request_duration_seconds_bucket[5m])) by (le))",
            "legendFormat": "p50"
          },
          {
            "expr": "histogram_quantile(0.95, sum(rate(agentops_api_request_duration_seconds_bucket[5m])) by (le))",
            "legendFormat": "p95"
          },
          {
            "expr": "histogram_quantile(0.99, sum(rate(agentops_api_request_duration_seconds_bucket[5m])) by (le))",
            "legendFormat": "p99"
          }
        ],
        "fieldConfig": {
          "defaults": {
            "unit": "s",
            "custom": { "drawStyle": "line", "fillOpacity": 5 }
          }
        }
      }
    ],
    "time": { "from": "now-1h", "to": "now" },
    "refresh": "30s"
  }
}
```

---

## 9. Alert Rules

### Alert Matrix

| Rule | Condition | Severity | Action |
|------|-----------|----------|--------|
| API 5xx rate cao | `rate(agentops_api_requests_total{status=~"5.."}[5m]) / rate(agentops_api_requests_total[5m]) > 0.01` | 🔴 Page | Page on-call, check deployment |
| Workflow fail rate cao | `sum(rate(agentops_workflow_runs_total{status="failed"}[5m])) > 5/60` | 🔴 Page | Page on-call, check Temporal |
| Pod CrashLoopBackOff | `kube_pod_container_status_waiting_reason{reason="CrashLoopBackOff"} > 0` | 🔴 Page | Page on-call, check logs |
| CNPG primary down | `cnpg_pg_replication_is_replica == 1` trên tất cả instances | 🔴 Page | Auto-failover should heal; page nếu > 2min |
| WAL archive lag | `cnpg_pg_stat_archiver_last_archived_time > 900` (15 phút) | ⚠️ Warn | RPO breach risk — check Ceph/network |
| HPA at max replicas | `kube_horizontalpodautoscaler_status_current_replicas == kube_horizontalpodautoscaler_spec_max_replicas` > 5min | ⚠️ Warn | Capacity limit — consider scaling |
| Cert expiry < 14d | `certmanager_certificate_expiration_timestamp_seconds - time() < 1209600` | ⚠️ Warn | Renew cert (chuẩn bị Full Strict) |
| Vault seal state changed | `vault_core_unsealed == 0` | 🔴 Page | Vault sealed — unseal immediately |
| OTel collector drop rate | `rate(otelcol_exporter_send_failed_spans_total[5m]) / rate(otelcol_exporter_sent_spans_total[5m]) > 0.01` | ⚠️ Warn | Scale collector hoặc check backend |
| Backup not completed | `time() - cnpg_pg_stat_archiver_last_archived_time > 86400` | 🔴 Page | DR risk — check backup job |

### Mẫu Alert Rules YAML (Mimir Ruler)

```yaml
groups:
  - name: agentops-critical
    interval: 30s
    rules:
      - alert: APIHighErrorRate
        expr: |
          sum(rate(agentops_api_requests_total{status=~"5.."}[5m]))
          / sum(rate(agentops_api_requests_total[5m])) > 0.01
        for: 5m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "API 5xx error rate > 1% trong 5 phút"
          description: "Current rate: {{ $value | humanizePercentage }}"
          runbook: "https://wiki.internal/runbook/api-5xx"

      - alert: WorkflowHighFailRate
        expr: |
          sum(rate(agentops_workflow_runs_total{status="failed"}[5m])) > 0.083
        for: 5m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "Workflow fail rate > 5/min"
          description: "Failed workflows: {{ $value | humanize }}/s"

      - alert: PodCrashLoopBackOff
        expr: |
          kube_pod_container_status_waiting_reason{reason="CrashLoopBackOff", namespace="agentops"} > 0
        for: 3m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "Pod {{ $labels.pod }} đang CrashLoopBackOff"

      - alert: CNPGPrimaryDown
        expr: |
          count(cnpg_pg_replication_is_replica{namespace="database"} == 0) == 0
        for: 2m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "CNPG: không có primary instance"
          description: "Auto-failover should self-heal. Page nếu kéo dài > 2min."

      - alert: VaultSealed
        expr: vault_core_unsealed == 0
        for: 1m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "Vault đã bị sealed"

      - alert: BackupNotCompleted
        expr: |
          time() - cnpg_pg_stat_archiver_last_archived_time > 86400
        for: 10m
        labels:
          severity: page
          team: sre
        annotations:
          summary: "Backup chưa hoàn thành trong 24h — DR risk"

  - name: agentops-warning
    interval: 60s
    rules:
      - alert: WALArchiveLag
        expr: |
          time() - cnpg_pg_stat_archiver_last_archived_time > 900
        for: 5m
        labels:
          severity: warning
          team: sre
        annotations:
          summary: "WAL archive lag > 15 phút — RPO breach risk"

      - alert: HPAAtMaxReplicas
        expr: |
          kube_horizontalpodautoscaler_status_current_replicas{namespace="agentops"}
          == kube_horizontalpodautoscaler_spec_max_replicas{namespace="agentops"}
        for: 5m
        labels:
          severity: warning
          team: sre
        annotations:
          summary: "HPA {{ $labels.horizontalpodautoscaler }} đang ở max replicas"

      - alert: CertExpiryWarning
        expr: |
          certmanager_certificate_expiration_timestamp_seconds - time() < 1209600
        for: 1h
        labels:
          severity: warning
          team: sre
        annotations:
          summary: "Certificate {{ $labels.name }} hết hạn trong < 14 ngày"

      - alert: OTelCollectorDropRate
        expr: |
          rate(otelcol_exporter_send_failed_spans_total[5m])
          / rate(otelcol_exporter_sent_spans_total[5m]) > 0.01
        for: 5m
        labels:
          severity: warning
          team: sre
        annotations:
          summary: "OTel Collector drop rate > 1%"
```

---

## 10. SLO + Error Budget

### SLO Definitions

| SLI | Target | Window | Budget/tháng | Ghi chú |
|-----|--------|--------|--------------|---------|
| **API Availability** | 99.9% | 30 ngày rolling | 43.2 phút downtime | Đo bằng: `1 - (5xx responses / total responses)` |
| **API Latency** | p99 < 2s | 30 ngày rolling | 1% requests được phép > 2s | Đo bằng: `histogram_quantile(0.99, ...)` |
| **Workflow Success Rate** | 99% | 30 ngày rolling | 1% workflows được phép fail | Exclude business validation failures (user input error) |
| **Browser Fetch Success** | 95% | 30 ngày rolling | 5% fetches được phép fail | Portal flakiness baseline — target sites không ổn định |

### Error Budget Calculation

```
Error Budget = (1 - SLO target) × total requests trong window

Ví dụ API Availability:
- SLO = 99.9%
- Budget = 0.1% × total_requests
- Nếu 1M requests/tháng → budget = 1000 failed requests
- Nếu 43200 seconds/tháng (30d) → budget = 43.2 seconds downtime
```

### Burn Rate Alert

```yaml
# Burn rate alert — nếu đốt budget nhanh gấp 14x → hết budget trong 3 ngày
- alert: APIAvailabilityBurnRateHigh
  expr: |
    (
      sum(rate(agentops_api_requests_total{status=~"5.."}[1h]))
      / sum(rate(agentops_api_requests_total[1h]))
    ) > (14 * 0.001)
  for: 5m
  labels:
    severity: page
    team: sre
  annotations:
    summary: "API error budget burn rate 14x — hết budget trong ~3 ngày"

# Burn rate alert — nếu đốt budget nhanh gấp 6x → hết budget trong 5 ngày
- alert: APIAvailabilityBurnRateMedium
  expr: |
    (
      sum(rate(agentops_api_requests_total{status=~"5.."}[6h]))
      / sum(rate(agentops_api_requests_total[6h]))
    ) > (6 * 0.001)
  for: 30m
  labels:
    severity: warning
    team: sre
  annotations:
    summary: "API error budget burn rate 6x — hết budget trong ~5 ngày"
```

### Error Budget Policy

| Budget còn lại | Action |
|----------------|--------|
| > 50% | Normal development velocity, deploy bình thường |
| 25% – 50% | Tăng review rigor, giảm risky deployments |
| < 25% | Freeze feature deployments, focus reliability |
| 0% (exhausted) | Full freeze — chỉ hotfix reliability issues |

---

## 11. Logs Query Cookbook

Các LogQL queries thường dùng cho troubleshooting hàng ngày.

### 11.1 Filter theo run_id

```logql
{service_name="agentops-runtime"} | json | run_id="run_abc123"
```

### 11.2 Tìm error traces (với stack trace)

```logql
{service_name=~"agentops-.+"} | json | level="error"
  | line_format "{{.ts}} [{{.level}}] {{.msg}} error={{.error_type}}: {{.error_message}}"
```

### 11.3 Audit events (policy decisions)

```logql
{service_name="agentops-api"} | json | msg=~"policy_decision.*"
  | label_format effect={{.effect}}, agent={{.agent_id}}
```

### 11.4 Browser fetch issues

```logql
{service_name="agentops-runtime"} | json | capability="browser_fetch" | level=~"warn|error"
```

### 11.5 Filter theo correlation_id (cross-service)

```logql
{service_name=~"agentops-.+"} | json | correlation_id="corr_xyz789"
  | line_format "{{.ts}} [{{.service_name}}] {{.msg}}"
```

### 11.6 Tìm retry attempts

```logql
{service_name="agentops-runtime"} | json | attempt > 1
  | line_format "{{.ts}} run={{.run_id}} task={{.task_id}} attempt={{.attempt}} {{.msg}}"
```

### 11.7 API authentication failures

```logql
{service_name="agentops-api"} | json | status="401" or msg=~".*unauthorized.*"
```

### 11.8 Slow database queries (> 1s)

```logql
{service_name=~"agentops-.+"} | json | msg=~".*query.*" | duration > 1s
```

### 11.9 Workflow lifecycle events

```logql
{service_name="agentops-runtime"} | json | msg=~"workflow.*(started|completed|failed).*"
  | line_format "{{.ts}} run={{.run_id}} {{.msg}}"
```

### 11.10 Volume analysis (log rate per service)

```logql
sum(rate({service_name=~"agentops-.+"}[5m])) by (service_name)
```

---

## 12. Traces Query Cookbook

Các TraceQL queries thường dùng trong Grafana Tempo.

### 12.1 Tìm API requests chậm (> 2s)

```
{ resource.service.name = "agentops-api" && name = "agentops.api.request" } | duration > 2s
```

### 12.2 Tìm failed workflows

```
{ resource.service.name = "agentops-runtime" && name = "temporal.workflow.run" && status = error }
```

### 12.3 Tìm traces theo run_id

```
{ span.run_id = "run_abc123" }
```

### 12.4 Tìm agent invocations theo agent_id

```
{ name = "agent.invoke" && span.agent_id = "automation_browser_fetch_v1" }
```

### 12.5 Tìm browser fetch timeout (> 30s)

```
{ name = "agent.adapter.activity" && span.capability = "browser_fetch" } | duration > 30s
```

### 12.6 Tìm policy deny events

```
{ name = "agent.policy.evaluate" && span.effect = "deny" }
```

### 12.7 Tìm database queries chậm

```
{ name = "cnpg.query" } | duration > 1s
```

### 12.8 Tìm traces có nhiều retries

```
{ span.attempt >= 3 }
```

### 12.9 Tìm handoff events giữa agents

```
{ name = "agent.handoff" && resource.service.name = "agentops-runtime" }
```

### 12.10 Tìm traces theo correlation_id (end-to-end)

```
{ span.correlation_id = "corr_xyz789" }
```

---

## 13. Capacity Estimate

### Baseline (production initial load)

| Signal | Volume/ngày | Retention | Storage tổng | Ghi chú |
|--------|-------------|-----------|--------------|---------|
| **Logs** | ~100 MB | 30d hot + 365d cold | ~3 GB hot + ~36.5 GB cold | JSON structured, compressed ~5:1 bởi Loki |
| **Traces** | ~50 MB | 7d | ~350 MB | Sau tail-sampling 10% baseline |
| **Metrics** | ~500 MB | 30d raw + 1y aggregated | ~15 GB raw + ~6 GB aggregated | Downsampled 5m→1h sau 30d |

### Storage Growth Projection

| Tháng | Logs (hot) | Logs (cold) | Traces | Metrics (raw) | Metrics (agg) | Tổng |
|-------|-----------|-------------|--------|---------------|----------------|------|
| 1 | 3 GB | 0 | 350 MB | 15 GB | 0 | ~18.5 GB |
| 3 | 3 GB | 6 GB | 350 MB | 15 GB | 1.5 GB | ~26 GB |
| 6 | 3 GB | 15 GB | 350 MB | 15 GB | 3 GB | ~36.5 GB |
| 12 | 3 GB | 33 GB | 350 MB | 15 GB | 6 GB | ~57.5 GB |

### S3 Lifecycle Policies

| Bucket | Rule | Transition | Expiration |
|--------|------|-----------|------------|
| `agentops-loki-prod` | chunks/ → GLACIER sau 30d | 30 ngày | 365 ngày |
| `agentops-tempo-prod` | Tự động bởi Tempo compactor | — | 7 ngày |
| `agentops-mimir-prod` | Managed bởi Mimir compactor | — | 365 ngày (blocks_retention_period) |

### Scaling Triggers

| Metric | Threshold | Action |
|--------|-----------|--------|
| Logs volume > 500 MB/day | 5x baseline | Tăng Loki write replicas, review log verbosity |
| Traces volume > 250 MB/day | 5x baseline | Giảm sampling rate hoặc tăng Tempo ingester |
| Metrics series > 500K active | 50% limit | Review high-cardinality labels, tăng Mimir ingester memory |
| Ceph S3 usage > 80% capacity | — | Expand Ceph OSD, add storage nodes |

Xem thêm: [capacity-and-sizing.md](./capacity-and-sizing.md) cho chi tiết sizing toàn hệ thống.

---

## 14. Agent observability (Phase 4D)

Phase 4D adds agent-scoped span attributes to every runtime step, plus a dedicated
Grafana dashboard and a stuck-approval alert.

### 14.1 Attribute glossary

Emitted by `services/runtime/worker_observability.py` (`enrich_step_span` /
`enrich_governance_span`) on every `step:<id>` span produced by
`services/runtime/executor.py`. All attributes are best-effort — missing values
are silently skipped, so legacy spans never break.

| Attribute | Type | Source | Cardinality |
|-----------|------|--------|-------------|
| `run_id` | string | `ExecutionContext.run_id` | high |
| `workflow.id` | string | `WorkflowDefinition.id` | low |
| `step.id` | string | `WorkflowStep.id` | medium |
| `step.kind` | string | `WorkflowStep.type` (one of 9 DSL types) | low |
| `worker.id` | string | skill spec `worker_id` | low |
| `worker.family` | string | `skill_type_to_family(skill_type)` — one of `{human, ai, system, governance}` | low |
| `worker.kind` | string | the skill type id (registry of 14, `services/runtime/skill_types/`) | low |
| `worker.version` | string | skill spec `version` (semver) | low |
| `worker.risk_level` | string | one of `{normal, sensitive, risky_action}` | low |
| `worker.owner_role` | string | skill spec `owner_role` | low |
| `tool.name` | string | `step.activity` or `step.capability` | low |
| `policy.decision.effect` | string | one of `{allow, deny, escalate}` | low |
| `policy.decision.policy_name` | string | versioned policy id | low |
| `policy.decision.policy_version` | string | integer version (stringified) | low |
| `policy.decision.accountable_role` | string | RBAC role (e.g. `finance.tax_lead`) | low |
| `tenant.id` | string | run vars (`tenant_id` / `tenant.id`) | medium |
| `task.id` | string | run vars (`task_id`) — Phase 4B integration | medium |

### 14.2 Dashboard install

```bash
# Render-only validation (recommended before kubectl apply):
kubectl create configmap grafana-dashboard-workforce-observability \
  --from-file=infra/grafana/dashboards/workforce-observability.json \
  --dry-run=client -o yaml | kubectl apply -f - -n observability

# Or, if dashboards are managed via Helm (grafana chart sidecar):
helm upgrade grafana grafana/grafana \
  --namespace observability \
  --reuse-values \
  --set-file "dashboards.default.workforce-observability.json"=infra/grafana/dashboards/workforce-observability.json \
  --dry-run --debug
```

Dashboard UID: `agentos-workforce-observability` (`infra/grafana/dashboards/workforce-observability.json`).
Variables: `$tenant`, `$worker_skill_family`. Panels (5): span count per
`worker.skill_type`, p95 step duration per `worker.skill_family`, policy decisions
distribution, error rate per `worker.id`, recent traces for `risky_action` workers.

### 14.3 Alert install

```bash
# Schema-only validation:
kubectl apply -f infra/grafana/alerts/stuck-approval.yaml \
  -n observability --dry-run=client

# Apply for real (SRE wires receiver afterwards via Alertmanager config):
kubectl apply -f infra/grafana/alerts/stuck-approval.yaml -n observability
```

`AgentOSStuckApproval` (rule group `agentos-workforce-governance`) fires when
`agentos_approval_pending_seconds > 1800` for 5 minutes. Severity: `critical`.
Annotations include `dashboard_url` (→ `agentos-workforce-observability`) and
`run_detail_url` templating against the labels.

> ⚠️ **TD-0402 note (2026-10-20):** no code in `services/` emits
> `agentos_approval_pending_seconds` yet (`git grep approval_pending` = 0 hits), so
> this alert cannot fire until an emitter lands. Likewise the ATLAS Sigma rules in
> `infra/grafana/alerts/atlas-*.yaml` select `event_type`s nothing emits, so they
> are `status: draft`.

### 14.4 Helm chart wrapping

If/when the dashboard + alert are wrapped in a chart (e.g. `infra/helm/bootstrap`),
the render check is:

```bash
helm template observability infra/helm/bootstrap/ \
  --show-only templates/prometheus-rules/agentos-stuck-approval.yaml \
  --show-only templates/configmaps/grafana-dashboard-workforce-observability.yaml
```

Currently the dashboard JSON + alert YAML are repo-only artefacts; ops applies
them out-of-band per §14.2 / §14.3.

---

## 15. Cross-references

| Document | Mô tả |
|----------|--------|
| [observability-standard.md](./observability-standard.md) | Tiêu chuẩn logging keys, span naming, metrics namespace (P2) |
| [capacity-and-sizing.md](./capacity-and-sizing.md) | Sizing tổng thể hệ thống bao gồm observability storage |
| [healthcheck-and-smoke-tests.md](./healthcheck-and-smoke-tests.md) | Smoke test queries sử dụng TraceQL/LogQL/PromQL |
| [stateful-infra-bootstrap.md](./stateful-infra-bootstrap.md) | Bootstrap Ceph S3 buckets + CNPG databases (Grafana DB) |
| [production-deployment-runbook.md](./production-deployment-runbook.md) | Deployment procedures cho observability stack |
| `infra/otel-config.yaml` | Current OTel config (debug — sẽ thay bằng prod config §3) |
| `infra/helm/bootstrap/values/otel.values.yaml` | Current Helm values (debug — sẽ thay bằng prod values §3) |
