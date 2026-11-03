# Runbook CI — Đưa nhân viên số (factory) lên CI cho HR/AMS test

> **Ngày soạn:** 2026-10-25 · **Code:** nhánh `feat/digital-worker-factory-lib` @ `762156cd` (+ bản vá reviewer đang làm, chưa commit) → MR vào `ci`
> **Cluster:** CI, namespace `agentos` · **Host:** `https://ci-agentos.frt.vn` · **Keycloak:** `https://ci-keycloak.frt.vn`, realm `ain-dev`
> **Phạm vi đợt này:** hệ thống công ty vẫn là **MOCK** trong cụm; chỉ **LLM là thật** (H100 vLLM, đã cấu hình sẵn trong `env.ci`).
> **Đối tượng:** DevOps (bước D-*), Keycloak admin (K-*), admin Portal (A-*), bên AgentOS chạy seed + smoke (S-*, T-*). Mỗi bước có **Làm** → **Kiểm** → **Kết quả đúng**.
> **Không có secret trong tài liệu này.** `<from loader>` = giá trị bên AgentOS tự nạp bằng loader không in ra; `<…>` khác = người làm tự điền. Secret đi qua Vault / Secret của cluster, **không bao giờ** vào `env.ci`.

File đi kèm (cùng MR):
- `infra/ci/mcp-mocks.yaml` — manifest mock cho CI (bước D-2).
- `docs/devops-deployment/ci-factory-config-diffs/` — `agentos-api.env.ci.add.yaml`, `agentos-worker.env.ci.add.yaml` (D-3), `agentos-worker.secret-keys.md` (D-4), `mcp-gateway.values-ci.yaml` + `mcp-gateway.values-ci.diff` (D-5).

---

## 0. Hiện trạng CI (bên AgentOS đã kiểm read-only, 2026-10-25)

| Hạng mục | Hiện trạng (đã kiểm) | Việc |
|---|---|---|
| api `ci-37642` (3 pod), worker `ci-37648` (3 pod), bff, ui-v2, edge-gateway, browser-worker | Running | D-1 (image mới có factory) |
| `agentos-mcp-gateway` (agentgateway v1.6.0) | Running; `values-ci.yaml` có JWT strict + issuer `ain-dev`, **`targets: []`**, 1 rule `platform.admin` theo `realm_access` | **D-5** |
| `AGENTOS_MCP_TRANSPORT=gateway`, `AGENTOS_MCP_GATEWAY_URL` | ✅ có trong `env.ci` api + worker | — |
| LLM tier light/standard/vision/decision/heavy/guard | ✅ `openai_compat` → H100 (`gemma-4-26B-A4B-it`, guard `gemma-4-E4B-it`) | — |
| Mock MCP (`mcp-mock`, `mcp-mock-inside`, `mcp-mock-ssc`) | ❌ chưa có Deployment/Service nào | **D-2** |
| `AGENTOS_PLATFORM_ENVIRONMENT` (api, worker) | ❌ thiếu | **D-3** |
| Secret `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP` / `_LONG_CHAU` (worker) | ❌ thiếu trong `agentos-worker-secret` | **D-4** |
| NetworkPolicy trong ns `agentos` | chỉ có `cowork-updates` (không chặn mock) | — |

**So khoá kind ↔ CI** (chỉ so TÊN khoá, ConfigMap + Secret + env trực tiếp của Deployment). Khoá kind có mà CI thiếu:

| Khoá | Service | Factory cần? | Đề xuất |
|---|---|---|---|
| `AGENTOS_PLATFORM_ENVIRONMENT` | api, worker | **Có** (registry `mcp_endpoints`, trang Kết nối hệ thống) | `'ci'` — D-3 |
| `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP`, `_LONG_CHAU` | worker | **Có** (mọi bước `skill_owner_secret` qua gateway) | secret: DevOps điền — D-4 |
| `AGENTOS_SEED_DEMO_PACKS` | api | **Không** — để TRỐNG trên CI | seed làm tay ở S-1; bật cờ này thì mỗi lần api khởi động sẽ nạp lại mọi pack |
| `LLM_STRUCTURED_OUTPUT_{LIGHT,STANDARD,VISION,HEAVY}` (kind = `json_schema`) | api, worker | Không (chỉ Dạy việc v2, ADR-0092) | không thêm đợt này |
| `LLM_PROVIDER_FAQ`, `LLM_MODEL_FAQ`, `ANTHROPIC_API_KEY` | api, worker | Không (FAQ tier, ADR-0084) | không thêm |
| `LLM_API_KEY_*` | api, worker | Không (H100 hiện không cần key) | không thêm |
| `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` | worker | Không (Facebook/external gateway chưa duyệt) | không thêm |
| `AGENTOS_API_INTERNAL_URL`, `AGENTOS_API_BASE`, `AGENTOS_BROWSER_WORKER_URL`, `AGENTOS_KEYCLOAK_CLIENT_SECRET` | worker | Không (recording/replay, không thuộc factory) | ngoài đợt này |
| `AGENTOS_DB_POOL_*`, `AGENTOS_PORTAL_PUBLIC_URL`, `AGENTOS_REDIS_PUBSUB_URL`, `AGENTOS_RECORDING_ISOLATION_ENABLED`, `AGENTOS_WORKER_METRICS_PORT`, `AGENTOS_ACTIVITY_HEARTBEAT_INTERVAL_S`, `AGENTOS_WORKER_GRACEFUL_SHUTDOWN_S`, `GRANIAN_WORKERS`, `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` | api/worker | Không | ngoài đợt này |

---

## Thứ tự chạy và người làm

| # | Bước | Người làm | Chặn bước sau? |
|---|---|---|---|
| 1 | **D-1** Merge MR vào `ci`, Jenkins build api / worker / ui-v2 / bff | B duyệt merge · DevOps chạy job | có |
| 2 | **D-2** Jenkins job mới: build + deploy mock MCP | DevOps | có (D-5, T-*) |
| 3 | **D-3** `env.ci` api + worker: `AGENTOS_PLATFORM_ENVIRONMENT` | DevOps | có |
| 4 | **D-4** Secret runtime client 2 chuỗi cho worker | DevOps + Keycloak admin | có (bước owner) |
| 5 | **K-1** Keycloak `ain-dev`: client runtime, role, user test | Keycloak admin | có (S-2, T-*) |
| 6 | **D-5** `values-ci.yaml` của gateway: target + rule | DevOps | có |
| 7 | Redeploy api + worker (nhận D-3, D-4), rồi gateway job (D-5) | DevOps | có |
| 8 | **A-1** RBAC cho vai trò HR trên `/admin/rbac` | admin Portal | có (test HR) |
| 9 | **S-1** Seed thư viện + pack worker + registry endpoint | AgentOS (orchestrator, sau khi B cho phép) | có |
| 10 | **S-2** Chủ sở hữu gắn credential (mock) + publish workflow | AgentOS + chủ sở hữu | có |
| 11 | **T-1…T-4** Smoke | AgentOS | — |
| — | **R** Rollback nếu cần | DevOps | — |

---

## D-1. Merge MR vào `ci` và build image (B duyệt, DevOps chạy)

**Làm:**
1. B (approver) review + merge MR `feat/digital-worker-factory-lib` → `ci` (W1/W3/W6/W7/H6 là L3: RAI đã ký ở `docs/governance/rai/`, DPIA HR ở `docs/governance/dpia/hr-pilot-2026-10.md`).
2. Chạy các Jenkins job hiện có cho **api, worker, ui-v2, bff** trên commit merge đó (không đổi job).

**Kiểm:**
```bash
export KUBECONFIG=<kubeconfig CI>
kubectl -n agentos get deploy agentos-api agentos-worker agentos-ui-v2 agentos-bff \
  -o custom-columns=NAME:.metadata.name,IMAGE:.spec.template.spec.containers[0].image
kubectl -n agentos rollout status deploy/agentos-api --timeout=300s
kubectl -n agentos rollout status deploy/agentos-worker --timeout=300s
kubectl -n agentos logs deploy/agentos-api --tail=300 | grep -iE 'traceback|migration.*fail' || echo "log sạch"
curl -s -o /dev/null -w '%{http_code}\n' https://ci-agentos.frt.vn/api/healthz
```
**Kết quả đúng:** tag image mới (khác `ci-37642` / `ci-37648`), pod Running, log không có `Traceback`, healthz `200`.
Các route mới phải có (không token ⇒ `401`, KHÔNG phải `404`):
```bash
for p in mcp/credentials admin/mcp/endpoints admin/intent-settings capabilities/cards; do
  printf '%s ' $p; curl -s -o /dev/null -w '%{http_code}\n' https://ci-agentos.frt.vn/api/$p; done
```

---

## D-2. Jenkins job mới `agentos-mcp-mock` (build + deploy mock)

Mock là **một image** (`tools/mcp_mock/Dockerfile`, build context = gốc repo) chạy 3 Deployment (khác nhau ở `--server`):

| Deployment / Service (`:8000`) | `--server` | Phục vụ target gateway |
|---|---|---|
| `mcp-mock` | `all` — mọi `tools/mcp_mock/fixtures/*.json` dưới `/<server_key>/mcp` | 34 target: ar, bapp, bravo, cms, data-warehouse, doc-library, dsms, econtract, eho, epayment, fptshop-web, fund-report, iam, jira-confluence, long-chill, mail, mrp, omni, outbound-fsell, outside, payroll, pim, pos, promotion, ptt-notify, rsa-by-project, rsa-ecom, rsa-ict, rsa-pharmacy, rsa-vaccine, sharepoint, survey-tool, tool-87333, uservices |
| `mcp-mock-inside` | `inside` | `inside` |
| `mcp-mock-ssc` | `ssc` | `ssc` |

Đã đối chiếu với `infra/helm/agentos-mcp-gateway/values-local.yaml` (36 target = 34 + inside + ssc). Fixture `facebook` có trong image nhưng **không** có target (vùng external, spec `mcp-external-gateway`).

Khác bản kind (`infra/kind/mcp-mocks.yaml`): image harbor + `imagePullSecrets: harbor-frt`, `imagePullPolicy: IfNotPresent`, label `app.kubernetes.io/*`, `automountServiceAccountToken: false`, `strategy: Recreate` (không bao giờ 2 pod cùng lúc vì bộ đếm nằm trong bộ nhớ), `emptyDir.sizeLimit`. Giữ: 1 replica, `readOnlyRootFilesystem`, `runAsNonRoot` (uid 1000), seccomp `RuntimeDefault`, drop ALL, probe `/healthz`, ClusterIP **không Ingress**.

**Làm — Jenkinsfile mẫu** (thay credential ID theo quy ước bên anh):
```groovy
pipeline {
  agent any
  parameters {
    string(name: 'AGENTOS_REF', defaultValue: 'ci', description: 'Commit/nhánh repo AgentOS (trùng commit app đang chạy)')
    booleanParam(name: 'DRY_RUN', defaultValue: false, description: 'Chỉ build + render, không deploy')
  }
  environment {
    NS = 'agentos'
    IMAGE = 'harbor.frt.vn/frt/agentos-mcp-mock'
  }
  stages {
    stage('Checkout') {
      steps { git url: '<repo AgentOS>', branch: "${params.AGENTOS_REF}", credentialsId: '<git-cred>' }
    }
    stage('Build + push') {
      steps {
        script { env.TAG = "ci-${env.BUILD_NUMBER}" }
        // Dockerfile tự chạy `--selftest` lúc build: fixture hỏng ⇒ build fail ở đây.
        sh 'docker build --platform linux/amd64 -f tools/mcp_mock/Dockerfile -t $IMAGE:$TAG .'
        withCredentials([usernamePassword(credentialsId: '<harbor-cred>', usernameVariable: 'U', passwordVariable: 'P')]) {
          sh 'echo "$P" | docker login harbor.frt.vn -u "$U" --password-stdin && docker push $IMAGE:$TAG'
        }
      }
    }
    stage('Render') {
      steps {
        sh 'sed "s/__MCP_MOCK_TAG__/$TAG/g" infra/ci/mcp-mocks.yaml > rendered-mocks.yaml'
        sh 'kubectl apply --dry-run=client -f rendered-mocks.yaml'
        sh '! grep -q __MCP_MOCK_TAG__ rendered-mocks.yaml'
        archiveArtifacts artifacts: 'rendered-mocks.yaml'
      }
    }
    stage('Deploy') {
      when { expression { !params.DRY_RUN } }
      steps {
        withCredentials([file(credentialsId: '<kubeconfig-ci>', variable: 'KUBECONFIG')]) {
          sh '''
            kubectl -n $NS apply -f rendered-mocks.yaml
            for d in mcp-mock mcp-mock-inside mcp-mock-ssc; do
              kubectl -n $NS rollout status deploy/$d --timeout=120s
            done
          '''
        }
      }
    }
  }
}
```
Base image `harbor.frt.vn/frt/python:3.12-slim` (đã dùng cho các image khác); bước `pip install -r tools/mcp_mock/requirements.txt` cần PyPI/mirror giống job api.

**Kiểm:**
```bash
kubectl -n agentos get deploy,svc,pod -l app.kubernetes.io/name=mcp-mock
kubectl -n agentos get ingress -o name | grep -i mock || echo "không có Ingress cho mock (đúng)"
# từ pod worker (cùng đường gateway/worker sẽ gọi):
kubectl -n agentos exec deploy/agentos-worker -c python -- python -c "
import urllib.request as u
for h in ('mcp-mock','mcp-mock-inside','mcp-mock-ssc'):
    print(h, u.urlopen(f'http://{h}.agentos.svc.cluster.local:8000/healthz', timeout=5).status)
import json; s=json.load(u.urlopen('http://mcp-mock.agentos.svc.cluster.local:8000/__stats', timeout=5))
print('servers', len(s) if isinstance(s, (list, dict)) else s)"
```
**Kết quả đúng:** 3 Deployment `1/1`, 3 Service ClusterIP cổng 8000, không Ingress; 3 dòng `200`; `__stats` liệt kê các server (≥ 34).

---

## D-3. `env.ci` của api và worker

**Làm:** thêm vào cuối `env.ci` (nhánh `main`):
- `devops-common/ci-configuration/bo/agentos-api` ← nội dung `ci-factory-config-diffs/agentos-api.env.ci.add.yaml`
- `devops-common/ci-configuration/bo/agentos-worker` ← nội dung `ci-factory-config-diffs/agentos-worker.env.ci.add.yaml`

Cả hai chỉ một dòng: `AGENTOS_PLATFORM_ENVIRONMENT: 'ci'`. Redeploy api + worker bằng pipeline thường (gộp với D-4).

**Kiểm 3 tầng** (rules §5.10):
```bash
for s in api worker; do
  kubectl -n agentos get cm agentos-$s-config -o jsonpath='{.data.AGENTOS_PLATFORM_ENVIRONMENT}'; echo " <- cm $s"
  kubectl -n agentos get deploy agentos-$s -o json | grep -c '"AGENTOS_PLATFORM_ENVIRONMENT"' # 0 = không có env literal đè
  kubectl -n agentos exec deploy/agentos-$s -c python -- sh -c 'echo pod=$AGENTOS_PLATFORM_ENVIRONMENT'
done
```
**Kết quả đúng:** `ci` ở ConfigMap, `0` env literal, pod in `pod=ci`.

---

## D-3b. Tự nạp pack sau deploy (spec `pack-sync-after-deploy`)

**Làm:** thêm 2 dòng cuối của `ci-factory-config-diffs/agentos-api.env.ci.add.yaml` vào `env.ci` của **api** (chỉ api — luồng nạp chạy trong tiến trình api):
`AGENTOS_PACK_SYNC_MODE: 'auto'` và `AGENTOS_PACK_SYNC_MAINTAINER: '<chủ sở hữu dòng thư viện trên CI>'` (xem kiểm dưới). UAT giống CI; prod đặt `approve` (cài + chạy thử, dừng trước phát hành).

**Trước khi bật — chọn đúng MAINTAINER.** Chạy thử thư viện chỉ chấp nhận đúng người đang sở hữu dòng thư viện trong DB (`mark_tested`). Trên CI các dòng này đứng tên người đã chạy S-1a (`$M`). Kiểm:
```bash
kubectl -n agentos exec deploy/agentos-api -c python -- python -c "
import os,psycopg; c=psycopg.connect(os.environ['AGENTOS_DB_URL'])
[print(r) for r in c.execute(\"select owner_sub,count(*) from skills where visibility='ho' group by 1\")]"
```
Một tên duy nhất ⇒ đặt `AGENTOS_PACK_SYNC_MAINTAINER` bằng tên đó (vd `khoipd`). Muốn đứng tên tài khoản dịch vụ `svc.pack-sync` (OQ-1) thì phải chuyển quyền sở hữu các dòng đó một lần trước (B/DevOps quyết; chưa có lệnh sẵn). Đặt sai ⇒ thư viện đổi nội dung báo `failed` "owned by someone else", thư viện không đổi vẫn `synced`.

**Từ đó:** mỗi lần deploy api, pack nào đổi nội dung được nạp tự động theo `services/runtime/workforce_seed/packs/sync/manifest.json` (thư viện trước, nhân viên số sau). S-1a/S-1b dưới đây chỉ còn dùng khi cần ép nạp tay; lệnh tay ghi cùng dấu vân tay nên lần boot sau không nạp lại.

**Kiểm** (sau khi pod api Running vài phút — nạp chạy nền, mỗi pack vài chục giây):
```bash
kubectl -n agentos logs deploy/agentos-api -c python | grep -i "pack sync"
kubectl -n agentos exec deploy/agentos-api -c python -- python -c "
import os,psycopg; c=psycopg.connect(os.environ['AGENTOS_DB_URL'])
[print(r) for r in c.execute('select pack_id,status,left(coalesce(detail,\'\'),120) from pack_sync_state order by pack_id')]"
```
**Kết quả đúng:** mọi pack `synced`. Pack `failed` ⇒ cột thứ ba nêu lý do (vd định nghĩa đã phát hành bị sửa mà không tăng version) — sửa pack rồi deploy lại. Quy trình còn `tested` vì chủ sở hữu chưa gắn kết nối là bình thường (S-2).

**Pack đã gỡ (`retired` trong manifest).** Từ 2026-11-03 (spec `hr-bhxh-worker-consolidation`) pack viết tay `hr-bhxh-decrease` đã xoá; manifest ghi `"retired": {"hr-bhxh-decrease": {"worker_id": "wk_hr_bhxh_decrease", "successor": "hr-h6-social-insurance"}}`. Lần sync đầu sau deploy: `hr-h6-social-insurance` 1.1.0 nạp trước (worker `wk_hr_h6` "An Xử Lý BHXH", phòng Hành chính nhân sự `hr-operations` — cây tổ chức do api tự seed lúc boot, trước pack-sync; HR-12a `wf_hr_bhxh_decrease` / HR-12b `wf_hr_bhxh_decrease_maternity` chuyển sang worker này, id workflow + mẫu đã lưu giữ nguyên; `wf_hr_12`, 12a, 12b chỉ còn ở `long_chau`), rồi dòng `hr-bhxh-decrease` của `pack_sync_state` báo `synced` kèm chi tiết "lưu trữ N nhân viên số, M quy trình; chuyển K thành viên sang hr-h6-social-insurance". Kiểm thêm:
```bash
kubectl -n agentos exec deploy/agentos-api -c python -- python -c "
import os,psycopg; c=psycopg.connect(os.environ['AGENTOS_DB_URL'])
[print(r) for r in c.execute(\"select worker_id,tenant_id,status from workers where worker_id like 'wk_hr_h6%' or worker_id like 'wk_hr_bhxh_decrease%' order by 1\")]
[print(r) for r in c.execute(\"select id,worker_id,status from workflows where id like 'wf_hr_12%' or id like 'wf_hr_bhxh_decrease%' order by 1\")]"
```
Đúng: `wk_hr_h6.*` active (2 dòng), `wk_hr_bhxh_decrease.*` `archived`; `wf_hr_12.fptshop`, `wf_hr_bhxh_decrease.fptshop` `archived`; `wf_hr_bhxh_decrease*.long_chau` trỏ `wk_hr_h6.long_chau` (trạng thái ngày 2026-11-03; từ 2026-11-04 các id này, cùng `wf_hr_12.long_chau`, là `archived` — xem đoạn «Đổi id HR-12» ngay dưới). Sync lần hai không đổi gì. Một lịch chạy do người thêm tay vào quy trình đã lưu trữ không bị gỡ tự động (log WARNING nêu id) — gỡ bằng `DELETE /api/workflows/{id}/schedule`.

**Đổi id HR-12 (2026-11-04, spec `hr-bhxh-worker-consolidation` R-13, #1814).** `hr-h6-social-insurance` (vẫn 1.3.0, chữ ký RAI giữ nguyên) không cài `wf_hr_12` nữa, và bốn quy trình con đổi id: `wf_hr_bhxh_decrease` → `wf_hr_12a`, `wf_hr_bhxh_decrease_maternity` → `wf_hr_12b`, `wf_hr_bhxh_increase_new_contract` → `wf_hr_12c`, `wf_hr_bhxh_increase_maternity_return` → `wf_hr_12d` (chỉ `long_chau`). Lần sync đầu sau deploy lưu trữ (`archived`) `wf_hr_12.long_chau` và bốn id cũ (`pack_retire` R-8b), không xoá; lịch sử chạy nằm lại ở các dòng đó. **Việc tay sau deploy:** mẫu đã lưu (`bhxh_template`, `bhxh_mapping`) khoá theo id instance, nên HR (chủ quy trình) lưu lại một lần cho mỗi quy trình `wf_hr_12a`…`wf_hr_12d` trên trang cấu hình quy trình; chưa lưu thì lượt chạy dừng báo thiếu đầu vào. Kiểm bằng cùng truy vấn `workflows` ở trên: `wf_hr_12a.long_chau`…`wf_hr_12d.long_chau` active trỏ `wk_hr_h6.long_chau`; `wf_hr_12.long_chau`, `wf_hr_bhxh_*.long_chau` `archived`.

---

## D-4. Secret runtime client cho worker (DevOps + Keycloak admin)

Chi tiết: `ci-factory-config-diffs/agentos-worker.secret-keys.md`. Tóm tắt: thêm `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP` và `AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU` (client secret của `agentos-runtime-fptshop` / `agentos-runtime-long_chau` trên `ain-dev`) vào Secret `agentos-worker-secret` qua Vault. **Không** vào `env.ci`.

**Kiểm (chỉ tên khoá):**
```bash
kubectl -n agentos get secret agentos-worker-secret \
  -o go-template='{{range $k,$v := .data}}{{$k}}{{"\n"}}{{end}}' | grep KEYCLOAK_CLIENT_SECRET_
```
**Kết quả đúng:** 2 dòng `_FPTSHOP`, `_LONG_CHAU`. Kiểm hoạt động thật ở **T-2**.

---

## K-1. Keycloak `ain-dev` — client, role, user test (Keycloak admin tạo; dưới đây chỉ là TÊN)

**1. Client dịch vụ (code đọc ở `services/runtime/keycloak_client.py`: client_id = `agentos-runtime-<chuỗi>`):**

| Client | Kiểu | Bắt buộc trên token |
|---|---|---|
| `agentos-runtime-fptshop` | confidential, **service account ON**, client-credentials | `aud` chứa `agentos-api`; claim `chain` = `fptshop` |
| `agentos-runtime-long_chau` | như trên | `aud` chứa `agentos-api`; claim `chain` = `long_chau` |

Hai client + mapper (`agentos-api-audience`, `chain-claim`) do `infra/keycloak/provision_ain_realm.py` tạo/sửa. Chạy `--plan` trước, `--apply` khi plan đúng (runbook `identity-access-runbook.md` bước IA-1):
```bash
KC_URL=https://ci-keycloak.frt.vn python3 infra/keycloak/provision_ain_realm.py --plan --web-origin https://ci-agentos.frt.vn
```
Gateway nhận dạng danh tính dịch vụ bằng `jwt.azp` ∈ {`agentos-runtime-fptshop`, `agentos-runtime-long_chau`} — tên phải đúng từng ký tự (có dấu `_` trong `long_chau`).

**2. Role.** Trên `ain-dev`, role của AgentOS là **client role của client `agentos-api`** (không phải realm role) — `provision_ain_realm.py` tạo đủ bộ = `VALID_ROLES`. Pack dùng các role sau:

| Role (client role `agentos-api`) | Dùng ở đâu |
|---|---|
| `platform.admin` | duyệt bước `approver_role: platform.admin` (15 bước); duyệt publish định nghĩa thư viện (`skill.library.publish`, admin floor); `mcp.admin`, `mcp.credential.admin`; cài đặt định tuyến ý định (`admin_flags.manage`) |
| `workflow.publish` | publish workflow (`POST /workflows/{id}/publish`) |
| `finance.approver` | 13 bước duyệt AMS |
| `finance.operator`, `finance.tax_lead` | người yêu cầu AMS (`runs.trigger`) |
| `hr.approver` | 13 bước duyệt HR |
| `hr.lead` | 1 bước duyệt HR; chủ sở hữu H1/H4 |
| `hr.operator` | người yêu cầu HR |

Không có role riêng `skill.library.maintainer` / `mcp.credential.admin` / "intent admin" trong code hiện tại: cả ba là **permission** mà mặc định chỉ `platform.admin` có (`services/api/permissions.py`, `_skill_permissions.py`). Không cần tạo thêm role.

**3. User test** — user **cục bộ của realm** (có mật khẩu, KHÔNG qua IdP SSO) vì runner golden và smoke đăng nhập bằng mật khẩu (`POST /api/auth/login`). Mỗi user vào **đúng một** group `/chains/<chuỗi>`. Mật khẩu: Keycloak admin đặt, gửi bên AgentOS qua kênh secret (cùng một mật khẩu cho cả bộ là được, runner dùng một mật khẩu).

| Username | Group | Client role `agentos-api` | Vai trò trong test |
|---|---|---|---|
| `admin.platform` | `/chains/long_chau` | `platform.admin`, `workflow.publish` | duyệt bước admin, publish, admin MCP |
| `finance.lead` | `/chains/fptshop` | `finance.tax_lead`, `finance.operator` | requester AMS fptshop; **chủ sở hữu W3** (owner_sub trong pack) |
| `finance.approver` | `/chains/fptshop` | `finance.approver` | duyệt AMS fptshop |
| `lc.operator` | `/chains/long_chau` | `finance.operator`, `finance.tax_lead` | requester AMS long_chau |
| `lc.approver` | `/chains/long_chau` | `finance.approver` | duyệt AMS long_chau |
| `hr.operator` | `/chains/fptshop` | `hr.operator` | requester HR |
| `hr.approver` | `/chains/fptshop` | `hr.approver` | duyệt HR |
| `hr.lead` | `/chains/fptshop` | `hr.lead` | **chủ sở hữu H1/H4** |
| `khoipd` (tài khoản B) | `/chains/fptshop` | `platform.admin`, `workflow.publish` | **chủ sở hữu 11 pack còn lại** (W1, W2, W4–W7, H2, H5–H8) |

> Chủ sở hữu khớp theo `preferred_username` (`services/api/auth.py`). Nếu tài khoản B trên `ain-dev` có username khác `khoipd`, thì sau S-1 admin đổi chủ sở hữu các worker đó trên Portal (Nhân viên số → worker → Chủ sở hữu) trước S-2.

**Kiểm:** đăng nhập `https://ci-agentos.frt.vn` bằng từng user → `https://ci-agentos.frt.vn/bff/api/auth/me` có `roles` đúng bảng và `tenant_id` đúng chuỗi.

---

## D-5. `values-ci.yaml` của mcp-gateway (DevOps)

**Làm:**
1. Repo `devops-common/ci-configuration/bo/mcp-gateway`, file `values-ci.yaml`: **thay toàn bộ** bằng `ci-factory-config-diffs/mcp-gateway.values-ci.yaml` (thay đổi xem `mcp-gateway.values-ci.diff`). Helm thay nguyên list, nên `targets` và `rules` phải đủ.
2. Chạy Jenkins job `agentos-mcp-gateway` với `DRY_RUN=true` (stage Render chạy guard của chart), rồi `DRY_RUN=false`. Phải chạy **sau D-2** (target trỏ vào Service mock).

Nội dung thay đổi:
- **36 target** → mock trong cụm (`http://mcp-mock.agentos.svc.cluster.local:8000/<key>/mcp`, inside/ssc → Service riêng), `backendAuth.passthrough`.
- **Rule người dùng** dùng client role: `has(jwt.resource_access) && "agentos-api" in jwt.resource_access && "<role>" in jwt.resource_access["agentos-api"].roles` (rule cũ `realm_access` giữ nguyên, vô hại).
- **Rule danh tính dịch vụ**: `mcp.tool.target == "<target>" && jwt.azp in ["agentos-runtime-fptshop", "agentos-runtime-long_chau"]` cho 28 target chủ sở hữu + rule theo tool trên inside/ssc — y hệt kind. Không target nào ngoài danh sách cho phép.

Bên AgentOS đã render thử với chart trong repo (không chạm cluster): `helm template … -f values.yaml -f mcp-gateway.values-ci.yaml` → exit 0 (guard JWT strict / issuer / JWKS / audiences / rule / prefixMode qua).

**Kiểm:**
```bash
helm -n agentos history agentos-mcp-gateway | tail -3
kubectl -n agentos rollout status deploy/agentos-mcp-gateway --timeout=120s
kubectl -n agentos logs deploy/agentos-mcp-gateway --tail=100 | grep -iE 'error|invalid' || echo "log sạch"
# không token vẫn phải 401:
kubectl -n agentos run mcpgw-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  -s -o /dev/null -w '%{http_code}\n' -X POST http://agentos-mcp-gateway/mcp \
  -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```
**Kết quả đúng:** revision mới `deployed`, pod 1/1, log không lỗi cấu hình (CEL), smoke không token = `401`.

---

## Redeploy api + worker

Sau D-3 + D-4: redeploy api và worker bằng pipeline thường (cùng image D-1). Kiểm lại D-3 (3 tầng) và D-4 (tên khoá).

---

## A-1. RBAC cho vai trò HR (admin Portal, `/admin/rbac`)

Mặc định trong code (`services/api/permissions.py`): `runs.trigger` = `finance.tax_lead`, `finance.operator`, `platform.admin`; `approvals.decide` = `finance.approver`, `platform.admin`. **Không có vai trò HR nào** ⇒ HR không chạy được workflow và không duyệt được bước `hr.approver` (bên AgentOS chưa kiểm bảng RBAC trên DB CI — có thể đã có người mở).

**Làm** (đăng nhập `admin.platform` → Quản trị → Phân quyền):
- `runs.trigger` += `hr.operator`, `hr.lead`
- `approvals.decide` += `hr.approver`, `hr.lead`
- (nếu màn duyệt cần) `inbox.read` += `hr.approver`, `hr.lead`

**Kiểm:** đăng nhập `hr.operator` → nút chạy workflow HR không bị 403; `hr.approver` thấy và duyệt được việc chờ duyệt.

---

## S-1. Seed trên CI (bên AgentOS chạy, sau khi B cho phép)

**Chạy ở đâu:** trong pod api bằng `kubectl exec` — image api có sẵn `scripts/`, các pack (`services/runtime/workforce_seed/packs`), mã hợp đồng mock (`tools/mcp_mock`, fix F1) và model embedding đã ghim revision (ví dụ intent của pack được nhúng đúng model mà router dùng). Pod tự có `AGENTOS_DB_URL` (DB CI, user app) ⇒ **máy Mac không cầm credential DB**, và code seed đúng bằng code đang chạy.

```bash
export KUBECONFIG=/Users/koi/Documents/workspaces/agentos/.env.ci/kubeconfig
API="kubectl -n agentos exec deploy/agentos-api -c python --"
M=<maintainer-username>     # người duyệt thư viện, vd khoipd
mkdir -p tmp/ci-factory      # log local (tmp/ gitignored)
```

**S-1a. Thư viện — 39 pack, mỗi pack: cài (owner) → trial trên mock → publish (maintainer).** Thứ tự = thứ tự đã nạp trên kind (factory spec §Design "Thứ tự nạp thư viện lên CI"); các pack thư viện không tham chiếu lẫn nhau (`skill_ref` = 0 trong `library-*.json`), nhưng giữ thứ tự cho dễ đối chiếu log.
```bash
LIBS="data-warehouse fund-report jira-confluence atlassian-aegis mail promotion ptt-notify rsa rules ssc \
bravo iam table text workflow reconcile inside payroll report long-chill \
ar bapp cms doc-library dsms econtract eho epayment hr mrp omni outbound-fsell outside pim pos \
sharepoint survey-tool uservices \
fptshop-web facebook"
for l in $LIBS; do p=library-$l; echo "== $p"
  $API python scripts/seed_worker_pack.py --pack $p --owner-sub $M || break
  $API python -m services.runtime.skills.maintainer_cli trial --pack $p --maintainer-sub $M || break
  $API python scripts/seed_worker_pack.py --pack $p --maintainer-sub $M || break
done 2>&1 | tee tmp/ci-factory/seed-libs.log
```
Kiểm: không `INVALID PACK` / `REFUSED` / `ERROR` trong log; mỗi pack in JSON summary.
```bash
grep -cE 'INVALID PACK|REFUSED|ERROR' tmp/ci-factory/seed-libs.log   # đúng: 0
```

**S-1b. Pack worker — 14 pack** (không nạp `device-sample`: pack demo; `hr-leave-request` tự nạp vào `long_chau` qua pack-sync). Pilot trước (W1 là đích hand-off của W2–W7):
```bash
WORKERS="ams-w1-ticket-coordination ams-w3-finance-reconciliation ams-w6-access-config-admin \
ams-w7-data-export hr-h4-payroll-data-control hr-h6-social-insurance \
ams-w2-order-payment-investigation ams-w4-channel-integration-check ams-w5-customer-vaccination-data \
hr-h1-recruitment-data hr-h2-candidate-screening hr-h5-labor-contract-review \
hr-h7-employee-support hr-h8-hr-analytics"
for p in $WORKERS; do echo "== $p"; $API python scripts/seed_worker_pack.py --pack $p || break; done \
  2>&1 | tee tmp/ci-factory/seed-workers.log
grep -cE 'INVALID PACK|REFUSED|ERROR' tmp/ci-factory/seed-workers.log   # đúng: 0
```
Kết quả đúng: workflow dùng hệ thống chủ sở hữu ở trạng thái **`tested`** (cổng publish từ chối cho tới khi chủ sở hữu gắn credential — đúng thiết kế, xem S-2).

**S-1c. Registry endpoint `mcp_endpoints` cho môi trường `ci` → mock.** Importer cần module sheet ở `docs/` (không có trong image), nên chạy từ checkout repo trên Mac **đúng commit đã deploy**, DSN do loader cấp:
```bash
git -C /Users/koi/Documents/workspaces/agentos fetch origin ci
git -C /Users/koi/Documents/workspaces/agentos worktree add --detach tmp/wt-ci-seed <commit đã deploy>
cd /Users/koi/Documents/workspaces/agentos/tmp/wt-ci-seed
# 1) dựng workbook "Môi trường": 36 dòng (server_key, ci, URL mock, auth, header, ghi chú MOCK)
../../.venv/bin/python <scratchpad>/build_ci_mock_endpoints.py tmp/ci-factory/ci-mock-endpoints.xlsx
# 2) dry-run, 3) apply, 4) render để đối chiếu với values-ci.yaml của gateway
AGENTOS_DB_URL=<from loader> ../../.venv/bin/python scripts/import_mcp_endpoints.py tmp/ci-factory/ci-mock-endpoints.xlsx
AGENTOS_DB_URL=<from loader> ../../.venv/bin/python scripts/import_mcp_endpoints.py tmp/ci-factory/ci-mock-endpoints.xlsx --apply --actor <your-username>
AGENTOS_DB_URL=<from loader> AGENTOS_PLATFORM_ENVIRONMENT=ci ../../.venv/bin/python scripts/import_mcp_endpoints.py --render-gateway ci
```
Script dựng workbook (`<scratchpad>/build_ci_mock_endpoints.py`, chạy từ gốc checkout; đọc `targets` từ `mcp-gateway.values-ci.yaml` và sheet contract `docs/integrations/_tools/mcp_endpoint_sheet.py`):
```python
import sys
from pathlib import Path
import yaml
from openpyxl import Workbook
sys.path.insert(0, "docs/integrations/_tools")
import mcp_endpoint_sheet as sheet

out = Path(sys.argv[1]); out.parent.mkdir(parents=True, exist_ok=True)
values = yaml.safe_load(open("docs/devops-deployment/ci-factory-config-diffs/mcp-gateway.values-ci.yaml"))
wb = Workbook(); ws = wb.active; ws.title = sheet.SHEET_NAME
ws.append(list(sheet.COLUMNS))
for t in values["agentgateway-standalone"]["config"]["mcp"]["targets"]:
    key, host = t["name"], t["mcp"]["host"]
    base = host[: -len("/mcp")] if host.endswith("/mcp") else host
    auth = "sso_passthrough" if key in ("inside", "ssc") else "pat"
    headers = "X-Jira-Token, X-Confluence-Token" if key == "jira-confluence" else ""
    ws.append([key, "ci", base, auth, headers, "", "", "",
               "MOCK CI (infra/ci/mcp-mocks.yaml) — thay bằng URL thật khi có"])
wb.save(out)
```
Đã thử offline: 36 dòng, `normalize` + quét secret của importer: **0 dòng bị từ chối**. Dòng `inside`/`ssc` = `sso_passthrough`; `jira-confluence` = `pat` + `X-Jira-Token, X-Confluence-Token`; còn lại `pat`; cột ghi chú "MOCK CI … thay bằng URL thật khi có".
Kết quả đúng: dry-run liệt kê 36 dòng `create`, exit 0; apply exit 0; render: `unresolved: []`.
> Registry chưa được đọc lúc chạy workflow (debt P2 của slice ENV) — bước này để trang Kết nối hệ thống hết báo lỗi và để có bản ghi môi trường `ci` trước khi thay URL thật.

**S-1d. Ví dụ intent.** Publish qua "cửa" chuẩn tự sinh ví dụ intent, nên **không cần backfill** cho đợt này. Kiểm (dry-run, không ghi), sau S-2:
```bash
$API python -m services.runtime.intent.backfill --all-tenants --only-missing   # exit 0 = không workflow published nào thiếu ví dụ
```
Chỉ khi exit 1 và B cho phép mới thêm `--apply`.

---

## S-2. Gắn credential của chủ sở hữu (mock) và publish

Mỗi bước `skill_owner_secret` cần credential của chủ sở hữu worker, gắn theo từng tenant. Trên mock, giá trị PAT là chuỗi giả bất kỳ (mock `jira-confluence` chỉ kiểm có header `X-Jira-Token`). Từ commit `691dc5bb`, chủ sở hữu worker HO dùng chung gắn được credential ở **mọi** tenant (đóng OQ-E3-1).

| Pack | Worker | Chủ sở hữu | Tenant | Workflow (trạng thái trong pack) | Hệ thống cần credential của chủ |
|---|---|---|---|---|---|
| ams-w1 | `wk_ams_w1` | khoipd | fptshop, long_chau | 4 (tested 4 — pilot hold) | jira-confluence |
| ams-w3 | `wk_ams_w3` | finance.lead | long_chau | 5 (tested 5 — pilot hold) | bravo, fund-report, jira-confluence, mail, rsa-by-project |
| ams-w6 | `wk_ams_w6` | khoipd | fptshop, long_chau | 7 (published 7) | doc-library, dsms, epayment, iam, jira-confluence, mrp, outside, uservices |
| ams-w7 | `wk_ams_w7` | khoipd | fptshop, long_chau | 3 (published 2, tested 1) | data-warehouse, jira-confluence, mail |
| hr-h4 | `wk_hr_h4` | hr.lead | fptshop, long_chau | 1 (published 1) | payroll |
| hr-h6 | `wk_hr_h6` | khoipd | fptshop, long_chau | 5 ở long_chau (`wf_hr_08`, `wf_hr_12a`, `wf_hr_12b`, `wf_hr_12c`, `wf_hr_12d`; published 5), 1 ở fptshop (`wf_hr_08`) | inside, long-chill, ssc (`lc-inside-hr` của 12a/b/c/d dùng token của người chạy, không gắn credential chủ) |
| ams-w2 | `wk_ams_w2` | khoipd | fptshop, long_chau | 13 (published 13) | jira-confluence, outbound-fsell, promotion, ptt-notify, rsa-by-project, rsa-ecom, rsa-pharmacy |
| ams-w4 | `wk_ams_w4` | khoipd | fptshop, long_chau | 8 (published 2, tested 6) | cms, fptshop-web, omni, pos, promotion, rsa-by-project, rsa-ict (facebook: không gắn — vùng external) |
| ams-w5 | `wk_ams_w5` | khoipd | long_chau | 11 (published 11) | jira-confluence, ptt-notify, rsa-by-project, rsa-vaccine |
| hr-h1 | `wk_hr_h1` | hr.lead | fptshop, long_chau | 1 (tested 1) | inside, ssc |
| hr-h2 | `wk_hr_h2` | khoipd | fptshop, long_chau | 1 (tested 1) | — |
| hr-h5 | `wk_hr_h5` | khoipd | fptshop, long_chau | 1 (published 1) | econtract, inside, long-chill |
| hr-h7 | `wk_hr_h7` | khoipd | fptshop, long_chau | 2 (published 1, tested 1) | eho, inside, long-chill |
| hr-h8 | `wk_hr_h8` | khoipd | fptshop, long_chau | 2 (published 2) | inside, ssc |

**Làm:**
1. **Admin** (`admin.platform`), Portal → Quản trị → Kết nối hệ thống: với mỗi server ở cột cuối, đặt "Header nhận mã truy cập" = `X-<Server>-Token` (`jira-confluence`: `X-Jira-Token`, `X-Confluence-Token`) cho cả 2 tenant — pack không mang header (kind cũng làm bước này bằng admin PATCH `/admin/mcp/servers/{server_key}`). Rồi **Làm mới catalog**.
2. **Chủ sở hữu** (khoipd / finance.lead / hr.lead), Portal → Kết nối của tôi: mỗi (tenant, server) đăng ký một credential giả (nhãn `ci-mock`, hạn ≤ hạn tối đa), rồi "Gắn cho mọi lượt dùng server này trong worker". API tương đương (token của chính chủ sở hữu):
   - `POST /api/mcp/credentials` `{server_key, secret, expires_at, label, consent_text_version: "mcp-owner-consent-v1", tenant}`
   - `PUT /api/mcp/credentials/workers/<worker_id>.<tenant>/servers/<server_key>?tenant=<tenant>` `{credential_id}` → trả `bound` > 0 và trạng thái sẵn sàng của worker.
3. **Publish** (user có `workflow.publish`): mỗi workflow cần test đang `tested` → `POST /api/workflows/<wf_id>.<tenant>/publish` (hoặc nút Publish trên Portal). Cổng publish từ chối (409, nêu lý do) nếu còn thiếu credential. Tối thiểu cho smoke: `wf_hr_14.fptshop`, `wf_ams_inc_08_1.fptshop` và đích hand-off `wf_ams_w1_02.fptshop`.
3b. **Publish instance fptshop của worker HO dùng chung — chạy lại seed sau khi gắn credential** (AD-S5-3, OQ-E4-3). Hiện chưa có ai trong fptshop giữ `workflow.publish_wide`, và admin.platform (tenant nhà long_chau) không thấy workflow fptshop (404), nên bước 3 không publish được các instance `*.fptshop`. Sau khi chủ sở hữu đã gắn credential (bước 2) ở fptshop, chạy lại seed cho từng pack có instance fptshop — seed publish qua cổng credential, giữ trạng thái/owner đã có:
   ```bash
   for p in ams-w1-ticket-coordination ams-w2-order-payment-investigation ams-w4-channel-integration-check ams-w6-access-config-admin ams-w7-data-export hr-h1-recruitment-data hr-h2-candidate-screening hr-h4-payroll-data-control hr-h5-labor-contract-review hr-h6-social-insurance hr-h7-employee-support hr-h8-hr-analytics; do
     echo "== $p"; $API python scripts/seed_worker_pack.py --pack $p || break
   done
   ```
   Kết quả đúng: `published` liệt kê các `wf_*.fptshop` vừa đủ credential; workflow còn thiếu ghi lý do ở `unpublished` (không lỗi). Việc cho chủ sở hữu publish ở mọi tenant mình sở hữu (mở rộng X1) là nợ ghi ở `docs/techdebt/TECHDEBT.md` (TD-2057).
4. **Lịch quét ticket W1** (`wf_ams_w1_01.*`, `ticket_poll`): mock Jira chưa seed trả `AMS-101` cho mọi JQL ⇒ mỗi tenant sinh một run lạc. Nếu không test W1-01, **tạm dừng** poll sau khi publish (ghi chú: publish/boot reconcile hiện bật lại poll — debt P2 của E2E-3).

**Kiểm:** Portal → Nhân viên số → worker → "Sẵn sàng" xanh cho tenant đã gắn; workflow ở trạng thái `published`.

---

## T. Smoke sau deploy (bên AgentOS)

**T-1. Health**
```bash
curl -s -o /dev/null -w '%{http_code}\n' https://ci-agentos.frt.vn/api/healthz          # 200
kubectl -n agentos get pods | grep -vE 'Running|Completed|NAME'  || echo "mọi pod Running"
```

**T-2. Gateway `tools/list` bằng danh tính dịch vụ** — chạy trong pod worker (secret runtime nằm sẵn trong env pod; script KHÔNG in token, chỉ in số tool theo target):
```bash
kubectl -n agentos exec deploy/agentos-worker -c python -- python -c "
import json, collections, httpx
from services.runtime.keycloak_client import get_runtime_keycloak_client
for chain in ('fptshop', 'long_chau'):
    tok = get_runtime_keycloak_client(chain).get_token()
    r = httpx.post('http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp',
        headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/json, text/event-stream',
                 'Content-Type': 'application/json'},
        json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, timeout=20)
    body = r.text
    if body.startswith('event:') or 'data:' in body[:20]:
        body = next(l[5:] for l in body.splitlines() if l.startswith('data:'))
    tools = (json.loads(body).get('result') or {}).get('tools') or []
    by = collections.Counter(t['name'].split('_', 1)[0] for t in tools)
    print(chain, r.status_code, len(tools), dict(sorted(by.items())))
"
```
**Kết quả đúng:** mỗi chuỗi `200`, có tool của các target chủ sở hữu (jira-confluence, bravo, iam, rsa-by-project, …) và của inside/ssc chỉ các tool được liệt kê; **không** có tool của `ar`, `bapp`, `pim`, `sharepoint`, `survey-tool`, `tool-87333` (không có rule cho danh tính dịch vụ). `401` = sai issuer/aud/secret; `200` nhưng 0 tool = `azp` không khớp rule.
(Nếu gateway trả lỗi phiên cho `tools/list` thiếu `initialize`, gửi `initialize` trước — chế độ `stateless` trên kind không cần.)

**T-3. Admin thấy catalog** — `admin.platform`: Quản trị → Kết nối hệ thống → **Làm mới catalog** không lỗi, có tool của 36 server. Kiểm thêm rule client-role của người dùng: `admin.platform` thấy mọi tool; `finance.lead` thấy `inside.leave_balance` / `manager_of` / `new_hires`.

**T-4. Một workflow golden qua ingress `https://ci-agentos.frt.vn`.**

Ưu tiên **H8 `wf_hr_14`** (fptshop, mock `ssc`, 1 bước duyệt `hr.approver`, không hand-off) — cần A-1. Phương án 2: **W2 `wf_ams_inc_08_1`** (fptshop, mock `rsa-by-project`, không duyệt, hand-off sang `wf_ams_w1_02` ⇒ W1-02 phải published ở fptshop).

Runner golden (`services/runtime/ai/eval/workflow_golden_run.py`) điều khiển mock bằng `kubectl exec deploy/agentos-worker -c worker`; trên CI container worker tên **`python`** ⇒ runner **chưa chạy được trên CI** cho tới khi có cờ `--container` (IR cho code, xem Mục "Chưa kiểm / cần quyết"). Khi đã có:
```bash
export KUBECONFIG=/Users/koi/Documents/workspaces/agentos/.env.ci/kubeconfig
export KB_CHECK_PASSWORD=<from loader>        # mật khẩu bộ user test K-1
OUT=tmp/ci-factory/golden-$(date +%Y%m%d-%H%M%S)-wf_hr_14
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_run \
  --golden services/tests/fixtures/workflow_golden/wf_hr_14.jsonl --out $OUT \
  --base-url https://ci-agentos.frt.vn/api --tenant fptshop \
  --kube-context kubeconfig-context --namespace agentos --container python \
  --user-for requester=hr.operator --user-for approver=hr.approver
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_score \
  --golden services/tests/fixtures/workflow_golden/wf_hr_14.jsonl --run $OUT
# đối chứng: case hỏng phải FAIL
.venv/bin/python -m services.runtime.ai.eval.workflow_golden_run \
  --golden services/tests/fixtures/workflow_golden/wf_hr_14_broken.jsonl --out ${OUT}-broken … (cùng cờ)
```
W2: `--golden …/wf_ams_inc_08_1.jsonl --tenant fptshop --user-for requester=finance.lead --user-for approver=admin.platform`.
**Kết quả đúng:** `[score] PASS decision_strict=1.0 … PASSED` (exit 0); bản `_broken` `FAIL` (exit 1).

**Smoke tay (dùng được ngay, không cần runner):**
1. `kubectl -n agentos exec deploy/agentos-worker -c python -- python -c "import urllib.request as u; print(u.urlopen(u.Request('http://mcp-mock.agentos.svc.cluster.local:8000/ssc/__reset', method='POST'), timeout=5).status)"`
2. Đăng nhập Portal bằng `hr.operator` → chạy "WF-HR-14" (fptshop) với input mẫu ở dòng 1 của `wf_hr_14.jsonl` (`trigger.inputs`).
3. `hr.approver` duyệt bước chờ duyệt.
4. Run `succeeded`; `GET http://mcp-mock.agentos.svc.cluster.local:8000/ssc/__stats` (từ pod worker) có lời gọi `ssc.*` đúng số trong `expect` của case; log worker không `Traceback`; bước LLM (nếu có) ghi `ai_invocations` provider `openai_compat`.

---

## R. Rollback

| Thành phần | Cách quay lại |
|---|---|
| Gateway (D-5) | `helm -n agentos history agentos-mcp-gateway` → `helm -n agentos rollback agentos-mcp-gateway <REV trước>` (về `targets: []`); hoặc revert commit `values-ci.yaml` + chạy lại job |
| Mock (D-2) | `kubectl -n agentos delete deploy,svc -l app.kubernetes.io/name=mcp-mock` (không có dữ liệu bền: state chỉ trong bộ nhớ) |
| `env.ci` (D-3) | revert commit trong 2 repo config, redeploy api/worker. Thiếu khoá thì chỉ trang registry báo lỗi, workflow vẫn chạy |
| Secret (D-4) | bỏ 2 khoá khỏi Vault, redeploy worker ⇒ bước chủ sở hữu lỗi rõ ràng (`Không lấy được danh tính nền tảng…`), không gọi ra ngoài |
| App (D-1) | chạy lại Jenkins job api/worker/ui-v2/bff với image tag cũ (`ci-37642` / `ci-37648` …); migration idempotent, chỉ thêm bảng/cột |
| Seed (S-1/S-2) | không xoá cứng: tắt workflow (Portal → Workflow → Ngừng / deprecate), thu hồi credential (`POST /api/admin/mcp/credentials/{id}/revoke`), pause trigger. Định nghĩa thư viện: `maintainer_cli deprecate-version` |
| Khẩn cấp: mọi lời gọi MCP | `AGENTOS_MCP_TRANSPORT=legacy_http` trong `env.ci` api + worker, redeploy (bỏ qua gateway) |

---

## Chưa kiểm / cần quyết

| # | Nội dung | Ai |
|---|---|---|
| U-1 | **Cú pháp CEL client-role** (`jwt.resource_access["agentos-api"].roles` + `has(...)`) chưa chạy trên agentgateway v1.6.0 — kind dùng realm role. Chỉ render chart (guard) đã qua. Kiểm ở T-3; nếu gateway báo lỗi CEL thì bỏ phần `has(...)`. | AgentOS (T-3) |
| U-2 | Runner golden hard-code container `worker`; CI là `python` ⇒ cần thêm cờ `--container` (IR code, nhỏ). Trước khi có: smoke tay. | reviewer / B |
| U-3 | Client `agentos-runtime-*`, bộ role và user test có trên `ain-dev` chưa — chưa kiểm (không có quyền admin Keycloak). | Keycloak admin |
| U-4 | `POST /api/auth/login` (ROPC) trên CI: `env.ci` api không đặt `AGENTOS_KEYCLOAK_ROPC_CLIENT_ID` ⇒ dùng mặc định `agentos-web`; client này có trên `ain-dev` chưa — chưa kiểm. Runner golden + smoke API cần nó; Portal (BFF) không cần. | Keycloak admin |
| U-5 | Username của B trên `ain-dev` có phải `khoipd` (11 pack ghi owner `khoipd`)? Nếu không ⇒ đổi chủ sở hữu trên Portal sau S-1. | B |
| U-6 | Bảng RBAC trên DB CI có thể khác mặc định code (A-1) — chưa đọc. | admin |
| U-7 | Image `harbor.frt.vn/frt/agentos-mcp-mock` chưa tồn tại; job D-2 cần quyền push harbor + PyPI mirror khi build. | DevOps |
| U-8 | Lỗi đã biết, không chặn smoke: W1-02 hand-back thiếu `labels` (OQ-E3-4), W1→W7 `period` dạng chữ (OQ-E3-5), lịch INC-13.1 thiếu `mailbox`; độ chính xác định tuyến intent dưới ngưỡng (OQ-E3-3). | B / router owner |
| U-9 | `services/runtime/workforce_seed/packs` W1/W3 đang "pilot hold" (tested); publish chỉ khi B muốn test W1/W3. | B |
