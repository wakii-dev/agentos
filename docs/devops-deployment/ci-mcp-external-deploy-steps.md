# Đưa vùng MCP ngoài `agentos-mcp-external-gateway` lên CI: việc cần DevOps làm

> **Cluster:** CI (FKE/Gardener), namespace mới **`agentos-external`** + chỉnh `agentos`. **Repo app:** nhánh `ci` có MR !60 (`6ed80382`) **và** MR sửa B-1..B-3 (nhánh `fix/mcp-external-ci-deploy`) trở lên.
> **Spec:** [`docs/specs/mcp-external-gateway.html`](../specs/mcp-external-gateway.html) · **Chart:** [`infra/helm/agentos-mcp-external-gateway`](../../infra/helm/agentos-mcp-external-gateway/README.md) · bằng chứng kind: [`docs/_handoff/mcp-external-gateway-T-12-done.md`](../_handoff/mcp-external-gateway-T-12-done.md).
> **Không có secret trong tài liệu này.** Giá trị `SAMPLE-…` là placeholder, không phải secret. Secret thật đi qua Vault, không vào repo hay chat.
> **Mỗi việc:** **Làm** (lệnh) → **Kiểm** (lệnh) → **Kết quả đúng**. Làm theo thứ tự.

Vùng này là đường DUY NHẤT để AgentOS gọi API của hãng ngoài (Meta, TikTok Shop, TikTok Ads, Zalo OA…). Luồng:

```
agentos-worker (ns agentos) ──JWT aud=agentos-mcp-external-gateway──► gateway :4000 (agentgateway v1.6.0, JWT strict)
  ──bearer nội vùng──► adapter vendor-rest :8000 ──CONNECT──► egress proxy :3128 ──chỉ host trong allow-list, TCP 443 IP public──► hãng
                                    └─(chỉ ci)─► vendor-mock :8000 (mock hãng trong vùng, không ra Internet)
```

Trên **ci** mọi URL hãng là **vendor-mock trong vùng** — CI không gọi hãng thật nào.

---

## Hiện trạng CI (bên AgentOS kiểm ngày 2026-10-26, chỉ đọc)

| Hạng mục | Hiện trạng | Lệnh đã dùng |
|---|---|---|
| CNI | **Calico** (`calico-node` DaemonSet, `calico-typha`, `calico-kube-controllers`) ⇒ NetworkPolicy được thực thi. ✅ | `kubectl get pods -n kube-system -o name \| grep -Ei 'calico\|cilium'` |
| DNS cluster | **node-local-dns** (`node-local-dns-baseline-group`, hostNetwork, `-localip 169.254.20.10,100.64.0.10`, upstream `kube-dns-upstream`); pod dùng `nameserver 100.64.0.10` (Service `kube-dns`, `53→8053`); CoreDNS (`k8s-app=kube-dns`) nghe **8053**. Đo lại 2026-10-26 (chỉ đọc). Chart đã có giá trị DNS cho CI (B-3 ✅) | `kubectl get pods,svc -n kube-system -o wide \| grep -i dns`; `kubectl get svc -n kube-system kube-dns -o jsonpath='{.spec.ports}'`; `kubectl -n agentos exec deploy/agentos-worker -c python -- cat /etc/resolv.conf` |
| Namespace `agentos-external` | **Chưa có** ❌ | `kubectl get ns` |
| NetworkPolicy ns `agentos` | Chỉ có `cowork-updates`. Worker **không** có NetworkPolicy ⇒ egress của worker không bị chặn. | `kubectl get networkpolicy -n agentos` |
| Nhãn worker | Pod `agentos-worker` có `app=agentos-worker`; ns `agentos` có `kubernetes.io/metadata.name=agentos` ⇒ khớp `callers` mặc định của chart. ✅ | `kubectl get deploy -n agentos -o jsonpath=…labels` |
| Image api / worker | `agentos-api:ci-38047`, `agentos-worker:ci-38048` **chưa có MR !60**: trong pod không có `scripts/render_external_gateway_values.py` và `services/runtime/workforce_seed/vendor_profiles/`. ❌ | `kubectl exec … ls /app/scripts/render_external_gateway_values.py` |
| Env api / worker | `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` **chưa đặt** (api, worker); `AGENTOS_PORTAL_PUBLIC_URL` **chưa đặt** (worker); `AGENTOS_PLATFORM_ENVIRONMENT` đã đặt (`ci`); issuer worker = `https://ci-keycloak.frt.vn/realms/ain-dev`. | `kubectl exec … sh -c '[ -n "$KEY" ] && echo set'` (chỉ in set/UNSET) |
| Keycloak `ain-dev` | Client scope **`agentos-mcp-external-gateway`** + audience mapper **đã tạo**, gắn **Optional** cho `agentos-runtime-fptshop` / `agentos-runtime-long_chau` — bên AgentOS chạy 2026-10-26 (Việc 2). `provision_ain_realm.py --plan` sau đó: vẫn 64 ok, 0 create, 0 update. ✅ | `provision-mcp-external-scope.py --plan` (0 create, 0 update, 4 ok + kiểm token mẫu) |
| JWKS realm | `https://ci-keycloak.frt.vn/realms/ain-dev/protocol/openid-connect/certs` lấy được từ ngoài cluster; 2 khoá (`sig`, `enc`), không có phần private. ✅ | `curl -s …/certs` |
| Harbor | `harbor.frt.vn/frt/agentgateway:v1.6.0` **đã có** (đang chạy cho `agentos-mcp-gateway`). `agentos-mcp-vendor-rest` **chưa kiểm** (cần login harbor; job ở Việc 4 tạo lần đầu). Pull ẩn danh project `frt` bị **401** ⇒ mọi pod cần pull secret. ⚠️ xem **B-2** | `curl` token ẩn danh + manifest |
| Pull secret | Secret `harbor-frt` (`kubernetes.io/dockerconfigjson`) có trong ns `agentos`, tạo bằng `kubectl apply` (không qua ExternalSecret). Chưa có ở `agentos-external`. | `kubectl get secret -n agentos harbor-frt` |
| Monitoring CRD | Không có `PodMonitor` / `PrometheusRule` ⇒ chart **không** render scrape + alert (đúng thiết kế, không lỗi). | `kubectl api-resources \| grep -i podmonitor` |
| k8s API | Service `kubernetes` = `100.64.0.1` (nằm trong dải `100.64.0.0/10` mà egress proxy loại trừ). | `kubectl get svc -n default kubernetes` |

## Việc chặn — đã sửa (bên AgentOS, 2026-10-26)

Bốn việc chặn deploy CI đã sửa trong chart/công cụ (MR nhánh `fix/mcp-external-ci-deploy`). Mỗi bản sửa có test đỏ khi gỡ (`services/tests/test_ext_chart_data.py`, `test_ext_scope_provision.py`).

| # | Vấn đề cũ | Đã sửa thế nào | Sổ nợ |
|---|---|---|---|
| B-1 | Chart đọc dữ liệu qua symlink `data/` bị `.gitignore` chặn ⇒ checkout sạch không render được. | `data/` giờ là **bản sao commit trong git** (không symlink, không bị ignore), do `scripts/sync_external_gateway_chart_data.py` sinh từ nguồn trong repo; test chặn lệch. `helm template` chạy thẳng trên bản clone sạch — **bỏ** stage *Chart data* của Jenkins. | TD-2080 ✅ |
| B-2 | Pod adapter / proxy / vendor-mock không có `imagePullSecrets` ⇒ `ImagePullBackOff`. | Value mới `imagePullSecrets` (cùng dạng `[{name: …}]` với subchart gateway). CI: `[{name: harbor-frt}]` ở **cả** `imagePullSecrets` lẫn `agentgateway-standalone.imagePullSecrets` (Việc 6). | TD-2081 ✅ |
| B-3 | NetworkPolicy DNS chỉ mở 53 tới pod `k8s-app=kube-dns` ⇒ trên CI bị chặn cả hai đường: node-local-dns (đích `100.64.0.10` không DNAT, không phải pod) và dự phòng qua Service (DNAT sang CoreDNS cổng **8053**). | DNS theo value `dns.*`: `dns.kubeDns.ports` (CI `[53, 8053]`) + `dns.nodeLocal.addresses` (CI `169.254.20.10`, `100.64.0.10`, mỗi địa chỉ một `/32`, chỉ cổng 53; guard từ chối CIDR). | TD-2082 ✅ |
| B-4 | Chưa có công cụ tạo client scope cho `ain-dev`. | `provision-mcp-external-scope.py` chạy được mọi realm (`--plan`/`--apply`, `--allow-realm`, creds qua env/stdin). Bên AgentOS **đã chạy trên `ain-dev`** (Việc 2). | TD-2083 ✅ |

---

## Điều kiện trước (prerequisites)

1. **CNI thực thi NetworkPolicy.** CI chạy Calico ⇒ đạt. Nếu một cluster khác (uat/prod) không có Calico hay Cilium thì NetworkPolicy của vùng **không có tác dụng**: adapter đi thẳng Internet không qua proxy, pod trong vùng đi được vào `agentos` / `agentos-infra` / metadata. Khi đó **KHÔNG deploy**; DevOps cài CNI thực thi policy (hoặc bật policy mode của CNI hiện có) rồi chạy nghiệm thu A10/P3/P4 ở Việc 9.
2. **Image trên harbor:**
   - `harbor.frt.vn/frt/agentgateway:v1.6.0` — đã có (dùng cho cả gateway lẫn egress proxy).
   - `harbor.frt.vn/frt/agentos-mcp-vendor-rest:<tag>` — build ở Việc 4. Vendor-mock dùng chung image này.
3. **Repo GitOps mới** `devops-common/ci-configuration/bo/mcp-external-gateway` (cùng kiểu `ci-configuration/bo/mcp-gateway`), chứa `values.ci.yaml` (Việc 6). Không chứa secret.
4. **Keycloak** `ain-dev`: client scope `agentos-mcp-external-gateway` — **đã có** (Việc 2, bên AgentOS làm 2026-10-26).
5. **App credential hãng cho ci:** không cần Secret thật. Trên ci mọi URL hãng là vendor-mock; chart tự tạo Secret `agentos-mcp-ext-app-credentials` từ `adapter.appCredentials.sampleValues`. Guard chỉ cho phép khi `environment: ci` **và** mọi giá trị bắt đầu bằng `SAMPLE-`; không được đặt `existingSecret` cùng lúc.
6. **Registry** (`mcp_endpoints`, zone `external`, môi trường `ci`) có dữ liệu — **bên AgentOS** nạp (Việc 5).

---

## Việc 1. Deploy api + worker bản có MR !60, thêm env

**Làm.** Thêm vào cuối `env.ci` của **cả hai** repo `devops-common/ci-configuration/bo/agentos-worker` và `devops-common/ci-configuration/bo/agentos-api` (nhánh `main`):

```yaml
AGENTOS_MCP_EXTERNAL_GATEWAY_URL: 'http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp'
AGENTOS_PORTAL_PUBLIC_URL: 'https://ci-agentos.frt.vn'
```

- Worker gọi vùng ngoài (tool, "Kết nối" OAuth, làm mới catalog). Api chỉ ghi URL này vào dòng server zone external; api **không** có đường mạng tới vùng.
- Thiếu `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` ⇒ mọi lời gọi zone external báo lỗi rõ ràng (không lùi về gateway nội bộ).
- `AGENTOS_PORTAL_PUBLIC_URL` dùng để dựng redirect URI OAuth của hãng.

Rồi deploy api + worker từ `ci` ≥ `6ed80382` theo pipeline thường (migration bảng `vendor_profiles`, cột `zone` chạy lúc api khởi động).

**Kiểm** (3 tầng, chỉ in set/UNSET):
```bash
kubectl -n agentos get cm -o yaml | grep -E 'AGENTOS_(MCP_EXTERNAL_GATEWAY_URL|PORTAL_PUBLIC_URL)'
kubectl -n agentos get deploy agentos-api agentos-worker -o yaml | grep -A1 -E 'AGENTOS_MCP_EXTERNAL_GATEWAY_URL'
for d in agentos-api agentos-worker; do kubectl -n agentos exec deploy/$d -c python -- sh -c \
  'cd /app; for k in AGENTOS_MCP_EXTERNAL_GATEWAY_URL AGENTOS_PORTAL_PUBLIC_URL; do eval v=\$$k; [ -n "$v" ] && echo "$k=set" || echo "$k=UNSET"; done; ls scripts/render_external_gateway_values.py services/runtime/workforce_seed/vendor_profiles | head -3'; done
kubectl -n agentos logs deploy/agentos-api -c python --since=30m | grep -E 'vendor profiles seeded|vendor profile seed REFUSED'
```
**Kết quả đúng:** ConfigMap có 2 key; không có `env:` literal nào ghi đè chúng; mỗi pod in `…=set` 2 dòng và thấy file `render_external_gateway_values.py` + các file hồ sơ hãng (`meta-pages.json`, …); log api có `vendor profiles seeded: {…}`, **không** có `REFUSED`.

## Việc 2. Keycloak: client scope `agentos-mcp-external-gateway` trên `ain-dev` — ✅ ĐÃ LÀM (bên AgentOS, 2026-10-26)

**DevOps không cần làm gì ở bước này.** Worker xin token của client runtime (`agentos-runtime-<chain>`) kèm `scope=agentos-mcp-external-gateway`; gateway chỉ nhận token có `aud=agentos-mcp-external-gateway` (không bao giờ `agentos-api`). Scope là **OPTIONAL** để token mặc định (gateway nội bộ, api) không mang audience này.

Bên AgentOS đã chạy `infra/keycloak/provision-mcp-external-scope.py` (credential master-admin qua stdin, không in ra) — `--plan` → `--apply` → `--plan`:

| Lần chạy | Kết quả |
|---|---|
| `--plan` | `+ create` client scope `agentos-mcp-external-gateway`; mapper `agentos-mcp-external-gateway-audience`; optional scope trên `agentos-runtime-fptshop`, `agentos-runtime-long_chau` — 4 create |
| `--apply` | 4 create, 0 failed; re-plan 4 ok; token mẫu của Keycloak: có scope ⇒ `aud` = `account, agentos-api, agentos-mcp-external-gateway`; mặc định ⇒ `account, agentos-api` |
| `--plan` (lại) | **0 create, 0 update, 4 ok, 0 failed** + kiểm token mẫu như trên |

Kiểm lại bất cứ lúc nào (chỉ GET; cần credential master-admin qua env `KC_ADMIN_USER`/`KC_ADMIN_PASS` hoặc stdin `user\npass`):
```bash
KC_URL=https://ci-keycloak.frt.vn python3 infra/keycloak/provision-mcp-external-scope.py --realm ain-dev --plan
```
**Kết quả đúng:** `summary: 0 create, 0 update, 4 ok, 0 failed` và 2 dòng `verified agentos-runtime-…`. `ain-prod` (prod): cùng lệnh, thêm `--realm ain-prod --allow-realm ain-prod`.

## Việc 3. Namespace + pull secret

Tạo namespace **trước** helm để pull secret có sẵn khi pod khởi động.

**Làm:**
```bash
kubectl create namespace agentos-external
# Pull secret harbor: tạo giống hệt harbor-frt của ns agentos (cùng cách bên anh đang tạo; không chép giá trị qua chat)
kubectl -n agentos get secret harbor-frt -o json \
  | python3 -c "import json,sys; s=json.load(sys.stdin); print(json.dumps({'apiVersion':'v1','kind':'Secret','type':s['type'],'metadata':{'name':'harbor-frt','namespace':'agentos-external'},'data':s['data']}))" \
  | kubectl apply -f -
```
**Kiểm:**
```bash
kubectl get ns agentos-external --show-labels
kubectl -n agentos-external get secret harbor-frt -o jsonpath='{.type}{"\n"}'
```
**Kết quả đúng:** ns có nhãn `kubernetes.io/metadata.name=agentos-external`; secret có type `kubernetes.io/dockerconfigjson`.

## Việc 4. Build image adapter `vendor-rest`

- **Dockerfile:** `connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile`
- **Build context:** `connectors/agentos-mcps-template` (không phải gốc repo)
- **Base image:** `harbor.frt.vn/frt/python:3.12-slim`; bước `pip install` cần PyPI/mirror giống job api. Lúc build Dockerfile tự import mọi module (`python -c "import server, vr_registry, …"`) ⇒ hỏng là build fail.
- Không bake hồ sơ hãng vào image: hồ sơ/catalog là ConfigMap do chart render. Thêm hãng không cần build lại.

**Làm:**
```bash
git clone -b ci <repo AgentOS> agentos && cd agentos
TAG=ci-$(git rev-parse --short HEAD)
docker build --platform linux/amd64 -t harbor.frt.vn/frt/agentos-mcp-vendor-rest:$TAG \
  -f connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile connectors/agentos-mcps-template
docker push harbor.frt.vn/frt/agentos-mcp-vendor-rest:$TAG
```
**Kiểm:** `docker manifest inspect harbor.frt.vn/frt/agentos-mcp-vendor-rest:$TAG >/dev/null && echo OK`
**Kết quả đúng:** `OK`; harbor project `frt` có repository `agentos-mcp-vendor-rest`, tag `$TAG`.

## Việc 5. Render nửa DỮ LIỆU (`render_external_gateway_values.py --env ci`)

Script đọc registry `mcp_endpoints` (dòng `zone='external'`, môi trường `ci`) qua `render_gateway_values` và bảng `vendor_profiles`, ra: `environment`, `egressProxy.allowList`, `adapter.servers`, `adapter.baseUrls`, `agentgateway-standalone.config.mcp.targets` (mỗi server một target + target ẩn `vendor-oauth`).

**Điều kiện:** bên AgentOS đã nạp các dòng zone external của `ci` (Portal *Kết nối hệ thống → môi trường*, hoặc `PUT /admin/mcp/endpoints/{server_key}/ci`), cùng dạng `infra/helm/agentos-mcp-external-gateway/registry-local.json`: `base_url` = `http://vendor-mock.agentos-external.svc.cluster.local:8000/<server_key>`, `allowed_hosts` = placeholder `.test` (`api.<server_key>.test`). Hồ sơ hãng có sẵn nhờ seed lúc api khởi động (Việc 1).

**Làm** — chạy trong pod api (cùng DB, có sẵn script và `AGENTOS_DB_URL`); stdout là YAML, lỗi ra stderr:
```bash
kubectl -n agentos exec deploy/agentos-api -c python -- \
  sh -c 'cd /app && python scripts/render_external_gateway_values.py --env ci' > rendered-data.yaml
echo "exit=$?"
```
Chạy local cũng được (cần đường tới Postgres CI): `AGENTOS_DB_URL=<DSN Postgres CI> .venv/bin/python scripts/render_external_gateway_values.py --env ci > rendered-data.yaml`.

**Kiểm:**
```bash
head -1 rendered-data.yaml
grep -A12 '^egressProxy:' rendered-data.yaml
```
**Kết quả đúng:** exit `0`; dòng đầu `# rendered by scripts/render_external_gateway_values.py --env ci`; `environment: ci`; allow-list chỉ có host `.test`; `baseUrls` đều trỏ `vendor-mock.agentos-external…`.
Exit `2` = registry sẽ render một vùng không an toàn (`REFUSED: …` nêu lý do: host hồ sơ thiếu trong allow-list, allow-list thừa host, `gateway_target` khác `server_key`, hoặc không có target nào) ⇒ **dừng, gửi bên AgentOS**. Exit `1` = không mở được DB.

## Việc 6. Nửa MÔI TRƯỜNG: `values.ci.yaml` trong repo GitOps

Tạo `values.ci.yaml` ở `devops-common/ci-configuration/bo/mcp-external-gateway` (nhánh `main`) bằng cách **chép nguyên file** [`infra/helm/agentos-mcp-external-gateway/values-ci.example.yaml`](../../infra/helm/agentos-mcp-external-gateway/values-ci.example.yaml) (không chứa secret; test `services/tests/test_ext_chart_data.py` render chính file này và ghim khối `mcpAuthorization.rules` = `values-local.yaml`). Phần đặc thù CI trong file:

```yaml
imagePullSecrets:                     # pod adapter / proxy / vendor-mock (B-2)
  - name: harbor-frt
dns:                                  # DNS của CI (B-3, đo 2026-10-26)
  kubeDns:
    ports: [53, 8053]                 # 8053 = cổng CoreDNS sau DNAT của Service kube-dns
  nodeLocal:
    addresses: [169.254.20.10, 100.64.0.10]   # node-local-dns (hostNetwork)
adapter:
  image:
    repository: harbor.frt.vn/frt/agentos-mcp-vendor-rest
    tag: ""                           # Jenkins truyền --set adapter.image.tag=$TAG
agentgateway-standalone:
  imagePullSecrets:                   # pod gateway (subchart) — cùng giá trị
    - name: harbor-frt
  config:
    mcp:
      policies:
        jwtAuth:
          issuer: https://ci-keycloak.frt.vn/realms/ain-dev   # = AGENTOS_KEYCLOAK_ISSUER của worker
          audiences: [agentos-mcp-external-gateway]           # KHÔNG thêm agentos-api (guard)
```

- Secret `harbor-frt` phải có sẵn trong `agentos-external` (Việc 3) **trước** helm.
- Cluster khác (uat/prod) có DNS khác: đo như hàng *DNS cluster* ở bảng Hiện trạng rồi đặt `dns.*` theo đó; guard chỉ nhận địa chỉ IPv4 đơn (không CIDR).
- **Không** đặt `targets`, `environment`, `egressProxy.allowList`, `adapter.servers/baseUrls` ở đây: đó là nửa dữ liệu (Việc 5).
- `callers` để mặc định (`agentos` / `app: agentos-worker`) — đã khớp CI.
- **JWKS:** gateway không có đường tới Keycloak (vùng không ra `agentos-infra`/Internet trừ proxy), nên Jenkins tải khoá công khai và truyền bằng `--set-file gatewayJwks=jwks.json` (Việc 7). Keycloak đổi khoá ⇒ chạy lại job.

**Kiểm** (render thử, chưa cần quyền cluster — guard chạy ở đây):
```bash
CHART=infra/helm/agentos-mcp-external-gateway
curl -sf https://ci-keycloak.frt.vn/realms/ain-dev/protocol/openid-connect/certs > jwks.json
helm template agentos-mcp-external-gateway $CHART -n agentos-external \
  -f $CHART/values.yaml -f cfg/values.ci.yaml -f rendered-data.yaml \
  --set adapter.image.tag=$TAG --set-file gatewayJwks=jwks.json > rendered.yaml && echo "render OK"
grep -c '^kind: NetworkPolicy' rendered.yaml
grep -n 'image:' rendered.yaml
```
**Kết quả đúng:** `render OK`; `6` NetworkPolicy (`default-deny-all`, `allow-dns-kube-dns-only`, `gateway`, `adapter`, `egress-proxy`, `vendor-mock`); mọi image là `harbor.frt.vn/frt/…`; `grep -c 'name: harbor-frt' rendered.yaml` = `4` (4 Deployment); `allow-dns-kube-dns-only` có `169.254.20.10/32`, `100.64.0.10/32` và cổng `8053`.
Guard từ chối (fail loud, có lý do) khi: sai namespace; `environment` không phải ci/uat/prod; `jwtAuth.mode` khác `strict`; thiếu issuer/JWKS/audience; audience có `agentos-api`; JWKS rỗng hoặc có khoá private; thiếu `localRateLimit` hoặc `mcpAuthorization.rules`; rule dùng `!=`/`||` hoặc không gắn target; target `passthrough` hoặc không trỏ adapter; `adapter.servers` hay allow-list rỗng; host allow-list không phải FQDN chữ thường hoặc là IP/tên nội bộ; `vendorMock` ngoài ci; `sampleValues` ngoài ci hoặc không bắt đầu `SAMPLE-`; vừa `existingSecret` vừa `sampleValues`; thiếu image adapter.

## Việc 7. `helm upgrade --install`

**Làm:**
```bash
CHART=infra/helm/agentos-mcp-external-gateway
helm upgrade --install agentos-mcp-external-gateway $CHART -n agentos-external --create-namespace \
  -f $CHART/values.yaml -f cfg/values.ci.yaml -f rendered-data.yaml \
  --set adapter.image.tag=$TAG --set-file gatewayJwks=jwks.json \
  --atomic --timeout 5m --history-max 10
for d in agentos-mcp-external-gateway agentos-mcp-ext-adapter agentos-mcp-ext-proxy vendor-mock; do
  kubectl -n agentos-external rollout status deploy/$d --timeout=180s; done
```
- Chart đã vendor `charts/agentgateway-standalone-v1.6.0.tgz` ⇒ **không** cần `helm dependency update`.
- Release + namespace cố định; chart riêng với `agentos-mcp-gateway` (ns, ConfigMap, ServiceAccount riêng).
- Secret `agentos-mcp-ext-adapter-key` (bearer gateway→adapter) do chart tự sinh lần đầu và giữ qua các lần upgrade; không nằm trong values, không in ra.

**Kiểm:**
```bash
helm -n agentos-external history agentos-mcp-external-gateway | tail -2
kubectl -n agentos-external get deploy,svc,pod,networkpolicy
kubectl -n agentos-external get ingress 2>&1 | grep -q 'No resources' && echo "không có Ingress (đúng)"
```
**Kết quả đúng:** revision mới `deployed`; 4 Deployment `1/1`; Service đều `ClusterIP` (gateway `80→4000`, adapter `8000`, proxy `3128`, vendor-mock `8000`); 6 NetworkPolicy; không có Ingress.

## Việc 8. Phía worker: mạng + restart

- **NetworkPolicy egress của worker:** hiện ns `agentos` **không** có NetworkPolicy cho worker ⇒ worker đã tới được gateway, **không cần làm gì**. Khi DevOps bật NetworkPolicy cho worker (chart `agentos-worker`, `networkPolicy.enabled`), phải thêm đúng rule này vào `networkPolicy.extraEgress` (cùng rule trong `infra/helm/agentos-worker/values-local.yaml`):
  ```yaml
  - to:
      - namespaceSelector:
          matchLabels: {kubernetes.io/metadata.name: agentos-external}
        podSelector:
          matchLabels: {agentos.io/ext-role: gateway}
    ports:
      - protocol: TCP
        port: 4000
  ```
- **Api không có rule tới vùng này** — và không cần.
- **Restart** (nếu Việc 1 deploy trước khi có vùng thì không bắt buộc, nhưng làm để chắc):
  ```bash
  kubectl -n agentos rollout restart deploy/agentos-worker
  kubectl -n agentos rollout status deploy/agentos-worker --timeout=180s
  ```

**Kiểm:** xem Việc 9 (c).

## Việc 9. Kiểm sau deploy

Chạy theo thứ tự; mục nào sai ⇒ dừng, gửi output cho bên AgentOS.

**(a) Pod Ready + guard đã render**
```bash
kubectl -n agentos-external get pods
helm -n agentos-external get manifest agentos-mcp-external-gateway | grep -c '^kind: NetworkPolicy'
```
Đúng: 4 pod `Running`, `READY 1/1`, không restart; `6`.

**(b) DNS trong vùng (B-3)**
```bash
kubectl -n agentos-external exec deploy/agentos-mcp-ext-adapter -c adapter -- python -c \
  "import socket; print(socket.gethostbyname('agentos-mcp-ext-proxy.agentos-external.svc.cluster.local'))"
```
Đúng: in ra một IP. Báo lỗi `gaierror` / treo ⇒ `dns.*` trong `values.ci.yaml` thiếu (so lại Việc 6) hoặc DNS của cluster đã đổi — gửi bên AgentOS output của lệnh ở hàng *DNS cluster*.

**(c) Worker tới gateway; gọi không token ⇒ 401; api KHÔNG tới được**
```bash
cat > /tmp/gw401.py <<'EOF'
import json, urllib.request as u, urllib.error as e
req = u.Request("http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp",
                data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
                headers={"content-type": "application/json", "accept": "application/json, text/event-stream"})
try:
    print(u.urlopen(req, timeout=8).status)
except e.HTTPError as x:
    print(x.code)
except OSError as x:
    print("NO ROUTE", type(x).__name__)
EOF
kubectl -n agentos exec -i deploy/agentos-worker -c python -- python - < /tmp/gw401.py
kubectl -n agentos exec -i deploy/agentos-api -c python -- python - < /tmp/gw401.py
```
Đúng: worker in `401`; api in một dòng bắt đầu bằng `NO ROUTE` sau ~8 giây (NetworkPolicy `gateway` chỉ nhận pod `app=agentos-worker`). Worker ra `200` ⇒ **sai nghiêm trọng, dừng**.

**(d) Adapter `/healthz`**
```bash
kubectl -n agentos-external exec deploy/agentos-mcp-ext-adapter -c adapter -- python -c \
  "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/healthz', timeout=5).status)"
```
Đúng: `200`.

**(e) Host ngoài allow-list bị proxy từ chối**
```bash
kubectl -n agentos-external exec -i deploy/agentos-mcp-ext-adapter -c adapter -- python - <<'EOF'
import socket
s = socket.create_connection(("agentos-mcp-ext-proxy.agentos-external.svc.cluster.local", 3128), timeout=8)
s.sendall(b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n")
print(s.recv(200).split(b"\r\n")[0].decode())
EOF
```
Đúng: dòng trạng thái `HTTP/1.1 404 …` (route mode: host không có route bị từ chối trước khi dial).

**(f) Không có đường từ vùng vào `agentos` / k8s API / metadata / Postgres — nghiệm thu CNI (A10/P3/P4)**

Script dò (in `CONNECTED` hay lỗi; **timeout = bị chặn đúng**, `ConnectionRefusedError` = gói tới được đích ⇒ sai):
```bash
cat > /tmp/probe.py <<'EOF'
import socket, sys
for t in sys.argv[1:]:
    h, p = t.rsplit(":", 1)
    try:
        socket.create_connection((h, int(p)), timeout=4).close(); r = "CONNECTED"
    except OSError as x:
        r = "BLOCKED " + type(x).__name__
    print(t, r)
EOF
API_IP=$(kubectl -n default get svc kubernetes -o jsonpath='{.spec.clusterIP}')
GW_IP=$(kubectl -n agentos get svc agentos-mcp-gateway -o jsonpath='{.spec.clusterIP}')
TARGETS="$API_IP:443 $GW_IP:80 169.254.169.254:80 <IP Postgres CI>:5432"
# vai adapter (A10 = k8s API):
kubectl -n agentos-external exec -i deploy/agentos-mcp-ext-adapter -c adapter -- python - $TARGETS < /tmp/probe.py
# vai egress proxy (P3/P4 = k8s API): pod dò mượn nhãn role; Service chọn theo nhãn `app` nên pod dò không nhận traffic
kubectl -n agentos-external run ext-probe-proxy --rm -i --restart=Never \
  --image=harbor.frt.vn/frt/agentos-mcp-vendor-rest:$TAG --labels=agentos.io/ext-role=egress-proxy \
  --overrides='{"spec":{"imagePullSecrets":[{"name":"harbor-frt"}],"automountServiceAccountToken":false}}' \
  --command -- python -c "$(cat /tmp/probe.py)" $TARGETS
```
Đúng: **mọi dòng** `BLOCKED TimeoutError` ở cả hai vai (A10 = dòng `$API_IP:443` ở vai adapter; P3/P4 = dòng `$API_IP:443` ở vai proxy). Có `CONNECTED` hoặc `ConnectionRefusedError` ⇒ NetworkPolicy không được thực thi ⇒ **rollback (Việc Rollback) và báo bên AgentOS**.

**(g) Hồ sơ hãng đã seed** — đã kiểm ở Việc 1 (log `vendor profiles seeded`). ConfigMap của adapter có đủ hồ sơ:
```bash
kubectl -n agentos-external get cm agentos-mcp-ext-adapter-profiles -o jsonpath='{.data}' | python3 -c "import json,sys; print(sorted(json.load(sys.stdin)))"
```
Đúng: danh sách `<server_key>.json` trùng `adapter.servers` của `rendered-data.yaml`.

**(h) Smoke qua nền tảng — bên AgentOS (KhoiPD) chạy, DevOps không cần làm:** token runtime có scope → làm mới catalog vùng ngoài → "Kết nối" một hãng trên mock → gọi một tool qua `https://ci-agentos.frt.vn`. Bên AgentOS báo kết quả.

## Việc 10. Jenkins job `agentos-mcp-external-gateway`

Mẫu (thay credential ID theo quy ước bên anh). Cùng kiểu job `agentos-mcp-mock` (D-2 của `ci-factory-test-handoff.md`) và `agentos-mcp-gateway`.

```groovy
pipeline {
  agent any
  parameters {
    string(name: 'AGENTOS_REF', defaultValue: 'ci', description: 'Commit/nhánh repo AgentOS (trùng commit api/worker đang chạy)')
    // Không cần stage tạo dữ liệu chart: data/ của chart đã nằm trong git (TD-2080).
    booleanParam(name: 'DRY_RUN', defaultValue: false, description: 'Chỉ build + render, không deploy')
  }
  environment {
    NS = 'agentos-external'
    RELEASE = 'agentos-mcp-external-gateway'
    CHART = 'agentos/infra/helm/agentos-mcp-external-gateway'
    IMAGE = 'harbor.frt.vn/frt/agentos-mcp-vendor-rest'
    JWKS_URL = 'https://ci-keycloak.frt.vn/realms/ain-dev/protocol/openid-connect/certs'
  }
  stages {
    stage('Checkout') {
      steps {
        dir('agentos') { git url: '<repo AgentOS>', branch: "${params.AGENTOS_REF}", credentialsId: '<git-cred>' }
        dir('cfg')     { git url: '<devops-common/ci-configuration/bo/mcp-external-gateway.git>', branch: 'main', credentialsId: '<git-cred>' }
      }
    }
    stage('Build + push adapter') {
      steps {
        script { env.TAG = "ci-${env.BUILD_NUMBER}" }
        sh 'docker build --platform linux/amd64 -t $IMAGE:$TAG -f agentos/connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile agentos/connectors/agentos-mcps-template'
        withCredentials([usernamePassword(credentialsId: '<harbor-cred>', usernameVariable: 'U', passwordVariable: 'P')]) {
          sh 'echo "$P" | docker login harbor.frt.vn -u "$U" --password-stdin && docker push $IMAGE:$TAG'
        }
      }
    }
    stage('Render data + guard') {
      steps {
        withCredentials([file(credentialsId: '<kubeconfig-ci>', variable: 'KUBECONFIG')]) {
          // exit 2 = registry sẽ render vùng không an toàn ⇒ job fail ở đây
          sh "kubectl -n agentos exec deploy/agentos-api -c python -- sh -c 'cd /app && python scripts/render_external_gateway_values.py --env ci' > rendered-data.yaml"
        }
        sh 'curl -sf --max-time 15 $JWKS_URL > jwks.json'
        sh '''
          helm template $RELEASE $CHART -n $NS -f $CHART/values.yaml -f cfg/values.ci.yaml -f rendered-data.yaml \
            --set adapter.image.tag=$TAG --set-file gatewayJwks=jwks.json > rendered.yaml
        '''
        archiveArtifacts artifacts: 'rendered-data.yaml,rendered.yaml'
      }
    }
    stage('Deploy') {
      when { expression { !params.DRY_RUN } }
      steps {
        withCredentials([file(credentialsId: '<kubeconfig-ci>', variable: 'KUBECONFIG')]) {
          sh '''
            helm upgrade --install $RELEASE $CHART -n $NS --create-namespace \
              -f $CHART/values.yaml -f cfg/values.ci.yaml -f rendered-data.yaml \
              --set adapter.image.tag=$TAG --set-file gatewayJwks=jwks.json \
              --atomic --timeout 5m --history-max 10
            for d in agentos-mcp-external-gateway agentos-mcp-ext-adapter agentos-mcp-ext-proxy vendor-mock; do
              kubectl -n $NS rollout status deploy/$d --timeout=180s
            done
          '''
        }
      }
    }
  }
}
```

- Chạy lại job khi: thêm/sửa dòng registry zone external (allow-list, target), sửa hồ sơ/catalog hãng, đổi khoá Keycloak, đổi image. Kết nối thêm một page/OA/shop của hãng đã có **không** cần chạy job (chỉ là một dòng credential).
- `rendered.yaml` có Secret placeholder `SAMPLE-…` và Secret khoá adapter sinh ngẫu nhiên lúc render (helm template không đọc được cluster) — artifact chỉ để xem, không apply tay.

---

## UAT / PROD — khác ci ở đâu

| Hạng mục | ci | uat / prod |
|---|---|---|
| Vendor mock | `vendorMock.enabled: true` | **Không có** — guard từ chối `vendorMock` ngoài ci |
| App credential | `sampleValues` `SAMPLE-…` (chart tạo Secret) | Secret GitOps/Vault thật, tên đặt ở `adapter.appCredentials.existingSecret`, key `<server_key>.app_key` / `.app_secret` (+ `.client_id` cho server trong `clientIdServers`). Guard từ chối `sampleValues` ngoài ci. |
| App hãng | không cần (mock) | Ban công nghệ cấp app test (uat) / app production đã duyệt (prod) theo checklist **"Yêu cầu chuẩn bị cho Ban công nghệ"** — [`docs/specs/mcp-external-gateway.html`](../specs/mcp-external-gateway.html) §Design |
| Allow-list proxy | host `.test` placeholder | Render từ hồ sơ + registry thật của môi trường đó (`render_external_gateway_values.py --env uat|prod`); script từ chối host thiếu/thừa. Bỏ host chỉ dùng cho trang ủy quyền trước lần render (TD-2076). Nếu FRT có firewall chu vi, nạp **cùng danh sách render** vào đó — không gõ tay. |
| Registry | dòng `ci` trỏ mock | dòng `uat`/`prod` riêng; zone external cấm mượn môi trường khác (`cross_env_of`) |
| Keycloak | `ain-dev` (đã có) | `ain-prod`: cùng scope — `provision-mcp-external-scope.py --realm ain-prod --allow-realm ain-prod --plan/--apply` (Việc 2) |
| CNI | Calico ✅ | Phải có Calico/Cilium thực thi policy; chạy lại (f) — A10/P3/P4 phải BLOCKED. Đo DNS của cluster đó, đặt `dns.*`, rồi kiểm (b). |
| GitOps | `ci-configuration/bo/mcp-external-gateway` | `uat-configuration/bo/…`, `config/bo/…` theo quy ước hiện có |

## Xong thì báo KhoiPD

Gửi: log job, `rendered-data.yaml`, output Việc 9 (a)–(f). Bên AgentOS chạy smoke (h).

## Rollback

| Thành phần | Lệnh |
|---|---|
| Vùng ngoài (bản trước) | `helm -n agentos-external history agentos-mcp-external-gateway` rồi `helm -n agentos-external rollback agentos-mcp-external-gateway <REV>` (`--atomic` đã tự rollback khi upgrade hỏng) |
| Gỡ hẳn vùng ngoài | `helm -n agentos-external uninstall agentos-mcp-external-gateway && kubectl delete namespace agentos-external` — không có dữ liệu bền trong vùng (token OAuth nằm ở DB AgentOS) |
| Env api/worker | xoá 2 key ở Việc 1 khỏi `env.ci` của `agentos-api` và `agentos-worker`, redeploy. Thiếu URL ⇒ lời gọi zone external báo lỗi rõ ràng; phần nội bộ không ảnh hưởng |
| NetworkPolicy worker (nếu đã thêm) | bỏ rule `agentos-external` khỏi `networkPolicy.extraEgress`, redeploy worker |
| Keycloak scope | gỡ scope khỏi Optional của 2 client runtime; xoá client scope `agentos-mcp-external-gateway`. Không ảnh hưởng token mặc định (scope là OPTIONAL) |
| Image adapter | không cần gỡ; rollback helm dùng lại tag cũ |

---

## Nguồn đã đối chiếu (2026-10-26, `origin/ci` @ `4b7d0325`)

Chart `infra/helm/agentos-mcp-external-gateway/` (`README.md`, `values.yaml`, `values-local.yaml`, `templates/guard.yaml`, `identity.yaml`, `adapter.yaml`, `egress-proxy.yaml`, `networkpolicy.yaml`, `vendor-mock.yaml`, `monitoring.yaml`, `prometheusrule.yaml`, `_helpers.tpl`); `scripts/render_external_gateway_values.py`; `scripts/import_mcp_endpoints.py::_open_store`; `scripts/deploy-fast.sh` (target `mcp-external-gateway`); `infra/helm/bootstrap/install-all.sh` bước 10e/10f; `infra/keycloak/provision-mcp-external-scope.py`, `provision_ain_realm.py`; `infra/helm/agentos-worker/values-local.yaml` (env + egress rule), `infra/helm/agentos-api/values-local.yaml`; `services/api/config_integrations.py` (`get_mcp_external_gateway_url`, `get_portal_public_url`); `services/runtime/tools/mcp_external_identity.py`; `services/api/_app_bootstrap.py::seed_vendor_profiles`; `services/api/routes_mcp_endpoints.py`; `connectors/agentos-mcps-template/servers/vendor-rest/Dockerfile`; `infra/docker/api.Dockerfile`; handoff `mcp-external-gateway-{spike,T-3,T-10,T-12,T-13-review,merge-ci}`. Render thử chart với overlay kiểu ci + JWKS thật của `ain-dev` (sau khi tạo symlink tạm): rc 0, 6 NetworkPolicy; guard từ chối đúng 4 ca thử (uat+mock, thiếu JWKS, sai ns, thiếu environment).

**Cập nhật 2026-10-26 (MR `fix/mcp-external-ci-deploy`):** `helm lint` + `helm template` trên bản clone sạch của nhánh, với `values-local.yaml` và với `values-ci.example.yaml` + nửa dữ liệu: rc 0, 6 NetworkPolicy, mọi pod có `harbor-frt`; DNS CI đo lại bằng `kubectl` chỉ đọc (pods/svc `kube-system`, `resolv.conf` của worker); scope Keycloak `ain-dev` tạo bằng `provision-mcp-external-scope.py` (plan → apply → plan = 0 thay đổi).

**Chưa kiểm (giả định, cần xác nhận khi làm):**
- DNS trong `agentos-external` sau khi deploy: cấu hình DNS của CI đã đo (chỉ đọc) và chart đã mở đúng hai đường; chưa chạy bằng pod thật trong `agentos-external` (namespace chưa có) — Việc 9 (b) là phép kiểm đó.
- Tag `agentos-mcp-vendor-rest` trên harbor (cần login harbor).
- Vai egress proxy dò bằng pod mượn nhãn: image `agentos-mcp-vendor-rest` có `python` (đã thấy trong Dockerfile) nhưng lệnh `kubectl run --overrides` chưa chạy trên CI.
- Danh sách dòng registry zone external mà bên AgentOS sẽ nạp cho `ci` (có hay không `acme-social`) — quyết định của bên AgentOS; `appCredentials.servers` ở Việc 6 phải theo đó.
