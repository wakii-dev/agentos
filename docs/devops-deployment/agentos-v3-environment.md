# AgentOS v3 — Chuẩn bị toàn bộ môi trường (CI · staging · prod trên FPT Cloud)

> **Đối tượng:** kỹ sư DevOps dựng môi trường từ đầu. Không cần đọc code.
> **Owner:** `KhoiPD@fpt.com` · **Ngày:** 2026-10-21 (sửa §5 GPU: card #1 một model, **card #2 nhiều tiến trình vLLM** — guard + reranker + embedding bake-off, ADR-0082 / spec `kb-v2-port` R-31; tier `decision` + `heavy` lên H100; đóng OQ-40) · **Bản HTML (có sơ đồ):** [`agentos-v3-environment.html`](agentos-v3-environment.html)
> **Sơ đồ:** 3 sơ đồ (thành phần · luồng CI · bố trí 2 card H100) nằm trong **bản HTML** — file MD này dùng bảng, không vẽ lại.

## Quy ước đọc

- Mọi số trong tài liệu này **lấy từ file thật trong repo** (chart/values/Dockerfile/CI), có ghi nguồn ở §12.
- Chỗ nào là phỏng đoán đều ghi **„ước tính, đo lại khi deploy"**. Không có số nào tự nghĩ ra.
- `agentos` = v3 (hệ mới). `agentops` = v2 (hệ cũ, đang chạy). **Hai hệ không dùng chung DB / bucket / realm / namespace** (ADR-0069 §1).
- Tên namespace mặc định: **`agentos`** (ứng dụng) · **`agentos-infra`** (middleware) · **`agentos-obs`** (quan sát, tuỳ chọn) · **`ingress-nginx`**.

---

## Mục lục

| § | Nội dung |
|---|---|
| 1 | Ba môi trường — phạm vi và khác biệt |
| 2 | Thành phần deployable trong cụm (bảng đầy đủ) |
| 3 | App phía máy người dùng (Cowork · Extension) + yêu cầu build |
| 4 | Middleware — bản đang dùng, yêu cầu prod, **cảnh báo `bitnamilegacy`** |
| 5 | GPU: 2 card H100 80GB độc lập trên FPT Cloud |
| 6 | CI — toolchain, service, danh sách job |
| 7 | Cấu hình & secret theo service (chỉ tên biến) |
| 8 | Ingress · mạng · bảo mật |
| 9 | Checklist DevOps theo thứ tự |
| 10 | Việc cần quyết / thiếu thông tin |
| 11 | Lệnh vận hành hay dùng · 11.1 sandbox local: issuer, CA local, máy thử Windows |
| 12 | Nguồn đã kiểm + các điểm ước tính |

---

## 1. Ba môi trường — phạm vi và khác biệt

| | **CI** | **Staging** | **Prod (FPT Cloud)** |
|---|---|---|---|
| Mục đích | chạy pipeline test/gate | E2E thật, nghiệm thu, diễn tập cutover | phục vụ người dùng |
| Hạ tầng | GitLab runner (docker) + service container | cụm k8s hoặc namespace riêng, **đủ middleware** | cụm k8s FPT Cloud + node pool GPU |
| DB | service container `pgvector/pgvector:pg16` (ephemeral) | PostgreSQL 16 + pgvector, PVC riêng | PostgreSQL 16 + pgvector HA + backup/PITR |
| LLM | không gọi model thật trong unit test | vLLM thật (dùng chung GPU với prod hoặc card riêng — cần quyết) | vLLM trên 2×H100 (card #1 = composer; card #2 = guard + reranker + embedding, §5) |
| Auth | không (test dùng double) | Keycloak realm `agentos` | Keycloak công ty, realm `agentos` |
| Ingress | không | có (host staging) | có (host prod + TLS thật) |
| `AGENTOS_DEV_AUTH` | không áp dụng | **0** | **0** |
| Secret | biến CI/CD của GitLab (masked + protected) | ESO → Vault, hoặc Secret thủ công | **ESO → Vault** (`externalSecrets.useExternalSecrets=true`) |
| CNI | — | **phải thực thi NetworkPolicy** (Calico/Cilium) | **phải thực thi NetworkPolicy** |

**Nguyên tắc chung (rules §5):**

1. **Chỉ PostgreSQL** — không có đường SQLite nào, cả runtime lẫn test.
2. **Không state trên file** — trạng thái vào DB, artifact vào MinIO/S3.
3. **`env.ci` của DevOps GitOps là nguồn duy nhất của cấu hình app** cho CI/prod. `kubectl patch configmap` hay `kubectl set env` một mình là **tạm**, bị revert ở lần redeploy sau.
4. **Direct-env trên Deployment thắng `envFrom` ConfigMap** — sửa một key mà pod không đổi thì kiểm cả 3 tầng: ConfigMap `.data` → `env:` literal trên Deployment → env thật trong pod.
5. Migration **idempotent**, chạy 2 lần không lỗi, qua `python -m services.runtime.migrate`.

---

## 2. Thành phần deployable trong cụm

Chart nằm ở `infra/helm/agentos-*`. Giá trị dưới đây là **mặc định trong chart** (`values.yaml`); overlay môi trường ghi đè.

> ⚠️ Mọi chart app đang mặc định `image.tag: dev` + `image.pullPolicy: Never` (dành cho kind + `kind load`). **Prod/staging phải ghi đè** `image.repository` (registry thật), `image.tag` (tag/digest phát hành) và `pullPolicy: IfNotPresent`. Overlay mẫu: `infra/helm/values-fpt-cloud.yaml` dùng `registry.fptcloud.com/agentos/agentos-api`.

### 2.1 Bảng thành phần

| # | Thành phần | Ngôn ngữ · runtime | Image gốc (Dockerfile) | Cổng | Replica (chart) | Request CPU/RAM | Limit CPU/RAM | Probe | PVC | Phụ thuộc |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **agentos-api** | Python 3.12 · Granian 2.8.4 (ASGI) | `harbor.frt.vn/frt/python:3.12-slim` | **8000** HTTP (cả `/metrics`) | 2 — **HPA bật**: min 2 / max 10, CPU 70% · Mem 80% | 500m / 384Mi | 1500m / 3Gi | readiness `GET /health` 5s/5s/to3s/f3 · liveness `GET /health` 15s/10s/to5s/f6 | không (`AGENTOS_DATA_DIR=/tmp/agentos`) | PostgreSQL · Redis · Temporal · Keycloak · MinIO · endpoint LLM · browser pool |
| 2 | **agentos-worker** (Temporal) | Python 3.12 · temporalio 1.36.1 · `tini` PID1 · uid 1000 | `harbor.frt.vn/frt/python:3.12-slim` | **9100** metrics · **9101** health | 1 — **HPA bật**: min 2 / max 5 (scale-down 600s, 1 pod / 300s) | 250m / 2Gi | 2 CPU / 8Gi | readiness `/health:9101` 10s/5s/to3s/f3 · **startup** `/health` 5s×40 = **200s** · liveness 20s/10s/to5s/f10 | không | PostgreSQL · Temporal · Redis · MinIO · Keycloak · LLM |
| 3 | **agentos-worker-browser** (browser pool) | Playwright 1.59.0 `run-server` + Chromium headless | **dùng chung image `agentos-worker`** | **9333** ws | 1 (cùng chart worker) | 100m / 512Mi | 1000m / 2Gi | `tcpSocket 9333`: readiness 10s/10s/f3 · liveness 30s/15s/f3 | không; `emptyDir` memory `/dev/shm` **256Mi** | gọi từ `agentos-api` + `agentos-worker` |
| 4 | **agentos-ui-v2** (Portal) | build Node 20 → nginx | build `harbor.frt.vn/frt/node:20-alpine` → runtime `harbor.frt.vn/frt/nginx:1.28-alpine` | **80** | 1 | 25m / 32Mi | — CPU / 128Mi | **chưa có probe trong chart → phải thêm trước prod** | không | proxy `/api` → `agentos-api`; `/config.js` sinh từ env lúc start |
| 5 | **agentos-bff** | Node 24 · Fastify 5.12.7 · openid-client 6.8.8 · ioredis 6 | `harbor.frt.vn/frt/node:24-alpine` | **8081** | **2** (yêu cầu, không phải ước lượng: BFF chết = web chết) | 50m / 96Mi | 500m / 384Mi | readiness `/healthz` 3s/10s/to2s/f3 · liveness 10s/20s/to2s/f3 | không (rootfs read-only) | `agentos-api:8000` · Redis:6379 · Keycloak |
| 6 | **agentos-edge-gateway** | Rust · axum 0.8.9 + tokio 1.53 (binary tĩnh musl) | build `rust:1-alpine` → runtime `alpine:3.23` | **8080** (WSS `/edge/connect`) | **2** (yêu cầu: lease phải chuyển được pod khi 1 pod chết) | 25m / 32Mi | 500m / 192Mi | readiness `/healthz` 2s/10s/to2s/f3 · liveness 5s/20s/to2s/f3 | không (rootfs read-only, **không cả `/tmp`**) | `agentos-api:8000` là upstream duy nhất (T-7 thêm Redis) |
| 7 | **agentos-codegen-sandbox** | Job một lần · Python 3.12-slim + pandas/numpy · uid **65534** | runner `agentos-codegen-runner` từ `python:3.12-slim` | — | 1 Job / lần chạy | — | — | — | không | **gVisor**: `RuntimeClass gvisor` handler `runsc` + `nodeSelector sandbox.gke.io/runtime=gvisor`; NetworkPolicy **deny-all** (in+out) |
| 8 | **cowork-updates** (feed cập nhật app) | nginx | `nginxinc/nginx-unprivileged:1.29-alpine` (pin tag **+ digest**) · uid 101 | **8080** container (Service 80) | 1 | 10m / 16Mi | — / 64Mi | readiness `/healthz` 2s/10s · liveness 5s/20s | không (`emptyDir` `/tmp`, `/var/cache/nginx`) | MinIO:9000, bucket `cowork-releases` prefix `updates/` |

### 2.2 Ghi chú vận hành theo thành phần

**agentos-api**
- `PodDisruptionBudget minAvailable: 1`; `strategy: RollingUpdate` (maxUnavailable 0 / maxSurge 1) ⇒ rollout không downtime.
- `hostNetwork: false` (đừng bật lại: pod lấy IP node làm vỡ NetworkPolicy theo label và chặn multi-replica).
- `GRANIAN_WORKERS` mặc định **1** — đây là **fail-safe, không phải số hiệu năng**: đường ghi/replay recording còn giữ state theo process. Nâng chỉ khi môi trường đó không dùng recording.
- **Migration khi deploy:** chart có Job hook `helm.sh/hook: pre-install,pre-upgrade` (`hook-weight -5`, `activeDeadlineSeconds 600`, `backoffLimit 1`) chạy `python -m services.runtime.migrate`. Helm **chờ** job xong mới roll Deployment; job fail ⇒ `helm upgrade` fail. Ngoài ra pod có initContainer `migrate-db` + `seed-db`.
- **Lần install ĐẦU TIÊN**: hook chạy trước khi Secret (non-hook) tồn tại ⇒ dùng `--no-hooks` cho lần đầu (bootstrap kind làm đúng vậy), hoặc chạy lại Job sau khi ESO đã tạo Secret.

**agentos-worker**
- `terminationGracePeriodSeconds: 330` = graceful shutdown của worker (300s) + 30s dự phòng. **Hạ xuống dưới 300s sẽ SIGKILL giữa activity.**
- `AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES: 4` — một activity ghi trình duyệt khởi động Chromium (~1,3 GB).
- Chart roll **cả** `agentos-worker` lẫn `agentos-worker-browser` (cùng chart, cùng image).

**agentos-worker-browser**
- `readOnlyRootFilesystem: false` **có chủ đích** (Chromium cần ghi profile/cache/sandbox).
- `tcpSocket` chỉ chứng minh cổng mở, **không** phát hiện pool bị treo; phát hiện treo là việc của phía app.
- NetworkPolicy của pool chỉ cho `agentos-api` + `agentos-worker` (ns `agentos`). Trên **kindnet** policy này chặn sai ⇒ dev tắt; **giữ bật ở CI/staging/prod có CNI thật**.
- **Pool là opt-in, mặc định TẮT** (`recording_isolation_enabled=False` trong code). Pod pool chạy nhưng api/worker **chưa dùng** tới khi đặt cả hai biến trong `env.ci` của **api và worker**: `AGENTOS_RECORDING_ISOLATION_ENABLED: 'true'` và `AGENTOS_BROWSER_POOL_WS_ENDPOINT: 'ws://<tên Service pool>:9333/'`. Bật cờ mà thiếu endpoint ⇒ api từ chối ghi thao tác (fail-loud, cố ý).
- ⚠️ **Tên Service pool khác nhau theo môi trường:** chart repo đặt `agentos-worker-browser`, còn CI (pipeline DevOps) đặt **`agentos-browser-worker`**. Lấy đúng tên bằng `kubectl -n <ns> get svc | grep -i browser` trước khi điền endpoint.

**agentos-codegen-sandbox**
- Node phải cài `runsc` + `containerd-shim-runsc-v1`. Nếu không: pod **không schedule được** — đó là trạng thái fail-closed mong muốn, không phải lỗi.
- NetworkPolicy deny-all **cần CNI thực thi**; harness còn tự kiểm mạng lúc chạy và từ chối chạy nếu mạng thông.

**cowork-updates**
- Đây là **manifest thuần** (`infra/k8s/local/cowork-updates.yaml`), **chưa có Helm chart** — nếu muốn dùng cho staging/prod phải đóng chart hoặc đưa vào GitOps.
- Hai lớp chặn ghi: `limit_except GET HEAD { deny all; }` ở nginx **và** bucket policy chỉ cấp `s3:GetObject` trên `updates/*`.

---

## 3. App phía máy người dùng + yêu cầu build

| | **RAI Cowork** (desktop) | **Extension trình duyệt** |
|---|---|---|
| Nguồn | `apps/cowork` (Tauri 2, Rust edition 2024), bản **0.1.8** | `apps/cowork-extension` |
| Dạng | app macOS/Windows (bundle `.app` / installer) | **Chrome MV3** (`manifest_version: 3`), `minimum_chrome_version: 136` |
| Quyền | keychain OS giữ refresh/offline token; đăng nhập **PKCE** | `debugger`, `downloads`, `nativeMessaging`; `optional_host_permissions: https://*/*` |
| Kết nối | WSS outbound tới `/edge/connect` + gọi `/api`, `/bff` | điều khiển qua native messaging từ Cowork host |
| **Runner build** | **macOS runner** cho bản mac · **Windows runner** cho bản Windows (cross-build không làm được) | Node (bundler `build.mjs`) — chạy được trên runner Linux |
| **Rust** | `Cargo.toml` khai `rust-version = "1.85"` nhưng **tauri 2.12.4 cần 1.90** và **keyring 4.2.0 cần 1.88** ⇒ dùng **Rust stable ≥ 1.90** (nợ **TD-0520**: MSRV khai không đạt được) | — |
| **Ký số** | hiện **ad-hoc** (`APPLE_SIGNING_IDENTITY=-`) → Gatekeeper vẫn cảnh báo khi copy sang máy khác. Cần **Apple Developer ID + notarization** và **Windows Authenticode** ⇒ **OQ-39**, đang **chặn T-21 (ký số + phân phối)** | kênh phân phối chưa chốt (Web Store nội bộ / enterprise policy) |
| CI hiện có | **không** — job `rust-checks` chỉ build `services/edge-gateway`; `apps/cowork/src-tauri` **không** build trong CI vì cần GTK/WebKit trên Linux (nợ **TD-0423**) | không có job |
| Phân phối bản mới | feed Tauri v2 static JSON: `latest.json` + `<app>.app.tar.gz` + `.sig`, publish bằng `scripts/cowork-release.sh` vào MinIO bucket `cowork-releases/updates/`, phục vụ qua `cowork-updates` tại `/cowork/updates/` | — |

**Thứ tự publish là bắt buộc:** upload artifact **trước**, `latest.json` **sau** — để feed không bao giờ quảng cáo một bản chưa tải được.

---

## 4. Middleware

### 4.1 Bản đang dùng (bootstrap `infra/helm/bootstrap/install-all.sh`) và yêu cầu prod

| Thành phần | Chart · bản | Image | Cấu hình local (kind) | Yêu cầu prod |
|---|---|---|---|---|
| **PostgreSQL 16 + pgvector** | `bitnami/postgresql` **18.6.6** | **tự build** `agentos/postgresql-pgvector:16.4-pgvector0.8.2`, base `bitnamilegacy/postgresql:16.4.0-debian-12-r0`, pgvector **v0.8.2** | PVC **2Gi**, req 100m/256Mi, limit RAM 1Gi, 1 pod | **HA** (replica/pooler) + backup/PITR + pin `@sha256`; dung lượng: overlay FPT Cloud **50Gi**, AI Factory **100Gi**, base pgvector 20Gi (**ước tính theo overlay, đo lại theo khối lượng KB/recording thật**). Phải bật `metrics.enabled` cho Prometheus |
| | | | **3 database trên cùng instance**: `agentos`, `temporal`, `temporal_visibility` | Keycloak có **database riêng** (`keycloak`) |
| | | | 2 bước **cần superuser**: `CREATE EXTENSION vector` + `ALTER ROLE agentos CREATEROLE` (bật sandbox `domain_reader`/`domain_writer`) | Phải giữ 2 bước này, nếu không: vector search tắt âm thầm + tính năng cô lập domain tắt âm thầm |
| **Keycloak** | `bitnami/keycloak` (**25.2.0**) | `bitnamilegacy/keycloak` + `bitnamilegacy/keycloak-config-cli` + sub-chart PG `bitnamilegacy/postgresql` | realm `agentos` import từ ConfigMap `keycloak-realm`; `tls.enabled=false` (TLS ở ingress); `proxyHeaders: xforwarded`; `production: false`; PVC PG 1Gi | realm `agentos` trên **Keycloak công ty**; `production: true`; **`proxyHeaders` là load-bearing** — thiếu thì cookie login mất `Secure` và login **không hoàn tất, log không nói gì**. Realm prod **chưa có user** (danh tính đến từ ETL v2→v3) ⇒ **OQ-41** |
| **Temporal** | `temporal/temporal` **1.7.0** | ảnh của chart | **PG-only** (không Cassandra), `numHistoryShards: 4` (**bất biến sau install đầu**), role `temporal` (CREATEDB), `maxConns 8`/datastore, retention **3d**, mỗi role 1 replica, `web` + `admintools` bật | mỗi role ≥ 2 replica; retention theo chính sách thật (3d là giá trị dev); **không** thêm khoá `cassandra:`/`postgresql:`/`prometheus:` vào values (chart ≥1.0.0-rc.2 fail chỉ vì khoá tồn tại) |
| **MinIO / S3** | `bitnami/minio` standalone | `bitnamilegacy/minio` + `minio-client` + `minio-object-browser` | bucket `agentos-artifacts`; console **tắt**; PVC 2Gi | S3 thật (overlay FPT Cloud: `https://s3.fptcloud.com`) hoặc MinIO HA; **`AGENTOS_S3_EXTERNAL_URL` phải là host mà máy ngoài cụm dial được** (presigned URL dùng host này); thêm bucket `cowork-releases` nếu dùng feed Cowork |
| **Redis** | manifest `infra/k8s/local/redis.yaml` | `redis:7-alpine` | `maxmemory 256mb`, `allkeys-lru`, **không persistence**, 1 pod | Cần HA. **Nhưng** client SSE pub/sub **chưa Sentinel-aware** (**TD-0344**) ⇒ cổng an toàn để nâng replica api vẫn mở (xem §10) |
| **OTel Collector** | `open-telemetry/opentelemetry-collector` | `otel/opentelemetry-collector-contrib` | mode `deployment`, receiver OTLP **4317/4318**, exporter **`debug`** (in ra stdout) | **phải đổi exporter** sang backend thật; preset hostMetrics/kubeletMetrics đang tắt |
| **ingress-nginx** | `ingress-nginx/ingress-nginx` | ảnh của chart | NodePort 30080/30443 + `hostPort` 80/443, `admissionWebhooks` tắt, `allowSnippetAnnotations: false` | LoadBalancer thật; **giữ `allowSnippetAnnotations: false`** (CVE-2021-25742) — mọi luật chặn đã viết bằng annotation thường |
| **kube-prometheus-stack** (tuỳ chọn) | `prometheus-community/kube-prometheus-stack` **92.3.0** | ảnh của chart | ns `agentos-obs`, chạy bằng `infra/observability/install-kube-prometheus-stack.sh` (**không tự chạy**) | cài trước nếu muốn bật `serviceMonitor` của vLLM; kèm PodMonitor/ServiceMonitor + SLO rules trong `infra/observability/` |

### 4.2 ⚠️ CẢNH BÁO: image `bitnamilegacy/*` không còn được vá bảo mật

**Hiện trạng đã kiểm:** repo đang trỏ `bitnamilegacy/*` ở **4 chỗ**:

| Chỗ | File |
|---|---|
| Keycloak + keycloak-config-cli + PG của Keycloak | `infra/helm/bootstrap/values/keycloak.values.yaml` |
| MinIO + minio-client + minio-object-browser | `infra/helm/bootstrap/values/minio.values.yaml` |
| **Base của image pgvector tự build** | `infra/postgres/pgvector.Dockerfile` (`ARG BITNAMI_BASE=bitnamilegacy/postgresql:16.4.0-debian-12-r0`) |
| (kéo theo) chart `postgresql` phải bật `global.security.allowInsecureImages: true` để chấp nhận repo non-Bitnami | `bootstrap/values/postgres.values.yaml`, `keycloak.values.yaml`, `minio.values.yaml` |

**Vấn đề:** Bitnami bỏ tag-có-version khỏi `docker.io/bitnami` (thay đổi catalog 8/2025) và chuyển ảnh cũ sang `docker.io/bitnamilegacy`. **`bitnamilegacy` là kho đóng băng — không nhận bản vá CVE mới.** Dùng nguyên trạng cho prod nghĩa là chạy Keycloak / MinIO / PostgreSQL trên base image không còn được vá.

**Đề nghị (chọn 1, cần quyết — xem §10):**

1. **Mirror + pin + quét** (nhanh nhất): mirror 4 ảnh trên vào **`harbor.frt.vn`**, pin bằng `@sha256`, bật quét Trivy/Grype định kỳ, chấp nhận rủi ro có văn bản và đặt hạn thay thế. `allowInsecureImages` vẫn cần vì repo khác Bitnami.
2. **Chuyển sang upstream chính chủ** (bền hơn, nhiều việc hơn): Keycloak → chart/image `keycloak/keycloak`; MinIO → `minio/minio` (hoặc S3 FPT Cloud, bỏ MinIO khỏi prod); PostgreSQL → **CloudNativePG** hoặc PG managed của FPT Cloud + `CREATE EXTENSION vector` (xem `infra/helm/postgres/README.md` "Track B").
3. **Bitnami Secure Images** (có phí) — giữ nguyên chart/values, đổi registry.

Trong mọi phương án: image pgvector **tự build** phải được **push lên registry của môi trường** và pin digest (`infra/helm/postgres/pgvector.base.values.yaml` đã ghi rõ "prod: pin by @sha256 digest"); hiện nó chỉ `kind load` vào cụm local, **chưa publish**.

---

## 5. GPU: 2 card H100 80GB độc lập trên FPT Cloud

> **Card #1 = `google/gemma-4-26B-A4B-it`** (tier `light` · `standard` · `vision` · `decision` · `heavy`), một model, không đổi.
> **Card #2 = nhiều tiến trình vLLM trên cùng một card:** guard `google/gemma-4-E4B-it` + reranker `BAAI/bge-reranker-v2-m3` (pha 1) + embedding cho bake-off (pha 2), mỗi model một Helm release, chia card bằng `--gpu-memory-utilization`.
> *(Quyết định B 2026-10-21, spec `docs/specs/kb-v2-port.html` OQ-1 / R-31, ADR-0082 — **thay** luật cũ "1 model mỗi card" cho card #2. Không MIG.)*

Chart dùng chung: `infra/helm/vllm` — **một chart, cài nhiều lần, mỗi vai trò một Helm release**. **Tên release = tên Service** mà api/worker trỏ tới.
Runbook chi tiết: `docs/runbook/vllm-selfhost.md` (lưu ý: runbook viết theo tên **v2** `ho-agentops*`/`agentops-vllm-*`; với v3 đổi thành `agentos`/`agentos-infra`/`agentos-vllm-*`).

> **Trạng thái:** chart đã **chuẩn bị + verify bằng `helm lint` / `helm template`**, **chưa từng chạy trên GPU thật trong cụm** (repo không có GPU). Mọi số VRAM / cold-start / concurrency dưới đây là **ước tính, đo lại khi deploy**. Nợ đang mở: **TD-0306** (prod chưa có endpoint LLM self-host).

> **Hiện trạng CI (đã kiểm 2026-10-21):** CI đang dùng **endpoint H100 bên ngoài cụm** `http://10.206.137.95:8090/v1` (không cần API key). `/v1/models` trả `google/gemma-4-E4B-it`, `gemma-4-e4b`, `google/gemma-4-26B-A4B-it`, `gemma-4-26b`. api **và** worker trỏ cả 6 tier (`light` · `standard` · `vision` · `decision` · `heavy` · `guard`) vào đó, model `google/gemma-4-26B-A4B-it` (riêng `guard` = `google/gemma-4-E4B-it`), `LLM_EXTRA_BODY_*={"reasoning_effort":"none"}`. Kind local (nhánh `fix/v3-local-llm-h100`) dùng **cùng endpoint** ⇒ **FPT AI Marketplace không còn dùng ở đâu nữa**.
> Đường chart in-cluster dưới đây (`agentos-vllm-composer` / `agentos-vllm-guard` / `agentos-vllm-reranker` / `agentos-vllm-embedding-*`) **vẫn là cách cài các model vào cụm**. Endpoint H100 ngoài cụm hiện **chưa** phục vụ reranker/embedding (DevOps thêm khi làm pha 1/2; kind trỏ cùng endpoint với CI, R-31). `LLM_BASE_URL_*` phải trỏ vào **cái nào đang chạy thật** (endpoint H100 ngoài cụm **hoặc** Service in-cluster) — không trỏ cả hai lẫn lộn.

### 5.1 Phân bổ 2 card

| | **Card #1 — Composer** | **Card #2 — Guard (+ reranker + embedding, xem 5.3)** |
|---|---|---|
| Helm release | `agentos-vllm-composer` | `agentos-vllm-guard` + `agentos-vllm-reranker` (pha 1) + `agentos-vllm-embedding-*` (pha 2) |
| Values | `infra/helm/vllm/values-composer.yaml` | `values-guard.yaml` · `values-reranker.yaml` · `values-embedding-bge-m3.yaml` · `values-embedding-qwen3-0-6b.yaml` |
| Model | `google/gemma-4-26B-A4B-it` (`--served-model-name` giống hệt) — **duy nhất** trên card | guard `google/gemma-4-E4B-it` (+ các model ở 5.3) |
| Lượng tử hoá | `--quantization fp8` (FP8 động từ checkpoint bf16) | **không** (bf16, model nhỏ) |
| Tier phục vụ | `light` · `standard` · `vision` · `decision` · `heavy` (`values-composer.yaml` chỉ ghi chú 3 tier đầu; `decision` + `heavy` dùng **cùng model, cùng endpoint** — xem 5.4) | `guard` (an toàn nội dung in/out) |
| `--max-model-len` | 32768 | 8192 |
| `--max-num-seqs` | 64 (cap của scheduler, **không** phải cap bộ nhớ) | 128 (prompt ngắn, `max_tokens=32`) |
| `--gpu-memory-utilization` | 0.90 | **0.45** (trước là 0.90 khi guard chạy một mình) |
| `--tensor-parallel-size` | 1 (1×H100 80GB đủ cho FP8) | 1 |
| `--enable-prefix-caching` | bật | bật (prefix của prompt guard lặp nhiều) |
| `--speculative-config` | **tắt** — chưa xác nhận Gemma 4 có MTP weights | tắt |
| PVC model-cache | **120Gi** | **40Gi** (guard) + 10Gi mỗi release reranker/embedding |
| Host CPU/RAM | req 4 CPU / 32Gi · limit 8 CPU / 64Gi | guard req 2 CPU / 12Gi · limit 4 CPU / 24Gi; reranker/embedding req 1 CPU / 4Gi · limit 2 CPU / 8Gi |
| `/dev/shm` | 8Gi (memory-backed) | tắt |
| GPU | `nvidia.com/gpu: 1` (đặt cả ở requests **và** limits) | `nvidia.com/gpu: 1` **mỗi pod** ⇒ node card #2 phải bật **chia sẻ GPU** của device plugin (5.5) |
| Probe | `/health` — **startup 120×10s = 20 phút** (lần đầu tải vài chục GB), readiness 10s/to5s/f3, liveness 15s/to5s/f6 | giống (reranker/embedding startup 60×10s) |
| PDB | `minAvailable: 1` | `minAvailable: 1` |

### 5.2 Ước tính VRAM card #1 (ước tính, đo lại khi deploy)

| | Số |
|---|---|
| VRAM card | 80 GB |
| Usable @ `gpu-memory-utilization 0.90` | ~72 GB |
| Trọng số composer FP8 | ~26 GB (bf16 sẽ ~52 GB) |
| Ngân sách KV còn lại | **~40 GB** (sau khi trừ overhead CUDA graph + activation ~4–8 GB) |
| Lượt KB ngắn (~1,6k token) | **~130 chuỗi đồng thời** |
| Context đầy 32k | ~6–7 chuỗi đồng thời |

**Số thật lấy ở đâu:** vLLM in ra lúc boot — `GPU KV cache size: … tokens`, `Maximum concurrency for … tokens per request: …x`, `# GPU blocks: N`. **Dùng log đó, không dùng bảng trên.** Rồi mới đặt `maxNumSeqs` + `gpuMemoryUtilization` theo load test.

```bash
kubectl -n agentos-infra logs deploy/agentos-vllm-composer \
  | grep -iE "GPU KV cache size|Maximum concurrency|# GPU blocks|Started server"
```

### 5.3 Card #2 — nhiều tiến trình vLLM (guard + reranker + embedding)

Mỗi model một tiến trình vLLM, một Helm release, một Service. `--gpu-memory-utilization` là **phần của cả card 80 GB** mà tiến trình được dùng; tổng các phần phải **≤ 0,80**.

**Ngân sách bộ nhớ (ước tính — đo lại khi deploy):**

| Release | Model | Trọng số (bf16) | `--gpu-memory-utilization` | ≈ GB | Endpoint | Pha |
|---|---|---|---|---|---|---|
| `agentos-vllm-guard` | `google/gemma-4-E4B-it` | ≈ 16 GB | **0.45** | ≈ 36 | `/v1/chat/completions` | có sẵn |
| `agentos-vllm-reranker` | `BAAI/bge-reranker-v2-m3` (568M, rev `953dc6f6…`) | ≈ 1,1–1,2 GB | **0.08** | ≈ 6,4 | `/v1/rerank` | **1 — cài ngay** |
| `agentos-vllm-embedding-bge-m3` | `BAAI/bge-m3` (rev `5617a9f6…`) | ≈ 1,1–1,2 GB | **0.08** | ≈ 6,4 | `/v1/embeddings` | 2 — bake-off |
| `agentos-vllm-embedding-qwen3-0-6b` | `Qwen/Qwen3-Embedding-0.6B` (rev `97b0c614…`) | ≈ 1,2 GB | **0.08** | ≈ 6,4 | `/v1/embeddings` | 2 — bake-off |
| **Tổng** | | | **0.69** | ≈ 55 | | headroom ≈ 0,31 (CUDA context mỗi tiến trình + phân mảnh) |

- **Pha 1:** guard + reranker = **0.53**. **Pha 2:** thêm 2 ứng viên embedding cho bake-off = **0.69**; sau bake-off **giữ 1 hoặc 0** release embedding (`helm uninstall` bên thua) ⇒ 0.61 hoặc 0.53. Baseline `intfloat/multilingual-e5-base` (768 chiều) **vẫn chạy CPU trong image** api/worker, không cài lên card.
- Reranker/embedding chạy **pooling runner** (`--runner pooling`, Context7 `/vllm-project/vllm` 2026-10-21) và ghim commit HF bằng `--revision`. Không gated ⇒ không cần secret `vllm-hf-token`.
- **Khởi động tuần tự, không song song.** vLLM đo bộ nhớ trống lúc boot để dựng KV cache; boot cùng lúc thì các tiến trình đo sai lẫn nhau. Thứ tự: guard → chờ Ready → reranker → chờ Ready → embedding. Dùng `helm install --wait` từng release. Restart một release lẻ khi các release khác đang chạy là bình thường (phần của nó vẫn còn trống).
- **Chia compute khi tải.** Ba tiến trình dùng chung SM của một card; rerank/embedding chạy lô sẽ tranh với guard (đường latency-critical). Cổng nghiệm thu: **p95 guard khi có tải rerank + embedding đồng thời ≤ 1,1 × p95 khi chạy một mình**. Re-embed hàng loạt (`services/runtime/knowledge/reembed.py`, backfill ingest) chạy **ngoài giờ cao điểm**; `--max-num-seqs` của reranker (64) / embedding (32) là núm hạ tải. Trượt cổng ⇒ hạ batch cap trước, sau đó mới hỏi B về card #3.
- **Không có cô lập bộ nhớ bằng phần cứng** (không MIG): một release đặt `gpuMemoryUtilization` quá tay làm release khác **không boot được** (fail loud lúc boot). Sửa số trong values, không sửa tay trên pod.

> ⚠️ **Đổi model embedding là việc có dây dưa, không phải đổi biến:** `AGENTOS_EMBEDDING_MODEL` / `_REVISION` / `_DIM` phải khớp nhau **và** khớp chiều cột vector trong pgvector, rồi phải **re-embed toàn bộ KB** (`services/runtime/knowledge/reembed.py`). Luật chọn: giữ e5-base trừ khi ứng viên thắng strict golden **và** recall vượt nhiễu (±1 điểm) — ADR-0082 §5, spec `kb-v2-port` §Design-3. Chiều mới (1024) ⇒ migration cột mới + re-embed + swap.

| | **Hiện trạng** | **Ngoài 2 card này** |
|---|---|---|
| Bake-off composer | **không deploy** trên 2 card này | **tương lai — cần spec riêng + GPU thêm.** Ứng viên **Qwen3.8-27B**, **Gemma 4 31B**; quyết theo golden gate ADR-0057 |

### 5.4 Tier `decision` và `heavy` (cùng card #1)

- Tier `decision` cần **logprobs** ⇒ chỉ chạy được qua provider `openai_compat`. **Đã kiểm 2026-10-21 trên endpoint H100:** `logprobs=true`, `top_logprobs=20` trả token `C`, bytes `[67]`, đủ 20 ứng viên.
- Mặc định **TẮT**; công tắc riêng `LLM_DECISION_ENABLED` tách khỏi cấu hình routing, để stage endpoint trước rồi bật sau trong một bước review được.
- Tier `heavy` **đã rời Anthropic, chạy trên H100** (B loại nhà cung cấp ngoài, 2026-10-21). `env.ci` của CI đã đặt `LLM_*_HEAVY` trỏ H100.
- **OQ-40 đã đóng** (2026-10-21): tier `decision` chạy trên H100, logprobs đã verify.

### 5.5 Yêu cầu nền tảng (phải có trước khi `helm install vllm`)

| ☐ | Việc |
|---|---|
| ☐ | **Driver NVIDIA + container toolkit** trên node GPU |
| ☐ | **NVIDIA device plugin** → `nvidia.com/gpu` hiện ra là extended resource schedulable |
| ☐ | **Node label** để nodeSelector bám (mẫu trong values: `nvidia.com/gpu.product: NVIDIA-H100-80GB-HBM3`) + một label phân biệt **card #2** (ví dụ `agentos.fpt/gpu-card: "2"` — tên label do DevOps chọn) để guard/reranker/embedding cùng rơi vào card #2. **Không chia MIG** |
| ☐ | **Chia sẻ GPU trên node card #2** (NVIDIA device plugin **time-slicing** hoặc **MPS**, số bản sao ≥ số release card #2, tối đa 4): mỗi pod xin `nvidia.com/gpu: 1`, mặc định device plugin chỉ cấp card cho **1** pod. Card #1 giữ cấp nguyên card |
| ☐ | **Taint** node GPU (mẫu: `nvidia.com/gpu=…:NoSchedule`) + **toleration** truyền vào chart |
| ☐ | `RuntimeClass nvidia` nếu cụm yêu cầu → `--set runtimeClassName=nvidia` |
| ☐ | **StorageClass** cho PVC model-cache (**120Gi** composer + **40Gi** guard + **10Gi** mỗi release reranker/embedding), `accessMode: ReadWriteOnce` → `--set persistence.storageClass=<sc>` |
| ☐ | **Secret `vllm-hf-token`** (Gemma là model gated). **Chart không template Secret** — tạo tay 1 lần: `kubectl -n agentos-infra create secret generic vllm-hf-token --from-literal=token=<HF_TOKEN>` |
| ☐ | **Mirror model** nếu cụm chặn egress: NetworkPolicy của chart chỉ quản **ingress** (egress default-allow để kéo weights từ HF). Cụm khoá chặt ⇒ mở egress tới mirror HF **hoặc** pre-seed sẵn PVC |
| ☐ | **Mạng từ ns app tới vLLM**: NetworkPolicy của chart cho ingress **chỉ** từ ns `agentos`, pod `agentos-api` + `agentos-worker`. Endpoint **không có auth** khi `apiKey.enabled=false` ⇒ **NetworkPolicy chính là access control**. **Không** expose vLLM qua ingress |
| ☐ | Phía api/worker: `networkPolicy.extraEgress` phải cho phép ns/port của vLLM (NetworkPolicy xét trên IP endpoint sau DNAT) |
| ☐ | Nếu bật `serviceMonitor.enabled=true` thì **phải bật cùng lúc** `networkPolicy.monitoring.enabled=true` — vLLM phục vụ `/metrics` **trên cùng cổng inference** |

### 5.6 Biến phải set trong `env.ci` (api **và** worker, cùng một lần)

Chart **cố tình không ship default** cho `light`/`standard`/`vision`/`decision`/`heavy` ⇒ unset sẽ rơi về **default trong code = Anthropic** — **trái quyết định B** (không dùng nhà cung cấp ngoài) ⇒ phải set đủ cả 6 tier. Tier `guard` **không có default base_url** ⇒ thiếu là **fail loud** (đúng ý muốn).

| Biến | Giá trị cần đặt (dạng) |
|---|---|
| `LLM_PROVIDER_{LIGHT,STANDARD,VISION,DECISION,HEAVY}` | `openai_compat` |
| `LLM_BASE_URL_{LIGHT,STANDARD,VISION,DECISION,HEAVY}` | in-cluster `http://agentos-vllm-composer.agentos-infra.svc.cluster.local:8000/v1` **hoặc** (CI hiện tại) `http://10.206.137.95:8090/v1` — trỏ cái đang chạy thật |
| `LLM_MODEL_{LIGHT,STANDARD,VISION,DECISION,HEAVY}` | `google/gemma-4-26B-A4B-it` (= `model.servedName`) |
| `LLM_EXTRA_BODY_{LIGHT,STANDARD,VISION,DECISION,HEAVY}` | JSON object tắt thinking: `{"reasoning_effort":"none"}` |
| `LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}` | `json_schema` (endpoint H100 vLLM ép JSON schema qua `response_format`, ADR-0092) · mặc định `none`; giá trị khác ⇒ **raise** |
| `LLM_DECISION_ENABLED` | bật khi đã stage endpoint (mặc định tắt, 5.4) |
| `LLM_IMAGE_MODE_VISION` | `url` (vLLM tự fetch được URL công khai) |
| `LLM_PROVIDER_GUARD` / `LLM_BASE_URL_GUARD` / `LLM_MODEL_GUARD` / `LLM_EXTRA_BODY_GUARD` | `openai_compat` / `…agentos-vllm-guard…:8000/v1` (hoặc CI hiện tại `http://10.206.137.95:8090/v1`) / `google/gemma-4-E4B-it` / `{"reasoning_effort":"none"}` |
| `AGENTOS_RERANK_BACKEND` / `AGENTOS_RERANK_BASE_URL` / `AGENTOS_RERANK_MODEL` | `vllm` / `http://agentos-vllm-reranker.agentos-infra.svc.cluster.local:8000` (hoặc endpoint H100 ngoài cụm khi DevOps mở) / `BAAI/bge-reranker-v2-m3` — **pha 1**; khoá do T-3 của spec `kb-v2-port` khai báo, admin UI chỉnh được tham số không bí mật (env chỉ seed) |
| `AGENTOS_EMBEDDING_BACKEND` / `AGENTOS_EMBEDDING_BASE_URL` | giữ `local` (e5-base CPU) cho tới khi B chọn người thắng bake-off; khi đổi: `openai_compat` + `…agentos-vllm-embedding-<ứng viên>…:8000/v1` (tên `_BASE_URL` chờ T-3/T-8 chốt) |
| `LLM_API_KEY_<TIER>` | **chỉ khi endpoint có auth** (endpoint H100 hiện tại **không cần**) — đây là **credential**, đi qua Vault/ESO, **không bao giờ** vào `env.ci`/ConfigMap |

**3 luật khi flip:**
1. Sửa **api và worker cùng lúc** (worker dùng chung code LLM: scoring, agent, guard).
2. `kubectl set env` / `patch` một mình là **tạm** — phải commit vào `env.ci`, không thì redeploy revert.
3. Verify **3 tầng**: ConfigMap `.data` → `env:` literal trên Deployment → env thật trong pod (`kubectl exec … -- sh -c 'echo $LLM_BASE_URL_STANDARD'`).

`LLM_EXTRA_BODY_<TIER>` phải là **JSON object hợp lệ**; sai cú pháp ⇒ **raise** (một "tắt thinking" bị nuốt im lặng làm mỗi lượt chậm gấp nhiều lần). Các khoá do gateway sở hữu (`model`, `messages`, `stream`, `stream_options`, `max_tokens`, `tools`, `tool_choice`, `response_format`) **bị từ chối**, không merge.

`LLM_STRUCTURED_OUTPUT_<TIER>` (ADR-0092) khai **năng lực** của endpoint: `json_schema` = endpoint ép schema gửi qua `response_format: {"type":"json_schema",…}` (vLLM guided decoding); `none` (mặc định, vd ollama trả 501) = gateway bỏ `response_format`, dùng forced tool + phục hồi TD-0310. Chỉ caller tự opt-in mới dùng (hiện: trích xuất Dạy việc v2); KB và tính năng khác không đổi. `response_format` vẫn là khoá gateway, không đặt qua `LLM_EXTRA_BODY_*`.

### 5.7 Cổng nghiệm thu trước khi cắt traffic sang vLLM (runbook §6 / ADR-0057)

| ☐ | Tiêu chí |
|---|---|
| ☐ | Golden full chạy **model thật qua ingress thật** (không `uvicorn`/`pytest`/TestClient — những cái đó bỏ qua ingress/SSE/auth ⇒ false-pass) |
| ☐ | **Verdict accuracy ≥ số trong ADR-0057** (fair-compare ≈ **91,4%**, ±1 điểm) |
| ☐ | **0 leak** · **100% câu trả lời có trích dẫn** |
| ☐ | **Guard bake-off đạt R-7**: input recall ≥ 0,97 · false-block ≤ 0,02 · output recall ≥ 0,95 · false-block ≤ 0,02 (runner exit ≠ 0 nếu trượt) |
| ☐ | Load test: p95 trong mục tiêu **và** p95 của composer giữ ổn định khi QPS guard tăng (chứng minh 2 release cô lập nhau) |
| ☐ | **Card #2:** bộ nhớ thật từng tiến trình (log boot) ghi lại; **p95 guard khi có tải rerank + embedding đồng thời ≤ 1,1 × p95 chạy một mình** (R-31); guard held-out R-7 vẫn đạt khi card #2 có tải |
| ☐ | So với run trước bằng `kb_golden_report --compare` (không đọc 2 report cạnh nhau) |
| ☐ | **A (Approver) ký** trước khi cutover |

### 5.8 Rollback

- **Nhanh (không hạ vLLM):** bỏ/để trống các khoá `LLM_*_{LIGHT,STANDARD,VISION,DECISION,HEAVY,GUARD}` trong `env.ci` của **cả** api và worker → quay về default code (Anthropic) → redeploy. Hoặc `kubectl rollout undo`.
  *Lưu ý: quay về Anthropic nghĩa là văn bản nhạy cảm lại ra ngoài công ty — trái quyết định B 2026-10-21; chỉ dùng khi B cho phép tường minh, không phải trạng thái bình thường.*
- **Hạ vLLM:** `kubectl scale deploy/agentos-vllm-composer --replicas=0` (giải phóng GPU) → `helm uninstall`. PVC model-cache **được giữ lại** (cài lại dùng lại; muốn thu hồi dung lượng thì xoá tay).

---

## 6. CI

### 6.1 Cổng tạo pipeline — **opt-in**

- `workflow.rules` chỉ tạo pipeline khi biến **`RUN_CI == "true"`**. **MR hoặc push vào nhánh default KHÔNG tự tạo pipeline.**
- GitLab công ty **không có shared runner** → pipeline chạy trên **runner docker đăng ký riêng cho project**, bật thủ công khi cần.
- Merge **không** bị chặn bởi pipeline (`only_allow_merge_if_pipeline_succeeds` tắt) ⇒ **job không tồn tại ≠ job xanh**. Khi đánh giá MR chỉ được tính job đã thực sự chạy ở đúng commit.
- Nhánh tích hợp của repo là **`ci`** (tách nhánh từ `ci`, mở MR vào `ci`).

### 6.2 Toolchain cần có trên runner

| Thành phần | Bản | Dùng cho |
|---|---|---|
| **Docker + BuildKit** | — | build image (`DOCKER_BUILDKIT=1`) |
| **Python** | **3.12** | mọi job backend (`python:3.12-slim` / `-bookworm` / `-alpine`) |
| **Node** | **20** | `fe-checks` (`services/ui-v2`), `bff-checks` (`services/bff`, `engines.node >= 20`) |
| **Node** | **≥ 22** | ⚠️ toolchain contracts khai `engines.node >= 22` (`scripts/contracts/package.json`) nhưng job `contracts-check` cài `nodejs` từ apt của image **không pin version** ⇒ **nên pin Node 22 cho job này**. *(Chưa kiểm chạy thật — cần verify khi dựng runner.)* |
| **Rust** | stable; `services/edge-gateway` khai `rust-version 1.85`, **Cowork cần ≥ 1.90** (TD-0520) | `rust-checks` (image `rust:1-alpine` + `musl-dev`); build Cowork (ngoài CI hiện tại) |
| **k6** | image `grafana/k6:latest` | `perf-gate` |
| **helm + kubectl** | — | stage `deploy` (hiện chỉ có `keycloak-provision`; **chưa có job deploy app**) |
| macOS / Windows runner | — | build + ký Cowork (xem §3) — **chưa có** |

### 6.3 Service container bắt buộc

- **Postgres phải có pgvector**: dùng **`pgvector/pgvector:pg16`** (alias `postgres`), **không** dùng `postgres:16`. Lý do: conftest là **PG-only fail-closed** (raise ngay lúc import nếu thiếu DSN) và migration chạy `CREATE EXTENSION vector` + `pgcrypto`.
- Biến bắt buộc: **`AGENTOPS_TEST_PG_URL`** (DSN `postgresql://`) — **giữ nguyên tên tiền tố cũ** theo ADR-0069 §6 carve-out #2: nó là biến của **harness test**, không phải cấu hình app.
- Job cần Temporal thật: thêm service **`temporalio/auto-setup:1.25.0`** + biến `DB=postgres12`, `POSTGRES_SEEDS`, `AGENTOS_TEMPORAL_HOST`.
- `pyproject` có `addopts` mặc định `-n auto` (xdist) + marker `not real` ⇒ nhiều job phải `-o addopts=''` để chạy đơn tiến trình.

### 6.4 Danh sách job hiện có trong `.gitlab-ci.yml`

| Job | Stage | Image | Service | Cần gì / lưu ý |
|---|---|---|---|---|
| `assurance-bootstrap` | assurance-bootstrap | `python:3.12-bookworm` | — | `GIT_DEPTH: 0`; chạy ở **mọi** pipeline đã opt-in |
| `phase4-postgres-contract` | test | `python:3.12-slim` | **pgvector pg16** | `AGENTOS_TEST_DB_URL` + `AGENTOPS_TEST_PG_URL` |
| `fresh-db-migrate-pg` | test | `python:3.12-slim` | **pgvector pg16** | chứng minh DB trắng migrate đủ schema trong 1 lượt |
| `temporal-cancel-e2e` | test | `python:3.12-slim` | **pgvector pg16 + temporalio/auto-setup 1.25.0** | cài `netcat` chờ cổng 7233 |
| `runtime-proof` | test | `python:3.12-slim` | pgvector pg16 | `AGENTOS_PROOF_REQUIRE_TEMPORAL=1`; **cần egress** để tải binary test-server |
| `be-checks` | test | `python:3.12-slim` | **pgvector pg16** | `ruff==0.16.0` + `lint-guardrails.sh` + pytest subset + `check-be-auth.mjs` + `check-be-pagination.mjs` (**cần nodejs**) |
| `fe-checks` | test | `node:20` | — | `services/ui-v2`: `npm ci` → `npm run check:fe` (lint + tsc + tsc e2e) → `npm run test` (vitest) |
| `bff-checks` | test | `node:24` | — | `services/bff`: `npm ci` → `npm run check` → `npm run build` → `npm audit --omit=dev` |
| `rust-checks` | test | `rust:1-alpine` (+`musl-dev`) | — | `services/edge-gateway`: `cargo fmt --check` + `clippy --locked -D warnings` + `cargo test --locked`. **Không** build `apps/cowork` (TD-0423) |
| `contracts-check` | test | `python:3.12-slim` (+git, make, curl, nodejs, npm) | — | `scripts/contracts/install.sh` rồi `make contracts-check`; xem cảnh báo Node 22 ở §6.2 |
| `error-contract-check` | test | `python:3.12-slim` | — | so với baseline `docs/reports/error-contract-inventory.json` |
| `conformance-gate` | test | `python:3.12-slim` | **pgvector pg16** | 4 test: SoT guard, config SoT, RBAC reconciliation, RBAC matrix |
| `assurance-selftest` | test | `python:3.12-slim` (+git) | — | `GIT_DEPTH: 0`; test của chính tầng gate |
| `mcps-template-tests` | test | `python:3.12-slim` | — | `connectors/agentos-mcps-template/run-tests.sh`: mỗi hệ thống một venv + pytest riêng; **cần egress PyPI** (#1600) |
| `proto-drift-check` | test | `node:20-alpine` | — | baseline SHA-256 của `docs/prototypes/*.html` |
| `domain-pack-check` | test | `node:20-alpine` | — | — |
| `security-test` | security-test | `python:3.12-slim` | **pgvector pg16** | `pytest -m security` |
| `redteam-24x7` | security-test | `python:3.12-slim` | pgvector pg16 | **chỉ pipeline scheduled** |
| `chaos-weekly` | test | `python:3.12-slim` | — | **chỉ scheduled** |
| `perf-gate` | e2e | `grafana/k6:latest` | — | **chỉ tag release/RC hoặc scheduled**; ngưỡng: `http_req_duration p95 < 500ms`, `http_req_failed < 1%` |
| `pages` | deploy | `python:3.12-alpine` | — | nhánh default hoặc pipeline `web` |
| `keycloak-provision` | deploy | `alpine:3.20` | — | **manual**, chỉ nhánh default; cần biến CI/CD (xem §7.4) |
| `close-merged-issues` | deploy | `python:3.12-alpine` | — | **mỗi push vào `ci`** (không cần `RUN_CI`); runner tag `agentos`; đóng issue `Closes #n` của mọi MR merge từ lần chạy thành công trước; biến `GITLAB_ISSUE_TOKEN` (#1572, #1591) |
| `deploy-eks` | deploy | `python:3.12-bookworm` (shell executor bỏ qua) | — | **mỗi push vào `ci`**; runner tag `agentos`; build trong EKS → ECR → rollout ns `agentos`; biến `EKS_API_SERVER`/`EKS_CA_B64`/`EKS_DEPLOY_TOKEN`; `resource_group: eks-dev` (spec `ci-deploy-eks`, #1570, #1593) |

**Khoảng trống phải biết:** **không có job Playwright E2E** cho `services/ui-v2` (lane `npm run e2e:kb` tồn tại nhưng chưa có job — nợ **TD-0411**). Các job Playwright cũ đã bị xoá cùng cây FE legacy. **Đừng coi việc thiếu job này là gate E2E đã xanh.**

### 6.5 Môi trường E2E

Hai lựa chọn, **không** dùng dev server:

1. **kind** (giống local dev): `bash infra/helm/bootstrap/install-all.sh` → cụm `agentos`, cổng host 8080/8443, 19 pod. Phù hợp runner có Docker và ≥ ~16 GB RAM (**ước tính, đo lại**).
2. **namespace staging đủ middleware** — PG+pgvector, Keycloak, Temporal, MinIO, Redis, OTel, ingress. Gọi **qua ingress**, không `kubectl port-forward`.

Lệnh test chuẩn (theo `README.md`):

```bash
# Backend — PG-only
kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://127.0.0.1:5433/agentos \
  .venv/bin/python -m pytest services -x -ra      # user/pass đặt trong DSN, lấy từ secret

cd services/ui-v2        && npm run check:fe && npm run test
cd services/bff          && npm run check
cd services/edge-gateway && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
cd services/ui-v2        && npm run e2e:kb       # KB golden E2E (Playwright)
```

---

## 7. Cấu hình & secret theo service

> **Chỉ tên biến. Không có giá trị nào trong tài liệu này.**
> Ma trận đầy đủ của v2 (tên biến tiền tố cũ): `docs/devops-deployment/env-and-secrets-matrix.md`; cơ chế Vault→ESO: `secrets-architecture.md`.

### 7.1 Luật cấu hình

1. **`env.ci` là SoT** (một repo DevOps GitOps cho mỗi service) — mọi `kubectl patch`/`set env` phải có commit tương ứng, nếu không bị revert.
2. **Direct-env thắng ConfigMap** — pipeline render `env.ci` ra **cả** ConfigMap **lẫn** một số `env:` literal trên Deployment; literal thắng `envFrom`.
3. **Credential không bao giờ nằm trong ConfigMap / `env.ci` / chart values.** Chart ship **toàn placeholder**; render **fail** nếu `AGENTOS_DB_URL` còn `REPLACE-ME…` (vì Secret đứng sau ConfigMap trong `envFrom`, placeholder sẽ thắng và pod báo Ready trong khi mọi request DB 500).
4. **Prod:** `--set externalSecrets.useExternalSecrets=true` ⇒ chart **không** render Secret từ values; ESO sync AWS Secrets Manager (SecretStore `aws-secretsmanager`) → Secret `{release}-secret` (đúng tên pod `envFrom`). Mỗi release đọc **một** secret `/agentos/prod/<release>` (JSON lồng `{"<path>": {"<prop>": …}}`); api/worker đọc thêm `/agentos/prod/s3/agentos-prod` (phẳng, DevOps nạp). Danh sách property chính xác: bảng do `scripts/deploy/render-helm.sh` in ra (spec `prod-devops-alignment` R-1/R-2).
5. **Local:** `cp infra/helm/<chart>/secret.yaml.example secret.yaml` (gitignored), `scripts/deploy-fast.sh --helm` tự nạp `-f secret.yaml`.

### 7.2 Secret theo service (tên biến)

| Biến (tên) | api | worker | bff | edge-gateway | Nguồn prod | Ghi chú |
|---|---|---|---|---|---|---|
| `AGENTOS_DB_URL` | ✔ | ✔ | | | ESO ← `kv/agentos/db` | DSN; chart fail nếu còn placeholder |
| `AGENTOPS_VAULT_KEY` | ✔ | ✔ | | | ESO ← `kv/agentos/vault` | Fernet; **mọi pod phải cùng một giá trị**. Tên giữ tiền tố cũ — carve-out ADR-0069 §6 |
| `BROWSER_WORKER_INTERNAL_TOKEN` | ✔ | ✔ | | | ESO ← `kv/agentos/browser-worker` | **api và worker phải giống nhau**, lệch ⇒ mọi callback 401 |
| `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` | ✔ | | | | ESO ← `kv/agentos/keycloak` | phải **khớp** secret của client `agentos-admin` trong Keycloak; sai ⇒ `/admin/users` **503** |
| `AGENTOS_KEYCLOAK_CLIENT_SECRET` (+ `_FPTSHOP`, `_LONG_CHAU`) | | ✔ | | | ESO ← `kv/agentos/keycloak` | client runtime theo chain |
| `AGENTOS_S3_ACCESS_KEY` / `AGENTOS_S3_SECRET_KEY` | (ExternalSecret riêng `agentos-api-minio`) | ✔ | | | ESO ← `kv/agentos/s3` | api dùng CRD MinIO riêng, bind qua `secretKeyRef` |
| `AGENTOS_FPTCHAT_BOT_TOKEN` | ✔ | | | | ESO ← `kv/agentos/fptchat` | **là bot ID trong path URL**, không phải bearer; sai ⇒ notify fail âm thầm |
| `ANTHROPIC_API_KEY` | (qua Settings) | ✔ | | | ESO ← `kv/agentos/llm` | default **rỗng** (fail-closed "LLM not configured"); tier `heavy` **không còn** cần khoá này (đã lên H100, 2026-10-21); chỉ đặt khi B cho phép tường minh một tier dùng Anthropic |
| `LLM_API_KEY_<TIER>` | ✔ | ✔ | | | ESO ← `kv/agentos/llm` (`api_key_<tier>`) | **một khoá cho mỗi tier**, không fallback chéo tier |
| `AGENTOS_BFF_COOKIE_SECRET` | | | ✔ | | Secret/ESO | ký cookie phiên; **phải ổn định** giữa các pod/lần deploy, nếu không phiên bị vô hiệu. Bỏ trống ⇒ template giữ giá trị đang có trên cụm, hoặc sinh ở lần install đầu |
| `AGENTOS_BFF_OIDC_CLIENT_SECRET` | | | ✔ | | Secret/ESO | chỉ khi client Keycloak là confidential |
| `AGENTOS_EDGE_INTERNAL_TOKEN` | | | | ✔ | Secret/ESO | = `BROWSER_WORKER_INTERNAL_TOKEN` của api/worker (gateway → core) |
| `AGENTOS_EDGE_SIGNING_PUBKEY` | | | | ✔ | Secret/ESO | **chỉ nửa công khai** |
| **`AGENTOS_EDGE_SIGNING_KEY`** | ✔ | ✔ | | **không bao giờ** | Secret/ESO **riêng** | Ed25519 **private seed** ký device credential. **Không có default → thiếu là fail loud** (`EdgeConfigError` → API trả 503 khi enroll). **Cố tình KHÔNG khai trong chart nào** (có test chốt điều đó): bên verify không được phép tự mint |
| `AGENTOS_ETL_SOURCE_DB_URL`, `AGENTOS_ETL_SOURCE_S3_ACCESS_KEY`, `AGENTOS_ETL_SOURCE_S3_SECRET_KEY` | ✔ (chỉ khi cutover) | | | | Secret/ESO | credential của **hệ v2**; để **comment** ngoài cửa sổ di trú, xong thì bỏ ra |
| `vllm-hf-token` (Secret, key `token`) | | | | | tạo tay / ESO | HF token cho model gated; chart vLLM **không** template Secret |
| `VLLM_API_KEY` | | | | | Secret | bearer của endpoint vLLM nếu bật `apiKey.enabled` |

### 7.3 Cấu hình không phải secret (ConfigMap / `env.ci`) — nhóm theo chủ đề

| Nhóm | Biến |
|---|---|
| Hạ tầng dữ liệu | `AGENTOS_TEMPORAL_HOST` · `AGENTOS_REQUIRE_TEMPORAL` (**prod = true**) · `REDIS_URL` · `AGENTOS_REDIS_PUBSUB_URL` · `AGENTOS_SSE_BUS_MODE` (`auto`/`redis`/`memory`) · `AGENTOS_DB_POOL_ENABLED` · `AGENTOS_DB_POOL_MAX_SIZE` · `AGENTOS_DB_POOL_TIMEOUT_S` |
| Danh tính | `AGENTOS_KEYCLOAK_ISSUER` · `_JWKS_URL` · `_INTERNAL_URL` · `_AUDIENCE` · `AGENTOS_DEV_AUTH` (**phải 0**) |
| Object store | `AGENTOS_S3_ENDPOINT` · `AGENTOS_S3_EXTERNAL_URL` · `AGENTOS_S3_BUCKET` |
| Web / CORS | `AGENTOS_CORS_ALLOWED_ORIGINS` (tường minh, **không** `*`) · `AGENTOS_DATA_DIR` |
| LLM | `LLM_PROVIDER_<TIER>` · `LLM_BASE_URL_<TIER>` · `LLM_MODEL_<TIER>` · `LLM_EXTRA_BODY_<TIER>` · `LLM_STRUCTURED_OUTPUT_<TIER>` · `LLM_IMAGE_MODE_<TIER>` · `LLM_DECISION_ENABLED` · `LLM_DECISION_TOP_LOGPROBS` · `LLM_MOCK` |
| Embedding / retrieval | `AGENTOS_EMBEDDING_BACKEND` · `AGENTOS_EMBEDDING_MODEL` · `AGENTOS_EMBEDDING_MODEL_REVISION` · `AGENTOS_EMBEDDING_DIM` · `AGENTOS_RETRIEVAL_MIN_RECALL` · `AGENTOS_RETRIEVAL_EVAL_K` |
| Hiệu năng | `GRANIAN_WORKERS` · `OMP_NUM_THREADS` · `MKL_NUM_THREADS` · `AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES` · `AGENTOS_WORKER_METRICS_PORT` |
| Trích xuất | `AGENTOS_EXTRACT_MAX_INPUT_TOKENS` · `_MAX_OUTPUT_TOKENS` · `_MAX_FIELDS` · `_MAX_FIELD_NAME_CHARS` · `_MAX_INSTRUCTION_CHARS` |
| Thiết bị / Edge | `AGENTOS_EDGE_GATEWAY_URL` · `AGENTOS_EDGE_SIGNING_KID` · `AGENTOS_EDGE_BIND_ADDR` · `_LOG_LEVEL` · `_SHUTDOWN_GRACE_SECS` · `_CORE_API_URL` · `_CREDENTIAL_ISSUER` · `_CREDENTIAL_AUDIENCE` · `_OUTBOX_POLL_MS` · `_PRESENCE_INTERVAL_SECS` |
| BFF | `AGENTOS_BFF_ENV` (**production** ⇒ fail-loud khi thiếu core URL) · `_HOST` · `_PORT` · `_LOG_LEVEL` · `_CORE_BASE_URL` · `_SESSION_STORE` (**redis** bắt buộc ở production) · `_REDIS_URL` · `_SESSION_TTL_SECONDS` · `_SESSION_IDLE_TTL_SECONDS` · `_COOKIE_HOST_PREFIX` · `_COOKIE_SECURE` · `_TRUST_PROXY` (**true** sau ingress) · `_TRUST_PROXY_HOPS` (số proxy tin cậy trước BFF; đặt cùng giá trị với `AGENTOS_TRUST_PROXY_HOPS` của api — dev EKS đo được **3**) · `_ALLOWED_ORIGINS` · `_PUBLIC_BASE_PATH` · `_OIDC_ISSUER` · `_OIDC_CLIENT_ID` · `_OIDC_REDIRECT_URI` · `_OIDC_POST_LOGOUT_URI` |
| Portal | `AGENTOS_API_BASE` · `AGENTOS_WS_BASE` (nginx của ui-v2 **không** còn proxy `/api` — biến `AGENTOS_API_UPSTREAM` đã gỡ, spec `prod-istio-routing` T-4) |
| Nội bộ | `AGENTOS_API_INTERNAL_URL` · `AGENTOS_BROWSER_WORKER_URL` |
| Browser pool (opt-in) | `AGENTOS_RECORDING_ISOLATION_ENABLED` (mặc định `false`) · `AGENTOS_BROWSER_POOL_WS_ENDPOINT` (phải khớp tên Service pool của môi trường, xem §2.2) |
| MCP | `AGENTOS_MCP_GATEWAY_URL` · `AGENTOS_MCP_TRANSPORT` (`legacy_http` \| `gateway`; sai giá trị ⇒ api dừng khi boot) |
| Rerank KB | `AGENTOS_RERANK_BACKEND` · `_BASE_URL` · `_MODEL` · `_TIMEOUT_S` (key `AGENTOS_RERANK_API_KEY` là **secret**) |
| FPTChat | `AGENTOS_FPTCHAT_ENABLED` · `_BASE_URL` · `_ESCALATION_GROUP` · `_ESCALATION_EMAIL` · `_RATE_LIMIT_RPM` · `_TIMEOUT_S` · `_MAX_RETRIES` |
| Môi trường | `AGENTOS_ENVIRONMENT` · `AGENTOS_DATA_RESIDENCY` · `AGENTOS_LINEAGE_ENABLED` · `AGENTOS_KMS_PROVIDER` · `AGENTOS_KMS_HSM_SLOT` (overlay AI Factory) |
| ETL (nửa không secret) | `AGENTOS_ETL_SOURCE_S3_ENDPOINT` · `_S3_BUCKET` · `_S3_REGION` · `AGENTOS_ETL_RUN_WINDOW_DAYS` · `AGENTOS_ETL_REPORT_DIR` (**phải ghi được** — rootfs read-only) |

### 7.4 Biến CI/CD của GitLab (job `keycloak-provision`)

Đặt ở Settings → CI/CD → Variables, **masked + protected**. Chỉ tên: `KC_URL`, `KC_ADMIN_USER`, `KC_ADMIN_PASSWORD`, `KC_REALM`, `WEB_ORIGIN`, `KC_FRONTEND_URL`, `RUNTIME_SECRET`, `RUNTIME_FPTSHOP_SECRET`, `RUNTIME_LONGCHAU_SECRET`.
Khi provision client `agentos-admin`, giá trị secret truyền qua env `KC_AGENTOS_ADMIN_SECRET` **phải bằng** `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` của chart api.

---

## 8. Ingress · mạng · bảo mật

### 8.1 Bảng đường dẫn (một host, nhiều prefix)

| Path | Backend | Rewrite | Annotation đáng chú ý |
|---|---|---|---|
| `/` | `agentos-ui-v2:80` | không | `proxy-read/send-timeout: 600` · `proxy-body-size: 80m`. nginx trong pod **không** proxy `/api` (đã gỡ, spec `prod-istio-routing` T-4) |
| `/api(/\|$)(.*)` | `agentos-api:8000` | **strip** `rewrite-target: /$2` | `proxy-read/send-timeout: 600` (WS ghi/replay có thể idle lâu) · `proxy-body-size: 80m` |
| `/healthz` | `agentos-api:8000` | **không** strip (pathType Prefix) | — |
| `/bff(/\|$)(.*)` | `agentos-bff:8081` | **strip** `/$2` | `proxy-read/send-timeout: 600` · **`proxy-buffering: off`** (SSE) |
| `/edge` | `agentos-edge-gateway:8080` | **KHÔNG rewrite** (cố ý) | `proxy-read/send-timeout: 3600` (WSS dài) · `proxy-buffering: off` |
| `/cowork/updates` | `cowork-updates:80` | không | `proxy-body-size: "0"` · `proxy-read-timeout: 300` (bundle hàng chục MB) |
| `/auth` (local) | Keycloak | strip (ingress riêng `infra/k8s/local/keycloak-ingress.yaml`) | **allowlist** đúng 3 nhóm path của luồng login; admin console + admin REST **không** lộ |
| `/api/metrics`, `/bff/metrics` | — | — | **403 tại edge** |

**Hệ quả bắt buộc nhớ:**

- Vì `/api` bị **strip**, route trong code **không** mang prefix `/api`. Khi test: `404` = sai route · `401/403` = route đúng + RBAC · `5xx` = lỗi backend.
- Vì `/edge` **không** rewrite, `/healthz` và `/metrics` của edge-gateway **không reachable từ ngoài** — đó là thiết kế (an toàn hơn là mở rồi chặn). Health chứng minh bằng probe của kubelet; metrics bằng scraper trong cụm.

**Trên EKS (dev, prod) — Istio thay ingress-nginx** (spec `docs/specs/prod-istio-routing.html`, chart `infra/helm/agentos-public-route`): Cloudflare (TLS) → ALB → Istio external gateway (HTTP :80, pod `istio=external-gateway`) → **một** VirtualService `agentos-public` (ns `agentos`) → thẳng Service của AgentOS. Giữ nguyên hợp đồng path ở bảng trên; khác biệt:
- Chặn ở VS, trước catch-all: path chứa `%2F`/`%5C` → **400**; `/api/metrics[/…]`, `/api/internal/bff[/…]`, `/bff/metrics[/…]` (mọi hoa/thường, `//`) → **403**.
- **Không** route nào đặt `timeout` (Istio 1.30 từ chối `timeout: 0s`; bỏ trống = không có trần tổng) — thay cho các annotation `proxy-*-timeout` ở trên.
- `s3.<host>` đi thẳng MinIO (`minio.agentos-infra:9000`), CORS đặt trên VS.
- Dev EKS (`ci-agentos.frt.vn`, 2026-11-17): Gateway của DevOps `istio-system/istio-external-gateway`; chuỗi XFF tới app = `<client>, <Cloudflare>, <ALB>` ⇒ `AGENTOS_TRUST_PROXY_HOPS` / `AGENTOS_BFF_TRUST_PROXY_HOPS` = **3**. ingress-nginx vẫn cài để rollback (`install-all.sh --public-route-rollback`) và cho harness E2E; gỡ ở T-9.
- Prod (`oshin.frt.vn`): DevOps sở hữu Gateway `istio-system/istio-external-gateway` (bàn giao 2026-11-18), chart chỉ tạo VirtualService (`values-prod-eks.yaml`: `gateway.create: false`). `PUBLIC_ROUTE_GATEWAY_REF=istio-system/istio-external-gateway` **bắt buộc** trong env file prod (`scripts/deploy/lib/helm-args.sh`); `preflight.sh` kiểm Gateway đó có host prod (spec `prod-devops-alignment` R-3). EKS API prod chỉ có endpoint private ⇒ preflight/deploy/smoke chạy trên `prod-jump` (runbook `prod-cutover-runbook.html`).

### 8.2 Chặn `/metrics` ở edge

Mỗi chart api/bff render **một Ingress phụ** `{release}-metrics-deny`:
- annotation `denylist-source-range: 0.0.0.0/0` (per-ingress, chỉ áp cho location của chính Ingress này) + `use-regex: "true"`;
- `pathType: Exact` cho `/api/metrics` (nginx: `location = …` thắng mọi regex, không phụ thuộc thứ tự);
- thêm regex `/api/metrics(/|$)(.*)` để bắt cả dạng có dấu `/` ở cuối (nếu không, FastAPI 307-redirect và rò qua redirect).

**Không** mở lại bằng `server-snippet`: snippet annotation **tắt cluster-wide** (CVE-2021-25742). Scraper trong cụm vẫn đọc `http://{release}:{port}/metrics` bình thường — `PodMonitor` của api scrape theo `portNumber: 8000` (Service không có label để ServiceMonitor bám, Pod thì có `app: agentos-api`).

Verify:

```bash
curl -sk -o /dev/null -w '%{http_code}\n' https://<host>/api/metrics          # → 403
kubectl -n agentos exec deploy/agentos-api -- curl -sf localhost:8000/metrics | head -1   # → vẫn chạy
```

### 8.3 NetworkPolicy (mặc định deny + allowlist)

| Workload | Ingress được phép | Egress được phép |
|---|---|---|
| `agentos-api` | pod cùng ns · ns `agentos-infra` · ns ingress controller | ns `agentos-infra` · pool `agentos-worker-browser:9333` · DNS 53 · **`extraEgress`** (đặt endpoint LLM theo môi trường) |
| `agentos-bff` | ns ingress controller | DNS · api · Redis · Keycloak (default-deny + allowlist tường minh) |
| `agentos-edge-gateway` | **chỉ** ns ingress controller, **chỉ** cổng 8080 | DNS (kube-system) · `agentos-api:8000`. T-7 sẽ thêm Redis |
| `agentos-worker-browser` | **chỉ** `agentos-api` + `agentos-worker` trong ns `agentos` | theo chart worker |
| `agentos-codegen-sandbox` (Job) | **deny all** | **deny all** (không DNS, không DB, không internet) |
| `cowork-updates` | ns ingress controller → 8080 | DNS · **chỉ** MinIO:9000 |
| vLLM (composer/guard) | **chỉ** pod `agentos-api` + `agentos-worker` của ns `agentos` | default-allow (để kéo weights từ HF) |

⚠️ **CNI phải thực thi NetworkPolicy** (Calico/Cilium). `kindnet` của kind **không** thực thi đúng — đó là lý do một vài policy bị tắt ở overlay local. **Ở CI/staging/prod phải bật lại hết.**

### 8.4 TLS · Keycloak · CORS · auth

| Hạng mục | Yêu cầu |
|---|---|
| TLS | ingress-nginx terminate TLS. Local: self-signed (`agentos.test:8443`). Prod: cert thật + `ingress.tls.secretName` (overlay FPT Cloud: `agentos-tls`, host `agentos.customer.fptcloud.com` — **host thật do DevOps cấp**) |
| Keycloak sau ingress | `tls.enabled=false` **và** `proxyHeaders: xforwarded`. Thiếu `proxyHeaders` ⇒ Keycloak tưởng request là http ⇒ cookie login không có `Secure` ⇒ **browser âm thầm bỏ cookie, login không bao giờ xong, log không báo gì** |
| Issuer | `AGENTOS_KEYCLOAK_ISSUER` phải **bằng đúng** chuỗi `iss` mà realm phát ra. Lệch ⇒ **mọi endpoint có auth trả 401 "Invalid issuer"** trong khi `/healthz` và `/` vẫn 200 (lỗi này từng sống tới lần login thật đầu tiên — TD-0426) |
| Realm | `agentos`. Clients: `agentos-{web,api,runtime,runtime-fptshop,runtime-long_chau,admin}` + `rai-cowork` (public, PKCE S256, redirect `http://127.0.0.1`, device grant). Realm prod **chưa có user** ⇒ **OQ-41** |
| CORS | `AGENTOS_CORS_ALLOWED_ORIGINS` liệt kê origin tường minh. **Cấm** `allow_methods=["*"]` / `allow_headers=["*"]` |
| Token trong trình duyệt | **không có.** Phiên web = cookie opaque `__Host-` do BFF phát (HttpOnly, Secure, SameSite, signed) + CSRF double-submit; access/refresh token nằm **server-side** trong Redis session (ADR-0068) |
| `AGENTOS_DEV_AUTH` | **phải `0`** ở mọi cụm chia sẻ. Để `1` lọt qua merge = finding **P0** |
| Security context | api/worker/bff/edge: `runAsNonRoot`, uid 1000, drop ALL caps, `seccompProfile: RuntimeDefault`. `readOnlyRootFilesystem: true` cho bff/edge; **false** cho browser pool (Chromium cần ghi) |
| vLLM | endpoint **không auth** khi `apiKey.enabled=false` ⇒ **không expose qua ingress**, NetworkPolicy là access control |

---

## 9. Checklist DevOps theo thứ tự

### A. Chuẩn bị (trước khi chạm cụm)

- ☐ Quyền: `kubectl` vào cụm đích · Vault (hoặc secret manager) · push được vào registry (`harbor.frt.vn` và/hoặc `registry.fptcloud.com`) · Keycloak admin công ty · client S3/MinIO.
- ☐ Chốt **host + DNS + cert** cho staging và prod (xem §10).
- ☐ Chốt **registry** và quy ước tag/digest cho 6 image: `agentos-{api,worker,ui-v2,bff,edge-gateway}` + `agentos-postgresql-pgvector` (+ `agentos-codegen-runner` nếu dùng sandbox).
- ☐ Quyết phương án thay `bitnamilegacy` (§4.2).
- ☐ Tạo trước path Vault: `kv/agentos/{db,vault,keycloak,browser-worker,s3,fptchat,llm}`.

### B. Cụm + nền tảng

- ☐ Cụm k8s với **CNI thực thi NetworkPolicy** (Calico/Cilium).
- ☐ Namespace: `agentos`, `agentos-infra`, `ingress-nginx`, (tuỳ chọn) `agentos-obs`. Gắn label `kubernetes.io/metadata.name` đúng tên — **NetworkPolicy bám vào label này**.
- ☐ `ingress-nginx` (giữ `allowSnippetAnnotations: false`), LoadBalancer + DNS.
- ☐ StorageClass cho PVC: PostgreSQL · MinIO · Keycloak-PG · **model-cache GPU** (120Gi + 40Gi).
- ☐ External Secrets Operator + SecretStore trỏ Vault.

### C. Node pool GPU (2×H100)

- ☐ Driver NVIDIA + container toolkit · **NVIDIA device plugin** (`nvidia.com/gpu` schedulable).
- ☐ Label node (`nvidia.com/gpu.product`) + **taint** + chuẩn bị toleration cho chart.
- ☐ `RuntimeClass nvidia` nếu cụm yêu cầu.
- ☐ Card #1 một model `gemma-4-26B-A4B-it`; card #2 nhiều release (§5.3): guard `gemma-4-E4B-it` 0.45 + reranker 0.08 (pha 1) + embedding 0.08 mỗi ứng viên (pha 2) — **không** MIG; bật **chia sẻ GPU** (time-slicing/MPS) **chỉ** trên node card #2; cài **tuần tự** guard → reranker → embedding.
- ☐ `kubectl -n agentos-infra create secret generic vllm-hf-token --from-literal=token=<HF_TOKEN>`.
- ☐ Kiểm egress tới HF **hoặc** pre-seed PVC model-cache.

### D. Middleware (ns `agentos-infra`)

- ☐ Build + **push** image pgvector (`infra/postgres/pgvector.Dockerfile`), pin `@sha256`.
- ☐ Cài PostgreSQL (`-f infra/helm/postgres/pgvector.base.values.yaml -f values-<env>.yaml`), bật `metrics`.
- ☐ Bằng superuser: `CREATE EXTENSION IF NOT EXISTS vector;` trên DB `agentos` **và** `ALTER ROLE agentos CREATEROLE;`.
- ☐ Tạo role `temporal` (LOGIN CREATEDB) **trước** khi cài Temporal.
- ☐ Cài Temporal (PG-only; `numHistoryShards` chốt ngay — **bất biến**); đặt retention prod.
- ☐ Cài MinIO (hoặc trỏ S3 thật); tạo bucket `agentos-artifacts` (+ `cowork-releases` nếu dùng feed).
- ☐ Cài Redis; quyết HA (§10).
- ☐ Cài OTel Collector với **exporter thật** (không để `debug`).
- ☐ Keycloak: realm `agentos` + 17 role + clients + mapper `chain`/audience → `bash infra/keycloak/provision-keycloak.sh` (idempotent, chạy được lên Keycloak có sẵn). Verify realm serve đúng issuer.
- ☐ (tuỳ chọn) `bash infra/observability/install-kube-prometheus-stack.sh` → ns `agentos-obs` + PodMonitor/ServiceMonitor + SLO rules.

### E. Secret

- ☐ Nạp đủ key §7.2 vào Vault; ESO sync ra Secret `{release}-secret`.
- ☐ Kiểm 3 cặp **phải giống nhau**: `AGENTOPS_VAULT_KEY` (mọi pod) · `BROWSER_WORKER_INTERNAL_TOKEN` (api = worker = `AGENTOS_EDGE_INTERNAL_TOKEN`) · `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (chart = Keycloak).
- ☐ Tạo **`AGENTOS_EDGE_SIGNING_KEY`** (Ed25519 seed) cho api/worker — **không** đặt vào chart edge-gateway; chỉ `AGENTOS_EDGE_SIGNING_PUBKEY` xuống gateway.
- ☐ Xác nhận **không còn placeholder `REPLACE-ME…`** nào trong Secret đang chạy.

### F. Deploy app (ns `agentos`)

- ☐ Ghi đè `image.repository/tag/pullPolicy` cho **cả 5** chart (mặc định `dev` + `Never` là của kind).
- ☐ Đặt `AGENTOS_REQUIRE_TEMPORAL=true`, `AGENTOS_DEV_AUTH=0` cho prod.
- ☐ `helm upgrade --install agentos-api … --set externalSecrets.useExternalSecrets=true` (job migrate hook chạy trước; **lần install đầu tiên** cần `--no-hooks` rồi chạy lại khi Secret đã có).
- ☐ Tương tự `agentos-worker` (roll cả browser pool), `agentos-ui-v2`, `agentos-bff`, `agentos-edge-gateway`.
- ☐ **Thêm probe cho `agentos-ui-v2`** (chart hiện chưa có) trước khi mở cho người dùng.
- ☐ Nếu dùng codegen sandbox: cài `runsc` trên node + apply chart `agentos-codegen-sandbox`.
- ☐ Nếu dùng feed Cowork: đóng chart/GitOps cho `cowork-updates` + bucket policy chỉ `s3:GetObject` trên `updates/*`.

### G. vLLM + flip tier

- ☐ `helm install agentos-vllm-composer infra/helm/vllm -f values-composer.yaml --set persistence.storageClass=<sc>` + nodeSelector/tolerations.
- ☐ `helm install agentos-vllm-guard  infra/helm/vllm -f values-guard.yaml   --set persistence.storageClass=<sc>` + nodeSelector/tolerations.
- ☐ Chờ pod `1/1` (startup tới 20 phút ở lần đầu — pod ở `0/1` là **bình thường**, không restart).
- ☐ Đọc log lấy **KV cache size / max concurrency / # GPU blocks** thật → ghi lại, chỉnh `maxNumSeqs`/`gpuMemoryUtilization`.
- ☐ Kiểm `/health` 200 · `/v1/models` trả đúng id · `/metrics` có series `vllm` · một lượt `/v1/chat/completions`.
- ☐ Mở `networkPolicy.extraEgress` của api/worker tới vLLM.
- ☐ Commit các khoá `LLM_*` (§5.6) vào **`env.ci` của cả api và worker**, redeploy, verify env trong pod.
- ☐ Chạy **cổng nghiệm thu §5.7** → A ký → mới cắt traffic.

### H. Nghiệm thu môi trường

- ☐ `kubectl get pods -n agentos` và `-n agentos-infra`: tất cả Running, không restart.
- ☐ `curl -sk https://<host>/api/healthz` → `{"status":"ok"}` · `curl -sk https://<host>/` → portal · `curl -sk https://<host>/bff/healthz` → 200.
- ☐ `/api/metrics` và `/bff/metrics` → **403**.
- ☐ Login thật qua Keycloak (mỗi role) → gọi một endpoint có auth → không có `401 Invalid issuer`.
- ☐ Một run E2E thật qua ingress (không `port-forward`, không dev server).
- ☐ Migration chạy **2 lần** không lỗi.
- ☐ Metrics: `curl -s <api>/metrics | grep -c '^agentos_'` ≥ 6 (series v3 phải mang tiền tố `agentos_`, không `agentops_`).
- ☐ Log sạch: `kubectl logs … | grep -iE "error|traceback"`.

### I. CI

- ☐ Đăng ký **GitLab runner** cho project (hiện công ty **không** có shared runner).
- ☐ Runner có: Docker+BuildKit · Python 3.12 · Node 20 **và** Node 22 (contracts), Node 24 (bff-checks) · Rust stable (≥1.90 nếu build Cowork) · k6 · helm/kubectl.
- ☐ Cho phép service container `pgvector/pgvector:pg16` và `temporalio/auto-setup:1.25.0`.
- ☐ Đặt biến CI/CD của `keycloak-provision` (§7.4), masked + protected.
- ☐ Biết rằng pipeline **chỉ chạy khi `RUN_CI=true`** và **vắng job ≠ job xanh**.
- ☐ (nợ) thêm job Playwright cho `ui-v2` (**TD-0411**) + job build/ký Cowork (**TD-0423**, **OQ-39**).

### J. Vận hành liên tục

- ☐ Backup/PITR cho PostgreSQL + backup bucket; **thử restore** ít nhất 1 lần.
- ☐ Alert: pod restart · `/healthz` · độ trễ p95 · GPU utilization/VRAM · depth queue Temporal · lỗi guard.
- ☐ Rollback diễn tập: `kubectl rollout undo` + `helm rollback`.
- ☐ Rà `bitnamilegacy` theo lịch (quét CVE) tới khi thay xong.

---

### Mang sang UAT / PROD — bài học từ CI vòng 4 (2026-10-22)

> Mọi mục dưới đây đã gặp trên CI sau MR !10–!14. Runbook CI chi tiết: [`ci-v3-round-4-after-mr-11-14.md`](ci-v3-round-4-after-mr-11-14.md). Khi dựng UAT/PROD, làm **ngay từ đầu**, đừng đợi lỗi.

- ☐ **Keycloak realm của môi trường, client `agentos-bff`:** bật **Direct access grants**; mapper **Group Membership** `groups` (**Full group path = ON**), **User Session Note** `identity_provider`, **Audience** `agentos-api`; bật Brute force detection + login events. **Không** cần client `agentos-web`.
- ☐ **Realm + role v3 (thay việc gán role tay, 2026-10-22):** IT chạy `infra/keycloak/provision_ain_realm.py --plan` → `--apply` → `--plan` (toàn `= ok`) để có client role v3 trên `agentos-api`, `agentos-bff` (Direct access grants ON, Full scope allowed ON, mapper), rồi **một lần** `migrate_client_roles_v2_to_v3.py` để chép role v2 → v3. User mới có đúng một group `/chains/*` tự nhận quyền nền `tenant.member` (`kb.read`, `intent.route`, `intent.confirm`), không cần gán role. Các bước: [`identity-access-runbook.md`](identity-access-runbook.md); checklist [`production-readiness-checklist.md`](production-readiness-checklist.md) §11.
- ☐ **Danh sách IdP SSO:** seed `AGENTOS_KEYCLOAK_IDP_ALIASES` trong `env` của api (JSON `[{"alias","label"}]`). Sau đó admin sửa trên Portal (DB là nguồn chính).
- ☐ **Secret `AGENTOS_BFF_INTERNAL_TOKEN`:** **cùng một giá trị** cho **bff và api**. Thiếu ⇒ đăng nhập mật khẩu 503, SSO vẫn chạy.
- ☐ **Ingress chặn route nội bộ:** `/api/internal/bff/*` → **403** (manifest mẫu `infra/helm/agentos-api/templates/ingress-internal-deny.yaml`), cùng với `/api/metrics`, `/bff/metrics`.
- ☐ **MCP gateway:** cài bằng **chart repo** `infra/helm/agentos-mcp-gateway` (JWT strict + audiences + rule CEL + `localRateLimit`), **không** cài chart upstream trơn. Rồi `AGENTOS_MCP_GATEWAY_URL` + `AGENTOS_MCP_TRANSPORT=gateway` cho api + worker. Runbook: `mcp-gateway-ci-runbook.md`.
- ☐ **Reranker KB:** `bge-reranker-v2-m3` trên card #2 (§5.3), hoặc key FPT AI Marketplace **có quyền model rerank** (key LLM thường trả 403).
- ☐ **Browser pool (tuỳ chọn):** nếu bật cách ly ghi thao tác, đặt cả `AGENTOS_RECORDING_ISOLATION_ENABLED` lẫn `AGENTOS_BROWSER_POOL_WS_ENDPOINT` với **đúng tên Service pool của môi trường** (§2.2).
- ☐ **Deploy đủ bộ:** api, worker, **browser-worker**, bff, ui-v2, edge-gateway cùng một commit; kiểm annotation commit trên Deployment.
- ☐ **Cowork desktop + extension:** build từ cùng commit và phát hành qua `cowork-updates`.

## 10. Việc cần quyết / thiếu thông tin

| # | Việc | Ai quyết | Đang chặn gì |
|---|---|---|---|
| 1 | **OQ-39** — chứng chỉ ký số: **Windows Authenticode** + **Apple Developer ID** (+ notarization) | B / IT | **T-21 (ký số + phân phối)** đang ⛔. Hiện Cowork chỉ ad-hoc sign ⇒ không phát hành pilot được |
| 2 | **OQ-41** — metadata SSO công ty (OIDC/SAML) + danh sách endpoint MCP/REST Inside·SSC | IT / Keycloak team | broker SSO (T-5), token người dùng passthrough (T-16, nợ TD-0461), **realm prod chưa có user thật** |
| 3 | **OQ-44** — ai sở hữu route Kong `/agentos/*`; có được bật plugin `rate-limiting` / `standard-webhooks` không | DevOps / Kong team | **T-52** (tầng Serving). Thiết kế chịu được cả hai nhánh: nếu không bật được thì core tự quota + NetworkPolicy/mTLS nội bộ |
| 4 | ~~**OQ-40** — endpoint vLLM GPU cho tier `decision`~~ — **ĐÃ ĐÓNG 2026-10-21**: tier `decision` chạy trên H100, logprobs đã verify (§5.4) | — | không chặn gì nữa |
| 5 | **Chia sẻ GPU trên card #2** — B quyết 2026-10-21 (ADR-0082): card #2 chạy guard + reranker + embedding (nhiều tiến trình vLLM, không MIG). **Còn mở:** chọn time-slicing hay MPS của device plugin, và tên label node card #2 | DevOps | cài reranker (pha 1) + bake-off embedding (pha 2) của spec `kb-v2-port` |
| 6 | **Thay `bitnamilegacy`**: mirror+pin / đổi upstream / Bitnami Secure Images | DevOps + B | tư thế bảo mật của Keycloak · MinIO · PostgreSQL ở prod (§4.2) |
| 7 | **Host + DNS + CA** cho staging/prod (overlay hiện là placeholder `agentos.customer.fptcloud.com`, `<company-keycloak>`) | DevOps | ingress, TLS, `AGENTOS_CORS_ALLOWED_ORIGINS`, `AGENTOS_S3_EXTERNAL_URL`, redirect URI của Keycloak |
| 8 | **Redis HA + khi nào nâng replica api** — client SSE pub/sub **chưa Sentinel-aware** (**TD-0344**); cổng an toàn còn mở (**TD-0320** SIGSEGV parking conn) | DevOps + B | overlay FPT Cloud đang ghim `replicaCount: 1` + `hpa.enabled: false`. Flip phải làm **một lần đủ bộ**: `AGENTOS_SSE_BUS_MODE=redis` + endpoint HA + budget `maxReplicas × pool maxSize < max_connections` |
| 9 | **PgBouncer** (**TD-0318**: DSN chính chưa qua pooler) + ngân sách `max_connections` | DevOps | điều kiện để nâng `maxReplicas` an toàn |
| 10 | **Probe cho `agentos-ui-v2`** (chart chưa có liveness/readiness) | DevOps (đổi chart) | rollout portal không an toàn |
| 11 | **Exporter OTel prod** (hiện `debug` → stdout) + nơi nhận trace/metric/log | DevOps | quan sát prod |
| 12 | **Retention Temporal prod** (local 3d) + `numHistoryShards` (bất biến sau install) | DevOps + B | phải chốt **trước** lần cài đầu |
| 13 | **Nguồn + cửa sổ ETL v2→v3** (`AGENTOS_ETL_SOURCE_*`) và thứ tự cutover theo bộ phận | B + DevOps | T-41, kế hoạch tắt v2 (+30 ngày sau bộ phận cuối) |
| 14 | **`cowork-updates` cho staging/prod** — hiện là manifest local, chưa có chart/GitOps | DevOps | phân phối bản cập nhật Cowork ngoài máy dev |
| 15 | **Reranker + bake-off embedding lên card #2** — đã có spec `kb-v2-port` (R-5/R-7/R-31). Bake-off **composer** vẫn là tương lai (spec riêng + GPU thêm) | B + M | §5.3 |

---

## 11. Lệnh vận hành hay dùng

```bash
# Dựng toàn bộ sandbox local (idempotent) — cụm kind `agentos`, cổng 8080/8443
bash infra/helm/bootstrap/install-all.sh

# Trạng thái
kubectl --context kind-agentos get pods -n agentos
kubectl --context kind-agentos get pods -n agentos-infra

# Kiểm qua ingress mà không sửa /etc/hosts
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/bff/healthz

# Redeploy nhanh (build + kind load + rollout restart, song song)
./scripts/deploy-fast.sh                 # cả 5 service
./scripts/deploy-fast.sh api ui-v2
./scripts/deploy-fast.sh --helm bff      # khi values/template/secret đổi
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api

# Rollback
kubectl -n agentos rollout undo deployment/agentos-api
helm -n agentos rollback agentos-api <REVISION>

# Kiểm env thật trong pod (tầng 3 của luật env.ci)
kubectl -n agentos exec deploy/agentos-api    -- sh -c 'echo $LLM_BASE_URL_STANDARD'
kubectl -n agentos exec deploy/agentos-worker -- sh -c 'echo $LLM_BASE_URL_GUARD'
```

> `scripts/deploy-fast.sh` và `install-all.sh` đều **từ chối chạy** nếu tên cluster/namespace/context/image chứa chữ `agentops` — v2 không bao giờ là mục tiêu.
> `scripts/deploy/{preflight,deploy-prod,rollback-prod,smoke-prod,render-helm}.sh` dành cho cụm prod thật (ESO, realm/S3 thật); **không chạy local**. Lưu ý các script này còn default namespace theo tên cũ (`ho-agentos`/`ho-agentos-infra`) ⇒ phải truyền `APP_NAMESPACE=agentos INFRA_NAMESPACE=agentos-infra`.

### 11.1 Sandbox local: issuer, CA local, máy thử Windows (spec `cowork-windows` R-8)

**Một issuer duy nhất cho toàn realm local:** `https://agentos.test:8443/auth/realms/agentos`.

| Chỗ đặt | Giá trị |
|---|---|
| `infra/helm/bootstrap/install-all.sh` | `KC_PUBLIC_BASE` mặc định `https://agentos.test:8443/auth` ⇒ realm `frontendUrl` ⇒ `iss` của mọi token (Cowork PKCE, ROPC `/api/auth/login`, BFF) |
| `infra/helm/agentos-{api,worker}/values-local.yaml` | `AGENTOS_KEYCLOAK_ISSUER` |
| `infra/helm/agentos-bff/values-local.yaml` | `AGENTOS_BFF_OIDC_ISSUER` |
| `infra/helm/agentos-mcp-gateway/values-local.yaml` | `jwtAuth.issuer` |
| `infra/k8s/local/keycloak-ingress.yaml` | `/auth/{realms,resources,js}` chỉ trên host `agentos.test` (đã bỏ host `agentos.localhost`) |

Năm chỗ trên phải **giống từng byte** — lệch một chỗ là `401 Invalid issuer` trên mọi endpoint (TD-0426). Trước đây issuer là `agentos.localhost`; đã bỏ vì Windows ép mọi tên `*.localhost` về loopback **của chính máy Windows**, nên trình duyệt trên máy thử bị đưa sang sai máy khi cụm kind chạy trên Mac.

**Hệ quả trên Mac (TD-0469):** trình duyệt hệ thống phải phân giải được `agentos.test` (vốn đã cần cho Portal). Cần dòng `127.0.0.1 agentos.test s3.agentos.test` trong `/etc/hosts` (cần sudo). Máy không có dòng này sẽ không mở được trang đăng nhập Keycloak — **chưa kiểm trên các máy dev hiện có**. `curl`/script vẫn dùng được `--resolve agentos.test:8443:127.0.0.1`.

**CA local — `scripts/local-ca.sh`:**

| Lệnh | Việc làm |
|---|---|
| `scripts/local-ca.sh generate` | Chỉ tạo file: CA ở `~/.agentos/local-ca/` (thư mục 0700, khoá 0600, **ngoài repo**; chạy lại thì **dùng lại** CA), leaf 397 ngày cho `agentos.test`, `s3.agentos.test`, `agentos.localhost` (tự cấp lại khi thiếu SAN / sắp hết hạn 30 ngày), xuất `local-ca.cer` (DER, chỉ phần public) + in SHA-256 fingerprint |
| `scripts/local-ca.sh apply` | `generate` + secret TLS `agentos-infra/agentos-local-tls` trên context `kind-agentos` (từ chối mọi tên chứa `agentops`), rồi kiểm controller ingress-nginx có cờ `--default-ssl-certificate=agentos-infra/agentos-local-tls` |
| `LOCAL_CA_DIR=<dir>` | Đổi chỗ để CA (từ chối nếu nằm trong repo) — dùng để thử `generate` vào thư mục tạm |

`install-all.sh` (bước 4) gọi `local-ca.sh apply` **trước** khi cài ingress-nginx và truyền `controller.extraArgs.default-ssl-certificate`. Không ingress app nào có khối `tls:`, nên mọi host trên controller dùng chứng chỉ mặc định này. Trên Mac, tin CA hay không là tuỳ (host process của Cowork kênh local vẫn giữ ngoại lệ sandbox); để `curl` kiểm chứng chỉ thật:

```bash
curl --cacert ~/.agentos/local-ca/ca.crt --resolve agentos.test:8443:127.0.0.1 \
  https://agentos.test:8443/api/healthz                     # không -k
curl -sk --resolve agentos.test:8443:127.0.0.1 \
  https://agentos.test:8443/auth/realms/agentos/.well-known/openid-configuration \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["issuer"])'
#   → https://agentos.test:8443/auth/realms/agentos
```

**Máy thử Windows (bước HUMAN — agent không được làm):**

1. Chép `~/.agentos/local-ca/local-ca.cer` sang máy Windows, đối chiếu SHA-256 fingerprint mà `local-ca.sh` in ra, rồi nhập vào kho của **người dùng hiện tại** (Windows hiện hộp xác nhận):
   `Import-Certificate -FilePath .\local-ca.cer -CertStoreLocation Cert:\CurrentUser\Root`
2. Thêm vào `C:\Windows\System32\drivers\etc\hosts` (cần admin): `<IP LAN của Mac> agentos.test s3.agentos.test`.
3. Kiểm: `Invoke-WebRequest https://agentos.test:8443/api/healthz -UseBasicParsing` ⇒ `200`, **không** tắt kiểm chứng chỉ.

**Cổng 8443 từ LAN (chưa kiểm):** `infra/kind/cluster.yaml` không đặt `listenAddress` cho `extraPortMappings`, nên kind publish `0.0.0.0:8443` (theo ghi chú trong `keycloak-ingress.yaml`, đã thấy qua `docker ps`) ⇒ máy khác trong LAN gọi được tới Mac. macOS Application Firewall có thể chặn/hỏi cho kết nối vào Docker Desktop — **chưa kiểm**; nếu Windows không tới được, kiểm System Settings → Network → Firewall trước. Hệ quả bảo mật: ingress local (Portal, API, trang login Keycloak) lộ ra LAN; admin console Keycloak vẫn không được route (allowlist trong `keycloak-ingress.yaml`).

---

## 12. Nguồn đã kiểm + các điểm ước tính

### 12.1 Nguồn (đọc/grep ngày 2026-10-18)

| Nội dung | File |
|---|---|
| Image gốc, cổng, user, entrypoint | `infra/docker/{api,worker,bff,edge-gateway,ui-v2}.Dockerfile`, `infra/browser-worker/Dockerfile`, `infra/codegen-sandbox/runner/Dockerfile`, `infra/postgres/pgvector.Dockerfile` |
| Replica · resources · probe · ingress · NetworkPolicy · secret | `infra/helm/agentos-{api,worker,ui-v2,bff,edge-gateway,codegen-sandbox}/values*.yaml` + `templates/**` |
| Bootstrap + bản chart middleware | `infra/helm/bootstrap/install-all.sh`, `infra/helm/bootstrap/values/{postgres,keycloak,temporal,minio,otel,ingress}.values.yaml` |
| GPU / vLLM | `infra/helm/vllm/{values,values-composer,values-guard}.yaml` + `templates/**`, `docs/runbook/vllm-selfhost.md` |
| Overlay môi trường | `infra/helm/values-fpt-cloud.yaml`, `values-fpt-ai-factory.yaml`, `infra/helm/postgres/{pgvector.base,values-fpt-cloud,values-fpt-ai-factory}.yaml`, `infra/helm/regions/values-{vn,eu,us,jp}.yaml` |
| Cụm local + manifest phụ | `infra/kind/cluster.yaml`, `infra/k8s/local/{redis,cowork-updates,keycloak-ingress}.yaml` |
| CI | `.gitlab-ci.yml`, `scripts/contracts/{install.sh,package.json,requirements.txt}`, `services/{ui-v2,bff}/package.json`, `services/edge-gateway/Cargo.toml`, `apps/cowork/src-tauri/Cargo.toml` |
| LLM tier · embedding · reranker | `services/api/config_llm.py`, `services/api/config_flags.py`, `services/api/config_fallback.py`, `services/runtime/knowledge/retrieve.py` |
| Khoá ký Edge | `services/runtime/devices/config.py`, `services/tests/test_de_chart_values.py` |
| Quyết định kiến trúc | ADR-0057 (model self-host), ADR-0066 (Edge Gateway), ADR-0068 (BFF), ADR-0069 (deployment mới · tên · ETL), ADR-0070 (Serving/Kong) |
| Trạng thái việc / OQ / nợ | `docs/project/tracker.md`, `docs/techdebt/TECHDEBT.md` |
| Script deploy | `scripts/deploy-fast.sh`, `scripts/deploy/*.sh`, `scripts/cowork-release.sh` |

### 12.2 Các điểm **ước tính / chưa verify** (phải đo lại khi deploy)

| # | Điểm | Vì sao |
|---|---|---|
| 1 | **Toàn bộ số VRAM / KV cache / số chuỗi đồng thời** ở §5.2 và **ngân sách card #2** ở §5.3 (trọng số, phần `gpu-memory-utilization`, p95 guard khi có tải) | Repo **không có GPU**; chart chỉ verify bằng `helm lint`/`helm template`. Số thật nằm trong log vLLM lúc boot |
| 2 | Thời gian cold-start vLLM | Ngân sách startup probe là **20 phút** (giới hạn trên), không phải số đo |
| 3 | Dung lượng PVC PostgreSQL/MinIO prod (50Gi / 100Gi theo overlay) | Con số trong overlay, chưa dựa trên khối lượng KB/recording thật |
| 4 | RAM runner để chạy kind cho E2E (~16 GB) | Suy từ việc bootstrap chạy 19 pod; chưa đo |
| 5 | Phiên bản Node mà `contracts-check` thực sự có (apt không pin) vs `engines >= 22` | Chưa chạy job đó để xác nhận |
| 6 | ~~Composer có phục vụ tier `decision` được hay không~~ | **Đã verify 2026-10-21** trên endpoint H100 (logprobs, top_logprobs=20) — không còn là ước tính |
| 7 | Gemma 4 MTP / reasoning-parser | Model-specific, **chưa verify** trên model card ⇒ `speculativeConfig` và `reasoningParser` để trống |
| 8 | `docs/devops-deployment/capacity-and-sizing.md` | Tài liệu **v2**, số resources trong đó **đã lệch** so với chart v3 hiện tại ⇒ dùng **chart** làm nguồn, không dùng bảng đó |
| 9 | `docs/runbook/vllm-selfhost.md` | Viết theo tên **v2** (`ho-agentops*`, `agentops-vllm-*`) ⇒ đổi sang `agentos`/`agentos-infra`/`agentos-vllm-*` khi áp cho v3 |
| 10 | `docs/devops-deployment/DEVOPS-HANDOFF.md` | Handoff của **v2**; vài luật đã lỗi thời cho v3 (ví dụ "API replicaCount=1 vì SSE in-process" — v3 đã có SSE qua Redis pub/sub) |
