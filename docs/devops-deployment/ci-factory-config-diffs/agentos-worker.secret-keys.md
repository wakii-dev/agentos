# agentos-worker — khoá SECRET cần thêm (DevOps điền, KHÔNG vào env.ci)

Đích: Secret `agentos-worker-secret` (ns `agentos`, cluster CI) — qua Vault / ExternalSecret
như các secret khác của worker. Worker đọc Secret này bằng `envFrom` (đã có sẵn trên Deployment).

| Khoá | Giá trị | Vì sao |
|---|---|---|
| `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP` | secret: DevOps điền — client secret của client **`agentos-runtime-fptshop`** trên realm `ain-dev` (Keycloak → Clients → agentos-runtime-fptshop → Credentials) | Bước gọi hệ thống bằng credential của chủ sở hữu (`skill_owner_secret`) trình JWT dịch vụ của chuỗi cho gateway (`services/runtime/tools/mcp_gateway_identity.py`). Thiếu ⇒ mọi lời gọi đó lỗi `Không lấy được danh tính nền tảng cho cổng MCP`. |
| `AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU` | secret: DevOps điền — client secret của **`agentos-runtime-long_chau`** | Như trên, chuỗi Long Châu. |

Không cần đặt `AGENTOS_KEYCLOAK_INTERNAL_URL` thêm: env.ci của worker đã có
(`https://ci-keycloak.frt.vn/realms/ain-dev`); client_id được suy ra `agentos-runtime-<chuỗi>`
(`services/runtime/keycloak_client.py`).

Kiểm (chỉ tên khoá, không in giá trị):
```bash
kubectl -n agentos get secret agentos-worker-secret \
  -o go-template='{{range $k,$v := .data}}{{$k}}{{"\n"}}{{end}}' | grep KEYCLOAK_CLIENT_SECRET_
# đúng: 2 dòng ..._FPTSHOP và ..._LONG_CHAU
```
