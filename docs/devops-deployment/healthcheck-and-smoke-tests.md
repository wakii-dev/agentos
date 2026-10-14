# Healthcheck and Smoke Tests — HO AgentOps Production

| Field | Value |
|-------|-------|
| **Owner** | SRE Lead |
| **Version** | 2.0 |
| **Last reviewed** | 2026-05-20 |
| **Decisions** | D3 Tempo/Loki/Mimir/Grafana · D5 CNPG · D6 Temporal PG-backed · D7 Ceph S3 sigv4 path-style · D10 Cloudflare Flexible |

---

## Mục đích

Catalog đầy đủ các probe (liveness/readiness) và smoke command cho gate G6 (infra ready), G7 (auth + business), G8 (sign-off). Mỗi mục có:

- **Command** chạy được ngay (copy-paste).
- **Pass criteria** — output kỳ vọng cụ thể.
- **Failure action** — bước xử lý khi fail.

> **Lưu ý /health vs /healthz:**
> - `/health` — endpoint nội bộ, dùng cho **container probe** (livenessProbe + readinessProbe trong Helm chart). Không expose qua ingress.
> - `/healthz` — endpoint expose qua **ingress**, dùng cho external smoke test từ bên ngoài cluster (qua Cloudflare hoặc origin direct).
>
> Cả hai trả `{"status":"ok"}` nhưng mục đích khác nhau. Không nhầm lẫn khi debug.

---

## Biến dùng chung

```bash
export APP_NAMESPACE=ho-agentops
export INFRA_NAMESPACE=ho-agentops-infra
export PROD_HOST=agentops.example.com        # domain sau Cloudflare
export BASE_URL=https://$PROD_HOST
export ORIGIN_IP=10.x.x.x                   # IP origin cluster (dùng cho /etc/hosts override)
```

Các biến bổ sung (tuỳ section):

```bash
export AGENTOPS_TEMPORAL_HOST=temporal-frontend.$INFRA_NAMESPACE.svc.cluster.local:7233
export AGENTOPS_TEMPORAL_NAMESPACE=default
export AGENTOPS_DB_URL=postgresql://agentops:***@agentops-cnpg-rw.$INFRA_NAMESPACE:5432/agentops
export AGENTOPS_S3_ENDPOINT=http://ceph-rgw.$INFRA_NAMESPACE.svc.cluster.local:8080
export AGENTOPS_S3_BUCKET=agentops-artifacts
export AGENTOPS_KEYCLOAK_JWKS_URL=http://keycloak.$INFRA_NAMESPACE.svc.cluster.local:8080/realms/agentops/protocol/openid-connect/certs
```

---

## API và ingress

### Container probe (in-cluster)

Chart `infra/helm/agentops-api/templates/deployment.yaml` cấu hình:

```yaml
livenessProbe:
  httpGet:
    path: /health      # ← endpoint nội bộ, port 8000
readinessProbe:
  httpGet:
    path: /health
```

### External smoke (qua Cloudflare)

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| API healthz (CF-fronted) | `curl -fsS "$BASE_URL/healthz"` | `{"status":"ok"}` | Kiểm tra ingress path `/healthz`, CF DNS, origin cert. |
| API healthz (origin direct) | `curl -fsS --resolve "$PROD_HOST:443:$ORIGIN_IP" "https://$PROD_HOST/healthz"` | `{"status":"ok"}` | Nếu pass nhưng CF fail → vấn đề CF config/DNS. |
| CF Ray ID | `curl -sI "$BASE_URL/healthz" \| grep -i cf-ray` | Header `cf-ray: <hex>-<colo>` | Nếu thiếu → request không qua CF; kiểm tra DNS proxy. |
| Internal pod probe | `kubectl -n $APP_NAMESPACE port-forward svc/agentops-api 18000:8000` rồi `curl -fsS http://127.0.0.1:18000/health` | `{"status":"ok"}` | Nếu internal pass nhưng external fail → ingress/TLS/DNS. |
| Auth required | `curl -sI "$BASE_URL/api/runs"` | HTTP 401 | Nếu 200 → dừng rollout, kiểm tra auth middleware. |

---

## UI

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| UI root | `curl -fsSI "$BASE_URL/"` | HTTP 200, `content-type: text/html` | Kiểm tra `agentops-ui` rollout, ingress path `/`. |
| Static assets | `curl -fsS "$BASE_URL/" \| grep -E 'script\|/assets/'` | Có `<script>` hoặc `/assets/` reference | Rebuild UI image; kiểm tra Vite build output. |
| API base wiring | Mở browser → DevTools Network → login | Calls đi `$PROD_HOST/api/...` | Rebuild UI với `VITE_API_BASE` đúng hoặc chỉnh ingress rewrite. |

---

## Worker và browser worker

### Temporal worker (port 9101)

Worker chạy aiohttp health server trên port 9101 (`services/runtime/worker.py:121`).

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Rollout | `kubectl -n $APP_NAMESPACE rollout status deploy/agentops-worker --timeout=2m` | `successfully rolled out` | Kiểm tra image/tag, env DB/Temporal/S3, crash log. |
| Health probe (port-forward) | `kubectl -n $APP_NAMESPACE port-forward deploy/agentops-worker 9101:9101` rồi `curl -fsS http://127.0.0.1:9101/health` | `{"status":"ok","temporal_connected":true}` | Kiểm tra Temporal connectivity, worker crash loop. |
| Log heartbeat | `kubectl -n $APP_NAMESPACE logs deploy/agentops-worker --tail=100 \| grep -Ei 'worker\|temporal\|task'` | Có tín hiệu polling/startup | Nếu Temporal unreachable → xử lý G2 Temporal trước. |

### Browser worker

> ⚠️ **TECH DEBT** — Browser worker chart (`infra/helm/agentops-worker/templates/browser-deployment.yaml`) **KHÔNG có readinessProbe/livenessProbe**. Browser worker chạy in-process queue, không expose HTTP endpoint. Smoke chỉ qua log heartbeat và rollout status.
>
> **Tracking:** <!-- TODO: link task tracker --> `AGENTOPS-XXXX` — Thêm sidecar health hoặc exec probe cho browser worker.

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Rollout | `kubectl -n $APP_NAMESPACE rollout status deploy/agentops-worker-browser --timeout=2m` | `successfully rolled out` | Kiểm tra image, chart `browserWorker.enabled=true`. |
| Log heartbeat | `kubectl -n $APP_NAMESPACE logs deploy/agentops-worker-browser --tail=100 \| grep -Ei 'browser\|mode\|worker'` | Startup mode `real` hoặc mode đã duyệt | Nếu `mock` ngoài staging → dừng live portal scope. |
| Process alive | `kubectl -n $APP_NAMESPACE exec deploy/agentops-worker-browser -- pgrep -f browser_worker` | PID tồn tại | Container running nhưng process chết → restart pod. |

---

## Temporal

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Frontend reachable | `kubectl -n $APP_NAMESPACE run temporal-probe --rm -i --restart=Never --image=busybox:1.36 -- nc -vz temporal-frontend.$INFRA_NAMESPACE.svc.cluster.local 7233` | `open` | Kiểm tra service/DNS/network policy. |
| Namespace | `temporal operator namespace describe --address "$AGENTOPS_TEMPORAL_HOST" --namespace "$AGENTOPS_TEMPORAL_NAMESPACE"` | Namespace info trả về | Tạo namespace: `temporal operator namespace create ...` |
| Pollers active | `temporal task-queue describe --address "$AGENTOPS_TEMPORAL_HOST" --task-queue agentops-default --namespace "$AGENTOPS_TEMPORAL_NAMESPACE"` | `pollers` array không rỗng | Kiểm tra worker rollout, task queue name match. |
| Workflow history | `temporal workflow list --address "$AGENTOPS_TEMPORAL_HOST" --namespace "$AGENTOPS_TEMPORAL_NAMESPACE" --limit 5` | Có workflow gần đây (sau business smoke) | Nếu rỗng sau run → worker không pick up; kiểm tra task queue. |

---

## PostgreSQL (CNPG)

> **D5**: Dùng CloudNativePG operator. Check qua CRD status, KHÔNG psql trực tiếp pod (vì primary/replica có thể failover).

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| CNPG cluster status | `kubectl get cluster -n $INFRA_NAMESPACE agentops-cnpg -o jsonpath='{.status.phase}'` | `Cluster in healthy state` | Kiểm tra operator logs, PVC, node resources. |
| Instances ready | `kubectl get cluster -n $INFRA_NAMESPACE agentops-cnpg -o jsonpath='{.status.readyInstances}'` | Bằng `.spec.instances` (vd: `3`) | Nếu thiếu → kiểm tra pod pending/crash, PVC. |
| Replica lag | `kubectl get cluster -n $INFRA_NAMESPACE agentops-cnpg -o jsonpath='{.status.replicaCluster.replicaLag}'` | `0` hoặc < 10MB | Lag cao → kiểm tra network, disk I/O. |
| WAL archive lag | `kubectl get cluster -n $INFRA_NAMESPACE agentops-cnpg -o jsonpath='{.status.firstRecoverabilityPoint}'` | Timestamp gần (< 5 phút) | Archive lag → kiểm tra S3/Ceph backup target, credentials. |
| Connectivity (qua rw service) | `kubectl -n $APP_NAMESPACE run pg-probe --rm -i --restart=Never --image=postgres:16 -- psql "$AGENTOPS_DB_URL" -c 'SELECT 1;'` | Trả `1` | Kiểm tra secret, network policy, CNPG service. |
| Tables (sau API rollout) | `kubectl -n $APP_NAMESPACE run pg-tables --rm -i --restart=Never --image=postgres:16 -- psql "$AGENTOPS_DB_URL" -c '\dt'` | Có bảng `runs`, `artifacts`, `audit`, `approvals` | Kiểm tra migration auto-apply trong API startup log. |

---

## Keycloak

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| JWKS endpoint | `curl -fsS "$AGENTOPS_KEYCLOAK_JWKS_URL" \| jq '.keys \| length'` | ≥ 1 | Kiểm tra realm, Keycloak pod, internal route. |
| Login (ROPC qua API) | `curl -fsS -X POST "$BASE_URL/api/auth/login" -H 'content-type: application/json' -d '{"username":"'"$SMOKE_USERNAME"'","password":"'"$SMOKE_PASSWORD"'"}'` | JSON có `access_token` | Kiểm tra ROPC enabled, client `agentops-web`, user/password. |
| Auth me | `curl -fsS "$BASE_URL/api/auth/me" -H "authorization: Bearer $TOKEN"` | Trả `username`, `roles` | Token invalid → kiểm tra JWKS URL, issuer/audience config. |

---

## Ceph S3 (D7 — sigv4 path-style)

> **Quan trọng:** Ceph RGW dùng signature v4 + `addressing_style=path`. Cấu hình AWS CLI:
>
> ```ini
> # ~/.aws/config
> [profile ceph]
> s3 =
>   signature_version = s3v4
>   addressing_style = path
> region = us-east-1
> ```

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Bucket list | `aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 ls "s3://$AGENTOPS_S3_BUCKET" --profile ceph` | Bucket tồn tại, list OK | Kiểm tra access key, bucket policy, endpoint. |
| Signature debug | `aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 ls "s3://$AGENTOPS_S3_BUCKET" --profile ceph --debug 2>&1 \| grep -i 'sigv4\|canonical'` | Thấy `SigV4` trong debug | Nếu `SigV2` → sửa config `signature_version`. |
| Put/Get/Delete | `echo smoke > /tmp/s3-smoke.txt && aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 cp /tmp/s3-smoke.txt "s3://$AGENTOPS_S3_BUCKET/smoke/probe.txt" --profile ceph && aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 cp "s3://$AGENTOPS_S3_BUCKET/smoke/probe.txt" /tmp/s3-smoke-dl.txt --profile ceph && diff /tmp/s3-smoke.txt /tmp/s3-smoke-dl.txt && aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 rm "s3://$AGENTOPS_S3_BUCKET/smoke/probe.txt" --profile ceph` | Upload, download match, delete OK | Kiểm tra IAM policy, bucket CORS, RGW health. |
| Presigned URL (browser download) | `aws --endpoint-url "$AGENTOPS_S3_ENDPOINT" --region us-east-1 s3 presign "s3://$AGENTOPS_S3_BUCKET/smoke/probe.txt" --expires-in 300 --profile ceph` rồi `curl -fsS "<presigned_url>"` | File content trả về | Kiểm tra RGW external URL, CORS, signature. |

---

## Cloudflare edge (D10 — Flexible)

> Cluster ingress nằm sau Cloudflare proxy. Smoke cần verify cả path CF→origin và origin direct.

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| CF Ray ID (external) | `curl -sI "$BASE_URL/healthz" \| grep -i 'cf-ray'` | `cf-ray: <hex>-<colo>` (vd: `7a1b2c3d-SIN`) | Request không qua CF → kiểm tra DNS proxy status (orange cloud). |
| Real-IP forwarding | `curl -sI "$BASE_URL/healthz" \| grep -i 'cf-connecting-ip'` | Header tồn tại (hoặc verify trong API log `X-Forwarded-For`) | Ingress không trust CF headers → cấu hình `use-forwarded-headers`. |
| Origin direct (bypass CF) | `curl -fsS --resolve "$PROD_HOST:443:$ORIGIN_IP" "https://$PROD_HOST/healthz"` | `{"status":"ok"}` — KHÔNG có `cf-ray` header | Nếu fail → origin cert/ingress issue (tách biệt khỏi CF). |
| Rate limit test | `for i in $(seq 1 20); do curl -sI "$BASE_URL/healthz" -o /dev/null -w "%{http_code}\n"; done` | Tất cả 200 (healthz nên exempt rate limit) | Nếu 429 → CF rate limit rule quá strict, thêm exception cho `/healthz`. |
| Cache rules | `curl -sI "$BASE_URL/assets/index.js" \| grep -i 'cf-cache-status'` | `HIT` hoặc `MISS` (static assets nên cache) | Nếu `DYNAMIC` → thêm Page Rule/Cache Rule cho `/assets/*`. |

---

## OpenTelemetry / Tempo / Loki / Mimir (D3)

### Tempo — distributed tracing

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Trace query (TraceQL) | `curl -fsS "http://tempo.$INFRA_NAMESPACE.svc.cluster.local:3200/api/search" --data-urlencode 'q={span.service.name="ho-agentops-api" && name="agentops.api.request"}' \| jq '.traces[0].traceID'` | Trả traceID gần đây | Kiểm tra OTEL_EXPORTER_OTLP_ENDPOINT, collector→Tempo pipeline. |
| Trace by ID | `curl -fsS "http://tempo.$INFRA_NAMESPACE.svc.cluster.local:3200/api/traces/<traceID>" \| jq '.batches \| length'` | ≥ 1 batch | Trace ingested nhưng không query được → Tempo compactor/retention. |

### Loki — structured logs

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Log query (LogQL) | `curl -fsS "http://loki.$INFRA_NAMESPACE.svc.cluster.local:3100/loki/api/v1/query_range" --data-urlencode 'query={namespace="ho-agentops",container="api"} \|= "request"' --data-urlencode 'limit=5' \| jq '.data.result[0].values[0]'` | Có log entry gần đây | Kiểm tra Promtail/Alloy agent, Loki ingester health. |
| Structured key filter | `curl -fsS "http://loki.$INFRA_NAMESPACE.svc.cluster.local:3100/loki/api/v1/query_range" --data-urlencode 'query={namespace="ho-agentops"} \| json \| level="error"' --data-urlencode 'limit=10' \| jq '.data.result \| length'` | 0 (không error) hoặc known errors | Error mới → investigate trước sign-off. |

### Mimir — metrics & alerts

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Alert state | `curl -fsS "http://mimir.$INFRA_NAMESPACE.svc.cluster.local:8080/prometheus/api/v1/alerts" \| jq '.data.alerts[] \| select(.state=="firing")'` | Không alert firing | Nếu có alert firing → resolve trước sign-off hoặc acknowledge. |
| API request rate | `curl -fsS "http://mimir.$INFRA_NAMESPACE.svc.cluster.local:8080/prometheus/api/v1/query" --data-urlencode 'query=rate(http_requests_total{namespace="ho-agentops",service="agentops-api"}[5m])' \| jq '.data.result[0].value[1]'` | > 0 (sau smoke) | Metrics không ingest → kiểm tra ServiceMonitor, collector scrape. |

---

## Live portal egress

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| CQT portal | `kubectl -n $APP_NAMESPACE run egress-cqt --rm -i --restart=Never --image=curlimages/curl:8.11.0 -- curl -fsSI https://hoadondientu.gdt.gov.vn` | HTTP response (200/301/302) | Mở firewall/proxy/egress allowlist; kiểm tra NetworkPolicy. |
| BI portal | `kubectl -n $APP_NAMESPACE run egress-bi --rm -i --restart=Never --image=curlimages/curl:8.11.0 -- curl -fsSI https://bi.fptshop.com.vn` | HTTP response | Xác nhận VPN/allowlist nội bộ. |
| E-Invoice portal | `kubectl -n $APP_NAMESPACE run egress-einvoice --rm -i --restart=Never --image=curlimages/curl:8.11.0 -- curl -fsSI https://einvoice-app.frt.vn` | HTTP response | Xác nhận DNS nội bộ/proxy. |

> Nếu cluster dùng egress gateway/proxy, thêm env `HTTP_PROXY`/`HTTPS_PROXY` vào probe pod hoặc verify NetworkPolicy cho phép egress tới các domain trên.

---

## Business workflow smoke

> Yêu cầu: `SMOKE_USERNAME`, `SMOKE_PASSWORD` đã set; token lấy từ login ở section Keycloak.

| Check | Command | Pass | Failure action |
|-------|---------|------|----------------|
| Catalog | `curl -fsS "$BASE_URL/api/workflows" -H "authorization: Bearer $TOKEN"` | JSON chứa `finance.tax_reconciliation.v1` | Kiểm tra workflow templates đóng gói trong API image. |
| Upload | `curl -fsS -X POST "$BASE_URL/api/uploads" -H "authorization: Bearer $TOKEN" -F "file=@$SMOKE_UPLOAD_FILE"` | Trả `upload_id` | Kiểm tra upload dir, ingress body size (`client_max_body_size`), auth role. |
| Preview | `curl -fsS -X POST "$BASE_URL/api/uploads/$UPLOAD_ID/preview" -H "authorization: Bearer $TOKEN"` | Trả preview rows/column mapping | Kiểm tra parser, file format support. |
| Start run | `curl -fsS -X POST "$BASE_URL/api/runs" -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' -d '{"workflow_id":"finance.tax_reconciliation.v1","upload_id":"'"$UPLOAD_ID"'"}'` | Trả `run_id`; Temporal workflow started | Kiểm tra worker/task queue/DB connectivity. |
| Approval | `curl -fsS "$BASE_URL/api/approvals?run_id=$RUN_ID" -H "authorization: Bearer $APPROVER_TOKEN"` | Pending approval xuất hiện (nếu workflow cần) | Kiểm tra RBAC, workflow signal configuration. |
| Artifact | `curl -fsS "$BASE_URL/api/runs/$RUN_ID/artifacts" -H "authorization: Bearer $TOKEN"` | Có artifact (Excel/report/evidence) | Kiểm tra worker S3 upload, domain pipeline completion. |
| Audit | `curl -fsS "$BASE_URL/api/audit?run_id=$RUN_ID" -H "authorization: Bearer $TOKEN"` | Có events: login, run_start, artifact_created, approval | Kiểm tra audit middleware, DB writes. |

---

## Lệnh nhanh

### Chạy smoke script

```bash
# Smoke cơ bản (external + in-cluster)
PROD_HOST=agentops.example.com scripts/deploy/smoke-prod.sh

# Chỉ external (không cần kubectl)
PROD_HOST=agentops.example.com scripts/deploy/smoke-prod.sh --external-only

# Full business workflow smoke
PROD_HOST=agentops.example.com \
  SMOKE_USERNAME=smoke-user \
  SMOKE_PASSWORD='***' \
  SMOKE_UPLOAD_FILE=/secure/sample.xlsx \
  RUN_BUSINESS_SMOKE=1 \
  scripts/deploy/smoke-prod.sh
```

### Biến enable trong script

| Biến | Default | Mô tả |
|------|---------|--------|
| `PROD_HOST` | (bắt buộc) | Domain production |
| `APP_NAMESPACE` | `ho-agentops` | Namespace ứng dụng |
| `INFRA_NAMESPACE` | `ho-agentops-infra` | Namespace infra (DB, Temporal, Ceph) |
| `SMOKE_USERNAME` | (optional) | User cho login smoke |
| `SMOKE_PASSWORD` | (optional) | Password cho login smoke |
| `RUN_BUSINESS_SMOKE` | `0` | Set `1` để chạy full business path |
| `SMOKE_UPLOAD_FILE` | (optional) | File Excel mẫu cho upload smoke |
| `SMOKE_WORKFLOW_ID` | `finance.tax_reconciliation.v1` | Workflow ID kỳ vọng trong catalog |

---

## Cross-references

| Tài liệu | Đường dẫn | Ghi chú |
|-----------|-----------|---------|
| Deployment README | [./README.md](./README.md) | Tổng quan deployment |
| Production runbook | [./production-deployment-runbook.md](./production-deployment-runbook.md) | Quy trình deploy step-by-step |
| Env & secrets matrix | [./env-and-secrets-matrix.md](./env-and-secrets-matrix.md) | Tất cả biến môi trường + secrets |
| Ingress & TLS | [./ingress-and-tls.md](./ingress-and-tls.md) | *(P3 — future)* |
| Network & egress | [./network-and-egress.md](./network-and-egress.md) | *(P3 — future)* |
| Database operations | [./database-operations.md](./database-operations.md) | *(P4 — future)* |
| Observability standard | [../devops/observability-standard.md](./observability-standard.md) | *(P5)* Chuẩn OTel/log/metric |
| Observability stack | [../devops/observability-stack.md](./observability-stack.md) | *(P5)* Tempo/Loki/Mimir deploy |
| Smoke script | [../../scripts/deploy/smoke-prod.sh](../../scripts/deploy/smoke-prod.sh) | Script tự động |
| API deployment chart | [../../infra/helm/agentops-api/templates/deployment.yaml](../../infra/helm/agentops-api/templates/deployment.yaml) | Container probe config |
| API ingress chart | [../../infra/helm/agentops-api/templates/ingress.yaml](../../infra/helm/agentops-api/templates/ingress.yaml) | `/healthz` path expose |
