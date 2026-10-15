# T-35 (phần hạ tầng) — AgentOS v3 trên kind cluster riêng `agentos` — DONE

> B duyệt 2026-10-15 · M: agent infra · A/B: KhoiPD@fpt.com · Repo `/Users/koi/Documents/workspaces/agentos`
> **Chưa commit** (theo chỉ thị). Stage sau đọc **§1 (lệch ADR)**, **§6 (hợp đồng ở biên)** và **§8 (việc còn mở)** trước khi code.

## 0. Một dòng

AgentOS v3 chạy **toàn bộ 6 pod app + 8 pod hạ tầng** trên cluster kind **`agentos`** (riêng hẳn, ingress hostPort **8080/8443**), truy cập `https://agentos.test:8443` — `/api/healthz` **200**, portal `/` **200**, `/bff/healthz` **200**, `/api/metrics` + `/bff/metrics` **403 ở ingress**; migrate chạy **2 lần exit 0** trong pod api; cluster v2 `ho-agentops` **vẫn Running, không bị chạm**.

## 1. ⚠ LỆCH ADR — B cần ký (đã ghi ledger TD-0416)

**ADR-0069 §1 + Alternatives A8 nói NGƯỢC với chỉ thị hôm nay.**

| | ADR-0069 (2026-10-14) | Chỉ thị B (2026-10-15) — **đã làm theo** |
|---|---|---|
| Cluster local | **chung** `ho-agentops`, chỉ thêm ns | **cluster riêng `agentos`** |
| A8 "cluster kind thứ hai" | **rejected** — *"tốn RAM/CPU gấp đôi mà không thêm cách ly cần thiết"* | **adopted** |
| Ingress | dùng chung ingress-nginx của v2 (80/443) | ingress **riêng**, hostPort **8080/8443** |

Lý do chỉ thị mới đúng hơn trong thực tế: v2 **đã** giữ 80/443 trên máy này, và `kind delete cluster --name agentos` phải không bao giờ chạm dữ liệu v2. ⇒ **ADR-0069 phải được amend** (§1 bullet "Local (kind)" + A8) để ADR không còn mâu thuẫn với code đã deploy.

## 2. Hằng số triển khai (hợp đồng cho mọi file sau này)

| Thứ | Giá trị |
|---|---|
| kind cluster · context | `agentos` · **`kind-agentos`** |
| ns app · ns infra | `agentos` · `agentos-infra` |
| host · cổng | `agentos.test` · **8080 (http) / 8443 (https)** |
| image | `agentos-<svc>:dev`, svc ∈ `api · ui-v2 · worker · bff · edge-gateway` |
| chart/release | `agentos-<svc>` (`agentos-worker` sở hữu **2** deployment: `agentos-worker` + `agentos-worker-browser`) |
| realm Keycloak | `agentos` (từ `infra/keycloak/agentos-realm.template.json`) |
| DB · user · pass · bucket | `agentos` · `agentos` · `agentos` · `agentos-artifacts` |
| đường truy cập | `curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/...` (**không sudo, không sửa `/etc/hosts`**) |

## 3. EXIT GATE — output thật

### 3.1 Pod (cả hai namespace)

```
$ kubectl --context kind-agentos get pods -n agentos
agentos-api-5c9f56776f-wdxzd              1/1   Running   0
agentos-bff-84ffcb87d8-6hwhf              1/1   Running   0
agentos-edge-gateway-549c468785-8shzp     1/1   Running   0
agentos-ui-v2-747654c9fd-gplsx            1/1   Running   0
agentos-worker-6685f9758d-cjvdx           1/1   Running   0
agentos-worker-browser-74f49ccf56-cqwnn   1/1   Running   0

$ kubectl --context kind-agentos get pods -n agentos-infra
keycloak-0                                      1/1   Running
keycloak-postgresql-0                           1/1   Running
minio-6d7cc5b755-4flsd                          1/1   Running
otel-opentelemetry-collector-5b4d486fd8-xnrq4   1/1   Running
postgres-postgresql-0                           1/1   Running
redis-7c95c69cb6-t4v8t                          1/1   Running
temporal-{admintools,frontend,history,matching,web,worker}   1/1   Running  (6 pod)
```

### 3.2 Qua ingress (`--resolve`, không sửa `/etc/hosts`)

```
/api/healthz    → HTTP 200   {"status":"ok"}
/               → HTTP 200   786 bytes (portal ui-v2)
/bff/healthz    → HTTP 200   {"status":"ok","service":"agentos-bff"}
```

### 3.3 `/metrics` KHÔNG truy cập được từ ingress (yêu cầu cứng)

```
/api/metrics      → HTTP 403       /bff/metrics   → HTTP 403
/api/metrics/     → HTTP 403       /bff/metrics/  → HTTP 403
/api/metrics/foo  → HTTP 403
/edge/healthz     → HTTP 404   ← edge KHÔNG publish /healthz,/metrics (xem §5.3)
```

Trong cụm thì scrape vẫn đọc được (tức là chặn đúng chỗ, không chặn oan):

```
api   /metrics → 175 series, 32 dòng tiền tố agentos_      (ADR-0069 B-P0-6 đòi ≥ 6 ✓)
bff   /metrics → 103/103 dòng tiền tố agentos_bff_          (100%)
edge  /metrics → 31 series agentos_edge_*
```

### 3.4 Migrate trong pod api — chạy 2 lần, idempotent

```
$ kubectl --context kind-agentos exec -n agentos -c api <api-pod> -- python -B -m services.runtime.migrate
#1  INFO agentos.migrate migrate: applying schema … / migrate: OK — schema up to date    exit=0
#2  INFO agentos.migrate migrate: applying schema … / migrate: OK — schema up to date    exit=0

117 bảng ở schema public; có đủ tên v3 sạch:
  job_roles, org_units, runs, skill_types, skills, worker_invocations, workers, workflows
seed:  workflows=22   workers=34   DISTINCT workflows.status = 'published'
pgvector: extversion = 0.8.2
domain sandbox: role domain_reader + domain_writer đã tạo (xem §4.4)
```

### 3.5 v2 KHÔNG bị chạm (chỉ đọc)

```
$ kubectl --context kind-ho-agentops get pods -n ho-agentops     # READ-ONLY
agentops-api-7cc7698664-7fdkf    1/1  Running  4  5h36m
agentops-api-7cc7698664-dpbfn    1/1  Running  4  5h35m
agentops-ui-74f7c95674-v5x4c     1/1  Running  66 59d
agentops-ui-v2-6f8866cf79-wxfdc  1/1  Running  7  5h54m
agentops-worker-…                1/1  Running  4  45h
agentops-worker-browser-…        1/1  Running  6  45h
mock-portal-…                    1/1  Running  36 123d
```

### 3.6 Cổng của repo

```
$ helm lint infra/helm/agentos-{api,ui-v2,worker,bff,edge-gateway,codegen-sandbox} \
      --set secrets.AGENTOS_DB_URL=…
6 chart(s) linted, 0 chart(s) failed

$ bash scripts/lint-guardrails.sh                 → exit 0, PASSED WITH WARNINGS: 60
$ (baseline: git worktree HEAD, cùng lệnh)        → exit 0, PASSED WITH WARNINGS: 60
⇒ KHÔNG thêm error/warning nào.

$ bash scripts/secret-scan.sh <114 file đã đổi>   → BLOCK=0  WARN=0  INFO=25  CLEAN
$ python3 -c "yaml.safe_load(open('.gitlab-ci.yml'))"  → OK, 25 top-level key
$ bash -n  install-all.sh · teardown.sh · deploy-fast.sh · .githooks/pre-commit  → OK
```

### 3.7 GUARD của `deploy-fast.sh` — chứng minh 3 vector

```
$ APP_NAMESPACE=ho-agentops   ./scripts/deploy-fast.sh api   → ✗ refusing … exit 1
$ KUBE_CONTEXT=kind-ho-agentops ./scripts/deploy-fast.sh api → ✗ refusing … exit 1
$ KIND_CLUSTER_NAME=ho-agentops ./scripts/deploy-fast.sh api → ✗ refusing … exit 1
```

Guard kiểm **4** thứ: token `agentops` trong (cluster|ns|context|image-prefix), context phải đúng
`kind-agentos`, cluster phải `agentos`, ns phải `agentos`, **và** context đó phải resolve về cluster
`kind-agentos` (để `kubectl config use-context` ở nơi khác không chuyển hướng được script).
`install-all.sh` + `teardown.sh` có guard cùng loại.

### 3.8 `deploy-fast.sh` đường CHẠY ĐƯỢC (không chỉ đường từ chối)

```
$ FAST_NO_BUILD=1 ./scripts/deploy-fast.sh bff edge-gateway
==> [bff] kubectl rollout restart (timeout 300s)
==> [edge-gateway] kubectl rollout restart (timeout 300s)
 ✓ [edge-gateway] rolled out in 3s
 ✓ [bff] rolled out in 13s
 ✓ all done in 13s                      ← song song, 2 service

$ FAST_NO_BUILD=1 ./scripts/deploy-fast.sh --helm bff
==> [bff] helm upgrade --install (timeout 300s)
==> [bff] applying values-local.yaml (kind-only overrides)
 ✓ [bff] helm upgrade in 1s             ← nhánh --helm + overlay local cũng chạy

# endpoint sau khi roll lại: /api/healthz 200 · / 200 · /bff/healthz 200 · /api/metrics 403
```

### 3.9 `install-all.sh` chạy LẠI từ đầu — idempotent, 25/25 bước

```
$ bash infra/helm/bootstrap/install-all.sh            # lần 2, trên cluster đang chạy
==> Ensure kind cluster 'agentos' (host 8080/8443)
==> cluster already exists — reusing
==> Add helm repos / Ensure namespaces / Install ingress-nginx
==> Render + apply Keycloak realm ConfigMap (realm=agentos)
==> Build + load agentos/postgresql-pgvector:16.4-pgvector0.8.2
==> Install Postgres → Enable pgvector → Grant CREATEROLE
==> Install Keycloak → Ensure Temporal role → Install Temporal
==> Install MinIO → OpenTelemetry Collector → Redis
==> Wait for Keycloak realm 'agentos'
==> Build docker images (agentos-<svc>:dev)   [5/5]
==> kind load docker-image                    [5/5]
==> Install agentos apps: api · ui-v2 · worker · bff · edge-gateway
==> READY.
```

Mọi release lên revision 2 (api **3**), tất cả `deployed`. Lần này release api **đã tồn tại** nên
Helm chạy **hook migrate** (`pre-upgrade`, weight -5) — hook tự xoá sau khi thành công
(`hook-delete-policy: hook-succeeded`), và `helm upgrade` không fail ⇒ **đường hook cũng đã được kiểm**,
không chỉ đường `--no-hooks` của lần đầu.

### 3.10 Trạng thái cuối + RAM

**19 pod `1/1 Running`**: 6 app (ns `agentos`) + 12 hạ tầng (ns `agentos-infra`) + 1 ingress-nginx.
Docker VM với **CẢ HAI** cluster (v2 + v3) chạy song song: `used 10.1 GB / available 13.8 GB` của 24 GB
⇒ còn dư dải rộng, không tái diễn sự cố cạn RAM.


## 4. 🔴 Bốn lỗi THẬT đã chặn deploy — gốc + cách sửa (không phải vá triệu chứng)

Cả bốn đều **không** phát hiện được bằng `helm lint`; chỉ deploy thật mới lộ. Đây là phần giá trị nhất của chặng này.

### 4.1 [P0] Realm Keycloak không import được → Keycloak CrashLoopBackOff

* **Triệu chứng:** `keycloak-0` restart 3 lần; log: `ERROR: value too long for type character varying(255)` trong một JDBC batch `update public.CLIENT`.
* **Gốc:** `description` của client `agentos-admin` trong `agentos-realm.template.json` dài **472** ký tự; cột `CLIENT.DESCRIPTION` của Keycloak là `varchar(255)`. Importer **abort toàn bộ realm**, không chỉ field đó.
* **Sửa (đúng tầng, cả nhóm):** quét **mọi** string trong realm đã render, thấy đúng 1 vi phạm → rút còn **243** ký tự. Rồi thêm **validation deterministic lúc render** vào `install-all.sh`: JSON hợp lệ **+ không string nào > 255**, fail-loud kèm **đường dẫn JSON**.
* **Đỏ-khi-gỡ (đã chứng minh):** chèn 300 ký tự vào description → guard in `544 chars > 255 at .clients[5].description` + `exit 7`; trả template về → guard PASSED.
* Realm sau sửa: `GET /realms/agentos` trả public_key ✓ (6 client, 26 realm-role, 26 group).

### 4.2 [P0] api pod `Init:Error` trên DB trống — thứ tự seed/migrate

* **Triệu chứng:** `[seed_db] ERROR: Seed failed: relation "workflows" does not exist`.
* **Gốc:** init container chạy `wait-for-postgres → seed-db`, còn schema lại do **main container** tạo lúc boot. Hook migrate của chart (`templates/migrate-job.yaml`) **không chạy được ở first install** (Helm apply pre-install hook TRƯỚC ConfigMap/Secret mà Job cần ⇒ `CreateContainerConfigError`), nên v2 workaround bằng `--no-hooks`. Trên **DB trống** thì workaround đó sập: seed chạy trước khi có schema → phụ thuộc vòng.
* **Sửa (đúng tầng):** thêm init container **`migrate-db`** (`python -B -m services.runtime.migrate`) **giữa** `wait-for-postgres` và `seed-db`. Thứ tự giờ là `wait-for-postgres → migrate-db → seed-db → api`. An toàn khi chạy mọi lần start (migration idempotent theo luật, và main container vẫn replay DDL như cũ). Bỏ hẳn nhu cầu "first install phải `--no-hooks`".

### 4.3 [P0] Seed dùng từ vựng lifecycle của **v2** → vi phạm CHECK constraint

* **Triệu chứng:** `new row for relation "workflows" violates check constraint "chk_workflows_status"`.
* **Gốc:** `scripts/seed_db.py` ghi `status='active'` (v2). v3 **cố ý** định nghĩa lifecycle `draft · tested · published · deprecated · archived` với MỘT chủ sở hữu (`services/runtime/migrations/_status_vocab.py`), và `_core_ddl_lifecycle.py` ghi rõ *"ETL maps the v2 'active' to 'published'"*. ⇒ **seed sai, schema đúng**.
* **Sửa cả nhóm, không chỉ dòng đầu:** đọc **mọi** CHECK `chk_%status%` đang sống (23 constraint) và **mọi** chỗ seed ghi status. Kết quả: `workflows` sai (2 nhánh dialect) nhưng `workers` **đúng** (`active` hợp lệ ở bảng đó) ⇒ chỉ sửa `workflows` → `'published'`, kèm comment nêu chủ sở hữu từ vựng. `ruff` sạch.

### 4.4 [P1] Isolation DB im lặng không bật

* **Triệu chứng:** migrate WARNING `domain reader/writer DB sandbox NOT provisioned — app DB role lacks privilege (permission denied to create role)`.
* **Gốc:** migration muốn tạo 2 role `NOLOGIN` (`domain_reader`/`domain_writer`); role app `agentos` không có `CREATEROLE` ⇒ **degrade im lặng** xuống chỉ validation ở tầng app (một tính năng bảo mật tắt mà không ai thấy).
* **Sửa:** thêm bước bootstrap `ALTER ROLE agentos CREATEROLE;` (bước superuser, cùng loại với `CREATE EXTENSION vector`). Verify sau sửa: migrate **không còn warning**, `pg_roles` có **domain_reader + domain_writer**.

## 5. Quyết định thiết kế đáng soi

### 5.1 Chặn `/metrics` ở ingress **không dùng snippet**

`server-snippet` bị tắt từ ingress-nginx 1.9 (CVE-2021-25742) và **vẫn để tắt** (`allowSnippetAnnotations: false`). Cơ chế thay thế, verify bằng Context7 (`/kubernetes/ingress-nginx`, annotations.md — *"Denylist source range … Adding an annotation to an Ingress rule overrides any global restriction"*):

* một Ingress **riêng** `{release}-metrics-deny` mang `denylist-source-range: "0.0.0.0/0"` ⇒ render `deny` **chỉ trong location của nó**;
* path **`pathType: Exact`** → nginx render `location = /api/metrics`, **thắng mọi regex bất kể thứ tự** (ngữ nghĩa nginx, không phụ thuộc cách ingress-nginx sort);
* **cộng thêm** một regex `/api/metrics(/|$)(.*)` cho biến thể có dấu `/` (FastAPI 307-redirect `/metrics/` → nếu để hở thì rò qua redirect); chuỗi path này **dài hơn** catch-all `/api(/|$)(.*)` nên cũng thắng theo luật sort của ingress-nginx.

Bật/tắt bằng `ingress.blockMetrics` (default **true**). Comment TODO cũ trong `ingress.yaml` ("prod overlay MUST add server-snippet") đã thay bằng mô tả cơ chế thật.

### 5.2 BFF ở `/bff` **có** strip prefix

`rewrite-target: /$2` ⇒ `/bff/healthz` → `/healthz` trong pod, khớp bất biến mà handoff BFF §5 đã ghi ("route không có tiền tố, ingress rewrite"). Kèm `proxy-buffering: off` + read/send timeout 600s cho SSE relay của T-36.

### 5.3 Edge gateway ở `/edge` **không** strip prefix (lệch có chủ đích)

WSS tương lai là `/edge/connect`; nếu strip thì nó thành `/connect` ⇒ phá hợp đồng T-7. Hệ quả **cố ý**: `/healthz` và `/metrics` của edge **không có đường nào từ ingress** (404) — an toàn hơn "publish rồi deny", nên chart này **không cần** metrics-deny. Health chứng minh bằng probe kubelet + `kubectl exec` (§3.3). Timeout 3600s cho socket dài.

### 5.4 Footprint khiêm tốn (VM 24 GB dùng chung với v2)

`values-local.yaml` của **cả 5** chart: 1 replica, HPA **off**, request nhỏ (để pod schedule được) nhưng **limit đủ** (để không OOMKill). api `150m/384Mi → 1cpu/2Gi`; worker `100m/640Mi → 1cpu/2Gi`; browser pool `100m/384Mi → 1cpu/1.5Gi`; bff `25m/80Mi → 320Mi`; edge `10m/24Mi → 128Mi`. Hạ tầng: PG request 256Mi (**limit giữ 1Gi** — v2 đã đo OOMKill ở 512Mi), Temporal 4 role × `50m/160Mi → 448Mi`, Keycloak `200m/384Mi → 1Gi` (JVM), MinIO console **tắt**. RAM VM còn trống sau khi dựng xong: **~15.8 GB**.

**Đã sửa `values-local` của api+worker, không copy nguyên từ v2:** bản v2 ghim `AGENTOS_SSE_BUS_MODE=redis` + địa chỉ **Redis-HA/Sentinel** (`redis-ha-0.redis-ha…`, `redis-sentinel…`). Cluster này chỉ có **một** Redis thường (`infra/k8s/local/redis.yaml`) ⇒ giữ nguyên thì `mode=redis` **fail loud lúc boot**. Đổi sang `auto` + `redis.agentos-infra…` (đúng cho 1 replica: không có cross-pod delivery nào phải chứng minh, và Redis chết không được làm sập api).

### 5.5 Secret local

`infra/helm/agentos-{api,worker}/secret.yaml` — **gitignored** (`infra/helm/**/secret.yaml`, đã verify bằng `git check-ignore`), sinh lúc bootstrap: Fernet key 32-byte **giống nhau** giữa api và worker (khác nhau ⇒ session mã hoá bởi pod này pod kia không đọc được) + `BROWSER_WORKER_INTERNAL_TOKEN` **giống nhau** (khác ⇒ mọi callback 401). Các khoá chưa dùng để `change-me-dev`. Dev-cred `agentos:agentos` / `minioadmin` nằm trong whitelist scanner. **Không commit creds** — `git status` không liệt kê 2 file này.

## 6. Hợp đồng ở biên — đã đọc CẢ HAI phía (2 lỗi im lặng bắt được)

| Biên | Một phía | Phía kia | Kết quả |
|---|---|---|---|
| **Embedding model** | code đọc `AGENTOS_EMBEDDING_MODEL(_REVISION)` (`config_flags.py:118,126`) | `api.Dockerfile`/`worker.Dockerfile` set **`AGENTOPS_`**_EMBEDDING_MODEL | ❌→✅ **đã sửa 2 Dockerfile.** Lệch này + `HF_HUB_OFFLINE=1` ⇒ config model bake-in rơi về default **im lặng** |
| **nginx upstream của portal** | chart ui-v2 set env `AGENTOS_API_UPSTREAM` | `ui-entrypoint.sh` đọc **`AGENTOPS_`**`_API_UPSTREAM`, default `agentops-api.ho-agentops…`, placeholder `__AGENTOPS_API_UPSTREAM__` | ❌→✅ **đã sửa entrypoint + `ui-v2-nginx.conf`.** Lệch này ⇒ proxy `/api` của portal trỏ host **của v2** (không resolve) → 502 |
| api `/healthz` | `{"status":"ok"}` | ingress path `/healthz` + `/api/healthz` | ✅ 200 cả hai |
| bff `/healthz` | `{status, service:"agentos-bff"}` | ingress `/bff` + probe | ✅ 200 |
| edge `/healthz` | `{status, service:"edge-gateway", version}` | probe kubelet (không qua ingress) | ✅ 200 trong cụm |
| seed ↔ CHECK constraint | `seed_db.py` status | `chk_workflows_status` / `chk_workers_status` | ❌→✅ §4.3 |
| podSelector sandbox | chart `agentos-codegen-sandbox` label | `infra/codegen-sandbox/networkpolicy-deny-all.yaml` | ✅ đổi **cả hai** cùng lúc |
| Fernet key · internal token | `agentos-api-secret` | `agentos-worker-secret` | ✅ cùng giá trị (§5.5) |

## 7. File đã viết

| Nhóm | File |
|---|---|
| kind | `infra/kind/cluster.yaml` (name `agentos`, 8080/8443, node image pin `v1.35.0@sha256:452d…`) |
| bootstrap | `infra/helm/bootstrap/install-all.sh` (guard + realm validation + CREATEROLE + 5 image + 5 chart) · `teardown.sh` · `values/{ingress,postgres,keycloak,temporal,minio,otel}.values.yaml` |
| chart rename (`git mv`, giữ lịch sử) | `agentops-api→agentos-api` · `agentops-worker→agentos-worker` · `agentops-ui-v2→agentos-ui-v2` · `agentops-codegen-sandbox→agentos-codegen-sandbox`; **xoá** `agentops-ui` (chart của FE đã chết, TD-0407) |
| chart mới | `infra/helm/agentos-bff/{Chart,values,values-local}.yaml` + `templates/{deployment,service,ingress,networkpolicy}.yaml` · `infra/helm/agentos-edge-gateway/` (cùng bộ) |
| chart sửa | `agentos-api/templates/ingress-metrics-deny.yaml` (**mới**) · `templates/ingress.yaml` · `templates/deployment.yaml` (init `migrate-db`) · `values.yaml` (`ingress.blockMetrics`) · `values-local.yaml` (viết lại) · `agentos-worker/values-local.yaml` (viết lại) |
| docker | `infra/docker/bff.Dockerfile` (**mới**, 3-stage, non-root uid 1000, read-only-FS) · `edge-gateway.Dockerfile` (**mới**, musl static → alpine, **5.09 MB**) · `api.Dockerfile` · `worker.Dockerfile` · `ui-entrypoint.sh` · `ui-v2-nginx.conf` |
| scripts | `scripts/deploy-fast.sh` (viết lại: guard cứng, 5 target, mọi lệnh pin `--context`) · `scripts/seed_db.py` (§4.3) |
| repo | `.dockerignore` · `.githooks/pre-commit` · `.gitlab-ci.yml` · `Makefile` · `README.md` |
| keycloak | `infra/keycloak/agentos-realm.template.json` (§4.1) |
| docs | `docs/techdebt/TECHDEBT.md` (TD-0416…TD-0424) · handoff này |

**Codemod toạ độ:** 65 file dưới `infra/helm/**` + `infra/codegen-sandbox/**` đổi `ho-agentops-infra→agentos-infra`, `ho-agentops→agentos`, `agentops→agentos`, `AGENTOPS_→AGENTOS_`, `AgentOps→AgentOS`. **Giữ nguyên `AGENTOPS_VAULT_KEY`** (ADR-0069 §6 carve-out #3) bằng sentinel trong lúc thay. Sau codemod đã **đọc lại** và sửa 4 chỗ bị nó phá: guard `*agentops*)` của `install-all.sh` (nếu để nguyên thì script **luôn** die) + 3 comment nói về v2 bị đổi sai nghĩa.

### `.dockerignore` — số đo trước/sau

Trước: mỗi `docker build` gửi **~3.2 GB** compiler output cho daemon — `apps/cowork/src-tauri/target` **2.0G**, `services/edge-gateway/target` **880M**, node_modules **114M+79M+76M**. Sau: `**/target`, `**/node_modules`, `src-tauri/gen`, dist của từng app bị loại. Đã verify image vẫn build đúng sau khi đổi (api rebuild sạch, 5/5 image build OK).

### Cổng mới ở `.githooks/pre-commit` và `.gitlab-ci.yml`

* Hook: **B** eslint diff-scoped **theo cây** (`services/ui-v2`, `services/bff`, `apps/cowork-extension` — danh sách là **data**, thêm cây = thêm một từ); **D** `cargo fmt --check` + `clippy -D warnings` cho crate có `.rs` staged (`services/edge-gateway`, `apps/cowork/src-tauri`, tự tìm `~/.cargo/bin/cargo`); **G** `make contracts-check` khi `contracts/` staged. Cây **không có** eslint config thì **in cảnh báo rõ** chứ không im lặng bỏ qua (`apps/cowork-extension` hiện vậy → TD-0422).
* CI (giữ nguyên cơ chế opt-in `RUN_CI=true` + rules riêng từng job): **`bff-checks`** (`npm ci` → `npm run check` = tsc+eslint+vitest → `build` → `npm audit`), **`rust-checks`** (fmt + clippy + `cargo test`, `--locked`), **`contracts-check`** (`make contracts-check`). `ruff`/`eslint(ui-v2)`/`vitest(ui-v2)` đã có ở `be-checks`/`fe-checks`. **Không** thêm vào `.assurance-required` (manifest đó có test tự kiểm riêng — ngoài scope).

## 8. Việc còn mở (ledger TD-0416…TD-0424)

| ID | Sev | Việc |
|---|---|---|
| **TD-0416** | **P1** | **Amend ADR-0069 §1 + A8** cho khớp cluster riêng + cổng 8080/8443 (§1) |
| TD-0417 | P2 | `infra/kind/host-ollama.yaml` hardcode `namespace: ho-agentops` ⇒ LLM tier self-host **chưa resolve** trên cluster v3 (pod vẫn start, chỉ lời gọi LLM lỗi) |
| TD-0418 | P2 | `scripts/seed_db.py` còn nhánh **SQLite** song song (trái PG-only; chính nó làm phải sửa status ở 2 chỗ) |
| TD-0419 | P3 | `infra/temporal/global-namespace.yaml` còn 8 token `agentops-*` (cấu hình multi-region prod, không dùng local) |
| TD-0420 | P3 | `infra/docker/ui-nginx.conf` mồ côi, vẫn trỏ toạ độ v2 |
| TD-0421 | P2 | Overlay **prod/region** đã rename nhưng chỉ `helm lint`, **chưa** render/diff với cluster thật |
| TD-0422 | P2 | `apps/cowork-extension` **không có eslint config** ⇒ hook không lint được (có cảnh báo) |
| TD-0423 | P2 | CI `rust-checks` **chưa phủ** `apps/cowork/src-tauri` (cần dep GTK/WebKit trên Linux — không đoán) |
| TD-0424 | P3 | Realm `agentos` **không có user mẫu** ⇒ **chưa đăng nhập browser / chưa chạy E2E cần auth** được |

**Không làm (đúng phạm vi):** không chạm `docs/architecture/**` (người khác đang sửa); không sửa `services/{api,runtime,ui-v2,bff,edge-gateway}` ngoài 1 dòng status của `seed_db.py`; không thêm user vào realm; không tạo eslint config trong `apps/**`; không chạm cluster v2 (chỉ `get pods` để chứng minh nó còn sống).

## 9. Lệnh cho stage sau

```bash
# dựng lại từ đầu (idempotent)
bash infra/helm/bootstrap/install-all.sh

# vòng lặp nhanh
./scripts/deploy-fast.sh                 # cả 5
./scripts/deploy-fast.sh api bff         # chọn service
./scripts/deploy-fast.sh --helm api      # khi values/template đổi
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api

# verify (KHÔNG cần sudo / sửa /etc/hosts)
R="--resolve agentos.test:8443:127.0.0.1"
curl -sk $R https://agentos.test:8443/api/healthz      # {"status":"ok"}
curl -sk $R https://agentos.test:8443/                  # portal
curl -sk $R https://agentos.test:8443/bff/healthz       # BFF
curl -sk $R -o /dev/null -w '%{http_code}\n' https://agentos.test:8443/api/metrics   # 403

kubectl --context kind-agentos get pods -n agentos
kubectl --context kind-agentos get pods -n agentos-infra
kubectl --context kind-agentos exec -n agentos deploy/agentos-api -c api -- python -B -m services.runtime.migrate

# test PG-only (AGENTOPS_TEST_PG_URL giữ tên cũ — ADR-0069 §6 carve-out #2)
kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5433:5432 &
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos .venv/bin/python -m pytest services -x -ra

# xoá cluster v3 (v2 không bị chạm)
bash infra/helm/bootstrap/teardown.sh
```

**Luật bắt buộc khi làm tiếp:** mọi `kubectl`/`helm` truyền **`--context kind-agentos`** tường minh. Cả 3 script
(`install-all.sh`, `deploy-fast.sh`, `teardown.sh`) đã có guard từ chối khi thấy token `agentops`, nhưng lệnh gõ tay
thì không ai chặn — và v2 đang phục vụ thật.
