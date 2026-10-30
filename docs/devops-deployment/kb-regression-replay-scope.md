# KB regression replay — client scope `kb-regression-replay` (CI realm)

> Spec `docs/specs/kb-learning-loop.html` R-3 · handoff `docs/_handoff/kb-learning-loop-stage-3-replay.md`
> (§service identity) + `kb-learning-loop-stage-3-scope.md`. Cùng khuôn với scope
> `agentos-mcp-external-gateway` (`ci-mcp-external-deploy-steps.md` Việc 2).
> Không có hostname/secret thật trong file này — `<keycloak-ci>` là placeholder.

## Vì sao cần

Mỗi đêm job `kb_lifecycle` (bước `regression_replay`, chạy trên **worker**) hỏi lại các câu
đã sửa qua **cửa chat thật** `POST /kb/chat` của **api** (auth, quota, guard, redaction,
verifier, SSE). Worker không có nhân viên để đăng nhập nên hỏi bằng định danh dịch vụ của
tenant: client `agentos-runtime-<chain>` (client-credentials) xin token kèm
`scope=kb-regression-replay`. Api chỉ nhận lượt replay khi token đã verify có:

| Claim | Giá trị | Do đâu có |
|---|---|---|
| `azp` | `agentos-runtime-<chain>` | client runtime (đã có) → principal loại *service* |
| `aud` | chứa `agentos-api` | mapper `agentos-api-audience` của client runtime (đã có) |
| `chain` | `fptshop` / `long_chau` | mapper `chain-claim` của client runtime (đã có) → tenant |
| `scope` | chứa `kb-regression-replay` | **scope mới này** (attribute `include.in.token.scope=true`) |

Scope **không** có protocol mapper (không thêm audience, không thêm claim) và phải là
**OPTIONAL** — token mặc định của runtime (đọc session, MCP) không bao giờ mang nó. Thiếu
scope ⇒ run replay dừng ngay với `stop_reason=ReplayIdentityUnavailable` (không ghi 300 dòng
lỗi), không ảnh hưởng chat của nhân viên.

## Việc 1. Tạo scope trên realm CI (`ain-dev`)

**Cách A (khuyến nghị) — chạy provisioner idempotent** (GET/POST/PUT, không bao giờ xoá;
credential master-admin qua env `KC_ADMIN_USER`/`KC_ADMIN_PASS` hoặc stdin `user\npass`,
không đặt trên dòng lệnh, không in ra):

```bash
KC_URL=https://<keycloak-ci> python3 infra/keycloak/provision-kb-replay-scope.py --realm ain-dev --plan  < creds
KC_URL=https://<keycloak-ci> python3 infra/keycloak/provision-kb-replay-scope.py --realm ain-dev --apply < creds
KC_URL=https://<keycloak-ci> python3 infra/keycloak/provision-kb-replay-scope.py --realm ain-dev --plan  < creds
```

| Lần chạy | Kết quả đúng |
|---|---|
| `--plan` (đầu) | `+ create client scope kb-regression-replay` + `optional scope … on agentos-runtime-fptshop` / `…-long_chau` — `summary: 3 create, 0 update` |
| `--apply` | 3 create, 0 failed; re-plan 3 ok; 2 dòng `verified agentos-runtime-…: with scope [... kb-regression-replay ...], default [...]` (không có `kb-regression-replay`); `verify OK` |
| `--plan` (lại) | `summary: 0 create, 0 update, 3 ok, 0 failed` + 2 dòng `verified …` |

Exit 1 = có lỗi (vd scope bị gắn **Default** — gỡ tay khỏi Default rồi chạy lại; client
runtime chưa có — chạy `provision_ain_realm.py` trước). `ain-prod`: cùng lệnh, thêm
`--realm ain-prod --allow-realm ain-prod`.

**Cách B — Admin Console (nếu không chạy được script):**
1. Realm `ain-dev` → *Client scopes* → *Create client scope*: Name `kb-regression-replay`,
   Type **None**, Protocol **OpenID Connect**, *Display on consent screen* **Off**,
   *Include in token scope* **On**. Không thêm mapper nào.
2. *Clients* → `agentos-runtime-fptshop` → *Client scopes* → *Add client scope* →
   `kb-regression-replay` → **Optional**. Lặp lại cho `agentos-runtime-long_chau`.
3. Kiểm bằng `--plan` của Cách A (chỉ GET) hoặc *Client scopes → Evaluate* (mục Verify).

## Việc 2. env.ci — KHÔNG thêm key mới

Replay dùng lại đúng các key worker đã có; api không cần key mới.

| Service | Key | Đã có vì |
|---|---|---|
| worker | `AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP`, `AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU` (Secret, ESO `kv/agentos/keycloak`) | secret của client runtime mỗi chain (đọc session, MCP) |
| worker | `AGENTOS_KEYCLOAK_INTERNAL_URL` | token endpoint của realm |
| worker | `AGENTOS_API_INTERNAL_URL` (vd `http://agentos-api.agentos.svc.cluster.local:8000`) | cửa `/kb/chat` gọi trong cluster |
| api | `AGENTOS_KEYCLOAK_{ISSUER,JWKS_URL}` | verify token (đã có) |

Kiểm (chỉ đọc) key có mặt trong pod worker — in **tên**, không in giá trị:
```bash
kubectl -n agentos exec deploy/agentos-worker -- sh -c \
  'for k in AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP AGENTOS_KEYCLOAK_CLIENT_SECRET_LONG_CHAU AGENTOS_KEYCLOAK_INTERNAL_URL AGENTOS_API_INTERNAL_URL; do eval v=\$$k; [ -n "$v" ] && echo "$k=set" || echo "$k=MISSING"; done'
```
**Kết quả đúng:** 4 dòng `…=set`.

## Verify

1. `provision-kb-replay-scope.py --plan` = `0 create, 0 update, 3 ok, 0 failed` + 2 dòng `verified`.
2. Admin Console → *Clients* → `agentos-runtime-fptshop` → *Client scopes* → *Evaluate*:
   service-account user, *Scope parameter* `kb-regression-replay` → *Generated access token*
   có `"scope": "… kb-regression-replay …"`, `"chain": "fptshop"`, `aud` chứa `agentos-api`;
   bỏ scope parameter → `scope` **không** chứa `kb-regression-replay`.
3. Sau bản deploy có kb-learning-loop: một run replay (job đêm `kb_lifecycle`, hoặc nút
   chạy ngay của màn chất lượng KB khi có) → run có kết quả từng ca, **không** `stop_reason=ReplayIdentityUnavailable`; log api
   có `kb chat: regression replay turn for tenant <chain>`.
