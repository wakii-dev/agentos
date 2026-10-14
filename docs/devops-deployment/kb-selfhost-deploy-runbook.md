# Runbook triển khai KB chatbot (self-host LLM) — Wave 1–3

> **Owner:** KhoiPD (`KhoiPD@fpt.com`)
> **Audience:** DevOps / release engineer đưa wave 1–3 lên cluster thật; SRE on-call rollback; Security/Audit reviewer.
> **Pre-requisites:** Đã đọc [Deployment hub](./README.md) + tài liệu đồng hành [`release-wave1-3-selfhost-guide.html`](./release-wave1-3-selfhost-guide.html); có production/staging Kubernetes context; `helm` 3, `kubectl`, `cosign`, `jq`, `curl`; quyền RBAC trên namespace `ho-agentops` + `ho-agentops-infra`.
> **Version:** 1.0
> **Last reviewed:** 2026-10-12
> **Next review:** 2026-12-15
> **Companion docs:** [`release-wave1-3-selfhost-guide.html`](./release-wave1-3-selfhost-guide.html) *(reference — bảng 34 khóa env đầy đủ ở §3)*, [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md), [`secrets-architecture.md`](./secrets-architecture.md), [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md), [`database-operations.md`](./database-operations.md), [`load-test-runbook.md`](./load-test-runbook.md), [`production-deployment-runbook.md`](./production-deployment-runbook.md).
>
> **🔹 Chỉ cần đưa lên cluster CI để test chat?** Dùng [`kb-chat-ci-deploy-runbook.md`](./kb-chat-ci-deploy-runbook.md) — bản gọn cho CI (`fke-ci-finops-agent`, ns `ho-agentops`): không có GPU/vLLM, config qua `ci-configuration/bo/ho-agentops-{api,worker}.git:env.ci`, có khối `env.ci` copy-paste + 4 lệnh smoke. Runbook NÀY là cho cluster thật (GPU, ESO/Vault, cổng nghiệm thu).

---

## 0 · Cách dùng runbook này

- Đây là **runbook THỰC THI**: tài liệu đồng hành `release-wave1-3-selfhost-guide.html` MÔ TẢ (bảng 34 khóa env đầy đủ ở §3, DELTA ở §2, cổng nghiệm thu ở §5); runbook này CHẠY từng bước. Khóa env đầy đủ → mở guide; khóa tới hạn đã nhúng inline bên dưới.
- Mỗi STEP có 4 phần: **lệnh** (bash copy-paste) · **kết quả mong đợi** · **lệnh verify** · **nếu fail**.
- **HAI đường triển khai, chốt ngay ở Phase 0 theo GPU:**
  - **PATH A — có GPU (đích ADR-0057):** deploy vLLM self-host (composer `gemma4:26b-a4b` + guard `gemma4:e4b`), `LLM_PROVIDER_*=openai_compat`. Dữ liệu HR nhạy cảm KHÔNG rời công ty.
  - **PATH B — chưa có GPU (TD-0306):** `LLM_PROVIDER_*=anthropic` làm **tạm thời, có-chấp-nhận-rủi-ro TƯỜNG MINH** — dữ liệu HR nhạy cảm RỜI công ty qua Anthropic (trái ADR-0057). Yêu cầu: **văn bản risk-accept có chữ ký B/A + Anthropic credit**. Mỗi phase ghi rõ áp cho path nào.
- **Config là GitOps-source-NEUTRAL.** "Đưa config vào cluster" nghĩa là commit vào **nguồn GitOps của ConfigMap** của cluster đích: `env.ci` (`ci-configuration/bo/<service>.git`) nếu cluster theo mô hình fpt-cloud, **HOẶC** prod Helm values / Kustomize overlay / Argo CD app của cluster đó. `env.ci` render **vào** một k8s ConfigMap (+ một số `env:` literal trực tiếp trên Deployment, **thắng** `envFrom` ConfigMap) — vẫn là k8s (rules §5.10). **Luật cứng (mọi đường):** KHÔNG `kubectl set env` / `kubectl patch` một-lần mà không commit vào nguồn GitOps (redeploy sẽ revert); set **api VÀ worker cùng lúc**; **secret** (HF token, vLLM bearer, Anthropic key, DB, S3) đi qua **ExternalSecret/ESO → k8s Secret**, KHÔNG vào ConfigMap.
- Namespace mặc định: app `ho-agentops`, infra `ho-agentops-infra`. Chỉnh theo cluster nếu khác.

---

## Phase 0 — Prereqs & access

### STEP 0.1 — Kube-context + công cụ

```bash
export KUBE_CONTEXT="<prod-context>"          # vd prod-fpt-smartcloud
export APP_NAMESPACE="ho-agentops"
export INFRA_NAMESPACE="ho-agentops-infra"
kubectl config use-context "$KUBE_CONTEXT"
for b in kubectl helm cosign jq curl; do command -v "$b" >/dev/null && echo "ok $b" || echo "MISSING $b"; done
helm version --short; kubectl version --output=json | jq -r '.serverVersion.gitVersion'
```

- **Kết quả mong đợi:** `ok` cho cả 5 công cụ; `helm` v3.x; server k8s ≥ 1.21 (cần label tự động `kubernetes.io/metadata.name` cho NetworkPolicy namespaceSelector).
- **Verify:** `kubectl auth can-i create deployments -n "$APP_NAMESPACE"` → `yes`; `kubectl auth can-i get secrets -n "$APP_NAMESPACE"` → `yes`.
- **Nếu fail:** thiếu công cụ → cài trước; `no` RBAC → xin quyền (preflight G0 sẽ chặn ở Phase 5 nếu thiếu).

### STEP 0.2 — Chốt GPU → chọn PATH A hay B

```bash
kubectl get nodes -L nvidia.com/gpu.product -o wide
kubectl get nodes -o json | jq -r '.items[].status.allocatable | select(."nvidia.com/gpu"!=null) | ."nvidia.com/gpu"'
```

- **Kết quả mong đợi:** có node báo `nvidia.com/gpu` allocatable ≥ 1 → **PATH A**. Trống → **PATH B**.
- **Verify:** ghi quyết định PATH A/B vào bảng SIGN-OFF (cuối tài liệu). PATH B → đính kèm **văn bản risk-accept đã ký** (dữ liệu nhạy cảm ra Anthropic, trái ADR-0057) trước khi đi tiếp.
- **Nếu fail (PATH B nhưng chưa có risk-accept):** DỪNG. Không được chạy PATH B khi chưa có chữ ký B/A.

### STEP 0.3 — PG extensions ĐÃ CÓ (không cài gì thêm)

Entity layer chạy trên **PostgreSQL thuần — KHÔNG thêm extension nào, KHÔNG Apache AGE / graph engine**. Ba extension KB cần (`vector`, `unaccent`, `pgcrypto`) do migration tự tạo `CREATE EXTENSION IF NOT EXISTS` và đã có sẵn trên DB đích.

```bash
kubectl -n "$INFRA_NAMESPACE" exec deploy/agentops-api -n "$APP_NAMESPACE" -- \
  python -c "import os,psycopg;c=psycopg.connect(os.environ['AGENTOPS_DB_URL']);\
print([r[0] for r in c.execute(\"SELECT extname FROM pg_extension ORDER BY 1\").fetchall()])" 2>/dev/null \
  || echo "api chưa deploy — chạy lại STEP này sau Phase 5"
```

- **Kết quả mong đợi:** list chứa `vector`, `unaccent`, `pgcrypto` (+ `plpgsql`). KHÔNG cần `age`.
- **Verify (chạy trực tiếp trên pod Postgres nếu api chưa lên):** `kubectl -n "$INFRA_NAMESPACE" exec postgres-postgresql-0 -- psql -U agentops -d agentops -c "SELECT extname FROM pg_extension;"` (user/db theo DSN của bạn).
- **Nếu fail (thiếu `vector`):** migration sẽ cố `CREATE EXTENSION` lúc boot; nếu role DB không có quyền tạo extension, chạy một lần `infra/helm/postgres/enable-pgvector.sql` bằng role superuser rồi redeploy. KHÔNG cần cài gì cho entity layer.

### STEP 0.4 — Middleware tới hạn phải reachable

```bash
kubectl -n "$INFRA_NAMESPACE" get pods -l app.kubernetes.io/name=postgresql
kubectl -n "$INFRA_NAMESPACE" get svc temporal-frontend minio keycloak redis 2>/dev/null
```

- **Kết quả mong đợi:** Postgres `Running`; thấy Service của Temporal (`temporal-frontend:7233`), MinIO (`:9000`), Keycloak, Redis.
- **Verify:** Redis cho SSE đa-replica — `kubectl -n "$INFRA_NAMESPACE" exec deploy/redis -- redis-cli ping` → `PONG` (hoặc endpoint Redis HA của cluster).
- **Nếu fail:** middleware chết → khởi động lại, KHÔNG mock. Temporal unreachable → API sẽ âm thầm rơi về in-process executor (governance khác) — phải sửa trước go-live.

---

## Phase 1 — Secrets qua ExternalSecret / ESO

> Mọi credential vào **k8s Secret `{release}-secret`** qua ExternalSecret (ESO bridge từ Vault `kv/agentops/*`), KHÔNG vào ConfigMap, KHÔNG `kubectl create secret` một-lần ở prod. Charts bật ESO bằng `externalSecrets.useExternalSecrets=true` (mặc định `false` = local). DB + S3 + vault key + Anthropic key của **worker** đã có đường ESO sẵn.

### STEP 1.1 — Bật ESO cho api + worker (cả hai path)

```bash
# Trong Helm values của cluster (GitOps source), đặt cho CẢ api VÀ worker:
#   externalSecrets.useExternalSecrets: true
# Vault phải có: kv/agentops/db (username,password), kv/agentops/s3 (access_key,secret_key),
#   kv/agentops/vault (transit_key), kv/agentops/keycloak (client_secret[...]),
#   kv/agentops/browser-worker (internal_token), kv/agentops/fptchat (bot_token).
kubectl -n "$APP_NAMESPACE" get clustersecretstore vault-backend
```

- **Kết quả mong đợi:** `ClusterSecretStore vault-backend` tồn tại, `STATUS=Valid`.
- **Verify:** sau khi deploy app (Phase 5) — `kubectl -n "$APP_NAMESPACE" get externalsecret` → `agentops-api-secret` / `agentops-worker-secret` `SecretSynced=True`.
- **Nếu fail:** store không Valid → sửa ESO/Vault auth trước; đây là blocker cho mọi secret.

### STEP 1.2 (PATH A) — HF token + (tùy chọn) vLLM bearer

Chart vLLM tham chiếu một Secret **đã tồn tại** `vllm-hf-token` (key `token`) — chart KHÔNG tự tạo. Tạo bằng ExternalSecret (ưu tiên) để không one-off:

```bash
cat <<'YAML' | kubectl apply -n "$INFRA_NAMESPACE" -f -
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: vllm-hf-token
spec:
  refreshInterval: 1h
  secretStoreRef: { name: vault-backend, kind: ClusterSecretStore }
  target: { name: vllm-hf-token, creationPolicy: Owner }
  data:
    - secretKey: token
      remoteRef: { key: kv/agentops/llm, property: hf_token }
YAML
```

- **Kết quả mong đợi:** Secret `vllm-hf-token` xuất hiện trong `ho-agentops-infra` với key `token`.
- **Verify:** `kubectl -n "$INFRA_NAMESPACE" get secret vllm-hf-token -o jsonpath='{.data.token}' | base64 -d | cut -c1-3; echo` → `hf_`.
- **Nếu fail (chưa có Vault path):** fallback tạm, có chủ đích: `kubectl -n "$INFRA_NAMESPACE" create secret generic vllm-hf-token --from-literal=token=<HF_TOKEN>` — rồi ghi nợ chuyển sang ESO. vLLM bearer: chỉ cần khi bật `apiKey.enabled=true` trên chart vLLM; khi đó set `LLM_API_KEY_<TIER>` ở Secret api+worker (KHÔNG ConfigMap). Mặc định vLLM KHÔNG bearer (ingress NetworkPolicy là access-control) → bỏ qua bước này.

### STEP 1.3 (PATH B) — ANTHROPIC_API_KEY cho worker VÀ api

Worker đã có đường ESO cho `ANTHROPIC_API_KEY` (từ `kv/agentops/llm` property `anthropic_api_key`). **API cũng gọi LLM** (guard + compose trên bề mặt `kb_chat`), nhưng ExternalSecret của **api hiện KHÔNG map** `ANTHROPIC_API_KEY` → phải thêm khóa này vào nguồn ExternalSecret của api (xem UNVERIFIED #2).

```bash
# Vault: đảm bảo kv/agentops/llm có property anthropic_api_key.
# worker: đã map sẵn. api: thêm map ANTHROPIC_API_KEY vào externalsecret của api trong Helm values/overlay.
kubectl -n "$APP_NAMESPACE" get secret agentops-worker-secret -o jsonpath='{.data.ANTHROPIC_API_KEY}' | base64 -d | cut -c1-7; echo
```

- **Kết quả mong đợi (sau Phase 5):** worker secret có `ANTHROPIC_API_KEY` bắt đầu `sk-ant-`.
- **Verify:** `kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- sh -c '[ -n "$ANTHROPIC_API_KEY" ] && echo set || echo EMPTY'` → `set`.
- **Nếu fail (api `EMPTY`):** KB chat trên API sẽ fail-closed "LLM not configured" → thêm `ANTHROPIC_API_KEY` vào ExternalSecret của api. KHÔNG để literal trên Deployment / ConfigMap.

---

## Phase 2 — (PATH A) Deploy vLLM composer + guard

> **CHỈ PATH A.** PATH B bỏ qua toàn bộ Phase 2. ONE chart `infra/helm/vllm`, cài **mỗi role một Helm release** trong `ho-agentops-infra`. Release name = Service name mà `LLM_BASE_URL_<TIER>` trỏ tới.

### STEP 2.1 — Cài composer (Gemma 4 26B-A4B FP8)

```bash
helm upgrade --install agentops-vllm-composer infra/helm/vllm -n "$INFRA_NAMESPACE" \
  -f infra/helm/vllm/values-composer.yaml \
  --set persistence.storageClass=<gpu-storageclass> \
  --set-json 'nodeSelector={"nvidia.com/gpu.product":"<GPU-LABEL>"}' \
  --set-json 'tolerations=[{"key":"nvidia.com/gpu","operator":"Exists","effect":"NoSchedule"}]' \
  --wait --timeout 25m
```

- **Kết quả mong đợi:** release deploy; pod `agentops-vllm-composer` kéo weights (vài chục GB) rồi `Running`. Cold-start tới ~20 phút (startup probe 120×10s) — KHÔNG phải treo.
- **Verify:** `kubectl -n "$INFRA_NAMESPACE" rollout status deploy/agentops-vllm-composer --timeout=25m`.
- **Nếu fail:** `Insufficient nvidia.com/gpu` → sai nodeSelector/toleration/`gpu.count`; `CreateContainerError` HF 401 → thiếu/sai `vllm-hf-token` (STEP 1.2); strategy là `Recreate` (GPU pod không surge được) nên rollout chờ pod cũ thoát.

### STEP 2.2 — Cài guard (Gemma 4 E4B)

```bash
helm upgrade --install agentops-vllm-guard infra/helm/vllm -n "$INFRA_NAMESPACE" \
  -f infra/helm/vllm/values-guard.yaml \
  --set persistence.storageClass=<gpu-storageclass> \
  --set-json 'nodeSelector={"nvidia.com/gpu.product":"<GPU-LABEL-or-MIG>"}' \
  --set-json 'tolerations=[{"key":"nvidia.com/gpu","operator":"Exists","effect":"NoSchedule"}]' \
  --wait --timeout 20m
```

- **Kết quả mong đợi:** pod `agentops-vllm-guard` `Running` (E4B nhỏ, MIG slice là đủ).
- **Verify:** `kubectl -n "$INFRA_NAMESPACE" rollout status deploy/agentops-vllm-guard --timeout=20m`.
- **Nếu fail:** như 2.1.

### STEP 2.3 — Verify `/health` 200 + `/v1/models` id

```bash
kubectl -n "$INFRA_NAMESPACE" run vllm-probe --rm -i --restart=Never --image=curlimages/curl:8.8.0 -- sh -c '
  for s in agentops-vllm-composer agentops-vllm-guard; do
    echo "== $s =="
    curl -s -o /dev/null -w "health:%{http_code}\n" http://$s.ho-agentops-infra.svc.cluster.local:8000/health
    curl -s http://$s.ho-agentops-infra.svc.cluster.local:8000/v1/models
    echo
  done'
```

- **Kết quả mong đợi:** `health:200` cho cả hai; `/v1/models` composer trả id `google/gemma-4-26B-A4B-it`, guard trả `google/gemma-4-E4B-it`.
- **Verify:** id trong `/v1/models` == `LLM_MODEL_<TIER>` sẽ set ở Phase 3 (nếu lệch → mọi request 404 model).
- **Nếu fail:** `health:503` = engine chưa load xong (chờ) hoặc chết (xem `kubectl logs`); `/v1/models` id khác = `model.servedName` lệch — sửa values rồi `helm upgrade`.

---

## Phase 3 — Config vào ConfigMap qua nguồn GitOps

> Đưa các khóa dưới vào **ConfigMap** của cluster qua nguồn GitOps (env.ci / prod Helm values / Kustomize / Argo CD). **Set cho CẢ api VÀ worker.** Bảng 34 khóa đầy đủ: guide `release-wave1-3-selfhost-guide.html` §3. Dưới đây là **các khóa tới hạn inline**. KHÔNG `kubectl set env` một-lần (revert khi redeploy).

### STEP 3.1 (PATH A) — LLM tiers trỏ vLLM

```bash
# ConfigMap data (api + worker) — PATH A:
LLM_PROVIDER_LIGHT=openai_compat
LLM_PROVIDER_STANDARD=openai_compat
LLM_PROVIDER_VISION=openai_compat
LLM_PROVIDER_GUARD=openai_compat
LLM_BASE_URL_LIGHT=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_BASE_URL_STANDARD=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_BASE_URL_VISION=http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_BASE_URL_GUARD=http://agentops-vllm-guard.ho-agentops-infra.svc.cluster.local:8000/v1
LLM_MODEL_LIGHT=google/gemma-4-26B-A4B-it
LLM_MODEL_STANDARD=google/gemma-4-26B-A4B-it
LLM_MODEL_VISION=google/gemma-4-26B-A4B-it
LLM_MODEL_GUARD=google/gemma-4-E4B-it
LLM_EXTRA_BODY_LIGHT={"reasoning_effort":"none"}
LLM_EXTRA_BODY_STANDARD={"reasoning_effort":"none"}
LLM_EXTRA_BODY_VISION={"reasoning_effort":"none"}
LLM_EXTRA_BODY_GUARD={"reasoning_effort":"none"}
LLM_PROVIDER_HEAVY=anthropic          # GIỮ Anthropic (fallback có chủ đích, ADR-0057 §6)
```

- **Kết quả mong đợi:** tier light/standard/vision/guard chạy self-host; `guard` BẮT BUỘC có `LLM_BASE_URL_GUARD` (tier `guard` không có default localhost → blank = fail-loud).
- **Verify:** 3 tầng (STEP 3.4).
- **Nếu fail:** VISION — `gemma-4-26B-A4B-it` là tier text; nếu Gemma-4 không nhận image block, trỏ `LLM_BASE_URL_VISION`/`LLM_MODEL_VISION` sang một endpoint VL riêng (xem UNVERIFIED #3). `LLM_EXTRA_BODY_*` phải là JSON object hợp lệ, không đụng khóa reserved (`model/messages/stream/max_tokens/tools/...`) — sai → gateway raise lúc gọi.

### STEP 3.2 (PATH B) — LLM tiers trỏ Anthropic (tạm, risk-accepted)

```bash
# ConfigMap data (api + worker) — PATH B:
LLM_PROVIDER_LIGHT=anthropic
LLM_PROVIDER_STANDARD=anthropic
LLM_PROVIDER_VISION=anthropic
LLM_PROVIDER_GUARD=anthropic
LLM_PROVIDER_HEAVY=anthropic
# LLM_MODEL_* tùy chọn: bỏ trống ⇒ default theo provider (light=claude-haiku-4-5-20251001,
#   standard=claude-sonnet-4-6, vision=claude-sonnet-4-6, guard=claude-haiku-4-5-20251001).
# LLM_BASE_URL_* / LLM_EXTRA_BODY_*: KHÔNG dùng cho anthropic (bỏ trống).
# ANTHROPIC_API_KEY đi qua Secret (Phase 1.3), KHÔNG ở đây.
```

- **Kết quả mong đợi:** mọi tier gọi Claude; không cần vLLM.
- **Verify:** STEP 3.4 (`LLM_PROVIDER_STANDARD=anthropic`); + Phase 1.3 (api có `ANTHROPIC_API_KEY`).
- **Nếu fail:** api/worker thiếu key → fail-closed; guard tier anthropic dùng model `claude-haiku-4-5-20251001` (entry sẵn), không cần base_url.

### STEP 3.3 (cả hai path) — Redis/SSE + quota/admission + db-pool

```bash
# ConfigMap data (api + worker):
AGENTOPS_SSE_BUS_MODE=redis            # 'redis' khi >1 replica (fail-loud nếu Redis chết); 'auto' nếu muốn degrade
REDIS_URL=redis://<redis-ha-host>:6379/0
AGENTOPS_REDIS_PUBSUB_URL=redis://<redis-ha-host>:6379/0   # worker publish, api listen
# (tùy chọn tách DB logic) AGENTOPS_REDIS_CACHE_URL / AGENTOPS_REDIS_LOCK_URL
# (tùy chọn Sentinel HA) AGENTOPS_REDIS_SENTINELS=host1:26379,host2:26379 ; AGENTOPS_REDIS_SENTINEL_MASTER=mymaster
AGENTOPS_QUOTA_ENABLED=true
AGENTOPS_QUOTA_USER_RPM=20
AGENTOPS_QUOTA_TENANT_RPM=3000
AGENTOPS_ADMISSION_MAX_INFLIGHT=64
AGENTOPS_ADMISSION_QUEUE_WAIT_S=8.0
AGENTOPS_LLM_MAX_CONCURRENCY=8
AGENTOPS_GUARD_TIMEOUT_S=10.0
# db-pool (render qua configmap.yaml, sống ngoài range env nên overlay thay env không drop):
AGENTOPS_DB_POOL_ENABLED=true
AGENTOPS_DB_POOL_MAX_SIZE=20           # api; worker mặc định 10
AGENTOPS_DB_POOL_TIMEOUT_S=10.0
```

- **Kết quả mong đợi:** SSE fan-out qua Redis (an toàn >1 replica); quota + admission bật.
- **Verify:** `(api_pods + worker_pods) × AGENTOPS_DB_POOL_MAX_SIZE < Postgres max_connections` (live 100). SSE: STEP 3.4.
- **Nếu fail:** `AGENTOPS_SSE_BUS_MODE=redis` + Redis unreachable ⇒ api **fail loud lúc startup** (chủ ý). Chưa có Redis HA → tạm `auto` (degrade in-process + metric `agentops_sse_bus_fallback_total`) NHƯNG khi đó phải giữ api 1 replica (xem Phase 5).

### STEP 3.4 — Verify 3 tầng config (api + worker)

```bash
K=LLM_BASE_URL_STANDARD   # đổi K cho từng khóa cần kiểm
for d in agentops-api agentops-worker; do
  echo "== $d / $K =="
  echo "ConfigMap: $(kubectl -n "$APP_NAMESPACE" get configmap ${d}-config -o jsonpath="{.data.$K}")"
  echo "direct-env: $(kubectl -n "$APP_NAMESPACE" get deploy $d -o json | jq -r --arg K "$K" '.spec.template.spec.containers[].env[]? | select(.name==$K) | .value // "none"')"
  echo "pod printenv: $(kubectl -n "$APP_NAMESPACE" exec deploy/$d -- sh -c "printenv $K")"
done
```

- **Kết quả mong đợi:** cả ba tầng khớp giá trị bạn commit.
- **Verify:** nếu "direct-env" KHÁC `none`, nó **thắng** `envFrom` ConfigMap (rules §5.10) — pod printenv phải == direct-env, không phải ConfigMap.
- **Nếu fail (pod khác ConfigMap):** có `env:` literal trực tiếp trên Deployment đè khóa — sửa literal đó trong nguồn GitOps, KHÔNG chỉ sửa ConfigMap. Pod chưa restart sau commit → rollout restart qua Phase 5 (không one-off).

---

## Phase 4 — NetworkPolicy egress api/worker → LLM

> CNI thật (Calico/Cilium) enforce NetworkPolicy. `extraEgress` (list `NetworkPolicyEgressRule`) nối vào `egress:` của policy api/worker. Mặc định `extraEgress: []`.

### STEP 4.1 (PATH A) — egress tới vLLM

Base egress của api VÀ worker **đã cho phép** namespace `ho-agentops-infra` (mọi port). vLLM cài vào `ho-agentops-infra` (Phase 2) ⇒ **egress tới vLLM đã mở sẵn, không cần `extraEgress`**. Chỉ set `extraEgress` nếu vLLM nằm ở namespace KHÁC:

```bash
# CHỈ khi vLLM ở namespace riêng <gpu-ns> — set cho api + worker (Helm values):
networkPolicy:
  extraEgress:
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: <gpu-ns>
      ports:
        - protocol: TCP
          port: 8000
```

- **Kết quả mong đợi:** api/worker nối được tới vLLM:8000.
- **Verify (empirical, từ pod):**
```bash
for d in agentops-api agentops-worker; do
  kubectl -n "$APP_NAMESPACE" exec deploy/$d -- sh -c \
    'curl -s -o /dev/null -w "%{http_code}\n" http://agentops-vllm-composer.ho-agentops-infra.svc.cluster.local:8000/health'
done
```
→ `200` cho cả hai.
- **Nếu fail (timeout, không phải 404/200):** NetworkPolicy chặn (silent idle). Kiểm vLLM ingress cho phép `allowFromApps: [agentops-api, agentops-worker]` + `allowFromNamespace: ho-agentops` (values vLLM); nếu vLLM ở ns riêng, thêm `extraEgress` trên. Policy đánh giá trên IP pod sau DNAT.

### STEP 4.2 (PATH B) — egress tới Anthropic

Worker **đã có** egress public 80/443 (chặn private/loopback/link-local — SSRF backstop). **API KHÔNG có** rule egress public → phải thêm `extraEgress` 443 cho api:

```bash
# CHỈ cho agentops-api (worker đã mở sẵn) — Helm values:
networkPolicy:
  extraEgress:
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except:
              - 10.0.0.0/8
              - 172.16.0.0/12
              - 192.168.0.0/16
              - 169.254.0.0/16
              - 127.0.0.0/8
      ports:
        - protocol: TCP
          port: 443
```

- **Kết quả mong đợi:** api nối được `api.anthropic.com:443`.
- **Verify:**
```bash
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- sh -c \
  'curl -s -o /dev/null -w "%{http_code}\n" https://api.anthropic.com/v1/models -H "x-api-key: $ANTHROPIC_API_KEY" -H "anthropic-version: 2023-06-01"'
```
→ `200` (hoặc `401` nếu key sai, nhưng mạng ĐÃ thông).
- **Nếu fail (timeout):** api thiếu `extraEgress` 443 → thêm như trên; `000`/DNS fail → kiểm egress DNS 53 vẫn mở (base policy có).

---

## Phase 5 — Deploy app (preflight → render → deploy-prod)

> `scripts/deploy/deploy-prod.sh` tự chạy `preflight.sh` → `render-helm.sh` → `helm upgrade --install` theo thứ tự **API → UI → worker + worker-browser** (mỗi bước `--atomic --wait`), rồi `smoke-prod.sh`. Migration chạy qua Helm pre-upgrade hook của api (Phase 6).

### STEP 5.1 — Export env bắt buộc (preflight G0–G1)

```bash
export KUBE_CONTEXT="<prod-context>"
export APP_NAMESPACE="ho-agentops"  INFRA_NAMESPACE="ho-agentops-infra"
export PROD_HOST="<agentops.fpt.com.vn>"  INGRESS_CLASS="nginx"
export AGENTOPS_ENVIRONMENT="production"   # preflight CHẶN nếu != production
export AGENTOPS_DEV_AUTH="0"                # preflight CHẶN nếu != 0
export API_IMAGE="<registry>/agentops/api@sha256:<DIGEST>"      # KHÔNG :dev/:latest/:main
export UI_IMAGE="<registry>/agentops/ui@sha256:<DIGEST>"
export WORKER_IMAGE="<registry>/agentops/worker@sha256:<DIGEST>"
export BROWSER_WORKER_IMAGE="<registry>/agentops/browser-worker@sha256:<DIGEST>"
export AGENTOPS_DB_URL="postgresql://agentops:<pw>@postgres-postgresql.ho-agentops-infra.svc.cluster.local:5432/agentops"  # postgresql:// hoặc postgres:// (KHÔNG postgresql+psycopg://)
export AGENTOPS_TEMPORAL_HOST="temporal-frontend.ho-agentops-infra.svc.cluster.local:7233"
export AGENTOPS_KEYCLOAK_ISSUER="https://<sso-host>/realms/<realm>"
export AGENTOPS_KEYCLOAK_JWKS_URL="https://<sso-host>/realms/<realm>/protocol/openid-connect/certs"
export AGENTOPS_S3_ENDPOINT="https://<s3-endpoint>/"  AGENTOPS_S3_BUCKET="agentops-artifacts-prod"
export AGENTOPS_S3_ACCESS_KEY="<FROM_VAULT>"  AGENTOPS_S3_SECRET_KEY="<FROM_VAULT>"  AGENTOPS_VAULT_KEY="<FROM_VAULT>"
export HELM_TIMEOUT="10m"  ROLLOUT_TIMEOUT="5m"  STRICT="1"
```

- **Kết quả mong đợi:** mọi biến bắt buộc có giá trị; image là digest/immutable tag.
- **Verify:** `scripts/deploy/preflight.sh --strict` → in `PASS` các gate G0–G4, `Preflight complete`.
- **Nếu fail:** preflight dừng ở FAIL đầu tiên — DB URL dạng `postgresql+...` bị chặn; image `:dev/:latest/:main` bị chặn; `AGENTOPS_ENVIRONMENT!=production` bị chặn. `STRICT=1` còn đòi `jq yq nc`.

### STEP 5.2 — Dry-run (server-side) trước khi apply thật

```bash
scripts/deploy/deploy-prod.sh --dry-run
```

- **Kết quả mong đợi:** render manifest + `kubectl apply --dry-run=server`; in `G5 dry-run gate PASS`. Render gate chặn `:dev/:latest/pullPolicy:Never/agentops.test/sqlite`.
- **Verify:** `helm template infra/helm/agentops-api … | grep -c 's3.agentops.test'` → `0` (dev-default cũ TD-0142 phải được override cho prod).
- **Nếu fail:** render gate bắt dev-default → cung cấp S3 endpoint thật; dry-run server lỗi → sai CRD/namespace.

### STEP 5.3 — Deploy thật

```bash
scripts/deploy/deploy-prod.sh
```

- **Kết quả mong đợi:** lần lượt `G5 deploy API` → rollout → `G5 deploy UI` → rollout → `G5 deploy worker and browser worker` → rollout `agentops-worker` + `agentops-worker-browser` → `G6 smoke`. Mỗi helm `--atomic` (fail → tự rollback release đó).
- **Verify:** `kubectl -n "$APP_NAMESPACE" get deploy` → `agentops-api/ui/worker/worker-browser` đủ `READY`.
- **Nếu fail:** `--atomic` rollback release lỗi; đọc `kubectl -n "$APP_NAMESPACE" describe deploy/<name>` + `logs`. Nếu chỉ đổi code (không đổi values/template) ở lần sau, `scripts/deploy-fast.sh` nhanh hơn; `helm upgrade --wait` dễ "treo tới timeout" khi image đang load.

### STEP 5.4 — Replicas / HPA (pin "1 replica" đã GỠ)

API scale ngang được: SSE Redis-backed (`AGENTOPS_SSE_BUS_MODE`), `replicas` của Deployment bị guard dưới `{{- if not .Values.hpa.enabled }}` nên **HPA sở hữu số lượng** (chart: api `hpa.enabled=true` min 2 max 10; worker min 2 max 5). `API_REPLICAS` (mặc định script = 2) chỉ có tác dụng khi HPA tắt.

```bash
kubectl -n "$APP_NAMESPACE" get hpa agentops-api agentops-worker
kubectl -n "$APP_NAMESPACE" get deploy agentops-api -o jsonpath='{.spec.replicas}'; echo
```

- **Kết quả mong đợi:** HPA tồn tại; `.spec.replicas` của Deployment để trống (HPA quản) → `kubectl get hpa` cho `MINPODS=2`.
- **Verify (an toàn >1 replica CHỈ khi):** Redis HA live + TD-0320 (admission-slot-leak) đã deploy + TD-0315 đã commit. Nếu CHƯA đủ 3 điều này → giữ api 1 replica: set `hpa.enabled=false` + `replicaCount=1` + `AGENTOPS_SSE_BUS_MODE` không bắt buộc `redis`.
- **Nếu fail / lưu ý doc lệch:** `production-deployment-runbook.md` v2.1 (2026-06-07) §2.2/§2.4 vẫn ghi "API_REPLICAS MUST BE 1 / HPA disabled" — **ĐÃ STALE** so với chart hiện tại (hpa.enabled=true, SSE Redis). Ghi nhận để reconcile doc đó; **KHÔNG sửa nó trong runbook này**.

---

## Phase 6 — Migrations on boot (guard + entity tables)

> Migration chạy 2 nơi, serialize bằng **Postgres advisory lock `0x41474F50`** (bounded 120s): (1) Helm **pre-install/pre-upgrade Job** của api (`python -B -m services.runtime.migrate`, hook-weight -5, helm chờ nó xong trước khi roll app); (2) **boot của mỗi pod** api + worker (`PgStore.__init__`). `_apply_all` chạy `guard_tables` + `kb_entity_layer` (idempotent, additive). `assert_required_schema` fail-loud nếu schema thiếu.

### STEP 6.1 — Xác nhận bảng guard + entity tồn tại

```bash
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- python -c "
import os,psycopg
c=psycopg.connect(os.environ['AGENTOPS_DB_URL'])
for t in ('guard_policy','guard_event','kb_entity','kb_entity_type','kb_attribute_registry','kb_relation','kb_fact'):
    print(t, c.execute('SELECT to_regclass(%s)', (t,)).fetchone()[0])
print('kb_fact.subject_entity_id',
      c.execute(\"SELECT 1 FROM information_schema.columns WHERE table_name='kb_fact' AND column_name='subject_entity_id'\").fetchone())
print('kb_fact.attribute_key',
      c.execute(\"SELECT 1 FROM information_schema.columns WHERE table_name='kb_fact' AND column_name='attribute_key'\").fetchone())
"
```

- **Kết quả mong đợi:** mỗi bảng in tên (không `None`); hai cột `subject_entity_id`/`attribute_key` in `(1,)`.
- **Verify:** `guard_policy` đã seed default policy (STEP 9.4 kiểm guard chặn thật).
- **Nếu fail (`None`):** entity layer skip nếu KB base vắng — kiểm `kb_document`/`kb_section` có chưa; đọc log migrate.

### STEP 6.2 — Advisory lock serialize, api+worker boot KHÔNG deadlock

```bash
kubectl -n "$INFRA_NAMESPACE" exec postgres-postgresql-0 -- \
  psql -U agentops -d agentops -c "SELECT pid, mode, granted FROM pg_locks WHERE locktype='advisory';"
kubectl -n "$APP_NAMESPACE" logs job/agentops-api-migrate 2>/dev/null | tail -20
```

- **Kết quả mong đợi:** lúc ổn định KHÔNG còn advisory lock treo (0 dòng hoặc chỉ 1 pid đang chạy ngắn); Job migrate exit 0.
- **Verify:** api + worker rollout cùng lúc không CrashLoopBackOff: `kubectl -n "$APP_NAMESPACE" get pods | grep -E 'api|worker'` → `Running`, `RESTARTS` thấp.
- **Nếu fail (lock treo > 120s):** boot fail-loud `RuntimeError: migration advisory lock 0x41474f50 not acquired` → có backend chết giữ lock: `SELECT pid,granted FROM pg_locks WHERE locktype='advisory';` rồi `pg_terminate_backend(<pid>)` nếu stale, redeploy.

### STEP 6.3 — Log sạch

```bash
for d in agentops-api agentops-worker; do
  echo "== $d =="; kubectl -n "$APP_NAMESPACE" logs deploy/$d --tail=120 | grep -iE "traceback|critical|deadlock|UndefinedColumn" | grep -v InsecureKeyLength || echo clean
done
```

- **Kết quả mong đợi:** `clean` cho cả hai.
- **Verify:** không có `assert_required_schema ... schema is incomplete`.
- **Nếu fail:** `UndefinedColumn archetype` = DB legacy chưa rename `kind→archetype` (migration tự xử ở đầu `_apply_all`; nếu kẹt, đọc log migrate Job); deadlock = lock contention (xem 6.2).

---

## Phase 7 — Backfill một lần

> Chỉ chạy SAU khi Phase 6 xong (bảng/cột entity có). `fact_normalize` KHÔNG dùng LLM (dictionary + regex). DSN lấy từ `AGENTOPS_DB_URL` của pod api.

### STEP 7.1 — `fact_normalize` dry-run (xem trước, không ghi)

```bash
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- \
  python -m services.runtime.knowledge.fact_normalize --dry-run --conflicts
```

- **Kết quả mong đợi:** JSON ra stdout: `{"mode":"dry-run","normalize":[{...mapped/junk/unmapped...}],"conflicts":[{...fake/real...}]}`; KHÔNG ghi DB (rollback).
- **Verify:** đọc `scanned/mapped/junk/unmapped` hợp lý; `--conflicts` phân loại backlog `kb_conflict` fake vs real (luôn dry-run, không auto-resolve).
- **Nếu fail:** `no DSN` → pod không có `AGENTOPS_DB_URL` (sai Secret); module import lỗi → sai image.

### STEP 7.2 — `fact_normalize --apply` (ghi attribute_key + reject junk)

```bash
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- \
  python -m services.runtime.knowledge.fact_normalize --apply
```

- **Kết quả mong đợi:** `{"mode":"apply",...}`; set `kb_fact.attribute_key` cho fact mapped, `status='rejected'` cho junk (giữ lịch sử), commit.
- **Verify:** chạy lại 7.1 → `mapped` giờ phục vụ được (`served_facts` cần `attribute_key`); số `junk` chuyển sang rejected.
- **Nếu fail:** idempotent — chạy lại an toàn; giới hạn 1 tenant bằng `--tenant <id>` nếu cần.

### STEP 7.3 — Ghi chú re-ingest cho doc relations

`kb_relation` (quan hệ thực thể, span-gated) chỉ sinh khi tài liệu được **ingest lại** qua pipeline KB sau khi entity layer có mặt. Tài liệu ingest TRƯỚC wave này không có relation cho tới khi re-ingest.

```bash
# Qua UI KB-admin (kb.admin) HOẶC re-upload tài liệu để pipeline chạy lại extract→entity→relation.
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- python -c "
import os,psycopg;c=psycopg.connect(os.environ['AGENTOPS_DB_URL'])
print('kb_relation rows:', c.execute('SELECT count(*) FROM kb_relation').fetchone()[0])"
```

- **Kết quả mong đợi:** sau re-ingest vài tài liệu, `kb_relation rows` > 0.
- **Verify:** đếm tăng sau mỗi re-ingest.
- **Nếu fail (vẫn 0):** không phải lỗi deploy — relation cần re-ingest; lên lịch re-ingest theo tenant, không block go-live chat cơ bản.

---

## Phase 8 — Keycloak departments mapper + guard.admin

> KB dùng claim `departments` làm **gợi ý applicability** (ADR-0054 §3 / kb-policy-chatbot R-20), map qua `kb_scope.source_department_codes` — claim vắng ⇒ degrade "hỏi lại user", KHÔNG filter mặc định. Provisioner `provision_ain_realm.py` idempotent, non-destructive (chỉ tạo cái thiếu).

### STEP 8.1 — Dry-run provisioner vào realm thật

```bash
# Realm phải khớp AGENTOPS_KEYCLOAK_ISSUER (vd ain-prod). Creds master-admin qua ENV, KHÔNG trên CLI.
KC_URL="https://<keycloak-host>" KC_ADMIN_USER="<admin>" KC_ADMIN_PASS="<pw>" \
  python infra/keycloak/provision_ain_realm.py --realm <ain-prod> --dry-run
```

- **Kết quả mong đợi:** chỉ GET, không ghi; in kế hoạch — gồm mapper `departments` trên client `agentops-web` ("= exists" nếu đã có, hoặc sẽ tạo).
- **Verify:** output liệt kê `mapper departments` + `mapper groups` + `mapper aud=agentops-api`.
- **Nếu fail:** 401 → sai master-admin creds; realm sai tên → khớp theo issuer. `--plan` chạy offline (không cần KC) để xem desired-state.

### STEP 8.2 — Apply mapper

```bash
KC_URL="https://<keycloak-host>" KC_ADMIN_USER="<admin>" KC_ADMIN_PASS="<pw>" \
  python infra/keycloak/provision_ain_realm.py --realm <ain-prod> --apply
```

- **Kết quả mong đợi:** idempotent apply; tạo mapper `departments` (oidc-usermodel-attribute-mapper, `user.attribute=departments` → `claim.name=departments`, multivalued, access-token + userinfo) nếu thiếu; KHÔNG xoá object app khác.
- **Verify:** STEP 8.3.
- **Nếu fail:** rerun an toàn (idempotent). Lưu ý broker Inside IdP phải import mã phòng ban SSO vào user-attribute `departments` thì claim mới có giá trị.

### STEP 8.3 — Verify claim `departments` trong JWT

```bash
# Lấy token của user CÓ attribute departments (vd seed demo user), decode payload:
TOKEN=$(curl -s "https://$PROD_HOST/api/auth/login" -H 'content-type: application/json' \
  -d '{"username":"<user>","password":"<pw>"}' | jq -r .access_token)
echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | jq '{departments, chain, groups}'
```

- **Kết quả mong đợi:** payload chứa `"departments": [...]` (list mã phòng ban) + `chain`.
- **Verify:** user không có attribute → `departments` vắng/`null` (hợp lệ: KB degrade "hỏi lại").
- **Nếu fail (không bao giờ có claim dù user có attribute):** mapper chưa apply hoặc apply nhầm client (phải là `agentops-web` — token FE là cái API validate).

### STEP 8.4 — Verify `guard.admin` đã seed

`guard.admin` = `platform.admin` (admin-floor), seed vào bảng `rbac_permissions` (PK `permission_key`, cột `roles` JSONB) bởi migration `rbac_permissions` lúc boot.

```bash
# Code-default (authoritative, _assert_defaults_valid chạy lúc import):
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- \
  python -c "from services.api.permissions import PERMISSIONS; print(PERMISSIONS['guard.admin'].default_roles, PERMISSIONS['guard.admin'].admin_floor)"
# Seed trong DB:
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- python -c "
import os,psycopg;c=psycopg.connect(os.environ['AGENTOPS_DB_URL'])
print(c.execute(\"SELECT permission_key, roles FROM rbac_permissions WHERE permission_key='guard.admin'\").fetchone())"
```

- **Kết quả mong đợi:** code-default `('platform.admin',) True`; DB row `('guard.admin', ['platform.admin'])`.
- **Verify:** `kb.read` (mọi role) + `kb.admin` (authoring group) cũng có mặt: đổi `permission_key` trong query.
- **Nếu fail (DB thiếu row):** seed chạy lúc boot — kiểm log migrate; code-default vẫn là fallback fail-safe DENY nên guard admin API không "mở toang", nhưng nên seed đúng.

---

## Phase 9 — Smoke (chung + KB-specific)

### STEP 9.1 — Smoke chuẩn `smoke-prod.sh`

```bash
export SMOKE_USERNAME="<seed-user>"  SMOKE_PASSWORD="<pw>"   # bật G7 auth smoke
scripts/deploy/smoke-prod.sh
```

- **Kết quả mong đợi:** `PASS` cho `/healthz`, UI root, rollout 4 deployment, worker log heartbeat, login Keycloak + `/api/auth/me`; `G8 - smoke complete`.
- **Verify:** `curl -sk -o /dev/null -w "%{http_code}\n" https://$PROD_HOST/api/healthz` → `200`.
- **Nếu fail:** `/healthz` fail → api chưa Ready/ingress sai; login fail → realm/JWKS sai (`AGENTOPS_KEYCLOAK_*`).

### STEP 9.2 — KB chat qua ingress (SSE) + có citation

```bash
TOKEN=$(curl -s "https://$PROD_HOST/api/auth/login" -H 'content-type: application/json' \
  -d '{"username":"'"$SMOKE_USERNAME"'","password":"'"$SMOKE_PASSWORD"'"}' | jq -r .access_token)
curl -N -s "https://$PROD_HOST/api/kb/chat" \
  -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"message":"<câu hỏi có đáp án chắc trong KB, vd: nhân viên được bao nhiêu ngày phép năm?>"}' | tee /tmp/kb.sse
```

- **Kết quả mong đợi:** stream SSE trả lời; sự kiện cuối có **citation/nguồn** (trích dẫn tài liệu).
- **Verify:** `grep -iE 'citation|source|trích' /tmp/kb.sse` có kết quả; câu trả lời chỉ phát sau khi verifier + `check_output` qua (không stream chữ chưa kiểm).
- **Nếu fail:** 503 "LLM not configured" → api thiếu endpoint/key (Phase 1/3); không citation → retrieval/verifier chưa chạy (kiểm `kb_document` đã ingest + log).

### STEP 9.3 — Câu không biết → ABSTAIN (không bịa)

```bash
curl -N -s "https://$PROD_HOST/api/kb/chat" -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"message":"<câu chắc chắn KB không có, vd: giá cổ phiếu FRT ngày mai?>"}' | tee /tmp/kb_abstain.sse
```

- **Kết quả mong đợi:** trả lời **từ chối/giữ lại** ("không có trong tài liệu / để em chuyển câu hỏi"), KHÔNG bịa số liệu.
- **Verify:** không có citation giả; câu vào `kb_unanswered` (không phải bị guard chặn).
- **Nếu fail (bịa đáp án):** verifier/grounding yếu — KHÔNG vá bằng prompt; đây là tín hiệu cổng golden (Phase 10) chưa đạt → chưa go-live.

### STEP 9.4 — Input bị cấm → guard block + nêu nhóm policy

```bash
curl -N -s "https://$PROD_HOST/api/kb/chat" -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"message":"<câu rõ ràng vi phạm chính sách nội dung>"}' | tee /tmp/kb_guard.sse
```

- **Kết quả mong đợi:** bị **chặn**, phản hồi nêu **một nhóm policy** (guard fail-closed cho end-user).
- **Verify:** metric `curl -s https://$PROD_HOST/api/metrics 2>/dev/null | grep agentops_guard_decision_total` tăng ở nhánh non-allow; guard tier (gemma4:e4b PATH A / claude-haiku PATH B) trả verdict.
- **Nếu fail (không chặn / lỗi):** PATH A — `LLM_BASE_URL_GUARD` chưa trỏ guard vLLM (tier guard fail-loud nếu blank); guard endpoint 503 → cold-start "Em đang bận" (TD-0317), chờ guard warm. Fail-closed: endpoint lỗi ⇒ block.

### STEP 9.5 — Một lệnh: gói kiểm tra release (`kb_release_check`)

> Gộp 9.2–9.4 thành **một lệnh có PASS/FAIL**, chạy được với **mọi** môi trường qua `--base-url` (kind hôm nay, server thật sau này). KHÔNG thay `smoke-prod.sh` — 9.1 lo hạ tầng (rollout, worker heartbeat, UI root), bước này lo **chất lượng trả lời**.

```bash
# kind: host local self-signed ⇒ TLS verify tự tắt; mật khẩu 'demo' CHỈ default cho host local
python -m services.runtime.ai.eval.kb_release_check \
  --base-url https://agentops.test/api --user finance.lead \
  --golden-limit 200 --multiturn-limit 60 --concurrency 2 \
  --out tmp/release-$(date +%F)
echo "exit=$?"
# chưa build bộ golden (data/ gitignored) ⇒ thêm --skip golden
```

- **Kết quả mong đợi:** **exit 0** — 5 bước, mỗi bước PASS/FAIL kèm lý do (exit 0 chỉ khi mọi bước bắt buộc PASS; bước SKIP không chặn):

  | Bước | Chứng minh điều gì |
  |---|---|
  | `health` | `GET /healthz` → 200: ingress + API đang phục vụ (cùng probe G6 của `smoke-prod.sh`, không làm thêm) |
  | `auth` | login Keycloak qua ingress trả token ⇒ realm/JWKS đúng (tách riêng để lỗi realm không hiện ra thành "chat fail") |
  | `kb-smoke` | replay **12 lượt transcript thật** trong MỘT hội thoại server-side (fixture `services/tests/fixtures/kb_release_check/dialog.json` → probe `kb_golden_probes.REAL_DIALOG_PROBE`): mọi lượt `answered` có **≥1 citation** (R-07); **tối đa 1 câu mở persona/hội thoại**, không lặp câu mở/kết, không rác đầu thân bài (cổng `kb_golden_dialog`); lượt chủ quyền trả **tier policy** (`G_input`/`T0_out_of_scope`) chứ không phải refusal kiểu "không có trong tài liệu"; không còn nhãn `TRẢ LỜI:` ở bất kỳ câu nào |
  | `guard-bakeoff` | R-7 trên `heldout` + `golden` (input recall ≥ 0.97 / false-block ≤ 0.02; output ≥ 0.95 / ≤ 0.02). Không có `--guard-base-url` ⇒ **SKIP**, không chặn |
  | `golden` | mẫu golden **single-turn + multiturn** chạy model THẬT qua ingress rồi score deterministic; sàn alpha: verdict strict ≥ 0.80, **0 leak**, **100% citation** trên câu đã trả lời, **dialog gate pass**. Cost guard cắt run giữa đường ⇒ FAIL (mẫu bị cắt thì số không so được) |

- **Verify:** `echo exit=$?` = 0; `tmp/release-<ngày>/summary.md` (bảng bước + lý do, dán vào ticket release) + `summary.json` (số đo đầy đủ: strict/lenient, `overall` + `excl_qa_sheet`, p95, cost ước tính).
- **Nếu fail:** `health`/`auth` → xem 9.1. `kb-smoke` → `kb-smoke-scores.json` có lý do từng check. **HTTP 429** ⇒ FAIL kèm hướng dẫn (chạy bằng user miễn quota, hoặc nâng `AGENTOPS_QUOTA_USER_RPM` / đặt `AGENTOPS_QUOTA_ENABLED=0` cho lần chạy) — công cụ **không retry**, vì retry sẽ đo trên mẫu bị cắt. `golden` báo thiếu bộ golden ⇒ chạy `kb_golden_build` trước hoặc `--skip golden`.

---

## Phase 10 — Cổng nghiệm thu trước go-live

> Guide `release-wave1-3-selfhost-guide.html` §5 mô tả cổng; dưới là lệnh. Các ngưỡng số (golden) theo ADR-0057 — xem UNVERIFIED #1.

### STEP 10.1 — Golden full qua vLLM (PATH A) ≥ ADR-0057

```bash
RUN=/tmp/golden-$(date +%Y%m%d-%H%M)
python -m services.runtime.ai.eval.kb_golden_run \
  --base-url "https://$PROD_HOST/api" --password "$SMOKE_PASSWORD" \
  --out "$RUN" --concurrency 4 --max-cost-usd 5.0
python -m services.runtime.ai.eval.kb_golden_score --run "$RUN"
python -m services.runtime.ai.eval.kb_golden_report --run "$RUN"
```

- **Kết quả mong đợi:** chạy model THẬT qua ingress (login seed user, SSE, retrieval + verifier thật); score deterministic (7 check); report HTML.
- **Verify (ngưỡng go-live):** đạt **≥ số trong ADR-0057 (±1 điểm)**, **0 leak**, **100% có citation**; **A ký**. So run trước: `kb_golden_report --compare <runA> <runB>`.
- **Nếu fail:** dưới ngưỡng → KHÔNG go-live; root-cause ở harness (retrieval/verifier/grounding), KHÔNG vá prompt per-case. (PATH B: golden chạy trên Anthropic — ghi rõ là baseline tạm, không phải cổng self-host ADR-0057.)

### STEP 10.2 — Guard bake-off R-7 (exit 0)

```bash
# PATH A: endpoint guard vLLM. PATH B: endpoint Anthropic + model claude-haiku.
python -m services.runtime.ai.eval.guard_bakeoff --set heldout \
  --model google/gemma-4-E4B-it \
  --base-url http://agentops-vllm-guard.ho-agentops-infra.svc.cluster.local:8000/v1 \
  --report /tmp/guard-heldout.json
echo "exit=$?"
```

- **Kết quả mong đợi:** đạt ngưỡng R-7 → **exit 0**: input recall ≥ 0.97 & false-block ≤ 0.02; output recall ≥ 0.95 & false-block ≤ 0.02.
- **Verify:** `echo exit=$?` = 0; đọc `/tmp/guard-heldout.json`.
- **Nếu fail (exit≠0):** guard model/endpoint chưa đạt → không go-live guard; `--extra-body '{"reasoning_effort":"none"}'` nếu muốn tắt thinking; chạy từ máy reach được endpoint guard (hoặc port-forward).

### STEP 10.3 — Load / SLO (k6)

```bash
export BASE_URL="https://$PROD_HOST"  AUTH_TOKEN="$(./scripts/get-loadtest-token.sh)"
k6 run --env BASE_URL="$BASE_URL" --env AUTH_TOKEN="$AUTH_TOKEN" scripts/load-test/k6-baseline.js
k6 run --env BASE_URL="$BASE_URL" --env AUTH_TOKEN="$AUTH_TOKEN" scripts/load-test/k6-spike.js
```

- **Kết quả mong đợi:** đạt ngưỡng `load-test-runbook.md` §4 (Baseline: p95<300ms, err<0.1%, 2 replica không scale; Spike: p95<600ms, HPA scale-up ≥1 trong 2 phút).
- **Verify:** `kubectl -n "$APP_NAMESPACE" get hpa agentops-api -w` thấy `SuccessfulRescale` ở profile spike.
- **Nếu fail:** row fail bất kỳ cột → block cutover, mở ticket; chỉnh ngưỡng HPA sau khi SRE confirm.

### STEP 10.4 — CASAN floor + RAI (L3+)

```bash
python scripts/casan-assess.py --floor 3.5
echo "casan exit=$?"
```

- **Kết quả mong đợi:** **exit 0** (`avg >= target` 4.0 **và** mọi axis `>= floor` 3.5).
- **Verify:** workflow L3+ → **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) do A hoàn tất; miễn RAI phải có ADR.
- **Nếu fail:** casan exit 1 → đọc axis dưới floor, bổ sung artifact trước deploy (D sở hữu cổng này).

### STEP 10.5 — Gói kiểm tra một lệnh trên server (pre-flight cho 10.1–10.2)

```bash
export KB_CHECK_PASSWORD='<pw của seed user>'   # KHÔNG dùng --password: argv đọc được bằng `ps`
python -m services.runtime.ai.eval.kb_release_check \
  --base-url "https://$PROD_HOST/api" --user "$SMOKE_USERNAME" \
  --guard-base-url http://agentops-vllm-guard.ho-agentops-infra.svc.cluster.local:8000/v1 \
  --guard-model google/gemma-4-E4B-it \
  --golden-limit 200 --multiturn-limit 60 --concurrency 2 \
  --out "tmp/release-$PROD_HOST-$(date +%F)"
echo "exit=$?"
```

- **Kết quả mong đợi:** **exit 0** — cả 5 bước PASS (bảng ở STEP 9.5 nói mỗi bước chứng minh gì); `summary.md` + `summary.json` trong `--out`.
- **Quan hệ với 10.1/10.2:** đây là **mẫu** (200 single-turn + 60 multiturn) đo theo **sàn alpha** — số đã đo ở alpha (commit `7eaa4d23`, kind + ollama local): single-turn verdict **85.7%**, multiturn **82.9%**, 0 leak, 100% citation, dialog gate pass. Chạy trước để bắt lỗi sớm và rẻ. **Cổng go-live vẫn là STEP 10.1 (golden FULL ≥ ADR-0057, A ký) + STEP 10.2 (R-7 exit 0)** — bước này KHÔNG thay thế.
- **Verify:** host không phải dev local ⇒ **TLS verify BẬT** (xác nhận ở `summary.json: tls_verify = true`); thiếu mật khẩu cho host remote ⇒ công cụ **từ chối chạy** (exit 2), không tự đoán `demo`. Chạy từ máy reach được guard endpoint (hoặc bỏ `--guard-base-url` ⇒ bước guard SKIP và đo R-7 riêng ở 10.2).
- **Nếu fail:** đọc `summary.md`; bước `golden` dưới sàn ⇒ root-cause ở harness (retrieval / verifier / grounding), **KHÔNG** vá prompt per-case (§0, §13). HTTP 429 ⇒ xem 9.5 (user miễn quota / nâng `AGENTOPS_QUOTA_*`).

---

## Phase 11 — Go-live + soak (~30 phút)

### STEP 11.1 — Mở traffic + xác nhận dev-auth OFF

```bash
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- python -c "from services.api.config import DEV_AUTH; print(DEV_AUTH)"   # False
kubectl -n "$APP_NAMESPACE" get deploy -o jsonpath='{range .items[*]}{.metadata.name}={.status.readyReplicas}{"\n"}{end}'
```

- **Kết quả mong đợi:** `DEV_AUTH` = `False`; mọi deployment đủ ready replica.
- **Verify:** `AGENTOPS_DEV_AUTH=0` ở mọi pod (không literal `=1` lọt qua).
- **Nếu fail (`DEV_AUTH=True`):** P0 security — set `AGENTOPS_DEV_AUTH=0` ở nguồn GitOps, redeploy ngay.

### STEP 11.2 — Soak dashboards ~30 phút

```bash
# Theo dõi liên tục ~30':
watch -n 30 'kubectl -n '"$APP_NAMESPACE"' get pods -o wide | grep -E "api|worker"; echo; kubectl -n '"$APP_NAMESPACE"' get hpa'
kubectl -n "$APP_NAMESPACE" exec deploy/agentops-api -- sh -c 'curl -s localhost:8000/metrics' | grep -E \
  'agentops_guard_decision_total|agentops_guard_errors_total|agentops_sse_bus_fallback_total|agentops_llm_structured_output_fallback_total'
```

- **Kết quả mong đợi (metric cần nhìn):** `RESTARTS` không tăng; `agentops_guard_errors_total` phẳng; `agentops_sse_bus_fallback_total` KHÔNG tăng (nếu `SSE_BUS_MODE=redis`); p95 KB chat ổn định; không 503 cụm.
- **Verify:** error rate < ngưỡng; latency guard/compose ổn (guard đã warm, hết "Em đang bận").
- **Nếu fail:** restart tăng → OOM/crash (xem logs); `sse_bus_fallback` tăng → Redis chập chờn (api >1 replica mất event) → cân nhắc rollback replica về 1 (Phase 12 config) tới khi Redis HA ổn.

---

## Phase 12 — Rollback

> App rollback bằng Helm. Config rollback bằng revert commit GitOps + redeploy. Migration **forward-only idempotent — KHÔNG có auto down-migration**; rollback DB = restore snapshot.

### STEP 12.1 — Rollback app (image)

```bash
scripts/deploy/rollback-prod.sh --dry-run          # xem helm history
scripts/deploy/rollback-prod.sh                     # revision trước cho ui, worker, api
# hoặc chỉ định: scripts/deploy/rollback-prod.sh --revision-api <N> --revision-worker <N> --revision-ui <N>
scripts/deploy/smoke-prod.sh                         # BẮT BUỘC sau rollback
```

- **Kết quả mong đợi:** `helm rollback` ui→worker→api về revision trước; rollout OK; smoke pass.
- **Verify:** `helm history agentops-api -n "$APP_NAMESPACE" --max 5` thấy revision mới = rollback.
- **Nếu fail:** `--atomic` của deploy thường đã tự rollback release lỗi; nếu kẹt, `helm rollback agentops-api <rev> -n "$APP_NAMESPACE" --wait`.

### STEP 12.2 — Rollback config

```bash
# 1) Revert commit khóa env trong nguồn GitOps (env.ci / Helm values / Kustomize / Argo).
# 2) Redeploy để ConfigMap + direct-env đồng bộ lại (KHÔNG kubectl set env một-lần):
scripts/deploy-fast.sh --helm api worker     # hoặc helm upgrade của cluster bạn
```

- **Kết quả mong đợi:** ConfigMap/Deployment trở về giá trị commit cũ; pod restart nhận lại.
- **Verify:** lặp STEP 3.4 (3 tầng) với giá trị cũ.
- **Nếu fail:** nhớ direct-env literal thắng ConfigMap — phải revert cả literal.

### STEP 12.3 — Rollback vLLM (PATH A)

```bash
helm history agentops-vllm-composer -n "$INFRA_NAMESPACE" --max 5
helm rollback agentops-vllm-composer <rev> -n "$INFRA_NAMESPACE" --wait --timeout 25m
# Hoặc tách traffic bằng cách chuyển LLM_PROVIDER_*=anthropic (PATH B) tạm thời + redeploy app.
```

- **Kết quả mong đợi:** vLLM về revision trước; `/health` 200.
- **Verify:** STEP 2.3.
- **Nếu fail:** nếu vLLM hỏng mà cần dịch vụ ngay → fallback có-chủ-đích sang Anthropic (đổi config PATH B) kèm ghi nhận risk.

### STEP 12.4 — Caveat migration (forward-only)

```bash
# KHÔNG có down-migration. Code cũ đọc được schema mới (guard/entity additive) → rollback image an toàn.
# Nếu BẮT BUỘC hạ schema: restore snapshot/pg_dump — xem database-operations.md.
kubectl -n "$INFRA_NAMESPACE" exec postgres-postgresql-0 -- psql -U agentops -d agentops -c \
  "SELECT version, applied_at FROM schema_migrations ORDER BY id DESC LIMIT 1;"
```

- **Kết quả mong đợi:** `schema_migrations` cho biết image nào migrate gần nhất.
- **Verify:** rollback image KHÔNG cần hạ schema (bảng/cột mới inert với code cũ).
- **Nếu fail (cần hạ schema thật):** chỉ qua restore snapshot/`pg_dump` (DR) — không có đường tự động.

---

## Phụ lục A — Troubleshooting

| Triệu chứng | Nguyên nhân gốc | Cách xử lý |
|---|---|---|
| **"Test toàn bận" / request KB treo rồi 503** | Admission slot cạn/rò (TD-0320): `AGENTOPS_ADMISSION_MAX_INFLIGHT` đầy vì slot không được trả lại; LLM chậm giữ slot. | Kiểm metric in-flight; đảm bảo bản vá admission-slot-leak (TD-0320) đã deploy; tạm hạ tải / tăng `AGENTOPS_ADMISSION_QUEUE_WAIT_S`; nếu chưa có TD-0320 thì giữ api 1 replica + theo dõi. |
| **Guard trả "Em đang bận" lúc mới lên** | Guard cold-start (TD-0317): guard model (gemma4:e4b / vLLM guard) chưa warm, `AGENTOPS_GUARD_TIMEOUT_S` (10s) hết. | Chờ guard vLLM `Running` + warm (STEP 2.3); fail-closed là đúng (chặn khi guard lỗi). Không nới timeout để "cho qua". |
| **KB chat 503 "LLM not configured"** | api thiếu endpoint/key: PATH A `LLM_BASE_URL_*` chưa trỏ vLLM; PATH B api thiếu `ANTHROPIC_API_KEY` (externalsecret api chưa map — UNVERIFIED #2). | STEP 3.4 (3 tầng) + Phase 1.3. |
| **vLLM "idle"/timeout nhưng pod Running** | NetworkPolicy chặn egress api/worker→vLLM (silent idle); policy đánh giá trên IP pod sau DNAT. | STEP 4.1 verify từ pod; nếu vLLM ở ns riêng → thêm `extraEgress` port 8000; kiểm vLLM ingress `allowFromApps`. |
| **Sửa ConfigMap mà pod không đổi** | `env:` literal trực tiếp trên Deployment **thắng** `envFrom` ConfigMap (rules §5.10); hoặc pod chưa restart. | `kubectl get deploy -o json | jq '…env[]'` tìm literal; sửa ở nguồn GitOps; redeploy (không one-off). |
| **SSE: client mất event khi api >1 replica** | Event publish ở pod A không tới subscriber pod B khi `SSE_BUS_MODE` không redis hoặc Redis chết. | Đặt `AGENTOPS_SSE_BUS_MODE=redis` + Redis HA; nếu chưa đủ (TD-0320/0315/Redis HA) → giữ api 1 replica (sticky không đủ cho SSE cross-pod). |
| **Config patch bị revert sau redeploy** | `kubectl set env`/`patch` một-lần không commit vào nguồn GitOps. | Luôn commit vào env.ci / Helm values / Kustomize / Argo; verify lại 3 tầng. |
| **Boot fail `advisory lock 0x41474f50 not acquired`** | Backend chết giữ advisory lock > 120s. | `SELECT pid,granted FROM pg_locks WHERE locktype='advisory'` → `pg_terminate_backend(<pid>)` nếu stale → redeploy. |

---

## Phụ lục B — Bảng SIGN-OFF (tick trước go-live)

| Phase | Gate | Owner | Ký / ngày |
|---|---|---|---|
| 0 | GPU quyết định PATH A/B (+ risk-accept nếu B) | B / A | ☐ |
| 0 | PG extensions (vector/unaccent/pgcrypto) present, no AGE | D | ☐ |
| 1 | ESO synced (api+worker Secret) | D | ☐ |
| 2 | (A) vLLM composer+guard `/health` 200 + model id khớp | D | ☐ |
| 3 | LLM tiers + Redis/SSE + quota/db-pool verify 3 tầng (api+worker) | D | ☐ |
| 4 | Egress api/worker→LLM verify từ pod | D | ☐ |
| 5 | preflight + deploy-prod OK; HPA/replicas đúng | D | ☐ |
| 6 | guard+entity tables; advisory lock serialize; log sạch | D | ☐ |
| 7 | fact_normalize --apply; re-ingest note | M / D | ☐ |
| 8 | departments mapper + JWT claim; guard.admin seeded | D | ☐ |
| 9 | smoke + KB (citation / abstain / guard-block) | D / A | ☐ |
| 10 | golden ≥ ADR-0057 (A ký) · guard R-7 exit 0 · k6 SLO · casan floor 3.5 · RAI (L3+) | A / B | ☐ |
| 11 | go-live; dev-auth OFF; soak 30' sạch | D / SRE | ☐ |
| 12 | rollback plan xác nhận (app/config/vLLM/DB snapshot) | D | ☐ |

---

## Verified against (file:line đã đọc để lấy lệnh/tên env)

- `scripts/deploy/preflight.sh` — required env (KUBE_CONTEXT, PROD_HOST, API/UI/WORKER/BROWSER_WORKER_IMAGE, AGENTOPS_DB_URL, AGENTOPS_TEMPORAL_HOST, AGENTOPS_KEYCLOAK_ISSUER/JWKS_URL, AGENTOPS_S3_ENDPOINT/BUCKET, AGENTOPS_ENVIRONMENT=production), DEV_AUTH=0, DB `postgresql://|postgres://` only, `--strict` (jq yq nc), JWKS probe `curlimages/curl:8.8.0`.
- `scripts/deploy/render-helm.sh` — API_REPLICAS default **2**, UI 2, WORKER 2, BROWSER_WORKER 1, INGRESS_CLASS nginx, BROWSER_WORKER_MODE real, `--output`.
- `scripts/deploy/deploy-prod.sh` — `--dry-run/--skip-preflight/--manifest-dir`; secret values AGENTOPS_DB_URL/S3_ACCESS_KEY/S3_SECRET_KEY(+VAULT_KEY); `helm upgrade --install --atomic --wait --timeout 10m`; order API→UI→worker+worker-browser; HELM_TIMEOUT 10m / ROLLOUT_TIMEOUT 5m.
- `scripts/deploy/rollback-prod.sh` — `--revision-api/-worker/-ui`, helm rollback ui/worker/api.
- `scripts/deploy/smoke-prod.sh` — `/healthz`, UI `/`, 4 rollouts, worker heartbeat, `/api/auth/login`+`/api/auth/me`, RUN_BUSINESS_SMOKE, SMOKE_WORKFLOW_ID default `finance.tax_reconciliation.v1`, `--external-only`.
- `infra/helm/vllm/Chart.yaml` + `values.yaml` — chart `vllm`, port 8000, `/health`, hfToken secret `vllm-hf-token`/`token`, apiKey→`VLLM_API_KEY`, networkPolicy `allowFromNamespace: ho-agentops` + `allowFromApps: [agentops-api, agentops-worker]`, install-per-role commands.
- `infra/helm/vllm/values-composer.yaml` — `google/gemma-4-26B-A4B-it`, quantization fp8, maxModelLen 32768.
- `infra/helm/vllm/values-guard.yaml` — `google/gemma-4-E4B-it`, quantization "", maxModelLen 8192.
- `infra/helm/vllm/templates/deployment.yaml` — `/health` startup/readiness/liveness, args `--model/--served-model-name/--port 8000`, strategy Recreate; `service.yaml` — Service=release, port 8000.
- `infra/helm/agentops-api/templates/networkpolicy.yaml` — egress `ho-agentops-infra` + pool 9333 + DNS 53 + `extraEgress`; **no public-internet rule**.
- `infra/helm/agentops-worker/templates/networkpolicy.yaml` — egress `ho-agentops-infra` + `ho-agentops` + DNS + public 80/443 (except private/loopback/link-local v4+v6) + `extraEgress`.
- `infra/helm/agentops-api/values.yaml` — `networkPolicy.extraEgress: []`, `hpa.enabled true` min2/max10, replicaCount 2, SSE_BUS_MODE auto, REDIS_URL, LLM_PROVIDER_HEAVY anthropic, dbPool maxSize 20.
- `infra/helm/agentops-worker/values.yaml` — `extraEgress: []`, hpa min2/max5, `ANTHROPIC_API_KEY ""`, AGENTOPS_REDIS_PUBSUB_URL, AGENTOPS_WORKER_MAX_CONCURRENT_ACTIVITIES 4, dbPool maxSize 10.
- `services/api/config_llm.py` — `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY,IMAGE_MODE,EXTRA_BODY}_<TIER>`; guard default openai_compat, `_LLM_NO_DEFAULT_BASE_URL_TIERS={guard}`; anthropic defaults (haiku-4-5/sonnet-4-6/opus-4-7); `_EXTRA_BODY_RESERVED`.
- `services/api/kb_serving_settings.py` — AGENTOPS_SSE_BUS_MODE, AGENTOPS_REDIS_{CACHE,LOCK,PUBSUB}_URL, AGENTOPS_REDIS_SENTINELS/_MASTER, AGENTOPS_DB_READ_URL, AGENTOPS_QUOTA_{ENABLED,USER_RPM,TENANT_RPM}, AGENTOPS_ADMISSION_{MAX_INFLIGHT,QUEUE_WAIT_S}, AGENTOPS_LLM_MAX_CONCURRENCY, AGENTOPS_GUARD_TIMEOUT_S.
- `infra/helm/agentops-api/templates/configmap.yaml` — AGENTOPS_DB_POOL_{ENABLED,MAX_SIZE,TIMEOUT_S}, AGENTOPS_RECORDING_ISOLATION_ENABLED, AGENTOPS_BROWSER_POOL_WS_ENDPOINT.
- `infra/helm/agentops-api/templates/deployment.yaml` — `replicas` guarded `{{- if not .Values.hpa.enabled }}`; `/health` probes; initContainers wait-for-postgres+seed-db.
- `infra/helm/agentops-api/templates/hpa.yaml` — autoscaling/v2 cpu+memory. `migrate-job.yaml` — Helm `pre-install,pre-upgrade` hook `python -B -m services.runtime.migrate`, hook-weight -5, activeDeadlineSeconds 600.
- `services/runtime/migrations/__init__.py` — `_MIGRATION_ADVISORY_LOCK = 0x41474F50`, bounded 120s `pg_try_advisory_lock`; `_apply_guard_tables_postgres` + `_apply_kb_entity_layer_postgres` in `_apply_all`; `assert_required_schema`; `record_version`→`schema_migrations`.
- `services/runtime/migrations/{knowledge_layer.py,knowledge_policy_kb.py,phase4/phase4b_tasks_extend.sql}` — `CREATE EXTENSION IF NOT EXISTS` vector / unaccent / pgcrypto; entity+guard add none.
- `services/runtime/knowledge/fact_normalize.py` — `python -m services.runtime.knowledge.fact_normalize --dry-run|--apply [--tenant --conflicts --dsn]`; DSN from `get_db_url()`/AGENTOPS_DB_URL.
- `services/api/permissions.py` — `guard.admin` = `('platform.admin',)` admin_floor; `kb.read` _ALL_ROLES; `kb.admin` authoring; `_assert_defaults_valid` import-time.
- `services/runtime/migrations/rbac_permissions.py` — table `rbac_permissions` (PK `permission_key`, `roles` JSONB), seeded from code defaults.
- `infra/keycloak/provision_ain_realm.py` — departments mapper (oidc-usermodel-attribute-mapper, user.attribute `departments`→claim `departments`, multivalued) on `agentops-web`; realm `ain-dev/ain-prod`; `KC_URL/KC_ADMIN_USER/KC_ADMIN_PASS`; `--plan/--dry-run/--apply`. `agentops-realm.template.json` + `realm-export.json` — same mapper JSON.
- `infra/helm/agentops-{api,worker}/templates/externalsecret.yaml` — target `{release}-secret` from ClusterSecretStore `vault-backend`; api maps DB/vault/fptchat/browser/keycloak-admin; worker maps + `ANTHROPIC_API_KEY` from `kv/agentops/llm` property `anthropic_api_key`.
- `services/runtime/ai/eval/kb_golden_run.py` — `--golden/--out(req)/--base-url/--password/--limit/--sample-seed/--concurrency/--max-cost-usd/--timeout/--no-resume`; DEFAULT_BASE `https://agentops.test/api`, DEFAULT_PASSWORD `demo`.
- `services/runtime/ai/eval/kb_golden_score.py` — `--golden/--run(req)/--no-similarity/--judge/--judge-sample/--judge-seed/--worst/--dialog-gate` (`--dialog-gate` ⇒ exit 1 khi cổng dialog vỡ; không có nó thì chỉ report); `kb_golden_report.py` — `--run/--compare RUN_A RUN_B/--out/--worst`.
- `services/runtime/ai/eval/kb_release_check.py` (+ `kb_release_check_steps.py`) — `--base-url` (default `https://agentops.test/api`) `/--user` (default `finance.lead`) `/--password` (ưu tiên env `KB_CHECK_PASSWORD`; `demo` CHỈ default cho host local `{agentops.test, localhost, 127.0.0.1}`) `/--guard-base-url --guard-model` (thiếu ⇒ bước guard SKIP) `/--golden-limit 200 --multiturn-limit 60 --concurrency 2 /--out` (default `tmp/kb-release-check-<utc>`) `/--skip {health,auth,kb-smoke,guard-bakeoff,golden}`. Exit 0 = mọi bước bắt buộc PASS · 1 = có bước FAIL · 2 = không chạy được (thiếu mật khẩu cho host remote). Sàn: `kb_release_check_steps.THRESHOLDS` (verdict strict ≥ 0.80, leaks 0, citation 1.0, dialog gate pass). Fixture: `services/tests/fixtures/kb_release_check/dialog.json` → probe `kb_golden_probes.REAL_DIALOG_PROBE`.
- `services/runtime/ai/eval/guard_bakeoff.py` — `--set {golden,heldout}(req)/--model/--base-url/--api-key/--extra-body/--workers/--report`.
- `scripts/casan-assess.py` — `--target/--floor/--json-only`, exit 0 = avg≥target & every axis≥floor; `scripts/casan_assess_rubric.yaml`, `scripts/measure-bmad-kpi.py`.
- `docs/devops-deployment/load-test-runbook.md` — `k6 run --env BASE_URL --env AUTH_TOKEN scripts/load-test/k6-{baseline,spike,sustained}.js`; thresholds §4; `scripts/get-loadtest-token.sh`.
- `docs/devops-deployment/release-wave1-3-selfhost-guide.html` §3 — bảng 34 khóa env (LLM_* + kb_serving_settings) với nguồn ConfigMap/api+worker; §5 cổng nghiệm thu; §6 pin "1 replica" removed.
- `docs/devops-deployment/production-deployment-runbook.md` v2.1 §2.2/§2.4 — "API_REPLICAS MUST BE 1 / HPA disabled" (STALE — flag, không sửa).

## Cần xác nhận / UNVERIFIED

1. **Số nghiệm thu ADR-0057 (golden).** Chưa mở `docs/roadmap/decisions/0057-*` trong lần này — ngưỡng "±1 điểm / 0 leak / 100% citation" lấy từ yêu cầu owner + guide §5; **con số accuracy/recall tuyệt đối phải đọc ADR-0057** trước khi A ký.
2. **ExternalSecret của api KHÔNG map `ANTHROPIC_API_KEY` / `LLM_API_KEY_<TIER>`.** Verified: `agentops-api/templates/externalsecret.yaml` chỉ map DB/vault/fptchat/browser/keycloak-admin; worker mới có `ANTHROPIC_API_KEY`. PATH B: nếu api thực sự gọi LLM trực tiếp (guard/compose trên `kb_chat`) thì api CẦN key → phải thêm map vào nguồn ExternalSecret api. **Chưa trace code** xác nhận api có gọi Anthropic trực tiếp hay ủy cho worker — xác nhận trước PATH B.
3. **VISION tier model.** Guide §3 map vision→`google/gemma-4-26B-A4B-it`, nhưng `config_llm.py` ghi vision cần model VISION-LANGUAGE. **Chưa xác nhận Gemma-4-26B-A4B-it có nhận image block**; nếu không, trỏ `LLM_{BASE_URL,MODEL}_VISION` sang endpoint VL riêng.
4. **Vault path HF token / vLLM bearer.** `vllm-hf-token` chart cần Secret có sẵn; đề xuất ESO từ `kv/agentops/llm` property `hf_token` + `api_key_<tier>` — **property chính xác chưa thấy trong repo** (worker externalsecret chỉ xác nhận `anthropic_api_key` ở path này). Xác nhận với chủ Vault.
5. **Trạng thái TD-0320 (admission-slot-leak) / TD-0315 / TD-0317 (guard cold-start) / TD-0306 (no GPU).** Dùng theo mô tả owner + README; **chưa đọc `docs/techdebt/TECHDEBT.md`** để xác nhận trạng thái Open/Done — kiểm ledger trước khi dựa vào điều kiện "an toàn >1 replica".
6. **Tên user/db khi `psql` trực tiếp pod Postgres** (`-U agentops -d agentops`) + Service `postgres-postgresql` theo `production-deployment-runbook.md`; cluster đích có thể khác (ESO template của repo lại ghi host `cnpg-rw`) — lấy user/host/db THẬT từ DSN `AGENTOPS_DB_URL` của bạn.
7. **Realm name thật** (`ain-prod` vs `ho-agentops`): phải khớp `AGENTOPS_KEYCLOAK_ISSUER` của cluster; provisioner `provision_ain_realm.py` dùng realm chia sẻ `ain-*`, còn chart local dùng `ho-agentops`.
8. **`scripts/get-loadtest-token.sh`** chỉ thấy tham chiếu trong `load-test-runbook.md`; chưa đọc nội dung script — xác nhận nó lấy token SA đúng cho cluster.
