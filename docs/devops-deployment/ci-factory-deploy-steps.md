# Đưa 14 nhân viên số (DW) lên CI để test: việc cần DevOps làm

> **Cluster:** CI, namespace `agentos`. **Repo app:** nhánh `ci` @ `e380bc43` trở lên.
> **Thời gian:** khoảng 1 giờ.
> **Không có secret trong tài liệu này.** Secret đi qua Vault, không đưa vào repo hay chat.

## Đã xong, không cần làm lại (bên AgentOS kiểm ngày 2026-10-26)

| Việc | Trạng thái |
|---|---|
| Deploy `agentos-api`, `agentos-worker`, `agentos-ui-v2`, `agentos-bff` từ `e380bc43` | ✅ |
| `env.ci` mới cho api/worker (`AGENTOS_PLATFORM_ENVIRONMENT=ci`, pool PG 30) | ✅ ConfigMap đã có |
| Keycloak `ain-dev`: client `agentos-runtime-fptshop` và `agentos-runtime-long_chau`, client role, 9 user test | ✅ bên AgentOS đã làm |
| Mạng tới aegis | ✅ không cần: namespace không có NetworkPolicy egress |

## Việc DevOps cần làm: 4 việc, làm theo thứ tự

### Việc 1. Thêm 2 secret vào Vault cho worker

- **Vault path:** `bo-ci/data/agentos-worker`. ExternalSecret `vault-agentos-worker` đồng bộ path này vào Secret `agentos-worker-secret`.
- **Thêm 2 key:**
  - `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP`
  - `AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU`
- **Giá trị** là client secret của 2 client `agentos-runtime-fptshop` / `agentos-runtime-long_chau` trên realm `ain-dev`. Lấy theo một trong hai cách:
  - Keycloak admin console → Clients → client → tab *Credentials*;
  - hoặc KhoiPD gửi qua kênh secret.
- Xong thì chạy:
  ```bash
  kubectl -n agentos rollout restart deploy/agentos-worker
  ```

**Kiểm** (chỉ in tên key, không in giá trị):
```bash
kubectl -n agentos get secret agentos-worker-secret -o json \
  | python3 -c "import json,sys; print([k for k in json.load(sys.stdin)['data'] if 'KEYCLOAK_CLIENT_SECRET' in k])"
# đúng: in ra 2 tên key ở trên
```

### Việc 2. Service mới: mock MCP

Mock đóng vai các hệ thống nội bộ (RSA, POS, Bravo, Jira, IAM, Inside, SSC…) tới khi hệ thống đó có trên **aegis**.
- Theo ADR-0095 (`docs/roadmap/decisions/0095-frt-internal-mcp-via-aegis.md`), AgentOS gọi mọi hệ thống nội bộ qua aegis, không gọi thẳng. **DevOps KHÔNG deploy server Jira/Confluence trên CI**: Jira do chủ Jira hoặc team nền tảng đăng ký lên aegis; AgentOS chỉ nạp URL aegis vào registry `mcp_endpoints`.
- Gồm 1 image và 3 Deployment. Mỗi Deployment kèm 1 Service ClusterIP cổng 8000, không có Ingress.
- Manifest: `infra/ci/mcp-mocks.yaml` trong repo app.

| Deployment / Service | Tham số | Đóng vai |
|---|---|---|
| `mcp-mock` | `--server all` | mọi hệ thống nội bộ còn lại |
| `mcp-mock-inside` | `--server inside` | Inside (HR) |
| `mcp-mock-ssc` | `--server ssc` | SSC (ticket HR) |

**Làm.** Chạy tay một lần cũng được, sau đó chuyển thành job Jenkins `agentos-mcp-mock`. Jenkinsfile mẫu nằm ở mục D-2 của `ci-factory-test-handoff.md`.
```bash
git clone -b ci <repo AgentOS> agentos && cd agentos
TAG=ci-$(git rev-parse --short HEAD)
docker build --platform linux/amd64 -f tools/mcp_mock/Dockerfile -t harbor.frt.vn/frt/agentos-mcp-mock:$TAG .
docker push harbor.frt.vn/frt/agentos-mcp-mock:$TAG
sed "s/__MCP_MOCK_TAG__/$TAG/g" infra/ci/mcp-mocks.yaml > rendered-mocks.yaml
kubectl apply --dry-run=client -f rendered-mocks.yaml
kubectl -n agentos apply -f rendered-mocks.yaml
for d in mcp-mock mcp-mock-inside mcp-mock-ssc; do kubectl -n agentos rollout status deploy/$d --timeout=120s; done
```
- Base image: `harbor.frt.vn/frt/python:3.12-slim`.
- Bước `pip install` cần PyPI hoặc mirror, giống job api.
- Lúc build, Dockerfile tự chạy `--selftest`: nếu fixture hỏng thì build fail ngay.
- Manifest đã dùng `imagePullSecrets: harbor-frt`.

**Kiểm:**
```bash
kubectl -n agentos get deploy,svc -l app.kubernetes.io/name=mcp-mock      # 3 deploy 1/1, 3 svc
kubectl -n agentos exec deploy/agentos-worker -c python -- python -c \
  "import urllib.request as u; [print(h, u.urlopen(f'http://{h}:8000/healthz', timeout=5).status) for h in ('mcp-mock','mcp-mock-inside','mcp-mock-ssc')]"
# đúng: 3 dòng, mỗi dòng 200
```

### Việc 3. Nâng cấp `agentos-mcp-gateway` (release đã có, chỉ upgrade)

Release `agentos-mcp-gateway` đã chạy trên CI từ 22/10 (helm revision 3). Lần này cần upgrade với `values.ci.yaml` mới trong repo `ci-configuration/bo/mcp-gateway`, đã merge ở MR `mcp-gateway!1`. Bản mới có 36 target trỏ vào mock ở Việc 2, cùng luật `download_file` cho `inside`/`ssc`.

**Làm sau Việc 2:**
```bash
cd agentos   # repo app nhánh ci (đã clone ở Việc 2)
git clone <ci-configuration/bo/mcp-gateway.git> cfg
CHART=infra/helm/agentos-mcp-gateway
helm template agentos-mcp-gateway $CHART -n agentos -f $CHART/values.yaml -f cfg/values.ci.yaml > /dev/null && echo "render OK"
helm upgrade --install agentos-mcp-gateway $CHART -n agentos \
  -f $CHART/values.yaml -f cfg/values.ci.yaml --atomic --timeout 5m
kubectl -n agentos rollout status deploy/agentos-mcp-gateway --timeout=120s
```
Chart đã có sẵn agentgateway v1.6.0 bên trong, không cần `helm dependency update`.

**Kiểm:**
```bash
helm -n agentos history agentos-mcp-gateway | tail -2      # có revision 4, STATUS deployed
kubectl -n agentos logs deploy/agentos-mcp-gateway --tail=100 | grep -iE 'error|invalid' || echo "log sạch"
kubectl -n agentos run mcpgw-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  -s -o /dev/null -w '%{http_code}\n' http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp
# đúng: 401 (gọi không có token thì gateway phải từ chối)
```

### Việc 4. Tài nguyên `agentos-worker`

Hiện worker chạy 3 bản, mỗi bản limit 1 CPU / 2G. Theo số đo tải, cần nâng limit lên:

| Deployment | Replicas | requests | limits |
|---|---|---|---|
| `agentos-worker` | 3 (giữ) | cpu `500m`, memory `1Gi` | cpu `2`, memory `3Gi` |

Phần này nằm trên chart/deployment, không nằm trong `env.ci`.

Kiểm thêm `max_connections` của Postgres CI. Cần ≥ 200: api 3 × 30, worker 3 × 30, cộng dự phòng.
```sql
SHOW max_connections;
```

**Kiểm:**
```bash
kubectl -n agentos get deploy agentos-worker -o jsonpath='{.spec.template.spec.containers[0].resources}{"\n"}'
```

## Xong thì báo KhoiPD

Bên AgentOS tự làm tiếp các bước sau, không cần DevOps:
- seed thư viện và 14 pack;
- nhập endpoint `ci` trỏ vào mock;
- gắn credential, publish;
- smoke test qua `https://ci-agentos.frt.vn`;
- mở cho team HR/AMS vào test.

## Rollback

| Thành phần | Lệnh |
|---|---|
| mcp-gateway | `helm -n agentos rollback agentos-mcp-gateway 3` |
| mock | `kubectl -n agentos delete -f rendered-mocks.yaml` |
| worker | bỏ 2 key vừa thêm trong Vault, đặt lại resources cũ, `kubectl -n agentos rollout restart deploy/agentos-worker` |
