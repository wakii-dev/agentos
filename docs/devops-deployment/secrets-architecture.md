# Secrets Architecture — HO AgentOps Production

> **Owner:** Security Lead  
> **Audience:** DevOps + Security  
> **Pre-requisites:** External Secrets Operator (ESO) đã cài trên cluster, HashiCorp Vault accessible  
> **Version:** 1.0  
> **Last reviewed:** 2026-05-20  
> **Next review:** 2026-08-20  
> **Companion docs:** [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md), [`production-deployment-runbook.md`](./production-deployment-runbook.md), [`workload-security.md`](./workload-security.md), [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md)

---

## 1. Mục đích

Tài liệu này mô tả kiến trúc quản lý secrets cho HO AgentOps production, bao gồm luồng dữ liệu Vault → K8s, topology, rotation procedures, emergency drill, và HA/DR.

Mục tiêu: **Zero plaintext secrets trong Git**, **rotation không downtime**, **time-to-rotate khi leak ≤ 30 phút**.

---

## 2. Architecture Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                    HashiCorp Vault (KV v2)                        │
│  kv/agentops/db │ /s3 │ /vault │ /fptchat │ /keycloak │ /registry│
└────────┬─────────────────────────────────────────────────────────┘
         │ (1) Kubernetes Auth (SA: agentops-eso)
         ▼
┌────────────────────────┐
│  ClusterSecretStore    │  (2) ESO polls mỗi refreshInterval (1h)
│  (vault-backend)       │
└────────┬───────────────┘
         ▼
┌────────────────────────┐
│  ExternalSecret CRDs   │  (3) Mapping: Vault key → K8s Secret key
│  per workload          │
└────────┬───────────────┘
         ▼
┌────────────────────────┐
│  Kubernetes Secrets    │  (4) ESO tạo/update tự động
│  (namespace:           │
│   ho-agentops)         │
└────────┬───────────────┘
         ▼
┌────────────────────────┐
│  Pods (envFrom)        │  (5) Rolling restart via Reloader
│  api / worker /        │      khi secret thay đổi
│  browser-worker        │
└────────────────────────┘
```

**Nguyên tắc:** Secret không nằm Git | Vault = single source of truth | ESO = cầu nối duy nhất | Mỗi workload có ExternalSecret riêng (least-privilege) | Refresh 1h | Reloader đảm bảo pod pickup.

---

## 3. Vault Topology

### 3.1 Mount paths (KV v2)

| Vault Path | Keys | Mô tả |
|---|---|---|
| `kv/agentops/db` | `username`, `password`, `url` | PostgreSQL credentials |
| `kv/agentops/s3` | `access_key`, `secret_key` | Ceph/S3 credentials |
| `kv/agentops/vault` | `transit_key` | Session vault encryption key |
| `kv/agentops/fptchat` | `bot_token` | FPT Chat bot token |
| `kv/agentops/browser-worker` | `internal_token` | Browser worker → API internal callback auth token |
| `kv/agentops/keycloak` | `client_secret` | Keycloak admin client |
| `kv/agentops/registry` | `docker_config_json` | Image pull credential |

**KV v2 config:** `max_versions=5`, `delete_version_after=90d`, `cas_required=true`.

### 3.2 Namespace

Root namespace (không Vault Enterprise namespace). Single tenant, phân tách qua policy path restriction.

### 3.3 Policies

```hcl
# agentops-read-prod — cho ESO
path "kv/data/agentops/*"     { capabilities = ["read"] }
path "kv/metadata/agentops/*" { capabilities = ["read", "list"] }

# agentops-rotate-admin — cho rotation scripts/admin
path "kv/data/agentops/*"     { capabilities = ["create", "update", "read"] }
path "kv/metadata/agentops/*" { capabilities = ["read", "list"] }
path "kv/delete/agentops/*"   { capabilities = ["update"] }
```

### 3.4 Kubernetes Auth

| Config | Value |
|---|---|
| Role | `agentops-eso` |
| Bound SA | `agentops-eso` @ `ho-agentops` |
| Policies | `agentops-read-prod` |
| TTL / Max TTL | `1h` / `24h` |

```bash
vault write auth/kubernetes/role/agentops-eso \
  bound_service_account_names=agentops-eso \
  bound_service_account_namespaces=ho-agentops \
  policies=agentops-read-prod ttl=1h max_ttl=24h
```

---

## 4. ExternalSecret CRD Examples

### 4.1 API Secrets

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: agentops-api-secrets
  namespace: ho-agentops
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: ClusterSecretStore
  target:
    name: agentops-api-secrets
    creationPolicy: Owner
    template:
      engineVersion: v2
      data:
        AGENTOPS_DB_URL: "postgresql://{{ .username }}:{{ .password }}@cnpg-rw.ho-agentops-infra.svc.cluster.local:5432/agentops"
        AGENTOPS_S3_ACCESS_KEY: "{{ .s3_access_key }}"
        AGENTOPS_S3_SECRET_KEY: "{{ .s3_secret_key }}"
        AGENTOPS_VAULT_KEY: "{{ .transit_key }}"
        AGENTOPS_FPTCHAT_BOT_TOKEN: "{{ .fptchat_bot_token }}"
        BROWSER_WORKER_INTERNAL_TOKEN: "{{ .browser_worker_token }}"
  data:
    - secretKey: username
      remoteRef: { key: kv/agentops/db, property: username }
    - secretKey: password
      remoteRef: { key: kv/agentops/db, property: password }
    - secretKey: s3_access_key
      remoteRef: { key: kv/agentops/s3, property: access_key }
    - secretKey: s3_secret_key
      remoteRef: { key: kv/agentops/s3, property: secret_key }
    - secretKey: transit_key
      remoteRef: { key: kv/agentops/vault, property: transit_key }
    - secretKey: fptchat_bot_token
      remoteRef: { key: kv/agentops/fptchat, property: bot_token }
    - secretKey: browser_worker_token
      remoteRef: { key: kv/agentops/browser-worker, property: internal_token }
```

### 4.2 Worker Secrets

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: agentops-worker-secrets
  namespace: ho-agentops
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: ClusterSecretStore
  target:
    name: agentops-worker-secrets
    creationPolicy: Owner
    template:
      engineVersion: v2
      data:
        AGENTOPS_DB_URL: "postgresql://{{ .username }}:{{ .password }}@cnpg-rw.ho-agentops-infra.svc.cluster.local:5432/agentops"
        AGENTOPS_S3_ACCESS_KEY: "{{ .s3_access_key }}"
        AGENTOPS_S3_SECRET_KEY: "{{ .s3_secret_key }}"
        AGENTOPS_VAULT_KEY: "{{ .transit_key }}"
        BROWSER_WORKER_INTERNAL_TOKEN: "{{ .browser_worker_token }}"
  data:
    - secretKey: username
      remoteRef: { key: kv/agentops/db, property: username }
    - secretKey: password
      remoteRef: { key: kv/agentops/db, property: password }
    - secretKey: s3_access_key
      remoteRef: { key: kv/agentops/s3, property: access_key }
    - secretKey: s3_secret_key
      remoteRef: { key: kv/agentops/s3, property: secret_key }
    - secretKey: transit_key
      remoteRef: { key: kv/agentops/vault, property: transit_key }
    - secretKey: browser_worker_token
      remoteRef: { key: kv/agentops/browser-worker, property: internal_token }
```

### 4.3 Browser Worker Secrets

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: agentops-browser-worker-secrets
  namespace: ho-agentops
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: ClusterSecretStore
  target:
    name: agentops-browser-worker-secrets
    creationPolicy: Owner
    template:
      engineVersion: v2
      data:
        AGENTOPS_S3_ACCESS_KEY: "{{ .s3_access_key }}"
        AGENTOPS_S3_SECRET_KEY: "{{ .s3_secret_key }}"
  data:
    - secretKey: s3_access_key
      remoteRef: { key: kv/agentops/s3, property: access_key }
    - secretKey: s3_secret_key
      remoteRef: { key: kv/agentops/s3, property: secret_key }
```

> **Note:** Browser worker hiện chạy in-process cùng worker. Khi tách process, ExternalSecret này deploy riêng.

---

## 5. ClusterSecretStore Configuration

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ClusterSecretStore
metadata:
  name: vault-backend
spec:
  provider:
    vault:
      server: "http://vault.vault.svc.cluster.local:8200"
      path: "kv"
      version: "v2"
      auth:
        kubernetes:
          mountPath: "kubernetes"
          role: "agentops-eso"
          serviceAccountRef:
            name: "agentops-eso"
            namespace: "ho-agentops"
```

**Không cần TLS/CA:** Vault endpoint HTTP nội bộ (D10 — Cloudflare Flexible, TLS terminate tại CF, origin HTTP). Nếu tương lai chuyển mTLS nội bộ, thêm `caProvider`.

ServiceAccount:

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: agentops-eso
  namespace: ho-agentops
```

---

## 6. Secret Types & Lifecycle

| Secret | Vault Path | Rotation | Owner | Ghi chú |
|---|---|---|---|---|
| DB credentials | `kv/agentops/db` | 90 ngày | DBA + Security | `ALTER ROLE` → Vault → ESO |
| S3 keys (Ceph) | `kv/agentops/s3` | 90 ngày | Storage + Security | Tạo key mới → revoke cũ sau 24h grace |
| Vault transit key | `kv/agentops/vault` | 180 ngày | Security | **Cần re-encrypt** sessions active |
| FPT Chat bot token | `kv/agentops/fptchat` | 180 ngày | Product + Security | Coordinate với FPT Chat vendor |
| Keycloak client secret | `kv/agentops/keycloak` | 90 ngày | IAM | Regenerate trong Keycloak Admin |
| Image pull-secret | `kv/agentops/registry` | 365 ngày | Release | Docker registry cred |
| ESO Vault token | (auto — K8s auth) | Sliding TTL 30d | ESO auto-renew | Không cần manual rotation |

---

## 7. Rotation Procedures

Mỗi procedure tuân theo flow: **Pre-check → Rotate tại source → Update Vault → Force ESO sync → Rolling restart → Verify → Audit**.

### 7.1 DB Password

```bash
# 1. Pre-check
vault kv get -mount=kv agentops/db
kubectl -n ho-agentops get pods -l app.kubernetes.io/name=agentops-api

# 2. Rotate tại PostgreSQL
NEW_PASS=$(openssl rand -base64 32 | tr -d '=/+' | head -c 40)
psql -h cnpg-rw.ho-agentops-infra.svc.cluster.local -U postgres \
  -c "ALTER ROLE agentops WITH PASSWORD '${NEW_PASS}';"

# 3. Update Vault
vault kv put -mount=kv agentops/db \
  username=agentops password="${NEW_PASS}" \
  url="postgresql://agentops:${NEW_PASS}@cnpg-rw.ho-agentops-infra.svc.cluster.local:5432/agentops"

# 4. Force ESO sync
kubectl -n ho-agentops annotate externalsecret agentops-api-secrets force-sync=$(date +%s) --overwrite
kubectl -n ho-agentops annotate externalsecret agentops-worker-secrets force-sync=$(date +%s) --overwrite

# 5. Rolling restart (Reloader tự trigger; manual nếu cần)
kubectl -n ho-agentops rollout restart deployment/agentops-api
kubectl -n ho-agentops rollout restart deployment/agentops-worker
kubectl -n ho-agentops rollout status deployment/agentops-api --timeout=5m
kubectl -n ho-agentops rollout status deployment/agentops-worker --timeout=5m

# 6. Verify
kubectl -n ho-agentops exec deploy/agentops-api -- python -c \
  "from config import settings; import sqlalchemy; sqlalchemy.create_engine(settings.db_url).connect().close(); print('OK')"
```

### 7.2 S3 Keys (Ceph)

```bash
# 1. Tạo key mới tại Ceph RGW
radosgw-admin key create --uid=agentops --key-type=s3 --gen-access-key --gen-secret

# 2. Update Vault
vault kv put -mount=kv agentops/s3 access_key="${NEW_AK}" secret_key="${NEW_SK}"

# 3. Force sync + restart (same pattern as §7.1 step 4-5)

# 4. Verify S3 operations
kubectl -n ho-agentops exec deploy/agentops-api -- python -c \
  "import boto3,os; s3=boto3.client('s3',endpoint_url=os.environ['AGENTOPS_S3_ENDPOINT'],\
  aws_access_key_id=os.environ['AGENTOPS_S3_ACCESS_KEY'],\
  aws_secret_access_key=os.environ['AGENTOPS_S3_SECRET_KEY']);\
  s3.put_object(Bucket=os.environ['AGENTOPS_S3_BUCKET'],Key='_rot_test',Body=b'ok');print('OK')"

# 5. Revoke key cũ sau 24h grace
radosgw-admin key rm --uid=agentops --key-type=s3 --access-key="${OLD_AK}"
```

### 7.3 Vault Transit Key

> ⚠️ Rotate key = sessions encrypted bằng key cũ cần re-encrypt.

```bash
# 1. Generate new key
NEW_KEY=$(openssl rand -base64 32)
OLD_KEY=$(vault kv get -mount=kv -field=transit_key agentops/vault)

# 2. Update Vault (giữ old key tạm cho re-encrypt)
vault kv put -mount=kv agentops/vault \
  transit_key="${NEW_KEY}" old_transit_key="${OLD_KEY}" \
  rotation_started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# 3. Force sync + restart

# 4. Re-encrypt active sessions
kubectl -n ho-agentops create job session-reencrypt-$(date +%s) \
  --from=cronjob/session-reencrypt

# 5. Cleanup old key sau khi re-encrypt xong
vault kv put -mount=kv agentops/vault transit_key="${NEW_KEY}"
```

---

## 8. Emergency Rotation Drill

**Scenario:** Secret leak detected. **Target: ≤ 30 phút.**

| Phút | Action | Owner |
|---|---|---|
| 0-2 | Xác định scope (secret nào, blast radius) | Security Lead |
| 2-5 | **Revoke tại source** (ALTER ROLE/key rm/regenerate) | DBA/Storage/IAM |
| 5-10 | Generate + write secret mới vào Vault | Security |
| 10-12 | Cycle ESO Vault token (nếu token bị leak) | Security |
| 12-15 | Force ESO re-sync tất cả ExternalSecrets | DevOps |
| 15-20 | Rolling restart tất cả workloads | DevOps |
| 20-25 | Smoke test + healthcheck | SRE |
| 25-30 | Audit log + notify stakeholders | Security |

```bash
# Force sync ALL ExternalSecrets
for es in $(kubectl -n ho-agentops get externalsecret -o name); do
  kubectl -n ho-agentops annotate "$es" force-sync=$(date +%s) --overwrite
done

# Restart all
kubectl -n ho-agentops rollout restart deployment/agentops-api
kubectl -n ho-agentops rollout restart deployment/agentops-worker
kubectl -n ho-agentops rollout restart deployment/agentops-ui

# Verify
scripts/deploy/smoke-prod.sh
```

**Drill schedule:** Quarterly. Acceptance: hoàn thành ≤ 30 phút, zero downtime (PDB min 1 pod available).

---

## 9. Vault HA & DR

### 9.1 Vấn đề

Vault mất = mọi secret không access → pod mới không start, rotation không thể. **Single point of failure.**

### 9.2 HA Config

| Component | Config |
|---|---|
| Storage | Raft (Integrated Storage), 3 nodes |
| Quorum | 2/3 — chịu 1 node fail |
| Auto-unseal | Transit auto-unseal |
| Anti-affinity | `preferredDuringScheduling` (spread across nodes, cùng AZ) |

### 9.3 Single-AZ Risk (D9)

Vault 3 nodes cùng AZ. AZ outage → Vault unavailable.

**Mitigation:**

| # | Biện pháp |
|---|---|
| 1 | Raft snapshot daily → Ceph bucket `vault-snapshots` |
| 2 | Cross-bucket replication sang `vault-snapshots-dr` |
| 3 | Snapshot retention 30 ngày, encrypted at rest |
| 4 | Restore drill quarterly |
| 5 | Pods đang chạy vẫn có secret trong memory (chỉ pod mới bị ảnh hưởng) |

```bash
# Backup
vault operator raft snapshot save /tmp/vault-snap-$(date +%Y%m%d).snap
aws --endpoint-url "${CEPH_S3_ENDPOINT}" s3 cp /tmp/vault-snap-*.snap s3://vault-snapshots/

# Restore
vault operator raft snapshot restore /tmp/vault-snap-YYYYMMDD.snap
vault kv list kv/agentops/  # verify
```

### 9.4 Alerts

| Metric | Threshold | Action |
|---|---|---|
| `vault_core_unsealed` | = 0 | PagerDuty P1 |
| `vault_raft_peers` | < 3 | Alert — quorum at risk |
| Snapshot age | > 25h | Alert — backup failed |
| ESO sync failures | > 3 consecutive | Alert — secrets stale |

---

## 10. ConfigMap vs Secret

| Loại dữ liệu | Đi vào | Ví dụ |
|---|---|---|
| Host / endpoint URL | **ConfigMap** | `AGENTOPS_TEMPORAL_HOST`, `AGENTOPS_S3_ENDPOINT`, `AGENTOPS_KEYCLOAK_ISSUER` |
| Audience / realm / bucket name | **ConfigMap** | `AGENTOPS_KEYCLOAK_AUDIENCE`, `AGENTOPS_S3_BUCKET` |
| Feature flags / tuning | **ConfigMap** | `AGENTOPS_DEV_AUTH`, `AGENTOPS_FPTCHAT_ENABLED`, `AGENTOPS_FPTCHAT_RATE_LIMIT_RPM` |
| Password / credential | **Secret** (ESO) | `AGENTOPS_DB_URL`, `AGENTOPS_S3_SECRET_KEY` |
| API key / token | **Secret** (ESO) | `AGENTOPS_FPTCHAT_BOT_TOKEN`, `AGENTOPS_VAULT_KEY` |
| Access key | **Secret** (ESO) | `AGENTOPS_S3_ACCESS_KEY` |
| Image pull credential | **Secret** (ESO) | `imagePullSecrets` |

> **Quy tắc:** Nếu leak giá trị gây unauthorized access → Secret. Nếu chỉ addressing/config → ConfigMap.

---

## 11. Anti-patterns

### ❌ AP-1: Hardcode secret trong values.yaml

`infra/helm/agentops-api/values.yaml` có block `secrets:` với dev defaults. Production: ExternalSecret override hoàn toàn. KHÔNG commit secret thật vào values.yaml.

### ❌ AP-2: Tmpfile env vars trong deploy script

🚧 **TECH DEBT:** `scripts/deploy/deploy-prod.sh` dùng pattern `make_secret_values` viết secrets ra tmpfile rồi pass `-f` cho helm. Vấn đề:
- Secret trên filesystem dù tạm thời.
- Visible trong `/proc/PID/environ`.
- Nếu process bị kill trước trap cleanup → file tồn tại.

**Migration:** Khi ESO triển khai, xóa `make_secret_values`, `SECRET_TMP_DIR`, và secret env vars khỏi deploy script + CI/CD pipeline.

### ❌ AP-3: Echo/log secret values

- KHÔNG echo/printf/cat secret trong scripts.
- KHÔNG log env vars chứa secret khi app startup.
- CI/CD phải mask biến có suffix `_KEY`, `_TOKEN`, `_PASSWORD`, `_SECRET`.

### ❌ AP-4: Manual `kubectl create secret`

Mọi secret namespace `ho-agentops` phải qua ESO. Manual secret = không audit trail, không auto-rotate, drift với Vault.

### ❌ AP-5: Shared secret across environments

Dev/staging/production PHẢI dùng secret khác nhau. Không copy cross-environment.

---

## 12. Cross-references

| Document | Liên quan |
|---|---|
| [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) | Full env var list, validation commands, failure modes |
| [`production-deployment-runbook.md`](./production-deployment-runbook.md) | G3 secrets gate |
| [`workload-security.md`](./workload-security.md) | Pod security, NetworkPolicy, RBAC |
| [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) | Bootstrap Vault, Ceph, PostgreSQL |
| [`../devops/cicd-pipeline.md`](./cicd-pipeline.md) | CI/CD secret injection (migrate → ESO) |
| [`../devops/observability-standard.md`](./observability-standard.md) | Vault health + ESO sync metrics |

---

*Document generated: 2026-05-20. Maintained by Security Lead. Review quarterly hoặc khi thay đổi secrets infrastructure.*
