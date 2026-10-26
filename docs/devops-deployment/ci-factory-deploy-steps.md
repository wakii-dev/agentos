# Đưa 14 nhân viên số (DW) lên CI để test: các bước cho DevOps

> **Cluster:** CI, namespace `agentos`. **Repo app:** nhánh `ci` @ `e380bc43` trở lên.
> **Thời gian:** khoảng 1–2 giờ, tính cả lần đầu tạo job mock.
> **Chi tiết:** từng lệnh, lý do và cách kiểm sâu hơn nằm ở `docs/devops-deployment/ci-factory-test-handoff.md` (mã bước D-1…D-5, K-1 được ghi trong ngoặc ở từng bước).
> **Không có secret trong tài liệu này.** Secret đi qua Vault/Secret của cluster, không đưa vào `env.ci` hay repo.

## Tổng quan: chỉ có 1 service mới

| Service | Hiện trạng trên CI (kiểm ngày 2026-10-26) | Việc cần làm |
|---|---|---|
| `agentos-ui-v2`, `agentos-bff` | ✅ đã chạy commit `e380bc43` | không |
| `agentos-api`, `agentos-worker` | ❌ còn commit cũ `c1a402b9`; ConfigMap chưa có key mới | **Bước 1:** build + deploy lại |
| `agentos-mcp-gateway` | đã có (helm release rev 3, ngày 22/10) | **Bước 3:** `helm upgrade` với values mới |
| `mcp-mock`, `mcp-mock-inside`, `mcp-mock-ssc` | ❌ chưa có, **đây là service mới** | **Bước 2:** build image + apply |
| Secret `agentos-worker-secret` | ❌ thiếu 2 key | **Bước 4** |
| Keycloak `ain-dev` | ❌ thiếu client runtime, user test | **Bước 5** (Keycloak admin) |

Làm theo đúng thứ tự 1 → 6. Bước nào cũng có phần **Kiểm**; chỉ sang bước sau khi phần Kiểm ra đúng kết quả.

---

## Bước 1. Deploy lại `agentos-api` và `agentos-worker` (D-1, D-3)

**Làm:** chạy 2 job Jenkins đang có của api và worker, build từ nhánh `ci` (commit `e380bc43` trở lên). Bước deploy sẽ render lại ConfigMap từ `env.ci`, các key mới đã có từ 2 MR config đã merge (`agentos-api!4`, `agentos-worker!3`).

**Chỉnh tài nguyên trên deployment.** Phần này không nằm trong `env.ci` nên phải chỉnh riêng:

| Deployment | Replicas | CPU request / limit | RAM request / limit |
|---|---|---|---|
| `agentos-worker` | 3 | 1 / 2 | 2Gi / 3Gi |
| `agentos-api` | 2–3 (giữ nguyên 3 cũng được) | như hiện tại | như hiện tại |

Pool PG đổi từ 10 lên 30. Với 3 pod api, Postgres CI cần `max_connections` ≥ khoảng 200 (api 3×30 + worker 3×30 + dự phòng). Hãy kiểm lại `max_connections` của PG CI.

**Kiểm:**
```bash
kubectl -n agentos get deploy agentos-api agentos-worker \
  -o 'custom-columns=NAME:.metadata.name,COMMIT:.metadata.annotations.arch-vision\.frt/commit,READY:.status.readyReplicas'
# COMMIT phải là e380bc43… (hoặc mới hơn)
kubectl -n agentos get cm agentos-api-config -o jsonpath='{.data.AGENTOS_PLATFORM_ENVIRONMENT} {.data.AGENTOS_DB_POOL_MAX_SIZE}{"\n"}'
# kết quả đúng: ci 30
kubectl -n agentos logs deploy/agentos-api --tail=300 | grep -iE 'traceback|migration.*fail' || echo "log sạch"
```

---

## Bước 2. Service mới: mock MCP (D-2)

Mock đóng vai các hệ thống nội bộ (RSA, POS, Bravo, Jira, IAM, Inside, SSC, …) cho tới khi các team cung cấp endpoint thật. Phần này gồm 1 image và 3 Deployment, mỗi Deployment kèm 1 Service ClusterIP cổng 8000, **không có Ingress**.

| Deployment / Service | Tham số chạy | Đóng vai |
|---|---|---|
| `mcp-mock` | `--server all` | mọi hệ thống nội bộ còn lại |
| `mcp-mock-inside` | `--server inside` | Inside (HR) |
| `mcp-mock-ssc` | `--server ssc` | SSC (ticket HR) |

**Làm.** Có thể làm tay một lần cho đợt test, rồi chuyển thành job Jenkins `agentos-mcp-mock` sau. Jenkinsfile mẫu ở mục D-2 của handoff.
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
- Image dùng base `harbor.frt.vn/frt/python:3.12-slim`.
- Bước `pip install` cần PyPI hoặc mirror, giống job api.
- Lúc build, Dockerfile tự chạy `--selftest`. Nếu fixture hỏng thì build fail ngay.

**Kiểm:**
```bash
kubectl -n agentos get deploy,svc -l app.kubernetes.io/name=mcp-mock     # 3 deploy READY 1/1, 3 svc
kubectl -n agentos exec deploy/agentos-worker -c python -- python -c \
  "import urllib.request as u; [print(h, u.urlopen(f'http://{h}:8000/healthz', timeout=5).status) for h in ('mcp-mock','mcp-mock-inside','mcp-mock-ssc')]"
# kết quả đúng: mỗi dòng in 200
```

---

## Bước 3. Nâng cấp `agentos-mcp-gateway` (D-5)

`values.ci.yaml` trong repo `ci-configuration/bo/mcp-gateway` đã có bản mới (MR `mcp-gateway!1` đã merge). Bản mới có 36 target trỏ vào mock, cùng luật `download_file` cho `inside`/`ssc`. Chart lấy từ repo app.

**Làm:**
```bash
cd agentos   # repo app, nhánh ci (đã clone ở Bước 2)
git clone <ci-configuration/bo/mcp-gateway.git> cfg
CHART=infra/helm/agentos-mcp-gateway
helm template agentos-mcp-gateway $CHART -n agentos -f $CHART/values.yaml -f cfg/values.ci.yaml > /dev/null && echo "render OK"
helm upgrade --install agentos-mcp-gateway $CHART -n agentos \
  -f $CHART/values.yaml -f cfg/values.ci.yaml --atomic --timeout 5m
kubectl -n agentos rollout status deploy/agentos-mcp-gateway --timeout=120s
```
Chart đã có sẵn agentgateway v1.6.0 bên trong, không cần `helm dependency update` và không kéo gì từ internet.

**Kiểm:**
```bash
helm -n agentos history agentos-mcp-gateway | tail -2            # có revision mới, STATUS deployed
kubectl -n agentos logs deploy/agentos-mcp-gateway --tail=100 | grep -iE 'error|invalid' || echo "log sạch"
kubectl -n agentos run mcpgw-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  -s -o /dev/null -w '%{http_code}\n' http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp
# kết quả đúng: 401 (gọi không có token thì gateway phải từ chối)
```

---

## Bước 4. Secret cho worker (D-4) — DevOps + Keycloak admin

**Làm:** thêm 2 key vào Secret `agentos-worker-secret` qua Vault. Giá trị là client secret của 2 client tạo ở Bước 5:
- `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP` ← client secret của `agentos-runtime-fptshop`
- `AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU` ← client secret của `agentos-runtime-long_chau`

Sau đó: `kubectl -n agentos rollout restart deploy/agentos-worker`.

**Kiểm** (chỉ in tên key, không in giá trị):
```bash
kubectl -n agentos get secret agentos-worker-secret -o json \
  | python3 -c "import json,sys; print([k for k in json.load(sys.stdin)['data'] if 'KEYCLOAK_CLIENT_SECRET' in k])"
# kết quả đúng: 2 tên key ở trên
```

---

## Bước 5. Keycloak `ain-dev` (K-1) — Keycloak admin

**Client dịch vụ.** Chạy script có sẵn, `--plan` trước, rồi `--apply` khi plan đúng:
```bash
python infra/keycloak/provision_ain_realm.py --plan
python infra/keycloak/provision_ain_realm.py --apply
```
Script tạo `agentos-runtime-fptshop` và `agentos-runtime-long_chau` ở dạng confidential, service account bật, kèm 2 mapper: audience `agentos-api` và claim `chain`. Cách chạy: runbook `identity-access-runbook.md` bước IA-1.

**User test.** Đây là user cục bộ của realm, có mật khẩu, không đi qua SSO. Mỗi user thuộc đúng 1 group. Role là **client role của `agentos-api`**:

| Username | Group | Client role `agentos-api` |
|---|---|---|
| `admin.platform` | `/chains/long_chau` | `platform.admin`, `workflow.publish` |
| `finance.lead` | `/chains/fptshop` | `finance.tax_lead`, `finance.operator` |
| `finance.approver` | `/chains/fptshop` | `finance.approver` |
| `lc.operator` | `/chains/long_chau` | `finance.operator`, `finance.tax_lead` |
| `lc.approver` | `/chains/long_chau` | `finance.approver` |
| `hr.operator` | `/chains/fptshop` | `hr.operator` |
| `hr.approver` | `/chains/fptshop` | `hr.approver` |
| `hr.lead` | `/chains/fptshop` | `hr.lead` |
| `khoipd` | `/chains/fptshop` | `platform.admin`, `workflow.publish` |

Mật khẩu do Keycloak admin đặt. Gửi mật khẩu cho bên AgentOS (KhoiPD) qua kênh secret, **không** gửi qua chat thường.

**Kiểm:** đăng nhập `https://ci-agentos.frt.vn` bằng từng user, rồi mở `https://ci-agentos.frt.vn/bff/api/auth/me`. `roles` và `tenant_id` phải đúng như bảng.

---

## Bước 6. Mạng tới aegis (Inside/Long Châu)

Bản mới có transport `aegis` cho tool nghỉ phép Inside/LC. Trên kind, NetworkPolicy đã từng chặn api gọi aegis.

**Làm:** nếu namespace `agentos` có NetworkPolicy egress thì mở cho `agentos-api` và `agentos-worker` ra host aegis (host đang cấu hình trong `env.ci` của nhánh `feat/v3-mcp-aegis-inside`). Nếu không có NetworkPolicy egress thì bỏ qua bước này.

**Kiểm:**
```bash
kubectl -n agentos get networkpolicy
kubectl -n agentos logs deploy/agentos-api --tail=300 | grep -i aegis | grep -iE 'timeout|refused|error' || echo "không lỗi aegis"
```

---

## Xong thì báo bên AgentOS (KhoiPD)

Bên AgentOS chạy tiếp, không cần DevOps:
- seed thư viện và 14 pack;
- nhập endpoint `ci` trỏ vào mock;
- gắn credential, publish;
- smoke test qua `https://ci-agentos.frt.vn`;
- rồi mở cho team HR/AMS vào test.

Nếu sau đó cần cài lại pack để publish các bản của FPTShop thì chạy trong pod api; lệnh nằm ở bước S-1/3b của handoff.

## Rollback

| Thành phần | Lệnh |
|---|---|
| api / worker | chạy lại job Jenkins với commit trước, hoặc `kubectl -n agentos rollout undo deploy/agentos-api` (tương tự cho worker) |
| mcp-gateway | `helm -n agentos rollback agentos-mcp-gateway <revision trước>` |
| mock | `kubectl -n agentos delete -f rendered-mocks.yaml` (không service nào khác phụ thuộc mock ngoài gateway) |
