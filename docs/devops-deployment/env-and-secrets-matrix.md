# Env & Secrets Matrix — HO AgentOps Production

> **Owner:** Security Lead + DevOps Lead (joint)
> **Audience:** DevOps engineers, security reviewers, SRE on-call cần lookup biến env/secret
> **Pre-requisites:** [Deployment hub](./README.md), [Secrets architecture](./secrets-architecture.md) (sẽ tồn tại sau P3)
> **Version:** 2.0
> **Last reviewed:** 2026-05-20
> **Next review:** 2026-08-20
> **Companion docs:** [`secrets-architecture.md`](./secrets-architecture.md), [`production-deployment-runbook.md`](./production-deployment-runbook.md), [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md)

---

## Mục đích

Tài liệu này là **single source of truth** cho mọi biến môi trường + secret mà HO AgentOps cần ở production. Mỗi dòng có:

- **Tên biến** chính xác (theo grep code).
- **Component** dùng biến.
- **Bắt buộc prod?** — Yes/No.
- **Source of truth** — ConfigMap, Kubernetes Secret (qua ExternalSecret/ESO), build-arg, deploy script env.
- **KMS-backed?** — value sống ở Vault/managed KMS hay plaintext trong cluster?
- **Sample redacted** — ví dụ giá trị (PII/secret thay bằng `***`).
- **Rotation cadence** — bao lâu xoay 1 lần.
- **Owner** — team chịu trách nhiệm cấp/xoay.
- **Validate command** — cách verify giá trị có giá trị + đúng format.
- **Failure mode khi missing/sai** — gì xảy ra ở runtime, log/metric quan sát.

> **Quy ước**: Không paste secret thật vào file này. Bất kỳ commit nào để lộ secret = rotate ngay + audit.

## Nguồn phát hiện

Tất cả biến trong file này được crawl từ:

- [`services/api/config.py`](../../services/api/config.py) — `Settings(BaseSettings)` + `_Fallback` lớp.
- [`services/runtime/worker.py`](../../services/runtime/worker.py), [`services/runtime/browser_worker.py`](../../services/runtime/browser_worker.py).
- [`infra/helm/agentops-api/values.yaml`](../../infra/helm/agentops-api/values.yaml) (env + secrets blocks).
- [`infra/helm/agentops-worker/values.yaml`](../../infra/helm/agentops-worker/values.yaml).
- [`infra/helm/agentops-ui/values.yaml`](../../infra/helm/agentops-ui/values.yaml).
- [`infra/docker-compose.dev.yml`](../../infra/docker-compose.dev.yml) (cho biến chỉ tồn tại ở dev).
- [`scripts/deploy/preflight.sh`](../../scripts/deploy/preflight.sh), [`scripts/deploy/render-helm.sh`](../../scripts/deploy/render-helm.sh), [`scripts/deploy/deploy-prod.sh`](../../scripts/deploy/deploy-prod.sh), [`scripts/deploy/smoke-prod.sh`](../../scripts/deploy/smoke-prod.sh).
- [`.gitlab-ci.yml`](../../.gitlab-ci.yml), [`.github/workflows/nightly-portal.yml`](../../.github/workflows/nightly-portal.yml).

Khi code thêm/đổi biến, doc này phải update **cùng commit**. CI doc-lint job (target state — job chưa tồn tại trong `.gitlab-ci.yml`; xem [`devops/cicd-pipeline.md`](./cicd-pipeline.md) §1.1 và §4.3 sau P5) sẽ flag drift.

## Phân loại biến

- **R (runtime)** — đọc bởi process app/worker chạy production.
- **B (build)** — chỉ ảnh hưởng image build; không đọc tại runtime.
- **D (deploy)** — chỉ dùng bởi deploy/CI scripts; không vào pod env.
- **T (test)** — chỉ dùng cho test/CI nightly; không vào prod runtime.

Mỗi dòng đánh dấu một class.

## Matrix — biến runtime (R) — Application

| Biến | Component | Bắt buộc prod | Source | KMS-backed | Sample redacted | Rotation | Owner | Validate | Failure mode |
|---|---|:-:|---|:-:|---|---|---|---|---|
| `AGENTOPS_DEV_AUTH` | API, worker | Y | ConfigMap | N | `"0"` | n/a | Security | `kubectl get cm agentops-api-config -o jsonpath='{.data.AGENTOPS_DEV_AUTH}'` → `0` | Nếu `1` ở prod, API skip Keycloak verify, mở quyền dev → block ngay. |
| `AGENTOPS_DB_URL` | API, worker | Y | **K8s Secret** ← ExternalSecret ← Vault `kv/agentops/db` | Y | `postgresql://agentops:***@cnpg-rw.ho-agentops-infra.svc.cluster.local:5432/agentops` | 90 ngày (cùng password rotation Postgres) | DBA + Security | `psql "$AGENTOPS_DB_URL" -c 'select 1'` từ pod | API/worker crash on startup khi connect fail; readinessProbe fail → rollout block. |
| `AGENTOPS_TEMPORAL_HOST` | API, worker | Y | ConfigMap | N | `temporal-frontend.ho-agentops-infra.svc.cluster.local:7233` | n/a | Platform | `nc -vz $host $port` từ pod | Worker không nhận task; API không start workflow → smoke G7 fail. |
| `AGENTOPS_TEMPORAL_NAMESPACE` | Worker | Recommend | ConfigMap | N | `default` | n/a | Platform | `temporal operator namespace describe --namespace $ns` | Nếu sai, worker poll empty queue; metric `temporal_long_request_failures_total` tăng. |
| `AGENTOPS_REQUIRE_TEMPORAL` | API | **Y (prod)** | ConfigMap (per-env overlay) | N | `"true"` | n/a | Platform | `kubectl exec deploy/agentops-api -- printenv AGENTOPS_REQUIRE_TEMPORAL` → `true` | Khi unset/false ở prod: nếu Temporal client None, API **âm thầm** chạy workflow bằng in-process executor (không durable + governance-gate divergence). Phải `true` để fail-loud **503** thay vì degrade. Đã set sẵn trong cả 9 overlay (gating !69 thêm flag, !70 set true). |
| `AGENTOPS_DB_POOL_ENABLED` / `_MAX_SIZE` / `_TIMEOUT_S` | API, worker | Recommend | ConfigMap | N | `"true"` / `"10"` / `"10.0"` | n/a | Platform/DBA | `kubectl get cm agentops-api-config -o jsonpath='{.data.AGENTOPS_DB_POOL_MAX_SIZE}'` | Tunable psycopg connection pool. Defaults = code defaults (bật / 10 / 10.0s). Tăng `MAX_SIZE` thận trọng vs Postgres `max_connections`. Đã wire vào api+worker configmap (gating !70). |
| `AGENTOPS_KEYCLOAK_ISSUER` | API, worker | Y | ConfigMap | N | `https://sso.example.fpt.com.vn/realms/ho-agentops` | n/a | IAM | `curl -fsS "$AGENTOPS_KEYCLOAK_ISSUER/.well-known/openid-configuration"` | API trả 401 cho mọi request có Bearer; smoke login fail. |
| `AGENTOPS_KEYCLOAK_JWKS_URL` | API, worker | Y | ConfigMap | N | `https://sso.example.fpt.com.vn/realms/ho-agentops/protocol/openid-connect/certs` | n/a | IAM | `curl -fsS "$AGENTOPS_KEYCLOAK_JWKS_URL" | jq .keys` | JWT verify thất bại; mọi request authenticated → 401. |
| `AGENTOPS_KEYCLOAK_AUDIENCE` | API | Y | ConfigMap | N | `agentops-api` | n/a | IAM | Decode token, kiểm `aud` claim | Token hợp lệ chữ ký nhưng audience sai → 401. |
| `AGENTOPS_KEYCLOAK_INTERNAL_URL` | API | Recommend (nếu issuer public không reachable từ pod) | ConfigMap | N | `http://keycloak.ho-agentops-infra.svc.cluster.local/realms/ho-agentops` | n/a | IAM/Platform | `kubectl run probe --rm -i --image=curlimages/curl -- curl -fsS $URL` | API ROPC login (`/api/auth/login`) timeout → smoke G7 fail. |
| `AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET` | API | Y nếu bật feature Admin Users (`/admin/users`) | **K8s Secret** ← ExternalSecret ← Vault `kv/agentops/keycloak` | Y | `********` | 90 ngày (cùng Keycloak client secret) | IAM + Security | `kubectl exec deploy/agentops-api -- python -c 'import os; t=os.environ.get("AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET",""); print(f"len={len(t)}")'` → `len>0` | Secret của confidential client `agentops-admin` (service account gọi Keycloak Admin REST API). Phải KHỚP secret đã set trên client trong Keycloak (qua `provision-keycloak.sh` env `KC_AGENTOPS_ADMIN_SECRET`); service account đó phải có realm-management roles `view-users`/`manage-users`/`query-users`. Nếu missing/sai/thiếu role → API mint admin token fail → trang **`/admin/users` trả 503** (fail-safe, không 500), secret không bao giờ log. |
| `AGENTOPS_S3_ENDPOINT` | API, worker, browser-worker | Y | ConfigMap | N | `https://s3.fpt-smartcloud.example/` | n/a | Storage | `aws --endpoint-url $URL s3 ls` (từ pod hoặc host bastion) | Upload/artifact download fail; presigned URL trả 404. |
| `AGENTOPS_S3_EXTERNAL_URL` | API | Y | ConfigMap | N | `https://s3.agentops.fpt.com.vn` | n/a | Storage/Network | `curl -fsSI "$AGENTOPS_S3_EXTERNAL_URL"` từ ngoài cluster | Browser-direct download (presigned) fail vì host không reachable từ trình duyệt. |
| `AGENTOPS_S3_BUCKET` | API, worker, browser-worker | Y | ConfigMap | N | `agentops-artifacts-prod` | n/a | Storage | `aws --endpoint-url $EP s3 ls "s3://$BUCKET"` | Upload fail; tất cả artifact run trả lỗi. |
| `AGENTOPS_S3_ACCESS_KEY` | API, worker, browser-worker | Y | **K8s Secret** ← ExternalSecret ← Vault `kv/agentops/s3` | Y | `AKIA****` | 90 ngày | Storage + Security | Upload/get smoke artifact | Tất cả thao tác S3 trả 403; healthcheck S3 fail. |
| `AGENTOPS_S3_SECRET_KEY` | API, worker, browser-worker | Y | **K8s Secret** ← ESO ← Vault | Y | `********` | 90 ngày (cùng access key) | Storage + Security | Cùng smoke trên | Cùng failure trên. |
| `AGENTOPS_DATA_DIR` | API | Y (nhưng phải là **emptyDir** hoặc PVC, không phải shared) | ConfigMap + Volume mount | N | `/var/lib/agentops` | n/a | Platform | `kubectl exec deploy/agentops-api -- ls $AGENTOPS_DATA_DIR` | Upload tạm thời mất khi pod restart nếu không có PVC; **TECH DEBT**: hiện tại upload đi qua DATA_DIR rồi mới register S3 — pod restart giữa upload + register làm lost upload. |
| `AGENTOPS_VAULT_KEY` | API (session vault) | Y nếu bật session capture (browser worker `real`) | **K8s Secret** ← ESO ← Vault `transit` key | Y | `gAAAAAB***` | 180 ngày | Security | `kubectl exec deploy/agentops-api -- python -c 'import os; print(bool(os.environ.get("AGENTOPS_VAULT_KEY")))'` | Code rơi vào fallback "self-generated" key — session capture mất khi pod restart; **không bao giờ chấp nhận ở prod**. |
| `AGENTOPS_BROWSER_MODE` | Browser worker | Y | ConfigMap | N | `real` | n/a | DevOps + Product | `kubectl logs deploy/agentops-worker | grep -i "browser_mode"` | `mock` ở prod = không fetch portal thật; live workflow fail im lặng (mock evidence). |
| `AGENTOPS_BROWSER_WORKER_URL` | Worker | **N — DEAD CONFIG** | (chart vẫn set, nhưng code không dùng) | N | `http://agentops-worker-browser:8001` | n/a | n/a | `grep -r AGENTOPS_BROWSER_WORKER_URL services/runtime/` → **không có reference runtime** | Không impact (browser worker chạy in-process). **TECH DEBT**: chart phải dọn khi code tách process; hiện tại reference có thể gây hiểu nhầm là service tồn tại. Xem [observability-standard.md](./observability-standard.md) §"Browser worker arch — current vs future". |
| `BROWSER_WORKER_INTERNAL_TOKEN` | API + Browser worker | **Y** | **K8s Secret** ← ExternalSecret ← Vault `kv/agentops/browser-worker` | Y | `bw-tok-***` | 90 ngày | Security | `kubectl exec deploy/agentops-api -- python -c 'import os; t=os.environ.get("BROWSER_WORKER_INTERNAL_TOKEN",""); print(f"len={len(t)}")'` → `len≥32` | Nếu missing/empty: API `_verify_internal_token()` luôn reject → browser worker `/progress` và `/finish` callbacks trả 401 → invocation status không reconcile, `agent_invocations` row stuck `running` vĩnh viễn. **P0 production blocker.** |
| `AGENTOPS_API_BASE` | Browser worker (in-process) | **Y** | ConfigMap | N | `http://agentops-api.ho-agentops.svc.cluster.local:8000` | n/a | Platform | `kubectl exec deploy/agentops-worker -- printenv AGENTOPS_API_BASE` | Nếu missing, browser worker dùng fallback `http://localhost:8000` — trong K8s pod riêng sẽ fail; trong in-process mode hiện tại có thể hoạt động nhưng không đáng tin cậy khi pod API và worker tách nhau. **Phải set explicit.** |
| `AGENTOPS_FPTCHAT_ENABLED` | API | Y nếu bật FPT Chat escalation | ConfigMap | N | `"true"` | n/a | Product/Platform | `kubectl exec deploy/agentops-api -- printenv AGENTOPS_FPTCHAT_ENABLED` | Khi `false`, escalation không gửi notification — có thể chấp nhận tùy gate. |
| `AGENTOPS_FPTCHAT_BASE_URL` | API | Y nếu enabled | ConfigMap | N | `https://api-chat.fpt.com/bot-external-api/ext-bot` | n/a | Platform | `curl -fsSI "$AGENTOPS_FPTCHAT_BASE_URL/health"` | Chat client fail; metric `agentops_fptchat_request_total{status="error"}` tăng. |
| `AGENTOPS_FPTCHAT_BOT_TOKEN` | API | Y nếu enabled | **K8s Secret** ← ESO ← Vault `kv/agentops/fptchat` | Y | `eyJhbGc***` | 180 ngày (do FPT Chat team cấp) | Product/Security | Send-test message tới group | 401/403 từ FPT Chat; escalation không gửi → MTTR tăng. |
| `AGENTOPS_FPTCHAT_ESCALATION_GROUP` | API | Y nếu enabled | ConfigMap | N | `6905f2d34b47b091a38b5b6b` | n/a (group ID cố định) | Product | Send-test | Escalation đi sai group hoặc fail. |
| `AGENTOPS_FPTCHAT_ESCALATION_EMAIL` | API | Y nếu enabled | ConfigMap | N | `oncall.ho.agentops@fpt.com` | n/a | Product | n/a | Email backup escalation không tới. |
| `AGENTOPS_FPTCHAT_RATE_LIMIT_RPM` | API | Recommend | ConfigMap | N | `"150"` | n/a | Platform | `grep` env trong pod | Quá rate limit → request tới FPT Chat bị 429. |
| `AGENTOPS_FPTCHAT_TIMEOUT_S` | API | Recommend | ConfigMap | N | `"10"` | n/a | Platform | env | Timeout dài làm latency request API tăng. |
| `AGENTOPS_FPTCHAT_MAX_RETRIES` | API | Recommend | ConfigMap | N | `"3"` | n/a | Platform | env | Quá retries gây amplification. |
| `AGENTOPS_DEV_JWT_SECRET` | API | **N — KHÔNG SET ở prod** | unset | n/a | unset | n/a | Security | `kubectl exec deploy/agentops-api -- printenv AGENTOPS_DEV_JWT_SECRET` → empty | Nếu set ở prod, khi `AGENTOPS_DEV_AUTH=1` (sai cấu hình) sẽ tạo JWT giả mạo. **Block ngay** ở G3 preflight. |

## Matrix — biến runtime (R) — Telemetry

| Biến | Component | Bắt buộc prod | Source | KMS-backed | Sample redacted | Rotation | Owner | Validate | Failure mode |
|---|---|:-:|---|:-:|---|---|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | API, worker, browser-worker | Y | ConfigMap | N | `http://otel-collector.ho-agentops-infra.svc.cluster.local:4317` | n/a | SRE | `nc -vz` từ pod | Trace/metric/log không export — Grafana dashboard trống; alert blind. |
| `OTEL_SERVICE_NAME` | tất cả services | Y | ConfigMap | N | `ho-agentops-api` (per-service: `ho-agentops-worker`, `ho-agentops-browser-worker`, `ho-agentops-ui`) | n/a | SRE | Query Tempo by service.name | Trace gộp lẫn lộn giữa services; SLO không phân biệt được. |
| `OTEL_RESOURCE_ATTRIBUTES` | tất cả services | Recommend | ConfigMap | N | `service.namespace=ho-agentops,service.version=$IMAGE_TAG,deployment.environment=prod` | per-deploy | SRE | Trace có resource attribute đúng | Khó filter trên dashboard. |

## Matrix — biến build (B) — Image build

| Biến | Component | Khi nào dùng | Sample | Owner | Failure mode |
|---|---|---|---|---|---|
| `VITE_AGENTOPS_UI_NEXT` | UI build | Build-time chỉ. Hiện tại Dockerfile UI hard-code `true`. **TECH DEBT**: cần đổi thành build-arg để có thể chuyển dev/prod nếu rollback feature. | `true` | Frontend Lead | Nếu sai, UI render UI cũ; users không thấy MA-2/MA-5 components. |
| `VITE_API_BASE` | UI build | Build-time. Default `/api`. | `/api` | Frontend Lead | UI gọi sai host API → CORS hoặc 404. |
| `IMAGE_TAG` | CI image build | CI only. Format `<semver>-<git-sha>` (xem [release-and-versioning.md](./release-and-versioning.md)). | `1.4.0-a1b2c3d` | Release | Nếu thiếu, image push lên registry với tag rỗng → fail. |
| `IMAGE_DIGEST` | CI image build/promotion | CI only. Format `sha256:...`. | `sha256:abc…` | Release | Promotion gate fail nếu tag != digest đã scan. |

## Matrix — biến deploy (D) — Scripts/CI

| Biến | Khi nào dùng | Sample | Owner | Validate | Failure mode |
|---|---|---|---|---|---|
| `KUBE_CONTEXT` | preflight, deploy, rollback | `prod-fpt-smartcloud` | DevOps | `kubectl config get-contexts` | Sai context → deploy nhầm cluster. |
| `APP_NAMESPACE` | tất cả deploy scripts | `ho-agentops` | DevOps | `kubectl get ns` | Namespace sai → resource tạo nhầm chỗ. |
| `INFRA_NAMESPACE` | preflight, smoke | `ho-agentops-infra` | Platform | `kubectl get ns` | Probe middleware fail. |
| `PROD_HOST` | preflight, render, smoke | `agentops.fpt.com.vn` | Network | `dig +short` | Smoke ingress fail. |
| `INGRESS_CLASS` | render-helm | `nginx` | Network | `kubectl get ingressclass` | Ingress controller pick up sai. |
| `API_IMAGE`, `UI_IMAGE`, `WORKER_IMAGE`, `BROWSER_WORKER_IMAGE` | preflight, render, deploy | `registry.example.fpt.com.vn/agentops/api@sha256:abc…` (placeholder, DevOps team thay) | Release | preflight reject `:dev`/`:latest`/`:main` | Image immutable mismatch → rollback ID không cố định. |
| `API_REPLICAS`, `UI_REPLICAS`, `WORKER_REPLICAS`, `BROWSER_WORKER_REPLICAS` | render | `2` (API/UI/worker), `1` (browser hiện tại; **TECH DEBT** capacity-and-sizing.md). | DevOps | `kubectl get deploy -o jsonpath` | Quá thấp → bị HPA scale up; quá cao → waste resource. |
| `BROWSER_WORKER_MODE` | render | `real` | DevOps + Product | `kubectl exec ... printenv AGENTOPS_BROWSER_MODE` | `mock` ở prod đã nói trên. |
| `HELM_TIMEOUT` | deploy/rollback | `10m` | DevOps | `helm history` | Atomic rollback bị abort sớm khi deploy chậm. |
| `ROLLOUT_TIMEOUT` | deploy | `5m` | DevOps | `kubectl rollout status` | Pod chưa ready → script fail trước thật sự xong. |
| `SMOKE_USERNAME`, `SMOKE_PASSWORD` | smoke G7 | `finance.operator.prod` / `********` | QA + IAM | login smoke | Skip business smoke; G7 không đủ evidence. |
| `SMOKE_UPLOAD_FILE` | smoke G7 | `/secure/samples/tax-smoke.xlsx` (synthetic, không PII) | QA + Product | `test -f $SMOKE_UPLOAD_FILE` | Skip upload smoke. |
| `SMOKE_WORKFLOW_ID` | smoke G7 | `finance.tax_reconciliation.v1` | Product | `curl /api/workflows` | Smoke workflow catalog skip. |
| `RUN_BUSINESS_SMOKE` | smoke G7 | `1` để bật full business smoke | DevOps | n/a | `0` = chỉ G6 health, không G7. |
| `STRICT`, `DRY_RUN` | preflight | `STRICT=1` cho production | DevOps | preflight log | Skip checks, false-positive PASS. |

## Matrix — biến test (T) — CI nightly + portal integration

| Biến | Khi nào dùng | Sample | Owner | Failure mode |
|---|---|---|---|---|
| `AGENTOPS_TEST_DB_URL` | GitLab `phase4-postgres-contract` job | `postgresql://agentops:agentops@postgres:5432/agentops_test` | DBA | Contract test fail; Phase 4B merge bị block. |
| `AGENTOPS_BROWSER_LIVE` | nightly portal workflow | `1` (chỉ nightly) | QA | Test skip nếu unset. |
| `FRTAI_PORTAL_USER` | nightly portal — GitHub Secret | `finance.lead@frt.vn` | Finance | Nightly fail. |
| `FRTAI_PORTAL_PASS` | nightly portal — GitHub Secret | `********` | Finance | Nightly fail. |

## Source-of-truth flow per class

```
┌─────────────────────────────────────────────────────────────────┐
│ Vault (HashiCorp, ho-agentops mount, KV v2)                     │
│   kv/agentops/db        → AGENTOPS_DB_URL                       │
│   kv/agentops/s3        → AGENTOPS_S3_ACCESS_KEY/SECRET_KEY     │
│   kv/agentops/vault     → AGENTOPS_VAULT_KEY                    │
│   kv/agentops/fptchat   → AGENTOPS_FPTCHAT_BOT_TOKEN            │
│   kv/agentops/browser-worker → BROWSER_WORKER_INTERNAL_TOKEN    │
│   kv/agentops/keycloak  → AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET │
│                           (= secret client agentops-admin)      │
└─────────────────────────────────────────────────────────────────┘
                  │
                  ▼ via External Secrets Operator (ESO)
                    ClusterSecretStore: vault-prod
                    ExternalSecret per-app
┌─────────────────────────────────────────────────────────────────┐
│ Kubernetes Secret (ho-agentops namespace)                       │
│   agentops-api-secret      ← all secrets above                  │
│   agentops-worker-secret   ← AGENTOPS_DB_URL, S3 keys, vault key│
└─────────────────────────────────────────────────────────────────┘
                  │
                  ▼ envFrom: secretRef in pod spec
            container env at runtime
```

Non-secret config (host, endpoint, audience…) đi qua ConfigMap. Detail trong [`secrets-architecture.md`](./secrets-architecture.md).

## Rotation calendar

| Lớp | Cadence | Owner | Trigger ngoài lịch |
|---|---|---|---|
| Postgres password (cùng `AGENTOPS_DB_URL`) | 90 ngày | DBA | Khi nghi ngờ leak; sau khi member rời team. |
| S3 keys (Ceph user) | 90 ngày | Storage + Security | Cùng trên. |
| `AGENTOPS_VAULT_KEY` | 180 ngày | Security | Khi compromise; phải re-encrypt mọi session vault entries. |
| FPT Chat bot token | 180 ngày (FPT Chat policy) | Product + Security | FPT Chat team cấp lại. |
| `BROWSER_WORKER_INTERNAL_TOKEN` | 90 ngày | Security | Rotate cùng lúc ở cả API + worker ExternalSecret; rolling restart tự động qua Reloader. |
| Keycloak client secret (nếu dùng client credentials) | 90 ngày | IAM | Cùng trên. |
| `AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET` (client `agentops-admin`) | 90 ngày | IAM + Security | Rotate ở Keycloak (`provision-keycloak.sh` env `KC_AGENTOPS_ADMIN_SECRET`) + Vault `kv/agentops/keycloak` cùng lúc; ESO sync + rolling restart (Reloader). |
| ESO ClusterSecretStore Vault token | 30 ngày (Vault sliding TTL) | Security | Token expiry → ESO log error; alert paged. |

Rotation drill mỗi 6 tháng, document tại [`secrets-architecture.md §Rotation drill`](./secrets-architecture.md).

## Validate checklist (G3 secrets/config gate)

Chạy trước G5 deploy:

```bash
# 1. Không có dev defaults trong env
scripts/deploy/preflight.sh --strict

# 2. Mọi secret bắt buộc đã sync từ Vault → K8s Secret
kubectl get externalsecret -n ho-agentops -o json | \
  jq -r '.items[] | "\(.metadata.name)\t\(.status.conditions[-1].type)\t\(.status.conditions[-1].status)"'
# Expect: tất cả "Ready / True"

# 3. Spot-check secret hiện diện (KHÔNG print value)
for k in AGENTOPS_DB_URL AGENTOPS_S3_ACCESS_KEY AGENTOPS_S3_SECRET_KEY AGENTOPS_VAULT_KEY; do
  kubectl get secret agentops-api-secret -n ho-agentops -o jsonpath="{.data.$k}" | \
    base64 -d | wc -c | xargs -I{} echo "$k: {} bytes"
done
# Expect: mỗi var > 8 bytes

# 4. ConfigMap không lẫn secret
kubectl get cm agentops-api-config -n ho-agentops -o yaml | \
  grep -Ei 'PASSWORD|TOKEN|SECRET_KEY|VAULT_KEY' && echo FAIL || echo PASS

# 5. Image immutable (digest, không tag)
kubectl get deploy -n ho-agentops -o jsonpath='{range .items[*]}{.metadata.name}={.spec.template.spec.containers[0].image}{"\n"}{end}'
# Expect: mỗi image kết thúc bằng @sha256:...
```

Mọi PASS = G3 gate green.

## Production values còn phải cung cấp khi deploy

Khi DevOps team chuẩn bị deploy lần đầu, các giá trị sau phải được cấp bởi infra/network/security teams (placeholder trong doc, không hard-code):

- `PROD_HOST` (FQDN production, do Network team cấp).
- TLS issuer cho Cloudflare (đã chốt Flexible mode — chỉ cần cert ở CF, không cert origin; nếu future Full Strict, bổ sung internal CA).
- Image registry path thật (D8 chốt placeholder; thay tại pipeline + scripts).
- Vault namespace + ClusterSecretStore endpoint (Security team cấp khi bootstrap ESO).
- Postgres connection string (DBA cấp sau khi bootstrap CNPG cluster).
- Ceph S3 endpoint + bucket + IAM user (FPT Smart Cloud team cấp).
- Keycloak realm URL + audience client (IAM team cấp).
- OTel collector endpoint (SRE cấp sau khi deploy Tempo+Loki+Mimir).

Mỗi item phải có ticket riêng. Khi cấp xong, owner cập nhật cell `Sample redacted` trong file này (sample, không phải value thật).

## Cross-references

- [`secrets-architecture.md`](./secrets-architecture.md) — ESO + Vault topology, rotation drill detail (P3).
- [`production-deployment-runbook.md`](./production-deployment-runbook.md) — runbook tham chiếu file này tại G3.
- [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) — bootstrap Vault, CNPG, Ceph S3 user (P4).
- Code: [`services/api/config.py`](../../services/api/config.py).
- Helm values: [`infra/helm/agentops-api/values.yaml`](../../infra/helm/agentops-api/values.yaml), [`infra/helm/agentops-worker/values.yaml`](../../infra/helm/agentops-worker/values.yaml).
- Deploy script: [`scripts/deploy/preflight.sh`](../../scripts/deploy/preflight.sh).

---

> Khi thêm hoặc xóa biến trong code/values, phải update file này cùng commit. CI doc-lint (P5) là **target state** (job chưa tồn tại trong `.gitlab-ci.yml`, và merge không bị chặn bởi pipeline — xem `cicd-pipeline.md` §1.1); hiện tại drift phải được người review phát hiện.
