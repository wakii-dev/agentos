# Stateful Infrastructure Bootstrap — HO AgentOps Production

> **Owner:** Platform Lead + DBA + Security  
> **Audience:** Platform Engineers, SRE, DBA  
> **Pre-requisites:** Kubernetes cluster provisioned (FPT Smart Cloud), `kubectl` + `helm` CLI configured  
> **Version:** 1.0  
> **Last reviewed:** 2026-05-20  
> **Next review:** 2026-08-20  
> **Companion docs:** [`secrets-architecture.md`](./secrets-architecture.md), [`database-operations.md`](./database-operations.md), [`disaster-recovery.md`](./disaster-recovery.md), [`../devops/observability-stack.md`](./observability-stack.md)

---

## 1. Mục đích

Tài liệu này là **tham chiếu production** cho việc bootstrap toàn bộ stateful infrastructure của HO AgentOps. Bao gồm: CloudNativePG, HashiCorp Vault, External Secrets Operator, Keycloak, Temporal, OTel observability stack, và cấu hình object store Ceph RGW.

> ⚠️ **CẢNH BÁO:** Script `infra/helm/bootstrap/install-all.sh` chỉ dành cho **kind sandbox** (single-replica Postgres bitnami, Postgres-backed Temporal, MinIO standalone, OTel debug exporter, Redis cache). **KHÔNG** sử dụng cho production. Doc này thay thế hoàn toàn cho môi trường prod.

---

## 2. Phase Order Overview

Thứ tự bootstrap production — mỗi phase phụ thuộc phase trước:

| Phase | Component | Namespace | Phụ thuộc |
|-------|-----------|-----------|-----------|
| 1 | Cluster + ingress-nginx + cert-manager | `ingress-nginx`, `cert-manager` | — |
| 2 | CNPG operator + Cluster CRD | `cnpg-system`, `ho-agentops-infra` | Phase 1 |
| 3 | Vault (Raft 3-node) + K8s auth | `ho-agentops-infra` | Phase 2 (Vault audit log to PG optional) |
| 4 | ESO operator + ClusterSecretStore | `external-secrets-system` | Phase 3 |
| 5 | Keycloak (HA 2 replicas) | `ho-agentops-infra` | Phase 2 + 4 |
| 6 | Temporal (PG-backed) | `ho-agentops-infra` | Phase 2 + 4 |
| 7 | OTel stack (Collector → Tempo → Loki → Mimir → Grafana) | `ho-agentops-infra` | Phase 2 + Ceph S3 |
| 8 | App charts (agentops-api, worker, ui) | `ho-agentops` | Phase 4 + 5 + 6 |

```text
Phase 1 ──► Phase 2 ──► Phase 3 ──► Phase 4 ──┬──► Phase 5
                                                ├──► Phase 6
                                                └──► Phase 7
                                                         │
                                          Phase 5+6+7 ──► Phase 8
```

---

## 3. CloudNativePG (CNPG)

### 3.1 Cài đặt Operator

```bash
helm repo add cnpg https://cloudnative-pg.github.io/charts
helm repo update

helm upgrade --install cnpg-operator cnpg/cloudnative-pg \
  --namespace cnpg-system --create-namespace \
  --set monitoring.podMonitorEnabled=true \
  --wait --timeout 5m
```

### 3.2 Deploy Cluster CRD

Tạo file `infra/helm/production/cnpg-cluster.yaml`:

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata:
  name: agentops-pg
  namespace: ho-agentops-infra
spec:
  instances: 3
  imageName: ghcr.io/cloudnative-pg/postgresql:16.4

  postgresql:
    parameters:
      max_connections: "200"
      shared_buffers: "512MB"
      effective_cache_size: "1536MB"
      work_mem: "8MB"
      maintenance_work_mem: "128MB"
      wal_buffers: "16MB"
      random_page_cost: "1.1"
      effective_io_concurrency: "200"
      log_min_duration_statement: "1000"
      log_checkpoints: "on"
      log_connections: "on"
      log_disconnections: "on"

  storage:
    size: 100Gi
    storageClass: ceph-block  # FPT Smart Cloud Ceph RBD

  walStorage:
    size: 20Gi
    storageClass: ceph-block

  backup:
    barmanObjectStore:
      destinationPath: "s3://agentops-wal-archive-prod/base"
      endpointURL: "${CEPH_S3_ENDPOINT}"
      s3Credentials:
        accessKeyId:
          name: ceph-s3-credentials
          key: ACCESS_KEY_ID
        secretAccessKey:
          name: ceph-s3-credentials
          key: SECRET_ACCESS_KEY
      wal:
        compression: gzip
        maxParallel: 4
      data:
        compression: gzip
    retentionPolicy: "30d"

  monitoring:
    enablePodMonitor: true

  bootstrap:
    initdb:
      database: agentops
      owner: agentops
      postInitSQL:
        - CREATE DATABASE keycloak OWNER agentops;
        - CREATE DATABASE temporal OWNER agentops;
        - CREATE DATABASE temporal_visibility OWNER agentops;
        - CREATE DATABASE grafana OWNER agentops;

  resources:
    requests:
      memory: "1Gi"
      cpu: "500m"
    limits:
      memory: "2Gi"
      cpu: "2000m"

  affinity:
    topologyKey: kubernetes.io/hostname

  enableSuperuserAccess: true
  superuserSecret:
    name: cnpg-superuser-secret
```

### 3.3 Apply

```bash
kubectl apply -f infra/helm/production/cnpg-cluster.yaml

# Verify
kubectl get cluster -n ho-agentops-infra
kubectl wait cluster/agentops-pg -n ho-agentops-infra \
  --for=condition=Ready --timeout=10m
```

> 📖 Operations (failover, switchover, backup restore): xem [`database-operations.md`](./database-operations.md)

---

## 4. HashiCorp Vault

### 4.1 Cài đặt Vault Helm Chart

```bash
helm repo add hashicorp https://helm.releases.hashicorp.com
helm repo update
```

### 4.2 Production values.yaml

```yaml
# infra/helm/production/vault-values.yaml
global:
  enabled: true

server:
  ha:
    enabled: true
    replicas: 3
    raft:
      enabled: true
      config: |
        ui = true
        listener "tcp" {
          tls_disable = 1
          address = "[::]:8200"
          cluster_address = "[::]:8201"
        }
        storage "raft" {
          path = "/vault/data"
          retry_join {
            leader_api_addr = "http://vault-0.vault-internal:8200"
          }
          retry_join {
            leader_api_addr = "http://vault-1.vault-internal:8200"
          }
          retry_join {
            leader_api_addr = "http://vault-2.vault-internal:8200"
          }
        }
        service_registration "kubernetes" {}

  dataStorage:
    enabled: true
    size: 10Gi
    storageClass: ceph-block

  resources:
    requests:
      memory: 256Mi
      cpu: 250m
    limits:
      memory: 512Mi
      cpu: 500m

  auditStorage:
    enabled: true
    size: 5Gi
    storageClass: ceph-block

ui:
  enabled: true
  serviceType: ClusterIP

injector:
  enabled: false  # Dùng ESO thay vì sidecar injector
```

### 4.3 Install + Initialize

```bash
helm upgrade --install vault hashicorp/vault \
  --namespace ho-agentops-infra \
  -f infra/helm/production/vault-values.yaml \
  --wait --timeout 10m

# Initialize (chỉ lần đầu)
kubectl exec -n ho-agentops-infra vault-0 -- vault operator init \
  -key-shares=5 -key-threshold=3 -format=json > vault-init-keys.json

# ⚠️ LƯU vault-init-keys.json OFFLINE AN TOÀN — KHÔNG commit vào Git

# Unseal mỗi node (3/5 keys)
for i in 0 1 2; do
  kubectl exec -n ho-agentops-infra vault-$i -- vault operator unseal <key1>
  kubectl exec -n ho-agentops-infra vault-$i -- vault operator unseal <key2>
  kubectl exec -n ho-agentops-infra vault-$i -- vault operator unseal <key3>
done
```

### 4.4 Seal Configuration

**Option A — Manual Unseal (mặc định cho single-AZ):**
- Mỗi lần pod restart cần unseal thủ công (hoặc script).
- Phù hợp single-AZ vì ít restart events.

**Option B — Auto-unseal qua Transit (nếu có Vault cluster khác):**
```hcl
seal "transit" {
  address = "https://vault-transit.internal:8200"
  token   = "<transit-token>"
  key_name = "autounseal"
  mount_path = "transit/"
}
```

> Khuyến nghị: Bắt đầu Manual Unseal. Migrate sang Auto-unseal khi có nhu cầu multi-AZ.

### 4.5 Kubernetes Auth Backend

```bash
kubectl exec -n ho-agentops-infra vault-0 -- sh -c '
  vault auth enable kubernetes

  vault write auth/kubernetes/config \
    kubernetes_host="https://$KUBERNETES_PORT_443_TCP_ADDR:443"

  # Policy cho ESO
  vault policy write agentops-eso - <<EOF
path "secret/data/ho-agentops/*" {
  capabilities = ["read", "list"]
}
path "secret/metadata/ho-agentops/*" {
  capabilities = ["read", "list"]
}
EOF

  # Role cho ESO ServiceAccount
  vault write auth/kubernetes/role/agentops-eso \
    bound_service_account_names=agentops-eso \
    bound_service_account_namespaces=external-secrets-system,ho-agentops-infra,ho-agentops \
    policies=agentops-eso \
    ttl=1h
'
```

### 4.6 Backup — Raft Snapshot

```bash
# CronJob: daily Raft snapshot → Ceph S3
# infra/helm/production/vault-backup-cronjob.yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: vault-raft-snapshot
  namespace: ho-agentops-infra
spec:
  schedule: "0 2 * * *"  # 02:00 daily
  jobTemplate:
    spec:
      template:
        spec:
          serviceAccountName: vault-backup-sa
          containers:
            - name: snapshot
              image: hashicorp/vault:1.17
              command:
                - /bin/sh
                - -c
                - |
                  vault operator raft snapshot save /tmp/vault-snapshot.snap
                  aws --endpoint-url $CEPH_S3_ENDPOINT s3 cp \
                    /tmp/vault-snapshot.snap \
                    s3://agentops-vault-snapshots-prod/$(date +%Y%m%d-%H%M%S).snap
              env:
                - name: VAULT_ADDR
                  value: "http://vault-active.ho-agentops-infra.svc:8200"
                - name: VAULT_TOKEN
                  valueFrom:
                    secretKeyRef:
                      name: vault-backup-token
                      key: token
                - name: CEPH_S3_ENDPOINT
                  valueFrom:
                    secretKeyRef:
                      name: ceph-s3-credentials
                      key: ENDPOINT_URL
                - name: AWS_ACCESS_KEY_ID
                  valueFrom:
                    secretKeyRef:
                      name: ceph-s3-credentials
                      key: ACCESS_KEY_ID
                - name: AWS_SECRET_ACCESS_KEY
                  valueFrom:
                    secretKeyRef:
                      name: ceph-s3-credentials
                      key: SECRET_ACCESS_KEY
          restartPolicy: OnFailure
```

---

## 5. External Secrets Operator (ESO)

### 5.1 Cài đặt

```bash
helm repo add external-secrets https://charts.external-secrets.io
helm repo update

helm upgrade --install external-secrets external-secrets/external-secrets \
  --namespace external-secrets-system --create-namespace \
  --set installCRDs=true \
  --set webhook.port=9443 \
  --wait --timeout 5m
```

### 5.2 ClusterSecretStore — vault-prod

```yaml
# infra/helm/production/cluster-secret-store.yaml
apiVersion: external-secrets.io/v1beta1
kind: ClusterSecretStore
metadata:
  name: vault-prod
spec:
  provider:
    vault:
      server: "http://vault-active.ho-agentops-infra.svc.cluster.local:8200"
      path: "secret"
      version: "v2"
      auth:
        kubernetes:
          mountPath: "kubernetes"
          role: "agentops-eso"
          serviceAccountRef:
            name: agentops-eso
            namespace: external-secrets-system
```

### 5.3 ServiceAccount cho ESO

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: agentops-eso
  namespace: external-secrets-system
```

### 5.4 Apply + Verify

```bash
kubectl apply -f infra/helm/production/cluster-secret-store.yaml

# Verify Ready
kubectl get clustersecretstore vault-prod \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'
# Expected: "True"

kubectl get clustersecretstore vault-prod \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].message}'
# Expected: "store validated"
```

> 📖 Chi tiết ExternalSecret patterns: xem [`secrets-architecture.md`](./secrets-architecture.md)

---

## 6. Keycloak

### 6.1 Khác biệt Dev vs Prod

| Setting | Dev (sandbox) | Prod |
|---------|---------------|------|
| `production` | `false` | `true` |
| `proxy` | `edge` | `edge` |
| `tls.enabled` | `false` | `true` (edge termination tại ingress) |
| `replicaCount` | 1 | 2 |
| PostgreSQL | Bitnami subchart | CNPG external |
| Admin password | Hardcoded `admin` | Vault ExternalSecret |

> ⚠️ **CẢNH BÁO:** Sandbox values có `production: false` → Keycloak chạy HTTP mode, hiển thị warning banner. Production **BẮT BUỘC** `KEYCLOAK_PRODUCTION=true`.

### 6.2 Production values.yaml

```yaml
# infra/helm/production/keycloak-values.yaml
replicaCount: 2

production: true
proxy: edge

tls:
  enabled: false  # TLS terminated at ingress-nginx

auth:
  adminUser: admin
  existingSecret: keycloak-admin-secret  # ExternalSecret từ Vault
  passwordSecretKey: password

# Dùng CNPG external — KHÔNG dùng bitnami subchart
postgresql:
  enabled: false

externalDatabase:
  host: agentops-pg-rw.ho-agentops-infra.svc.cluster.local
  port: 5432
  user: agentops
  database: keycloak
  existingSecret: keycloak-db-secret  # ExternalSecret từ Vault
  existingSecretPasswordKey: password

extraStartupArgs: "--import-realm"

extraVolumes:
  - name: realm-config
    configMap:
      name: keycloak-realm

extraVolumeMounts:
  - name: realm-config
    mountPath: /opt/bitnami/keycloak/data/import
    readOnly: true

resources:
  requests:
    memory: 512Mi
    cpu: 250m
  limits:
    memory: 1Gi
    cpu: 1000m

service:
  type: ClusterIP
  ports:
    http: 80
  containerPorts:
    http: 8080

ingress:
  enabled: true
  ingressClassName: nginx
  hostname: keycloak.agentops.fpt.ai
  tls: true
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
    nginx.ingress.kubernetes.io/proxy-buffer-size: "128k"
```

### 6.3 ExternalSecret cho Keycloak

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: keycloak-admin-secret
  namespace: ho-agentops-infra
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: vault-prod
  target:
    name: keycloak-admin-secret
  data:
    - secretKey: password
      remoteRef:
        key: secret/data/ho-agentops/keycloak
        property: admin_password
---
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: keycloak-db-secret
  namespace: ho-agentops-infra
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: vault-prod
  target:
    name: keycloak-db-secret
  data:
    - secretKey: password
      remoteRef:
        key: secret/data/ho-agentops/database
        property: keycloak_password
```

### 6.4 Install

```bash
# Realm ConfigMap
kubectl create configmap keycloak-realm \
  --from-file=realm.json=infra/keycloak/realm-export.json \
  -n ho-agentops-infra --dry-run=client -o yaml | kubectl apply -f -

# ExternalSecrets
kubectl apply -f infra/helm/production/keycloak-external-secrets.yaml

# Helm install
helm upgrade --install keycloak bitnami/keycloak \
  --namespace ho-agentops-infra \
  -f infra/helm/production/keycloak-values.yaml \
  --wait --timeout 15m
```

---

## 7. Temporal

### 7.1 Khác biệt Dev vs Prod

| Setting | Dev (sandbox) | Prod |
|---------|---------------|------|
| Persistence | Cassandra | PostgreSQL (CNPG) |
| Replicas | 1 mỗi service | 2 mỗi service |
| Elasticsearch | disabled | disabled (dùng PostgreSQL visibility) |
| Web UI | public | internal-only |

### 7.2 Production values.yaml

```yaml
# infra/helm/production/temporal-values.yaml
server:
  replicaCount: 2
  config:
    persistence:
      default:
        driver: "sql"
        sql:
          driver: "postgres12"
          host: agentops-pg-rw.ho-agentops-infra.svc.cluster.local
          port: 5432
          database: temporal
          user: agentops
          existingSecret: temporal-db-secret
          secretName: temporal-db-secret
          secretKey: password
          maxConns: 20
          maxIdleConns: 20
          maxConnLifetime: "1h"
      visibility:
        driver: "sql"
        sql:
          driver: "postgres12"
          host: agentops-pg-rw.ho-agentops-infra.svc.cluster.local
          port: 5432
          database: temporal_visibility
          user: agentops
          existingSecret: temporal-db-secret
          secretName: temporal-db-secret
          secretKey: password
          maxConns: 20
          maxIdleConns: 20
          maxConnLifetime: "1h"

  frontend:
    replicaCount: 2
    resources:
      requests:
        memory: 256Mi
        cpu: 200m
      limits:
        memory: 512Mi
        cpu: 500m

  history:
    replicaCount: 2
    resources:
      requests:
        memory: 512Mi
        cpu: 200m
      limits:
        memory: 1Gi
        cpu: 1000m

  matching:
    replicaCount: 2
    resources:
      requests:
        memory: 256Mi
        cpu: 200m
      limits:
        memory: 512Mi
        cpu: 500m

  worker:
    replicaCount: 2
    resources:
      requests:
        memory: 256Mi
        cpu: 200m
      limits:
        memory: 512Mi
        cpu: 500m

cassandra:
  enabled: false

mysql:
  enabled: false

postgresql:
  enabled: false  # Dùng CNPG external

elasticsearch:
  enabled: false

prometheus:
  enabled: true

grafana:
  enabled: false

web:
  enabled: true
  replicaCount: 1
  ingress:
    enabled: true
    ingressClassName: nginx
    hosts:
      - temporal-ui.internal.agentops.fpt.ai
    annotations:
      nginx.ingress.kubernetes.io/auth-url: "https://keycloak.agentops.fpt.ai/realms/ho-agentops/protocol/openid-connect/auth"

admintools:
  enabled: true

schema:
  setup:
    enabled: true
  update:
    enabled: true
```

### 7.3 ExternalSecret cho Temporal DB

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: temporal-db-secret
  namespace: ho-agentops-infra
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: vault-prod
  target:
    name: temporal-db-secret
  data:
    - secretKey: password
      remoteRef:
        key: secret/data/ho-agentops/database
        property: temporal_password
```

### 7.4 Install

```bash
kubectl apply -f infra/helm/production/temporal-external-secrets.yaml

helm upgrade --install temporal temporal/temporal \
  --namespace ho-agentops-infra \
  -f infra/helm/production/temporal-values.yaml \
  --wait --timeout 20m

# Verify
kubectl get pods -n ho-agentops-infra -l app.kubernetes.io/instance=temporal
temporal operator namespace list --address temporal-frontend.ho-agentops-infra.svc:7233
```

---

## 8. OTel Observability Stack

> 📖 Chi tiết đầy đủ: xem [`../devops/observability-stack.md`](./observability-stack.md)

### 8.1 Bootstrap Order

```text
OTel Collector → Tempo → Loki → Mimir → Grafana
```

Mỗi component cần object storage (Ceph S3) đã sẵn sàng trước khi deploy.

### 8.2 Tóm tắt cấu hình

| Component | Backend Storage | Replicas | Helm Chart |
|-----------|----------------|----------|------------|
| OTel Collector | — (stateless) | 2 | `open-telemetry/opentelemetry-collector` |
| Tempo | Ceph S3 (`agentops-tempo-prod`) | 1 (monolithic) | `grafana/tempo` |
| Loki | Ceph S3 (`agentops-loki-prod`) | 1 (monolithic) | `grafana/loki` |
| Mimir | Ceph S3 (`agentops-mimir-prod`) | 1 (monolithic) | `grafana/mimir-distributed` |
| Grafana | CNPG db `grafana` hoặc SQLite + PVC | 1 | `grafana/grafana` |

### 8.3 OTel Collector — Production Config

```yaml
# Khác biệt so với sandbox: KHÔNG dùng debug exporter
config:
  receivers:
    otlp:
      protocols:
        grpc:
          endpoint: 0.0.0.0:4317
        http:
          endpoint: 0.0.0.0:4318
  processors:
    batch:
      timeout: 5s
      send_batch_size: 1024
    memory_limiter:
      check_interval: 1s
      limit_mib: 512
      spike_limit_mib: 128
  exporters:
    otlphttp/tempo:
      endpoint: http://tempo.ho-agentops-infra.svc:3200
    otlphttp/loki:
      endpoint: http://loki.ho-agentops-infra.svc:3100/otlp
    prometheusremotewrite/mimir:
      endpoint: http://mimir.ho-agentops-infra.svc:9009/api/v1/push
  service:
    pipelines:
      traces:
        receivers: [otlp]
        processors: [memory_limiter, batch]
        exporters: [otlphttp/tempo]
      metrics:
        receivers: [otlp]
        processors: [memory_limiter, batch]
        exporters: [prometheusremotewrite/mimir]
      logs:
        receivers: [otlp]
        processors: [memory_limiter, batch]
        exporters: [otlphttp/loki]
```

### 8.4 Object Storage cho Telemetry

Mỗi component cần bucket riêng trên Ceph S3 — xem §9 bên dưới.

---

## 9. Object Store — Ceph RGW (FPT Smart Cloud)

> **KHÔNG tự bootstrap.** FPT Smart Cloud team quản lý Ceph cluster. Chúng ta chỉ consume qua S3-compatible API.

### 9.1 Client Configuration

| Parameter | Value |
|-----------|-------|
| Endpoint URL | Provided by FPT Smart Cloud (VD: `https://s3.fptcloud.com`) |
| Region | `vi-hanoi-1` (hoặc theo FPT cung cấp) |
| Addressing style | `path` (KHÔNG virtual-hosted) |
| Signature version | `s3v4` |
| Credentials | IAM user tạo qua FPT portal → lưu vào Vault |

### 9.2 Buckets cần tạo

| Bucket | Mục đích | Retention |
|--------|----------|-----------|
| `agentops-artifacts-prod` | App artifacts (uploads, exports) | 365 ngày → transition cold |
| `agentops-wal-archive-prod` | PostgreSQL WAL archive (CNPG backup) | 30 ngày |
| `agentops-tempo-prod` | Tempo traces | 14 ngày |
| `agentops-loki-prod` | Loki logs | 30 ngày |
| `agentops-mimir-prod` | Mimir metrics | 90 ngày |
| `agentops-vault-snapshots-prod` | Vault Raft snapshots | 90 ngày |

### 9.3 Bucket Policy (mỗi bucket)

- **Encryption:** SSE-S3 (server-side encryption mặc định)
- **Versioning:** Enabled
- **Lifecycle rules:**
  ```json
  {
    "Rules": [
      {
        "ID": "transition-cold",
        "Status": "Enabled",
        "Transition": {
          "Days": 90,
          "StorageClass": "COLD"
        }
      },
      {
        "ID": "expire-old",
        "Status": "Enabled",
        "Expiration": {
          "Days": 365
        }
      }
    ]
  }
  ```
- **Cross-bucket replication:** Off-AZ (nếu FPT hỗ trợ multi-AZ replication)

### 9.4 AWS CLI / boto3 Config

```ini
# ~/.aws/config (hoặc env vars trong pod)
[profile fptcloud]
endpoint_url = https://s3.fptcloud.com
s3 =
  addressing_style = path
  signature_version = s3v4
region = vi-hanoi-1
```

```bash
# Verify connectivity
aws --endpoint-url $CEPH_S3_ENDPOINT s3 ls --profile fptcloud
```

### 9.5 Credentials trong Vault

```bash
vault kv put secret/ho-agentops/ceph-s3 \
  ACCESS_KEY_ID="<from-fpt-portal>" \
  SECRET_ACCESS_KEY="<from-fpt-portal>" \
  ENDPOINT_URL="https://s3.fptcloud.com"
```

> 📖 Mapping secrets → pods: xem [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md)

---

## 10. Validation — Post-Bootstrap Checklist

Sau khi hoàn tất bootstrap, chạy các lệnh sau để verify:

```bash
# 1. CNPG cluster ready
kubectl get cluster -n ho-agentops-infra
# Expected: agentops-pg   3/3   Ready

# 2. ClusterSecretStore ready
kubectl get clustersecretstore vault-prod \
  -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}'
# Expected: True

# 3. ESO operator running
kubectl get pods -n external-secrets-system
# Expected: All pods Running

# 4. Vault sealed status
kubectl exec -n ho-agentops-infra vault-0 -- vault status
# Expected: Sealed = false

# 5. Temporal namespace list
temporal operator namespace list \
  --address temporal-frontend.ho-agentops-infra.svc:7233
# Expected: lists default namespace

# 6. Ceph S3 buckets
aws --endpoint-url $CEPH_S3_ENDPOINT s3 ls
# Expected: lists all agentops-*-prod buckets

# 7. Keycloak realm
curl -fsS "https://keycloak.agentops.fpt.ai/realms/ho-agentops" | jq .realm
# Expected: "ho-agentops"

# 8. Grafana login
curl -fsS "http://grafana.ho-agentops-infra.svc:3000/api/health"
# Expected: {"commit":"...","database":"ok","version":"..."}
```

---

## 11. Upgrade Path

### 11.1 CloudNativePG

- **Minor upgrade (16.x → 16.y):** Rolling update tự động — CNPG operator thực hiện rolling restart, primary failover tự động.
- **Major upgrade (16 → 17):** Tạo Cluster mới với `bootstrap.pg_basebackup` từ cluster cũ, verify, switch traffic.
- **Operator upgrade:** `helm upgrade cnpg-operator` — operator tự reconcile existing clusters.

```bash
helm upgrade cnpg-operator cnpg/cloudnative-pg \
  --namespace cnpg-system --reuse-values
```

### 11.2 Vault

- **Rolling Raft upgrade:** Upgrade standby nodes trước, leader cuối cùng.
- Step-down leader → upgrade → rejoin.

```bash
# 1. Upgrade standby nodes
kubectl set image statefulset/vault vault=hashicorp/vault:1.18 -n ho-agentops-infra

# 2. Vault tự rolling restart (standby trước, active cuối)
kubectl rollout status statefulset/vault -n ho-agentops-infra

# 3. Verify
kubectl exec -n ho-agentops-infra vault-0 -- vault status
```

### 11.3 Temporal

- **Schema update:** Temporal chart có `schema.update.enabled: true` — tự chạy migration job khi helm upgrade.
- **Service upgrade:** Rolling deployment, zero-downtime.

```bash
helm upgrade temporal temporal/temporal \
  --namespace ho-agentops-infra \
  -f infra/helm/production/temporal-values.yaml \
  --wait --timeout 20m
```

### 11.4 Keycloak

- **Rolling upgrade:** 2 replicas → upgrade 1 tại 1 thời điểm.
- **DB migration:** Keycloak tự chạy Liquibase migration khi startup.

```bash
helm upgrade keycloak bitnami/keycloak \
  --namespace ho-agentops-infra \
  -f infra/helm/production/keycloak-values.yaml \
  --wait --timeout 15m
```

### 11.5 ESO

```bash
helm upgrade external-secrets external-secrets/external-secrets \
  --namespace external-secrets-system --reuse-values
```

---

## 12. Anti-patterns

| ❌ KHÔNG làm | ✅ Thay vào đó |
|-------------|---------------|
| Dùng `install-all.sh` cho prod | Dùng doc này + Helm values riêng cho prod |
| Single-replica Postgres (bitnami) | CNPG 3 instances |
| Cassandra cho Temporal | PostgreSQL (CNPG) |
| MinIO standalone | FPT Smart Cloud Ceph RGW |
| OTel debug exporter | Tempo + Loki + Mimir backends |
| Hardcode passwords trong values | Vault + ESO ExternalSecrets |
| `production: false` cho Keycloak | `KEYCLOAK_PRODUCTION=true` |
| Skip unseal verification | Verify `Sealed=false` trên cả 3 nodes |
| Single replica cho stateful services | Minimum 2 replicas (Keycloak, Temporal services) |
| Expose Temporal Web UI public | Internal-only ingress + auth proxy |

---

## 13. Cross-references

| Document | Nội dung liên quan |
|----------|-------------------|
| [`secrets-architecture.md`](./secrets-architecture.md) | Vault topology, ESO patterns, rotation procedures |
| [`database-operations.md`](./database-operations.md) | CNPG operations: failover, backup, restore, monitoring |
| [`disaster-recovery.md`](./disaster-recovery.md) | DR procedures cho toàn bộ stateful components |
| [`../devops/observability-stack.md`](./observability-stack.md) | Chi tiết Tempo/Loki/Mimir/Grafana deployment |
| [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) | Mapping secrets → environment variables |
| [`production-readiness-checklist.md`](./production-readiness-checklist.md) | Checklist trước go-live |
| [`ingress-and-tls.md`](./ingress-and-tls.md) | TLS termination, cert-manager config |
| [`network-and-egress.md`](./network-and-egress.md) | Network policies, egress rules |

---

*Tài liệu này được tạo cho HO AgentOps production deployment. Mọi thay đổi infrastructure phải được review bởi Platform Lead + DBA trước khi apply.*
