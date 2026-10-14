# Ingress & TLS — Cloudflare Flexible Mode

| Field | Value |
|-------|-------|
| **Owner** | Network Lead, Security |
| **Companion docs** | `network-and-egress.md`, `env-and-secrets-matrix.md` |
| **Decision refs** | D9 (Single-AZ), D10 (Cloudflare Flexible) |
| **Last updated** | 2026-05-20 |

---

## 1. Mục đích

Tài liệu mô tả topology ingress từ client đến service bên trong cluster, bao gồm:

- Cách Cloudflare terminate TLS và forward HTTP về origin.
- Cấu hình ingress-nginx trong cluster (namespace `ingress-nginx`).
- IP allowlist bắt buộc để chỉ chấp nhận traffic từ Cloudflare.
- Security headers, large-file handling, real-IP forwarding.
- Lộ trình migration sang Full Strict khi compliance yêu cầu.

---

## 2. Topology

```
┌──────────┐        HTTPS (443)        ┌─────────────────────────────────┐
│  Client  │ ─────────────────────────▶ │  Cloudflare Edge                │
│ (browser)│                            │  • TLS terminate                │
└──────────┘                            │  • WAF (managed rules)          │
                                        │  • Rate limit (per-host/path)   │
                                        │  • Bot management               │
                                        │  • Cache (assets/bypass API)    │
                                        └───────────────┬─────────────────┘
                                                        │ HTTP (port 80)
                                                        ▼
                                        ┌─────────────────────────────────┐
                                        │  ingress-nginx (cluster)        │
                                        │  • IP allowlist (CF ranges ONLY)│
                                        │  • Real-IP: CF-Connecting-IP    │
                                        │  • Security headers             │
                                        │  • Path routing                 │
                                        └───────────────┬─────────────────┘
                                                        │ HTTP
                                                        ▼
                                        ┌─────────────────────────────────┐
                                        │  Backend Services               │
                                        │  • agentops-api (FastAPI :8000) │
                                        │  • agentops-ui  (nginx :80)    │
                                        │  • minio (Ceph S3 :9000)       │
                                        └─────────────────────────────────┘
```

**Lưu ý**: Flexible mode = HTTPS chỉ giữa client ↔ Cloudflare. Traffic CF → origin là **plaintext HTTP port 80**. Origin KHÔNG cần certificate.

---

## 3. Cloudflare Configuration

### 3.1 SSL/TLS Mode

| Setting | Value | Lý do |
|---------|-------|-------|
| SSL/TLS encryption mode | **Flexible** | Origin không có cert; CF terminate TLS cho client |
| Always Use HTTPS | ON | Redirect HTTP → HTTPS tại edge |
| Minimum TLS Version | TLS 1.2 | Loại bỏ TLS 1.0/1.1 |
| TLS 1.3 | ON | Performance + security |

### 3.2 WAF & Security

| Feature | Config |
|---------|--------|
| Managed WAF | ON — OWASP Core Ruleset |
| Bot Fight Mode | ON |
| Challenge Passage | 30 minutes |
| Browser Integrity Check | ON |
| Hotlink Protection | ON (cho assets) |

### 3.3 Rate Limiting

| Rule | Threshold | Action | Scope |
|------|-----------|--------|-------|
| Login brute-force | 10 req/min per IP | Challenge → Block | `/api/auth/*` |
| API general | 300 req/min per IP | Challenge | `/api/*` |
| S3 presigned | 100 req/min per IP | Challenge | `s3.*` all paths |
| Global fallback | 1000 req/min per IP | Log | `*` |

### 3.4 Cache Rules

| Host/Path | Cache | TTL | Notes |
|-----------|-------|-----|-------|
| `<UI host>/assets/*` | Cache Everything | 1 year | Vite content-hashed filenames |
| `<UI host>/icons/*` | Cache Everything | 1 year | Static icons |
| `<UI host>/` (HTML) | Bypass Cache | — | `no-store` từ origin |
| `<API host>/api/*` | Bypass Cache | — | Dynamic responses |
| `<API host>/healthz` | Bypass Cache | — | Health check |
| `<S3 host>/*` | Cache Everything | 1 hour | Presigned URL có expiry riêng |
| SSE/WebSocket | Bypass Cache | — | `Upgrade: websocket` header |

### 3.5 Page Rules (3 hosts)

```
1. <UI host>/assets/*
   → Cache Level: Cache Everything, Edge Cache TTL: 1 year

2. <API host>/api/*
   → Cache Level: Bypass, Disable Performance

3. <S3 host>/*
   → Cache Level: Cache Everything, Edge Cache TTL: 3600s
```

---

## 4. IP Allowlist (BẮT BUỘC)

### 4.1 Yêu cầu

Cluster ingress-nginx **CHỈ** chấp nhận traffic từ Cloudflare IP ranges. Mọi request từ IP khác bị reject 403.

Annotation cần thêm vào **mỗi Ingress resource**:

```yaml
metadata:
  annotations:
    nginx.ingress.kubernetes.io/whitelist-source-range: "<CF IPv4>,<CF IPv6>"
```

Hoặc cấu hình global trong ConfigMap `ingress-nginx-controller`:

```yaml
data:
  whitelist-source-range: "173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,..."
```

> ⚠️ **GAP HIỆN TẠI**: Các ingress template trong `infra/helm/agentops-api/templates/` và `infra/helm/agentops-ui/templates/` hiện **KHÔNG có** annotation `whitelist-source-range`. Cần thêm trong code task riêng.

### 4.2 Cloudflare IP Ranges (tham khảo)

Nguồn chính thức:
- IPv4: https://www.cloudflare.com/ips-v4
- IPv6: https://www.cloudflare.com/ips-v6

### 4.3 CronJob tự động sync CF IPs

CronJob chạy mỗi 24h, fetch IP ranges mới nhất từ Cloudflare và patch ConfigMap ingress-nginx:

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: sync-cloudflare-ips
  namespace: ingress-nginx
  labels:
    app.kubernetes.io/name: sync-cloudflare-ips
    app.kubernetes.io/component: security
spec:
  schedule: "0 3 * * *"  # 03:00 UTC daily
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  concurrencyPolicy: Forbid
  jobTemplate:
    spec:
      backoffLimit: 3
      activeDeadlineSeconds: 120
      template:
        metadata:
          labels:
            app.kubernetes.io/name: sync-cloudflare-ips
        spec:
          serviceAccountName: cf-ip-sync
          restartPolicy: OnFailure
          containers:
            - name: sync
              image: bitnami/kubectl:1.30
              command:
                - /bin/sh
                - -ec
                - |
                  # Fetch Cloudflare IP ranges
                  IPV4=$(wget -qO- https://www.cloudflare.com/ips-v4 | tr '\n' ',')
                  IPV6=$(wget -qO- https://www.cloudflare.com/ips-v6 | tr '\n' ',')
                  ALL_IPS="${IPV4}${IPV6}"
                  # Remove trailing comma
                  ALL_IPS="${ALL_IPS%,}"

                  if [ -z "$ALL_IPS" ]; then
                    echo "ERROR: Failed to fetch CF IPs, aborting"
                    exit 1
                  fi

                  echo "Fetched CF IPs: $ALL_IPS"

                  # Patch ingress-nginx ConfigMap
                  kubectl patch configmap ingress-nginx-controller \
                    -n ingress-nginx \
                    --type merge \
                    -p "{\"data\":{\"whitelist-source-range\":\"${ALL_IPS}\"}}"

                  echo "ConfigMap patched successfully"

                  # Trigger nginx reload (controller watches ConfigMap)
                  # No manual reload needed — ingress-nginx auto-reloads on CM change
              resources:
                requests:
                  cpu: 50m
                  memory: 64Mi
                limits:
                  cpu: 100m
                  memory: 128Mi
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: cf-ip-sync
  namespace: ingress-nginx
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: cf-ip-sync
  namespace: ingress-nginx
rules:
  - apiGroups: [""]
    resources: ["configmaps"]
    resourceNames: ["ingress-nginx-controller"]
    verbs: ["get", "patch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: cf-ip-sync
  namespace: ingress-nginx
subjects:
  - kind: ServiceAccount
    name: cf-ip-sync
    namespace: ingress-nginx
roleRef:
  kind: Role
  name: cf-ip-sync
  apiGroup: rbac.authorization.k8s.io
```

---

## 5. Real-IP Forwarding

### 5.1 Vấn đề

Khi traffic đi qua Cloudflare, source IP mà ingress-nginx thấy là IP của Cloudflare edge server, không phải client thật.

### 5.2 Giải pháp

Cloudflare gửi header `CF-Connecting-IP` chứa IP thật của client. Cấu hình ingress-nginx ConfigMap:

```yaml
data:
  use-forwarded-headers: "true"
  forwarded-for-header: "CF-Connecting-IP"
  compute-full-forwarded-for: "true"
```

### 5.3 Kết quả trong app

| Header | Giá trị | Nguồn |
|--------|---------|-------|
| `X-Forwarded-For` | `<client-real-ip>` | nginx merge từ CF-Connecting-IP |
| `X-Forwarded-Proto` | `https` | nginx set (vì CF gửi `X-Forwarded-Proto: https`) |
| `X-Real-IP` | `<client-real-ip>` | nginx extract |

### 5.4 App-level usage

```python
# FastAPI — lấy real client IP
client_ip = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
# hoặc
client_ip = request.headers.get("X-Real-IP", request.client.host)
```

### 5.5 Cookie Secure flag

- Cookie `Secure` hoạt động vì client giao tiếp với CF qua HTTPS.
- Browser gửi cookie qua HTTPS → CF forward qua HTTP → origin nhận cookie bình thường.
- App set `Secure; SameSite=Lax` trên cookie — browser chỉ gửi khi HTTPS (đúng vì client↔CF là HTTPS).

---

## 6. Per-Host Ingress Detail

### 6.1 Bảng tổng hợp

| Host | Service | Path | Đặc điểm |
|------|---------|------|-----------|
| `agentops.test` (UI) | agentops-ui | `/` | SPA fallback, assets immutable cache |
| `agentops.test` (API) | agentops-api | `/api(/\|$)(.*)`, `/healthz` | Rewrite target, streaming, timeout 300s |
| `s3.agentops.test` | minio-external:9000 | `/` | Presigned URL, NO host rewrite, body unlimited |

### 6.2 UI Host — `agentops.test` path `/`

**Ingress**: `infra/helm/agentops-ui/templates/ingress.yaml`

Cấu hình cache (xử lý bởi UI nginx container — `infra/docker/ui-nginx.conf`):
- `/assets/*`: `Cache-Control: public, max-age=31536000, immutable` (Vite content-hash)
- `/icons/*`: `Cache-Control: public, max-age=31536000`
- `/` (HTML): `Cache-Control: no-cache, no-store, must-revalidate`
- SPA fallback: `try_files $uri $uri/ /index.html`

### 6.3 API Host — `agentops.test` path `/api`

**Ingress**: `infra/helm/agentops-api/templates/ingress.yaml`

| Annotation | Value | Mục đích |
|------------|-------|----------|
| `rewrite-target` | `/$2` | Strip `/api` prefix |
| `proxy-body-size` | `100m` (cần thêm) | Upload CSV ~100MB |
| `proxy-read-timeout` | `300` (cần thêm) | SSE/long-running |
| `proxy-send-timeout` | `300` (cần thêm) | Streaming response |
| `proxy-buffering` | `off` (cần thêm) | SSE/WS real-time |

> **Note**: UI nginx container (`ui-nginx.conf`) đã cấu hình proxy `/api/` → FastAPI với timeout 300s và `proxy_buffering off`. Ingress-level annotation bổ sung cho trường hợp traffic đi thẳng qua ingress.

### 6.4 S3 Host — `s3.agentops.test`

**Ingress**: `infra/helm/agentops-api/templates/minio-ingress.yaml`

| Annotation | Value | Mục đích |
|------------|-------|----------|
| `proxy-body-size` | `0` (unlimited) | Large object upload |
| `proxy-read-timeout` | `600` | Slow upload/download |
| `proxy-send-timeout` | `600` | Slow upload/download |
| `backend-protocol` | `HTTP` | MinIO speaks HTTP |
| `enable-cors` | `true` | FE fetch presigned URL |

⚠️ **KHÔNG rewrite Host header** — SigV4 presigned URL ký với `Host=s3.agentops.test`. Nếu ingress rewrite Host thành `minio.*`, MinIO trả `SignatureDoesNotMatch`.

---

## 7. Security Headers

### 7.1 Chiến lược

Security headers set tại **2 lớp**:
1. **Cloudflare** (edge) — first line, áp dụng cho mọi response.
2. **ingress-nginx** (cluster) — fallback, đảm bảo headers tồn tại ngay cả khi bypass CF (debug).

### 7.2 Headers áp dụng

| Header | Value | Áp dụng | Notes |
|--------|-------|---------|-------|
| `X-Frame-Options` | `DENY` | All hosts | Chống clickjacking |
| `X-Content-Type-Options` | `nosniff` | All hosts | Chống MIME sniffing |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | All hosts | Limit referrer leak |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` | All hosts | Restrict browser APIs |
| `Content-Security-Policy` | (xem bên dưới) | UI host only | XSS protection |
| ~~`Strict-Transport-Security`~~ | ~~SKIP~~ | — | Flexible mode = HTTP origin → HSTS gây loop. Chỉ bật khi migrate Full Strict |

### 7.3 CSP cho UI Host

```
default-src 'self';
script-src 'self' 'unsafe-inline';
style-src 'self' 'unsafe-inline';
img-src 'self' data: blob: https://s3.agentops.test;
connect-src 'self' https://s3.agentops.test wss:;
font-src 'self';
frame-ancestors 'none';
base-uri 'self';
form-action 'self';
```

### 7.4 Mẫu Ingress Annotation YAML

```yaml
metadata:
  annotations:
    # Security headers (fallback — CF cũng set tại edge)
    nginx.ingress.kubernetes.io/configuration-snippet: |
      more_set_headers "X-Frame-Options: DENY";
      more_set_headers "X-Content-Type-Options: nosniff";
      more_set_headers "Referrer-Policy: strict-origin-when-cross-origin";
      more_set_headers "Permissions-Policy: camera=(), microphone=(), geolocation=()";

    # CSP — chỉ cho UI ingress
    # nginx.ingress.kubernetes.io/configuration-snippet: |
    #   more_set_headers "Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://s3.agentops.test; connect-src 'self' https://s3.agentops.test wss:; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'";
```

> **Note**: `configuration-snippet` cần enable trong ingress-nginx ConfigMap: `allow-snippet-annotations: "true"`.

---

## 8. Large-File Handling

### 8.1 Upload Flow

```
Client (browser)
  → HTTPS POST /api/uploads (body ≤100MB)
  → Cloudflare edge (max upload size = 100MB default trên Pro plan)
  → HTTP → ingress-nginx (proxy-body-size: 100m)
  → HTTP → FastAPI (streaming receive, write to Ceph S3)
```

### 8.2 Cấu hình

| Layer | Setting | Value |
|-------|---------|-------|
| Cloudflare | Max Upload Size | 100MB (Pro plan default) |
| ingress-nginx (API) | `proxy-body-size` | `100m` |
| ingress-nginx (S3) | `proxy-body-size` | `0` (unlimited) |
| FastAPI | `UploadFile` | Streaming, không load toàn bộ vào RAM |

### 8.3 Download / Streaming Response

Artifact download (CSV export, report PDF) dùng streaming response:

```yaml
# Annotation cho API ingress
nginx.ingress.kubernetes.io/proxy-buffering: "off"
nginx.ingress.kubernetes.io/proxy-request-buffering: "off"
```

Kết hợp với `ui-nginx.conf` đã có `proxy_buffering off` cho `/api/`.

---

## 9. Cert-Manager

### 9.1 Hiện tại: KHÔNG cần

Flexible mode = Cloudflare terminate TLS, origin nhận HTTP. **Không cần certificate tại origin**.

### 9.2 Khi nào cần cert-manager

| Scenario | Cần cert-manager? | Timeline |
|----------|-------------------|----------|
| Cloudflare Flexible (hiện tại) | ❌ Không | Now |
| Migration to Full Strict | ✅ Cần origin cert | Future (compliance) |
| Intra-cluster mTLS (service mesh) | ✅ Cần | Không trong scope |
| Internal services (non-public) | Optional | Nếu cần HTTPS internal |

### 9.3 Quyết định

**Skip cert-manager bootstrap** cho phase hiện tại. Sẽ deploy khi migration to Full Strict (xem §10).

---

## 10. Migration to Full Strict (Future)

Khi compliance yêu cầu end-to-end encryption (CF → origin cũng HTTPS):

### 10.1 Prerequisites

- cert-manager deployed trong cluster
- DNS-01 challenge solver (Cloudflare API token) hoặc internal CA
- Ingress-nginx hỗ trợ TLS termination

### 10.2 Steps

```bash
# 1. Deploy cert-manager
helm repo add jetstack https://charts.jetstack.io
helm install cert-manager jetstack/cert-manager \
  --namespace cert-manager --create-namespace \
  --set crds.enabled=true

# 2. Tạo ClusterIssuer (Let's Encrypt + Cloudflare DNS-01)
cat <<EOF | kubectl apply -f -
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-prod
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: infra@company.com
    privateKeySecretRef:
      name: letsencrypt-prod-key
    solvers:
      - dns01:
          cloudflare:
            apiTokenSecretRef:
              name: cloudflare-api-token
              key: api-token
EOF

# 3. Thêm TLS section vào mỗi Ingress
# Ví dụ cho agentops-api:
spec:
  tls:
    - hosts:
        - agentops.example.com
      secretName: agentops-tls
  rules:
    - host: agentops.example.com
      ...

# 4. Đổi Cloudflare SSL mode: Flexible → Full (Strict)
# Dashboard → SSL/TLS → Overview → Full (strict)

# 5. Verify
curl -vI https://agentops.example.com 2>&1 | grep "SSL certificate"
# Phải thấy origin cert valid
```

### 10.3 Rollback

Nếu có vấn đề sau migration:
1. Đổi CF mode về Flexible.
2. Xóa `spec.tls` khỏi Ingress resources.
3. Traffic tự động fallback về HTTP origin.

---

## 11. Debug Procedures

### 11.1 Phân biệt lỗi CF vs Origin

| Triệu chứng | Nguyên nhân | Cách xác nhận |
|--------------|-------------|---------------|
| 520 | Origin trả response không hợp lệ | Check nginx error log |
| 521 | Origin down / không listen port 80 | `curl origin:80` |
| 522 | Connection timeout CF → origin | Firewall / IP allowlist block CF |
| 523 | Origin unreachable | DNS / network issue |
| 524 | Origin timeout (>100s) | Long request, tăng CF timeout |
| 525/526 | SSL handshake failed | Chỉ xảy ra ở Full/Strict mode |
| 5xx từ origin | App error | Check app logs |

### 11.2 CF Ray ID Correlation

Mỗi request qua Cloudflare có header `cf-ray` (ví dụ: `cf-ray: 8a1b2c3d4e5f6-SIN`).

```bash
# 1. Lấy Ray ID từ response header
curl -sI https://agentops.example.com/api/health | grep -i cf-ray
# cf-ray: 8a1b2c3d4e5f6-SIN

# 2. Tìm trong nginx access log
kubectl logs -n ingress-nginx deploy/ingress-nginx-controller \
  | grep "8a1b2c3d4e5f6"

# 3. Nếu nginx log format chưa có cf-ray, thêm vào ConfigMap:
data:
  log-format-upstream: >-
    $remote_addr - $remote_user [$time_local] "$request"
    $status $body_bytes_sent "$http_referer" "$http_user_agent"
    $request_length $request_time [$proxy_upstream_name]
    [$proxy_alternative_upstream_name] $upstream_addr
    $upstream_response_length $upstream_response_time
    $upstream_status $req_id $http_cf_ray
```

### 11.3 Bypass Cloudflare (debug trực tiếp origin)

```bash
# Resolve host về IP origin, bypass CF hoàn toàn
ORIGIN_IP="<node-ip>"

# Test UI
curl -H "Host: agentops.test" http://${ORIGIN_IP}:80/

# Test API health
curl -H "Host: agentops.test" http://${ORIGIN_IP}:80/healthz

# Test S3
curl -H "Host: s3.agentops.test" http://${ORIGIN_IP}:80/minio/health/live
```

### 11.4 Cloudflare Analytics

- **Dashboard** → Analytics → Traffic: xem request volume, cache hit ratio, threats blocked.
- **Dashboard** → Security → Events: xem WAF blocks, rate limit triggers.
- **Dashboard** → Speed → Optimization: xem cache performance.

---

## 12. Verification Commands

```bash
# === Cluster Ingress Status ===

# 1. Kiểm tra ingress-nginx controller running
kubectl get pods -n ingress-nginx
# Expected: ingress-nginx-controller-xxx Running

# 2. Kiểm tra ingress resources
kubectl get ingress -A
# Expected: 3 ingress (agentops-api, agentops-minio, agentops-ui)

# 3. Kiểm tra ConfigMap ingress-nginx
kubectl get configmap ingress-nginx-controller -n ingress-nginx -o yaml
# Verify: whitelist-source-range, use-forwarded-headers, forwarded-for-header

# 4. Test connectivity từ trong cluster
kubectl run curl-test --rm -it --image=curlimages/curl -- \
  curl -H "Host: agentops.test" http://ingress-nginx-controller.ingress-nginx.svc/healthz

# === Cloudflare Verification ===

# 5. Verify CF đang proxy (không DNS-only)
dig +short agentops.example.com
# Expected: CF IP (104.x.x.x hoặc 172.x.x.x), KHÔNG phải origin IP

# 6. Verify TLS từ client
curl -vI https://agentops.example.com 2>&1 | grep "issuer"
# Expected: issuer: Cloudflare Inc

# 7. Verify security headers
curl -sI https://agentops.example.com | grep -iE "(x-frame|x-content-type|referrer-policy)"
# Expected:
# x-frame-options: DENY
# x-content-type-options: nosniff
# referrer-policy: strict-origin-when-cross-origin

# 8. Verify IP allowlist hoạt động (từ non-CF IP phải bị block)
curl -H "Host: agentops.test" http://<origin-ip>:80/healthz
# Expected: 403 Forbidden (nếu allowlist đã apply)

# === CronJob Verification ===

# 9. Kiểm tra CronJob status
kubectl get cronjob sync-cloudflare-ips -n ingress-nginx
# Expected: SCHEDULE=0 3 * * *, ACTIVE=0

# 10. Manual trigger để test
kubectl create job --from=cronjob/sync-cloudflare-ips manual-cf-sync -n ingress-nginx
kubectl logs job/manual-cf-sync -n ingress-nginx
# Expected: "ConfigMap patched successfully"

# 11. Verify ConfigMap đã update
kubectl get configmap ingress-nginx-controller -n ingress-nginx \
  -o jsonpath='{.data.whitelist-source-range}' | tr ',' '\n' | wc -l
# Expected: ~20-25 CIDR ranges
```

---

## 13. Cross-References

| Document | Liên quan |
|----------|-----------|
| `docs/deployment/network-and-egress.md` | Egress rules, network policies |
| `docs/deployment/env-and-secrets-matrix.md` | Cloudflare API token cho cert-manager (future) |
| `infra/helm/agentops-api/templates/ingress.yaml` | API ingress template |
| `infra/helm/agentops-api/templates/minio-ingress.yaml` | S3 proxy ingress |
| `infra/helm/agentops-ui/templates/ingress.yaml` | UI ingress template |
| `infra/helm/bootstrap/values/ingress.values.yaml` | ingress-nginx Helm values |
| `infra/docker/ui-nginx.conf` | UI container nginx config (proxy, cache, SPA) |
| Cloudflare Dashboard | WAF, rate limit, cache, SSL settings |
