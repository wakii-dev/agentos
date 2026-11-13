# Runbook CI v3 — Vòng 4: hoàn tất sau khi merge MR !11 – !14

> **Ngày:** 2026-10-22 · **Code:** `ci` @ `b69feb8` · **Cluster:** CI, namespace `agentos` · **Host:** `https://ci-agentos.frt.vn` · **Keycloak:** `https://ci-keycloak.frt.vn`, realm `ain-dev`
> **Đối tượng:** DevOps (bước D-*) và IT Keycloak (bước K-*). Mỗi bước có **Làm** → **Kiểm** → **Kết quả đúng**.
> **Không có secret trong tài liệu này.** Giá trị `<…>` do người làm tự điền. Secret đi qua Vault / Secret của cluster, **không bao giờ** vào `env.ci`.

---

## 0. Hiện trạng (bên AgentOS đã kiểm lúc deploy sáng 2026-10-22)

| Hạng mục | Hiện trạng | Việc cần làm |
|---|---|---|
| api `ci-36899`, worker `ci-36898`, bff `ci-36900`, ui-v2 `ci-36897`, edge-gateway `ci-36896` | ✅ Running, migration đã chạy | — |
| `agentos-browser-worker` | ⚠️ còn image cũ `ci-36524` | **D-6** |
| Đăng nhập **mật khẩu** | ❌ 503 `login_guard_unavailable`: thiếu `AGENTOS_BFF_INTERNAL_TOKEN` | **D-1** |
| Đăng nhập **SSO** | ✅ 2 nút FPTShop / Long Châu. Tenant đúng hay không còn phụ thuộc **K-2** | **K-1, K-2** |
| `POST /api/internal/bff/login/check` từ internet | ⚠️ trả 401, phải là **403** (chưa chặn ở ingress) | **D-2** |
| MCP gateway (`agentgateway`) | ⚠️ chart upstream, **không có JWT / không có rule phân quyền** | **D-3** |
| `AGENTOS_MCP_TRANSPORT`, `AGENTOS_MCP_GATEWAY_URL` | ❌ chưa có | **D-4** |
| Reranker KB (`AGENTOS_RERANK_*`) | ❌ chưa có ⇒ KB chạy không rerank (vẫn trả lời, kém chính xác hơn) | **D-5** |
| Cowork desktop + extension | ⚠️ cần bản mới (recorder đổi) | **D-7** |

**Thứ tự khuyến nghị:** D-1 → K-1 → K-2 → ~~K-3~~ **IA-1 → IA-2** → D-2 → D-6 → (D-3 → D-4) → D-5 → D-7 → **Bước 9: kiểm tổng**.
Trong đó D-1, K-1, K-2, IA-1/IA-2 và D-2 là **chặn người dùng / bảo mật**, làm ngay. Các bước còn lại có thể làm sau.

> **Cập nhật 2026-10-22 (nhánh `feat/v3-identity-access-layer`, thay MR !15):** **K-3 đã superseded** — xem ngay đầu mục K-3 bên dưới và runbook mới [`identity-access-runbook.md`](./identity-access-runbook.md). K-1 và K-2 vẫn đúng, nhưng giờ do `provision_ain_realm.py` kiểm và sửa (bước IA-1), không cần làm tay.

---

## D-1. Secret `AGENTOS_BFF_INTERNAL_TOKEN` cho **bff VÀ api** (bắt buộc, chặn đăng nhập mật khẩu)

**Vì sao:** BFF gọi core để kiểm giới hạn số lần đăng nhập và ghi audit. Hai bên phải có **cùng một token**. Thiếu token thì đăng nhập mật khẩu bị từ chối (503), SSO vẫn chạy.

Pod đọc secret qua `envFrom`: bff đọc Secret **`agentos-bff-secret`**, api đọc **`agentos-api-secret`**. Hiện **cả hai đều chưa có** key này.

**Làm:**
1. Sinh **một** giá trị:
   ```bash
   openssl rand -hex 32
   ```
2. Đưa **cùng giá trị đó** vào nguồn secret của **cả hai** service theo quy trình Vault hiện tại của team (cùng chỗ đang giữ `AGENTOS_BFF_COOKIE_SECRET` / `AGENTOS_EDGE_INTERNAL_TOKEN`):
   - service **`agentos-bff`** → key `AGENTOS_BFF_INTERNAL_TOKEN`
   - service **`agentos-api`** → key `AGENTOS_BFF_INTERNAL_TOKEN`
3. Chạy lại pipeline deploy của **`agentos-api`** rồi **`agentos-bff`**, để Secret được render và pod khởi động lại.

**Kiểm:**
```bash
# chỉ kiểm KEY có mặt, không in giá trị
kubectl -n agentos get secret agentos-bff-secret -o jsonpath='{.data}' | grep -o AGENTOS_BFF_INTERNAL_TOKEN
kubectl -n agentos get secret agentos-api-secret -o jsonpath='{.data}' | grep -o AGENTOS_BFF_INTERNAL_TOKEN
# hai giá trị phải giống nhau (so băm, không in giá trị)
for s in agentos-bff-secret agentos-api-secret; do
  kubectl -n agentos get secret $s -o jsonpath='{.data.AGENTOS_BFF_INTERNAL_TOKEN}' | base64 -d | shasum -a 256; done
kubectl -n agentos logs deploy/agentos-bff --since=5m | grep -c "AGENTOS_BFF_INTERNAL_TOKEN chưa đặt"
curl -s -X POST https://ci-agentos.frt.vn/bff/auth/login -H 'content-type: application/json' \
  -d '{"username":"khong-ton-tai","password":"x"}' -w ' %{http_code}\n'
```

**Kết quả đúng:**
- cả hai Secret có key;
- hai dòng băm **giống hệt nhau**;
- log đếm ra `0`;
- lệnh đăng nhập thử trả **401** (sai tài khoản), không còn 503 `login_guard_unavailable`. Nếu trả 503 `login_misconfigured` thì làm tiếp **K-1**.

---

## K-1. Keycloak `ain-dev`, client `agentos-bff`: bật Direct access grants (IT)

**Vì sao:** đăng nhập mật khẩu của v3 đi qua client `agentos-bff` (MR !12). **Không cần** tạo client `agentos-web`.

**Làm:**
1. Keycloak Admin Console → realm **`ain-dev`** → **Clients** → **`agentos-bff`** → tab **Settings**.
2. Mục **Capability config** → bật **Direct access grants** → **Save**.

**Kiểm:** đăng nhập bằng mật khẩu ở `https://ci-agentos.frt.vn/login` với một tài khoản test có mật khẩu.

**Kết quả đúng:** vào được Portal. Không còn thông báo "Cấu hình đăng nhập chưa đúng".

---

## K-2. Keycloak `ain-dev`, client `agentos-bff`: mapper (IT)

**Vì sao:** v3 lấy tenant từ **đúng một** group `/chains/<tenant>` trong token. Thiếu mapper thì người dùng đăng nhập vào bị báo "Tài khoản chưa được gán đơn vị". Làm giống client `agentops-web` của v2.

**Làm:** Clients → **`agentos-bff`** → **Client scopes** → **`agentos-bff-dedicated`** → **Add mapper** → **By configuration**:

| Mapper | Loại | Cấu hình |
|---|---|---|
| `groups` | **Group Membership** | Token Claim Name `groups` · **Full group path = ON** · Add to ID token ON · Add to access token ON · Add to userinfo ON |
| `identity_provider` | **User Session Note** | User Session Note `identity_provider` · Token Claim Name `identity_provider` · JSON type `String` · Add to access token ON |
| `aud-agentos-api` | **Audience** (kiểm có chưa; chưa có thì thêm) | Included Client Audience `agentos-api` · Add to access token ON |

Đồng thời (realm settings):
- **Realm settings → Security defenses → Brute force detection**: bật, nếu team cho phép.
- **Realm settings → Events → User events settings**: bật lưu events loại `LOGIN`, `LOGIN_ERROR`.

**Kiểm:** Clients → `agentos-bff` → Client scopes → tab **Evaluate** → chọn một user thật → **Generated access token**.

**Kết quả đúng:** token có `"groups": ["/chains/fptshop"]` (hoặc `/chains/long_chau`), có `"aud"` chứa `agentos-api`. Đăng nhập SSO trên v3 vào đúng đơn vị.

> Nếu một user có **0 hoặc ≥ 2** group `/chains/*` thì v3 sẽ báo "chưa gán đơn vị". Đây là thiết kế cố ý, IT sửa group cho user đó.

---

## K-3. ~~Keycloak `ain-dev`: client role `agentos-api` cho người dùng (IT)~~ — **SUPERSEDED 2026-10-22**

> **Không làm K-3 bằng tay nữa.** Spec [`v3-identity-access-layer`](../specs/v3-identity-access-layer.html) thay bước này bằng ba thay đổi:
> - **R-1 — quyền nền `tenant.member`:** server tự thêm cho người có đúng một group `/chains/<đơn vị>` (`kb.read`, `intent.route`, `intent.confirm`). User mới không cần role nào vẫn chat KB được ⇒ lỗi "mọi trang 403" dưới đây không còn cho người dùng thường.
> - **R-2 — provisioner `provision_ain_realm.py`:** tạo client role v3 trên `agentos-api` (= `VALID_ROLES − IMPLICIT_ROLES`), đặt `fullScopeAllowed` trên `agentos-bff` (thay mục 1 và 3 bên dưới). Runbook bước **IA-1**.
> - **R-3 — `migrate_client_roles_v2_to_v3.py`, IT chạy MỘT LẦN:** chép phép gán role `agentops-api` (user + group) sang `agentos-api` (thay mục 2 bên dưới; `platform.admin` qua group không chép, B duyệt riêng). Runbook bước **IA-2**.
>
> Nội dung gốc của K-3 giữ nguyên bên dưới để lưu vết (sự cố đã gặp và lý do).

<details><summary>Nội dung gốc K-3 (lưu vết, không làm theo)</summary>


**Đã gặp trên CI (2026-10-22):** user `hr.manager` đăng nhập được, đúng tenant `fptshop`, nhưng `/bff/api/auth/me` trả `roles: ["offline_access","uma_authorization","default-roles-ain-dev"]`, `capabilities: []` ⇒ `GET /kb/scopes/mine`, `/kb/conversations` = **403** ("Không tải được danh mục phạm vi").
**Vì sao:** trên realm dùng chung, v3 đọc role từ **client role của `agentos-api`** (`resource_access["agentos-api"].roles`). User v2 chỉ có role trên client **`agentops-api`** (v2) ⇒ v3 không thấy role nào.

**Làm:**
1. Clients → **`agentos-api`** → tab **Roles** → tạo (nếu chưa có) các client role:
   `platform.admin` · `finance.tax_lead` · `finance.operator` · `finance.approver` · `finance.auditor` · `finance.bank_ops` · `hr.lead` · `hr.operator` · `hr.approver` · `hr.auditor` · `builder.finance` · `builder.tax` · `workflow.publish`
   (danh sách chuẩn = `VALID_ROLES` trong `services/api/auth.py`; tên phải khớp từng ký tự).
2. **Gán qua group** (khuyến nghị, giống v2): với mỗi group v2 đang cấp client role `agentops-api` cho người dùng, thêm **client role `agentos-api` cùng tên** vào group đó (Groups → group → **Role mapping** → Assign role → Filter by clients → `agentos-api`). User sẵn có tự nhận role v3, không phải gán từng người.
   Test ngay: gán trực tiếp cho user test (vd `hr.manager` → `hr.lead`; tài khoản quản trị → `platform.admin`).
3. Clients → **`agentos-bff`** → **Client scopes**: scope **`roles`** (có mapper *client roles*) phải ở trạng thái Default; tab **Dedicated scope → Scope** để **Full scope allowed = ON** (hoặc thêm scope mapping tới client `agentos-api`) — nếu không token sẽ thiếu `resource_access["agentos-api"]`.

**Kiểm:** Clients → `agentos-bff` → Client scopes → **Evaluate** → chọn user → *Generated access token* có
`"resource_access": {"agentos-api": {"roles": ["hr.lead", …]}}`. Rồi user **đăng xuất → đăng nhập lại**, mở `https://ci-agentos.frt.vn/bff/api/auth/me`.

**Kết quả đúng:** `roles` có role v3, `capabilities` **không rỗng**; trang Hỏi đáp (`/kb-chat`) không còn báo "Không tải được danh mục phạm vi".

</details>

---

## D-2. Chặn route nội bộ `/api/internal/bff/*` ở ingress (bảo mật)

**Vì sao:** route này chỉ để BFF gọi core trong cluster (`http://agentos-api:80/internal/bff/login/{check,audit}`). Hiện từ internet vẫn chạm được (401). Phải trả **403**. Cơ chế giống ingress `agentos-api-metrics-deny` mà team đã apply.

**Làm:** apply manifest sau (đã điền đúng host, TLS secret, service, port trên CI):
```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: agentos-api-internal-deny
  namespace: agentos
  annotations:
    nginx.ingress.kubernetes.io/denylist-source-range: "0.0.0.0/0"
    nginx.ingress.kubernetes.io/use-regex: "true"
spec:
  ingressClassName: nginx
  rules:
    - host: ci-agentos.frt.vn
      http:
        paths:
          - path: /api/internal/bff(/|$)(.*)
            pathType: ImplementationSpecific
            backend:
              service:
                name: agentos-api
                port:
                  number: 80
  tls:
    - hosts: [ci-agentos.frt.vn]
      secretName: frt-vn-tls
```
```bash
kubectl apply -f agentos-api-internal-deny.yaml
```
Nhớ đưa manifest này vào nguồn GitOps / template của team, để lần deploy sau không mất. Mẫu gốc trong repo: `infra/helm/agentos-api/templates/ingress-internal-deny.yaml`.

**Kiểm:**
```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://ci-agentos.frt.vn/api/internal/bff/login/check
curl -s -o /dev/null -w '%{http_code}\n' https://ci-agentos.frt.vn/api/healthz
```
**Kết quả đúng:** dòng 1 = **403**, dòng 2 = **200**.

---

## D-3. MCP gateway: thay chart upstream bằng chart của repo

**Vì sao:** release `agentgateway` hiện tại là chart upstream, **không xác thực JWT và không có rule phân quyền**. Chưa có hệ thống nào nối vào (`targets: []`) nên chưa nguy hiểm, nhưng **phải thay trước khi thêm bất kỳ hệ thống nào**. Chart của repo tự **từ chối render** nếu thiếu JWT strict / issuer / JWKS / audiences / rule / rate limit.

Runbook đầy đủ: `docs/devops-deployment/mcp-gateway-ci-runbook.md` (đã có trong `ci`). Tóm tắt:

**Làm:**
1. Image: kiểm `harbor.frt.vn/frt/agentgateway:v1.6.0` đã có (đang chạy nên đã có).
2. Repo cấu hình (team đã có `ci-configuration/bo/agentgateway` / `mcp-gateway`): tạo `values.ci.yaml` theo **mục 3 của runbook**. Điền:
   - `jwtAuth.mode: strict`
   - `issuer: https://ci-keycloak.frt.vn/realms/ain-dev` (giống hệt `AGENTOS_KEYCLOAK_ISSUER` của api)
   - `jwks.url:` = `AGENTOS_KEYCLOAK_JWKS_URL` của api
   - `audiences: [agentos-api]`
   - `mcpAuthorization.rules:` ít nhất `'"platform.admin" in jwt.realm_access.roles'`
   - `localRateLimit` (mẫu trong values.yaml của chart)
   - `targets: []`
3. Gỡ release cũ và cài chart repo:
   ```bash
   helm -n agentos uninstall agentgateway
   helm upgrade --install agentos-mcp-gateway infra/helm/agentos-mcp-gateway -n agentos \
     -f infra/helm/agentos-mcp-gateway/values.yaml -f values.ci.yaml --atomic --timeout 180s
   ```
   (`infra/helm/agentos-mcp-gateway` lấy từ repo AgentOS @ `ci`; chart upstream đã vendor sẵn, không cần internet.)

**Kiểm:**
```bash
kubectl -n agentos rollout status deploy/agentos-mcp-gateway
kubectl -n agentos run mcpgw-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  -s -o /dev/null -w '%{http_code}\n' -X POST http://agentos-mcp-gateway/mcp \
  -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```
**Kết quả đúng:** rollout OK. Gọi không token trả **401**. Nếu ra **200** thì **dừng lại và báo bên AgentOS** (JWT chưa strict).

---

## D-4. Bật MCP cho api và worker (`env.ci`)

**Làm:** thêm vào `env.ci` của **`agentos-api`** VÀ **`agentos-worker`**:
```yaml
AGENTOS_MCP_GATEWAY_URL: 'http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp'
AGENTOS_MCP_TRANSPORT: 'gateway'
```
Chạy lại pipeline api và worker.

**Kiểm:**
```bash
for d in agentos-api agentos-worker; do kubectl -n agentos exec deploy/$d -- sh -c 'echo $AGENTOS_MCP_TRANSPORT $AGENTOS_MCP_GATEWAY_URL'; done
```
**Kết quả đúng:** cả hai in `gateway http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp`.

> Giá trị `AGENTOS_MCP_TRANSPORT` sai (khác `legacy_http` / `gateway`) thì api **dừng khi khởi động**, có báo lỗi rõ. Đây là cố ý.

---

## D-5. Reranker cho KB

**Vì sao:** KB của v3 xếp hạng lại đoạn văn bằng `bge-reranker-v2-m3`. Chưa có thì KB vẫn trả lời nhưng kém chính xác hơn, và mỗi lượt sẽ đếm metric `rerank_degraded`.

**Cách A (khuyến nghị, tự host):** chạy `BAAI/bge-reranker-v2-m3` trên **card #2 H100**, cùng card với guard `google/gemma-4-E4B-it`, mỗi model một tiến trình vLLM:
- guard `--gpu-memory-utilization 0.45`, reranker `0.08`;
- khởi động **lần lượt** (guard trước);
- chi tiết bộ nhớ ở `docs/devops-deployment/agentos-v3-environment.md` §5.

**Cách B (tạm, giống v2 CI):** FPT AI Marketplace. Cần **key có quyền model `bge-reranker-v2-m3`** (key LLM hiện tại trả 403 cho rerank), đưa vào Secret của **api và worker**: key `AGENTOS_RERANK_API_KEY`.

**Làm:** `env.ci` của **`agentos-api`** VÀ **`agentos-worker`**:
```yaml
AGENTOS_RERANK_BACKEND: 'vllm'
AGENTOS_RERANK_BASE_URL: '<Cách A: http://<host-H100>:<port>/v1 | Cách B: https://mkp-api.fptcloud.com/v1>'
AGENTOS_RERANK_MODEL: 'bge-reranker-v2-m3'
AGENTOS_RERANK_TIMEOUT_S: '2.0'
```
Chạy lại pipeline api và worker.

**Kiểm:**
```bash
# Cách A: endpoint phải trả điểm
curl -s -m 10 http://<host-H100>:<port>/v1/rerank -H 'content-type: application/json' \
  -d '{"model":"bge-reranker-v2-m3","query":"nghỉ phép","documents":["nghỉ phép năm","bảng lương"]}' | head -c 300
kubectl -n agentos exec deploy/agentos-api -- sh -c 'echo $AGENTOS_RERANK_BACKEND $AGENTOS_RERANK_MODEL'
```
**Kết quả đúng:** endpoint trả JSON có `results` / `score`. Pod in `vllm bge-reranker-v2-m3`.

---

## D-6. Deploy lại `agentos-browser-worker`

**Làm:** chạy pipeline **`agentos-browser-worker`** từ `ci` @ `b69feb8` (đang chạy `ci-36524` cũ).

**Kiểm:** `kubectl -n agentos get deploy agentos-browser-worker -o jsonpath='{.spec.template.spec.containers[0].image}'` → tag mới, pod Running.

---

## D-7. Cowork desktop + extension

**Vì sao:** MR !14 đổi recorder: phân loại thao tác đọc/ghi, cờ `navigates`, host gửi `effect`. Máy người dùng cần bản mới.

**Làm:** build lại **Cowork desktop** (`apps/cowork`) và **extension** (`apps/cowork-extension`) từ `ci` @ `b69feb8`, phát hành qua kênh cập nhật `cowork-updates` như các bản trước.

**Kiểm:** máy test cập nhật lên phiên bản mới, mở Cowork, kết nối được (thiết bị hiện "online" trên Portal → Thiết bị).

---

## 9. Kiểm tổng sau cùng

```bash
H=https://ci-agentos.frt.vn
curl -s -o /dev/null -w 'healthz %{http_code}\n' $H/api/healthz                               # 200
curl -s $H/bff/auth/providers                                                                # 2 IdP
curl -s -o /dev/null -w 'internal %{http_code}\n' -X POST $H/api/internal/bff/login/check    # 403
kubectl -n agentos get pods                                                                  # tất cả 1/1 Running
for d in agentos-api agentos-worker agentos-bff; do kubectl -n agentos logs deploy/$d --since=10m | grep -ciE 'traceback|"level":(50|60)'; done   # 0 0 0
```

Rồi báo bên AgentOS. Bên AgentOS sẽ kiểm tiếp chức năng:
- đăng nhập SSO và mật khẩu, đúng đơn vị;
- KB trả lời có trích dẫn;
- Quản trị → **Kết nối hệ thống** làm mới catalog;
- dạy việc có bước trình duyệt chạy trên Cowork.

---

## Bên AgentOS tự làm (không phải DevOps)

- **ETL dữ liệu KB v2 CI → v3 CI (T-24):** cần DevOps cấp **một tài khoản DB chỉ đọc** cho DB v2 CI, đưa vào Secret dưới tên `AGENTOS_ETL_SOURCE_DB_URL`, **chỉ bật trong cửa sổ chạy ETL**. Bên AgentOS hẹn giờ riêng.
- **Rotate các secret bị lộ (TD-0714):** bên AgentOS phối hợp xử lý.

## Rollback

| Bước | Cách quay lại |
|---|---|
| D-2 | `kubectl -n agentos delete ingress agentos-api-internal-deny` |
| D-3 | `helm -n agentos uninstall agentos-mcp-gateway`, rồi cài lại release `agentgateway` cũ nếu cần |
| D-4 | đặt `AGENTOS_MCP_TRANSPORT: 'legacy_http'` trong `env.ci` api + worker, chạy lại pipeline |
| D-5 | xoá các key `AGENTOS_RERANK_*` khỏi `env.ci`; KB tự chạy không rerank |
| Image | `kubectl -n agentos rollout undo deploy/<tên>` |
