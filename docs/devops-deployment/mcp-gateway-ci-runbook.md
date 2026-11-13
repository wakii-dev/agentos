# Runbook — Triển khai `agentos-mcp-gateway` (agentgateway) lên cluster CI

> **Đối tượng:** DevOps · **Nguồn:** spec `docs/specs/mcp-enablement.html` (R-11), ADR-0061, chart `infra/helm/agentos-mcp-gateway`
> **Thời gian ước tính:** chuẩn bị lần đầu khoảng 1–2 giờ; mỗi lần deploy sau khoảng 2 phút.

---

## 0. Hiểu nhanh trước khi làm

**Gateway này làm gì?** `agentos-mcp-gateway` là **cổng duy nhất** để AgentOS (api, worker) gọi sang các hệ thống công ty qua giao thức MCP (Inside, SSC, …). Gateway làm 4 việc:
- kiểm tra JWT của người dùng (Keycloak, chế độ `strict`);
- phân quyền theo từng tool bằng role trong token;
- chuyển token của người dùng sang hệ thống đích (BYOT);
- ghi log và trace (OTel) cho mọi lần gọi.

**Vì sao pipeline chỉ cần `helm upgrade --install`?** Bên mình không build code gì cả, chỉ dùng image chính thức của agentgateway. Đây là "app chart không có bước build", nên hướng **pipeline riêng chỉ chạy helm** là đúng.

**Ba nguyên tắc cần giữ:**

| # | Nguyên tắc | Lý do |
|---|------------|-------|
| 1 | Deploy **chart bọc trong repo AgentOS** (`infra/helm/agentos-mcp-gateway`), không deploy thẳng chart upstream | Chart bọc đã vendor sẵn agentgateway **v1.6.0** (file `charts/agentgateway-standalone-v1.6.0.tgz`) và có `templates/guard.yaml`. Guard **từ chối render** nếu thiếu JWT strict, issuer, JWKS, rule phân quyền hoặc `prefixMode: always`. Nhờ vậy version gateway đi cùng version app, và nâng version là một MR của AgentOS. |
| 2 | Cấu hình riêng của môi trường để ở **repo GitOps riêng** dạng `values.ci.yaml` | Config gateway là YAML lồng nhau (issuer, rule, danh sách hệ thống), không phải biến môi trường, nên không đặt vào `env.ci`. |
| 3 | **Không kéo gì từ internet lúc deploy** | Image mirror sang harbor; chart đã vendor nên không cần `helm dependency update`. |

**Luồng tổng thể:**

```
Jenkins job "agentos-mcp-gateway"
   ├─ checkout repo AgentOS (nhánh ci)               → chart infra/helm/agentos-mcp-gateway
   ├─ checkout ci-configuration/bo/mcp-gateway.git    → values.ci.yaml
   └─ helm upgrade --install … --atomic               → Deployment + Service (ClusterIP) trong ns agentos
                                                          ▲
                        agentos-api / agentos-worker ─────┘  http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp
```

---

## 1. Điều kiện trước khi bắt đầu

| # | Điều kiện | Cách kiểm tra |
|---|-----------|---------------|
| 1 | MR MCP (`feat/v3-mcp-enablement`) **đã merge vào `ci`** | `git ls-tree origin/ci infra/helm/agentos-mcp-gateway` có kết quả. **Chưa merge thì làm trước được bước 2–4, chỉ chưa chạy bước 5.** |
| 2 | Máy chạy Jenkins có `helm` ≥ 3.14 và `kubectl` | `helm version`, `kubectl version --client` |
| 3 | Jenkins có kubeconfig / service account deploy vào ns `agentos` của cluster CI | Dùng lại credential của pipeline các service AgentOS hiện có |
| 4 | Có quyền push lên `harbor.frt.vn/frt/` | `docker login harbor.frt.vn` |
| 5 | Biết các giá trị Keycloak đang dùng cho api trên CI | Lấy từ `env.ci` của api: `AGENTOS_KEYCLOAK_ISSUER`, `AGENTOS_KEYCLOAK_JWKS_URL` |

---

## 2. Bước 1 — Mirror image agentgateway sang harbor (làm 1 lần cho mỗi version)

Chạy trên một máy có internet và đã login harbor:

```bash
# 1. Kéo image chính thức (bản amd64 cho node CI)
docker pull --platform linux/amd64 cr.agentgateway.dev/agentgateway:v1.6.0

# 2. Gắn tag harbor
docker tag cr.agentgateway.dev/agentgateway:v1.6.0 harbor.frt.vn/frt/agentgateway:v1.6.0

# 3. Đẩy lên harbor
docker push harbor.frt.vn/frt/agentgateway:v1.6.0
```

**Kiểm tra:** trên harbor UI, project `frt` có repository `agentgateway`, tag `v1.6.0`.

> Image chạy bằng user non-root uid `65532`, đã khai trong chart. Không cần sửa securityContext.

---

## 3. Bước 2 — Tạo repo cấu hình `ci-configuration/bo/mcp-gateway.git`

1. Tạo repo mới cùng nhóm với các repo `ci-configuration/bo/<service>.git` hiện có.
2. Tạo file `values.ci.yaml` theo mẫu dưới. Thay mọi chỗ `<…>`:

```yaml
# values.ci.yaml — cấu hình agentos-mcp-gateway cho cluster CI
agentgateway-standalone:
  image:
    registry: harbor.frt.vn          # image đã mirror ở Bước 1
    repository: frt/agentgateway
    tag: v1.6.0
  config:
    frontendPolicies:
      # Trace về OTel collector (cùng collector các service AgentOS đang dùng)
      tracing:
        host: <otel-collector-host>:4317
        protocol: grpc
        randomSampling: true
      # Mỗi dòng access log ghi AI gọi tool nào
      accessLog:
        add:
          user: 'jwt.preferred_username'
          client: 'jwt.azp'
    mcp:
      policies:
        jwtAuth:
          mode: strict                                   # BẮT BUỘC, chart từ chối giá trị khác
          issuer: <GIÁ TRỊ AGENTOS_KEYCLOAK_ISSUER của api>   # phải KHỚP TỪNG KÝ TỰ
          audiences: [agentos-api]
          jwks:
            url: <GIÁ TRỊ AGENTOS_KEYCLOAK_JWKS_URL của api>
        mcpAuthorization:
          rules:
            # Admin nền tảng thấy mọi tool (dùng khi "Làm mới catalog" trên Portal)
            - '"platform.admin" in jwt.realm_access.roles'
            # Thêm 1 rule cho mỗi hệ thống khi hệ thống đó lên (xem Bước 7)
      targets: []    # chưa có hệ thống thật nào: để rỗng, gateway vẫn chạy được
```

3. Commit vào nhánh mặc định của repo cấu hình.

**Lưu ý quan trọng:**
- `issuer` phải **giống hệt** issuer api đang dùng. Lệch một ký tự (thừa `/` cuối, `http` với `https`) là mọi lời gọi bị 401.
- **Không** đặt `jwtAuth.mode` thành `optional` hoặc `permissive`; chart sẽ fail ngay khi render, và đó là cố ý.
- File này **không chứa secret**: gateway chỉ đọc khoá công khai JWKS, không cần client secret.

---

## 4. Bước 3 — Tạo Jenkins job "agentos-mcp-gateway"

Job **chỉ có bước helm**, không build, không push image. Mẫu `Jenkinsfile`; thay credential ID theo quy ước bên anh:

```groovy
pipeline {
  agent any
  parameters {
    string(name: 'AGENTOS_REF', defaultValue: 'ci', description: 'Nhánh/commit repo AgentOS (phải trùng commit app đang chạy)')
    booleanParam(name: 'DRY_RUN', defaultValue: false, description: 'Chỉ render + diff, không deploy')
  }
  environment {
    NS = 'agentos'
    RELEASE = 'agentos-mcp-gateway'
    CHART = 'agentos/infra/helm/agentos-mcp-gateway'
  }
  stages {
    stage('Checkout') {
      steps {
        dir('agentos') { git url: '<repo AgentOS>', branch: "${params.AGENTOS_REF}", credentialsId: '<git-cred>' }
        dir('cfg')     { git url: '<ci-configuration/bo/mcp-gateway.git>', branch: 'main', credentialsId: '<git-cred>' }
      }
    }
    stage('Render (guard)') {
      steps {
        // Guard trong chart fail ở đây nếu config thiếu JWT strict / issuer / JWKS / rule
        sh 'helm template $RELEASE $CHART -n $NS -f $CHART/values.yaml -f cfg/values.ci.yaml > rendered.yaml'
        archiveArtifacts artifacts: 'rendered.yaml'
      }
    }
    stage('Deploy') {
      when { expression { !params.DRY_RUN } }
      steps {
        withCredentials([file(credentialsId: '<kubeconfig-ci>', variable: 'KUBECONFIG')]) {
          sh '''
            helm upgrade --install $RELEASE $CHART -n $NS \
              -f $CHART/values.yaml -f cfg/values.ci.yaml \
              --atomic --timeout 180s --history-max 10
            kubectl -n $NS rollout status deploy/$RELEASE --timeout=120s
          '''
        }
      }
    }
  }
}
```

**Giải thích:**
- `-f values.yaml` rồi `-f values.ci.yaml`: file sau ghi đè file trước, theo cùng mô hình các service khác.
- `--atomic`: nếu pod không Ready trong 180 giây, helm **tự rollback** về bản trước.
- **Không** cần `helm dependency update`: file `charts/agentgateway-standalone-v1.6.0.tgz` đã nằm trong repo.
- Stage "Render" chạy được cả khi chưa có quyền vào cluster, nên dùng để kiểm tra config trước.

---

## 5. Bước 4 — Deploy lần đầu

1. Chạy job với `DRY_RUN=true`. Mở `rendered.yaml` và kiểm tra:
   - image `harbor.frt.vn/frt/agentgateway:v1.6.0`;
   - Service kiểu `ClusterIP`, port 80 → 4000;
   - không có Ingress.
2. Chạy lại job với `DRY_RUN=false`.
3. Kiểm tra bằng `kubectl`:

```bash
kubectl -n agentos get deploy,svc,pod -l app.kubernetes.io/instance=agentos-mcp-gateway
kubectl -n agentos logs deploy/agentos-mcp-gateway --tail=50
```

Kết quả mong đợi: pod `Running`, `READY 1/1`, log không có `error`.

---

## 6. Bước 5 — Kiểm tra nhanh (smoke test)

**6.1. Gọi không kèm token phải bị chặn (401)**, chứng tỏ JWT strict đang hoạt động:

```bash
kubectl -n agentos run mcpgw-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  -s -o /dev/null -w '%{http_code}\n' -X POST http://agentos-mcp-gateway/mcp \
  -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Kết quả đúng là `401`. Nếu ra `200` là sai cấu hình nghiêm trọng: **dừng lại và báo bên AgentOS**.

**6.2. Gọi với token thật** (làm sau Bước 6, khi app đã nối vào gateway): đăng nhập Portal bằng tài khoản platform admin, vào **Quản trị → Kết nối hệ thống → Làm mới catalog**. Không báo lỗi là đạt; nếu `targets` còn rỗng thì danh sách tool trống là đúng.

---

## 7. Bước 6 — Nối app AgentOS vào gateway

Chỉ làm khi MR MCP đã merge vào `ci` **và** api, worker đã deploy bản có MCP.

Thêm vào **cả hai** repo `ci-configuration/bo/api.git` và `ci-configuration/bo/worker.git` (file `env.ci`):

```
AGENTOS_MCP_GATEWAY_URL=http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp
AGENTOS_MCP_TRANSPORT=gateway
```

Sau đó redeploy api và worker theo pipeline bình thường, rồi kiểm tra 3 tầng:

```bash
# (a) ConfigMap
kubectl -n agentos get cm -o yaml | grep -E 'AGENTOS_MCP_(GATEWAY_URL|TRANSPORT)'
# (b) env literal trên Deployment (env literal THẮNG ConfigMap)
kubectl -n agentos get deploy agentos-api agentos-worker -o yaml | grep -A1 -E 'AGENTOS_MCP_'
# (c) env thật trong pod
kubectl -n agentos exec deploy/agentos-api -- sh -c 'echo $AGENTOS_MCP_TRANSPORT $AGENTOS_MCP_GATEWAY_URL'
```

> `AGENTOS_MCP_TRANSPORT` mặc định là `legacy_http`. Đặt sai giá trị (không phải `legacy_http` hoặc `gateway`) thì api **dừng ngay khi khởi động** và báo lỗi rõ ràng. Đây là cố ý.

---

## 8. Bước 7 — Thêm một hệ thống công ty mới (lặp lại cho từng hệ thống)

Khi team Connector báo hệ thống X đã có MCP server (đạt bộ kiểm tra conformance) và đã deploy, chỉ sửa `values.ci.yaml` rồi chạy lại job. **Không sửa code AgentOS.**

```yaml
      targets:
        - name: inside                     # chữ thường, KHÔNG dùng dấu "_"
          mcp:
            host: http://<service-mcp-inside>.<ns>.svc.cluster.local:8000/mcp
          policies:
            backendAuth:
              passthrough: {}             # chuyển token người dùng sang hệ thống đích
```

Và thêm rule phân quyền tương ứng trong `mcpAuthorization.rules`, ví dụ:

```yaml
            - 'mcp.tool.target == "inside" && "finance.operator" in jwt.realm_access.roles'
```

Sau khi deploy, admin vào Portal **Kết nối hệ thống → Làm mới catalog** để tool mới xuất hiện, rồi gắn nhãn đọc/ghi và chọn tenant được dùng.

**Rule phân quyền cần nhớ:** tool không có rule nào cho phép sẽ **bị ẩn khỏi** `tools/list`, nên người dùng không biết tool đó tồn tại. Thiếu rule thì tool "biến mất", không phải lỗi.

---

## 9. Rollback

```bash
helm -n agentos history agentos-mcp-gateway        # xem các revision
helm -n agentos rollback agentos-mcp-gateway <REV> # quay về revision <REV>
```

Rollback nhanh nhất khi gateway hỏng: đổi `AGENTOS_MCP_TRANSPORT=legacy_http` trong `env.ci` của api và worker, rồi redeploy. App quay về đường cũ, không qua gateway.

---

## 10. Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|-------------|------------------------|------------|
| Job fail ở "Render" với `jwtAuth.mode must be 'strict'` / `issuer is required` / `rules is required` | `values.ci.yaml` thiếu hoặc sai trường | Sửa đúng trường theo mẫu Bước 2. Đây là guard cố ý, **không** sửa chart để bỏ qua. |
| Pod `ImagePullBackOff` | Chưa mirror image hoặc sai tag | Làm lại Bước 1, kiểm tra `image.registry/repository/tag` |
| Mọi lời gọi có token vẫn 401 | `issuer` lệch với token (thừa `/`, sai realm, http/https) hoặc JWKS không truy cập được | So `issuer` với claim `iss` trong token; `curl` thử JWKS URL từ một pod trong ns `agentos` |
| `tools/list` trả rỗng dù đã có target | Thiếu rule trong `mcpAuthorization.rules` cho role của người dùng | Thêm rule (Bước 7) |
| Gọi tool báo lỗi kết nối | Gateway không ra được tới MCP server (NetworkPolicy/DNS) | Từ pod gateway thử `curl <host target>`; mở egress tương ứng |
| Không thấy trace | Sai host OTel hoặc collector chưa nhận gRPC 4317 | Kiểm tra `frontendPolicies.tracing.host` |
| `helm upgrade` treo rồi rollback | Pod không Ready (thường do image hoặc config) | Xem `kubectl describe pod` và log; `--atomic` đã tự rollback |

---

## 11. Checklist tóm tắt

- [ ] Image `harbor.frt.vn/frt/agentgateway:v1.6.0` đã có trên harbor
- [ ] Repo `ci-configuration/bo/mcp-gateway.git` có `values.ci.yaml`, `issuer` khớp api
- [ ] Jenkins job chạy được `DRY_RUN=true`; `rendered.yaml` đúng image, Service ClusterIP
- [ ] Deploy thật: pod Running 1/1
- [ ] Smoke test không token trả `401`
- [ ] (Sau khi MR MCP merge) `env.ci` của api và worker có `AGENTOS_MCP_GATEWAY_URL` và `AGENTOS_MCP_TRANSPORT=gateway`; đã kiểm tra 3 tầng
- [ ] Portal → Kết nối hệ thống → Làm mới catalog không lỗi

Có vướng mắc gì, gửi bên AgentOS: log job Jenkins, `rendered.yaml`, và output `kubectl -n agentos describe pod -l app.kubernetes.io/instance=agentos-mcp-gateway`.
