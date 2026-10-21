# DevOps Handoff — HO AgentOps (1-page)

> **🆕 AgentOS v3 (hệ mới, deployment riêng):** dùng [`agentos-v3-environment.html`](agentos-v3-environment.html) ([bản .md](agentos-v3-environment.md)) — môi trường CI/staging/prod + 2 card H100, sơ đồ thành phần. Trang này là handoff của **v2** (`agentops-*`, `ho-agentops*`).

> **Mục đích:** trang duy nhất để forward cho DevOps. Đây là **checklist điều phối** — chi tiết từng bước nằm trong các doc được link. Đọc theo thứ tự.
> **Trạng thái:** tất cả gating của architecture board đã đóng → **GO** (xem `../architecture/architecture-board-review-2026-06.html`). RC: tag `v0.2.0-rc.1`.
> **Entry point đầy đủ:** [`README.md`](./README.md) (lộ trình đọc theo persona).
> **⚠️ Đã có env chạy từ ~26/05?** Nhảy thẳng tới [**⬆️ Nâng cấp môi trường ≤ 2026-05-26**](#️-nâng-cấp-môi-trường-đã-deploy--2026-05-26-delta--đọc-trước-nếu-env-đang-chạy-từ-2605) — delta toàn bộ sprint 02–08/06 (Keycloak + secrets + pgvector + migrations) phải áp trước.

---

## 0. Pre-requisites
- Quyền: `kubectl` vào cluster đích, Vault (hoặc secret manager), image registry (push), Keycloak admin của công ty, S3/MinIO client.
- Đã đọc: [`production-readiness-checklist.md`](./production-readiness-checklist.md) → [`secrets-architecture.md`](./secrets-architecture.md).
- Chọn **1 overlay** đúng môi trường: `infra/helm/values-on-prem.yaml` · `values-fpt-cloud.yaml` · `values-fpt-ai-factory.yaml` · `values-hyperscaler-aws.yaml` · `values-hyperscaler-gcp.yaml` · hoặc `infra/helm/regions/values-{vn,eu,us,jp}.yaml`. Đặt `ENV` = overlay đã chọn cho các lệnh bên dưới.

---

## 5 việc BẮT BUỘC (mới từ đợt gating — đừng bỏ sót)

1. **Inject secret thật** (thay placeholder) — cơ chế **Vault→ESO (prod)** / `secret.yaml` gitignored (local): xem **§B** bên dưới + [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md). `values.yaml secrets:` toàn placeholder → **không secret nào nằm git** (MR !103/!104).
   - `BROWSER_WORKER_INTERNAL_TOKEN` — **cùng MỘT giá trị cho api + worker** (callback Bearer phải khớp).
   - `AGENTOPS_VAULT_KEY` (Fernet, cùng giá trị mọi pod), Keycloak client secrets (`...FPTSHOP`, `...LONG_CHAU`), `AGENTOPS_DB_URL` (**giờ ở Secret, không phải ConfigMap**), `AGENTOPS_S3_ACCESS_KEY/SECRET_KEY`, `AGENTOPS_FPTCHAT_BOT_TOKEN` (bot ID FPTChat → `kv/agentops/fptchat`).
   - `AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET` (feature Admin Users `/admin/users`) — secret của confidential client `agentops-admin`. Phải tồn tại **và** KHỚP secret đã set trên client trong Keycloak: chạy `provision-keycloak.sh` với env `KC_AGENTOPS_ADMIN_SECRET=<same value>`. Ngoài ra service account của client đó phải có realm-management roles `view-users`/`manage-users`/`query-users` — `provision-keycloak.sh` cấp **idempotent** (verify step fail-closed nếu thiếu). Thiếu/sai → `/admin/users` trả 503.
2. **`AGENTOPS_REQUIRE_TEMPORAL=true`** ở prod → API fail-loud **503** thay vì âm thầm chạy in-process (không durable). Đã set sẵn trong 9 overlay; verify nếu dùng env tùy biến.
3. **API `replicaCount` = 1, HPA tắt** — **giữ ở 1 cho tới khi đủ 3 điều kiện STEP 5.4** (`kb-selfhost-deploy-runbook.md` STEP 5.4 · `production-deployment-runbook.md` §2.4): `AGENTOS_SSE_BUS_MODE=redis` · Redis HA chạy thật · TD-0320 đã deploy + TD-0315 đã commit. Lý do KHÔNG còn là SSE in-process (bus đã sang Redis). Mọi overlay env + region đã pin sẵn kèm comment có ngày; `hpa.minReplicas: 2 / maxReplicas: 10` đã đặt trước nên mở cổng = bật `hpa.enabled`.
4. **Build + push image Postgres-pgvector** — Postgres mặc định không có extension. `infra/postgres/pgvector.Dockerfile` + `infra/helm/postgres/enable-pgvector.sql`.
5. **Đăng ký GitLab runner** — project hiện **0 runner** → RC pipeline (e2e-full + perf-gate) đang stuck pending. [`gitlab-runner-and-pages-setup.md`](./gitlab-runner-and-pages-setup.md).

---

## ⬆️ Nâng cấp môi trường đã deploy ≤ 2026-05-26 (DELTA — đọc TRƯỚC nếu env đang chạy từ 26/05)

> Bản 26/05 **thiếu toàn bộ sprint 02–08/06** — đặc biệt **Keycloak**. Áp theo thứ tự (Keycloak trước, drift lớn nhất). Mọi bước **idempotent** → chạy lại an toàn. Sau khi áp delta, vẫn chạy "Thứ tự chạy" bên dưới để rollout.

### A. KEYCLOAK — re-provision (drift lớn nhất) → `bash infra/keycloak/provision-keycloak.sh`
Provisioner là **per-resource upsert idempotent** (KHÔNG partialImport). Nó kéo realm 26/05 lên hiện trạng:
- **Chuẩn hoá realm + ma trận 17 role** (== `VALID_ROLES`, commit `0f3944a` 07/06): `builder.finance/builder.tax`, `finance.{tax_lead,operator,approver,auditor,bank_ops}`, `hr.{lead,operator,approver,auditor}`, `legal.{lead,operator,approver,auditor}`, `platform.admin`, `workflow.publish`. Bản 26/05 nhiều khả năng chưa có đủ → drift realm↔VALID_ROLES (conformance-gate `test_rbac_role_reconciliation` sẽ đỏ).
- **Client mới `agentops-admin`** (confidential, service-account) + cấp SA realm-management roles **`view-users`/`manage-users`/`query-users`/`view-realm`** (`fd03591`+`7e65840`, 08/06) — cho feature **Admin Users `/admin/users`**. Thiếu client/secret → `/admin/users` **503**; thiếu **`view-realm`** → đổi role **403**.
- **Fix KC 26 import** `userProfile` → `kc.user.profile.config` (`3e8fdb2`, 03/06) — bản cũ có thể KHÔNG import được trên Keycloak 26.
- **3 client secret đã rotate** (`90f2886`): set lại khi provision qua env `KC_AGENTOPS_ADMIN_SECRET` + per-chain runtime secrets.

Verify (provisioner tự fail-closed nếu thiếu): realm có đúng **17 role**; clients = `agentops-{web,api,runtime,runtime-fptshop,runtime-long_chau,admin}`; `service-account-agentops-admin` giữ 4 realm-management role; chain + audience mappers còn nguyên.

### B. SECRETS — Vault → ExternalSecret → K8s — xem [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) · [`secrets-architecture.md`](./secrets-architecture.md)
**Cơ chế (MR !103/!104, 09/06):** chart `agentops-api` + `agentops-worker` giờ có `templates/externalsecret.yaml`, gate bởi `externalSecrets.useExternalSecrets`:
- **Prod** → deploy với `--set externalSecrets.useExternalSecrets=true` → ESO sync **Vault → Secret `{release}-secret`** (đúng tên pod `envFrom`); helm-values Secret KHÔNG render. Tạo trước các Vault path: `kv/agentops/{db,vault,keycloak,browser-worker,s3,fptchat}`.
- **`values.yaml secrets:` giờ TOÀN placeholder** (đã scrub mọi fixtures) → **không secret nào nằm git**. Local-dev: `cp infra/helm/<chart>/secret.yaml.example secret.yaml` (gitignored) rồi điền giá trị; `scripts/deploy*.sh` tự nạp `-f secret.yaml`.

Các key Vault phải có (pod đọc qua `envFrom {release}-secret`):
- `AGENTOPS_DB_URL` — **đã chuyển ConfigMap → Secret (MR !104)**: không để password trong ConfigMap. ESO build từ `kv/agentops/db` (`username`+`password`) qua `target.template`.
- `AGENTOPS_VAULT_KEY` (Fernet, cùng mọi pod, `dace029`) — `kv/agentops/vault`. Session vault.
- `AGENTOPS_FPTCHAT_BOT_TOKEN` — **bot ID** FPTChat (đặt trong URL path `/bot/{id}`, **KHÔNG** phải bearer token) — `kv/agentops/fptchat#bot_token`. Notify đã bật (`AGENTOPS_FPTCHAT_ENABLED=true`, escalation `khoipd@fpt.com`); thiếu/sai bot ID → `notify()` fail âm thầm (không chặn quyết định approve/reject).
- `AGENTOPS_KEYCLOAK_ADMIN_CLIENT_SECRET` (= secret `agentops-admin`, **khớp** giá trị set trên KC) — `/admin/users`.
- `BROWSER_WORKER_INTERNAL_TOKEN` (**cùng giá trị** api + worker) — callback browser-worker, else 401.
- per-chain `AGENTOPS_KEYCLOAK_CLIENT_SECRET` / `_FPTSHOP` / `_LONG_CHAU` (đã rotate) — `kv/agentops/keycloak`.
- worker: `AGENTOPS_S3_ACCESS_KEY` / `_SECRET_KEY` — `kv/agentops/s3` (api dùng MinIO ExternalSecret riêng `agentops-api-minio`).

### C. CONFIG env mới (đặt trong overlay)
- `AGENTOPS_REQUIRE_TEMPORAL=true` (prod fail-loud, không âm thầm chạy in-process).
- `AGENTOPS_DB_POOL_ENABLED` / `_MAX_SIZE` / `_TIMEOUT_S` (tunable psycopg pool).
- **API `replicaCount=1`** — nếu bản 26/05 đặt 2–3 thì **HẠ về 1**: giữ ở 1 cho tới khi đủ 3 điều kiện STEP 5.4 (xem mục 3 ở trên).
- **`REDIS_URL` phải GIỐNG nhau** cho api + worker (L2 cache invalidate-on-write, `c64fbc3` 06/06) — lệch → admin sửa SoT không thấy cross-replica.

### D. POSTGRES — image pgvector (`5309df6`/`e1d1aa3`, 07/06)
- Build + dùng image **pgvector** (Bitnami-base) + chạy `enable-pgvector.sql`. Một số migration mới cần extension.

### E. APP rollout — ~30 migration idempotent chạy lúc boot (advisory-lock serialized, boot-safe `bd025b1`)
Deploy image mới tự áp: multi-tenant `tenant_id` + backfill (runs/workflows/approvals/tasks/audit/analytics/policy_decisions), `approvals_tenant` + `approvals_quorum`, `audit_core_fk`, `rbac_permissions`, `tenants`, domains/NIST/redaction SoT, `user_notification_prefs`, `value_metrics`, … (idempotent, advisory lock chống deadlock concurrent-boot).
- **Rebuild image `agentops-browser-worker`** — Dockerfile thêm `chmod a+rX /app` cho pod non-root (uid 1000) + probes/securityContext/PDB. KHÔNG rebuild → crash-loop PermissionError.
- Probes api/worker đã tune (liveness 5s/6) — fix crash-loop exit-137 (`6fdf222`/`bd025b1`).

### F. VERIFY sau nâng cấp
- Login mỗi role; `/admin/users` 200 + đổi role/tạo user; `/admin/policies`; `/settings` notif; cross-tenant isolation; `/health`; **api replicas = 1**; conformance-gate xanh (realm↔VALID_ROLES khớp).

---

## Thứ tự chạy (high-level — bám runbook cho từng bước)

> Chi tiết đầy đủ: [`production-deployment-runbook.md`](./production-deployment-runbook.md). Lệnh dưới là khung điều phối.

```bash
# 1) SECRETS — tạo trong Vault/secret-manager rồi sync sang K8s (ExternalSecret).
#    Validate từng biến theo cột "Validate" trong env-and-secrets-matrix.md.

# 2) STATEFUL INFRA — Postgres(+pgvector), Temporal, Redis, MinIO/S3, Keycloak.
#    Xem stateful-infra-bootstrap.md. Build pgvector image trước:
docker build -t <registry>/agentops-postgres-pgvector:<tag> -f infra/postgres/pgvector.Dockerfile .
docker push <registry>/agentops-postgres-pgvector:<tag>
helm upgrade --install postgres infra/helm/postgres -f infra/helm/postgres/values-<env>.yaml -n <infra-ns>

# 3) KEYCLOAK — realm + RBAC (idempotent, chạy được lên Keycloak có sẵn của công ty).
bash infra/keycloak/provision-keycloak.sh   # đọc header script cho biến môi trường cần set

# 4) APP — helm upgrade với overlay đã chọn (api replicaCount=1 cho tới khi đủ điều kiện STEP 5.4).
#    PROD: thêm --set externalSecrets.useExternalSecrets=true → secret lấy từ Vault qua ESO
#    (helm-values Secret không render). LOCAL: bỏ flag + cung cấp infra/helm/<chart>/secret.yaml.
helm upgrade --install agentops-api    infra/helm/agentops-api    -f infra/helm/$ENV --set externalSecrets.useExternalSecrets=true -n <app-ns>
helm upgrade --install agentops-worker infra/helm/agentops-worker -f infra/helm/$ENV --set externalSecrets.useExternalSecrets=true -n <app-ns>
helm upgrade --install agentops-ui     infra/helm/agentops-ui     -f infra/helm/$ENV -n <app-ns>
#   (browser-worker nằm trong chart agentops-worker; cần image agentops-browser-worker đã build/push)

# 5) INGRESS — phải rewrite/strip prefix /api về API service (runbook §3.3a). Nếu sai → mọi /api/* 404.
#    Xem ingress-and-tls.md.

# 6) VERIFY — healthcheck + smoke.
#    Xem healthcheck-and-smoke-tests.md. Tối thiểu:
kubectl get pods -n <app-ns>                       # tất cả 1/1; api đúng 1 replica
curl -fsS https://<host>/api/healthz               # 200
#    + cross-tenant SSE/approvals isolation, login mỗi role, 1 run E2E.
```

---

## Tham chiếu nhanh theo việc
| Việc | Doc |
|------|-----|
| Go/no-go checklist + ký off | [`production-readiness-checklist.md`](./production-readiness-checklist.md) |
| Mọi env var + secret (+ cách validate) | [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md) |
| Vault → ESO → K8s Secret | [`secrets-architecture.md`](./secrets-architecture.md) |
| Postgres/Temporal/Redis/S3/Keycloak bootstrap | [`stateful-infra-bootstrap.md`](./stateful-infra-bootstrap.md) |
| Build/scan/sign/promote image | [`image-build-and-promotion.md`](./image-build-and-promotion.md) · [`cicd-pipeline.md`](./cicd-pipeline.md) |
| Ingress + TLS (gồm rewrite `/api`) | [`ingress-and-tls.md`](./ingress-and-tls.md) |
| Healthcheck + smoke | [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md) |
| Rollback / DR | [`production-deployment-runbook.md`](./production-deployment-runbook.md) §6 · [`disaster-recovery.md`](./disaster-recovery.md) |
| Observability / SLO | [`observability-standard.md`](./observability-standard.md) · [`observability-stack.md`](./observability-stack.md) |
| DB ops | [`database-operations.md`](./database-operations.md) |
| GitLab runner (CI blocker) | [`gitlab-runner-and-pages-setup.md`](./gitlab-runner-and-pages-setup.md) |

## Rủi ro đã chấp nhận (cần ký off, không block launch)
- Single standalone Postgres (SPOF, chưa WAL-archive) — deploy CNPG hoặc chấp nhận RPO PVC-snapshot/pg_dump.
- Phase-3b partitioning/retention chưa enforce (`audit_7y`).
- API chưa scale >1 cho tới khi có cross-replica SSE bus.

---
*Sinh kèm đợt remediation gating (MR !68–!72) + RC follow-ups (!73/!75/!76) + admin/governance arc (!80–!84). Cập nhật: 2026-06-09 — secrets chuẩn-hoá ESO/Vault (MR !103/!104): §B viết lại (ExternalSecret cho api+worker, `AGENTOPS_DB_URL` chuyển ConfigMap→Secret, `AGENTOPS_FPTCHAT_BOT_TOKEN`→`kv/agentops/fptchat`, `values.yaml secrets` toàn placeholder, local dùng `secret.yaml`/`.example`), bước APP thêm `--set externalSecrets.useExternalSecrets=true`. (Trước đó 2026-06-08 — thêm §"Nâng cấp môi trường ≤ 2026-05-26".)*
