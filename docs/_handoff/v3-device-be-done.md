# v3-device-be — stage done (slice `device-be`, wave 2)

> Spec: `docs/specs/v3-device-execution.html` (B duyệt 2026-10-17 18:21) · Outcome **O-1, O-3, O-4, O-5, O-6** phía server
> Orchestrator: `docs/_handoff/v3-teach-byot-device.md` · Nhánh `feat/v3-golden2-leave-cowork` · **KHÔNG commit, KHÔNG push**
> Trạng thái: **DONE** (exit gate xanh — §5). Wave 1 để lại §2–§5 rỗng; wave 2 hoàn tất phần server để E2E thật chạy được.

---

## 0. Đọc 3 điều này trước

**(a) ⛔ API KHÔNG BOOT ĐƯỢC đến khi IR-D1 được áp.** `services/api/app.py:481` đã
`include_router(routes_devices.router)` nhưng `services/api/permissions.py` **chưa** đăng ký
`devices.link` / `devices.manage`. `require_permission` raise **lúc import**, nên `deploy-fast.sh api`
hiện tại sẽ crash-loop. Bằng chứng (chạy 2026-10-17 20:02):

```
$ AGENTOS_DB_URL=… .venv/bin/python -c "import services.api.app"
ValueError: require_permission: unknown permission 'devices.link'; must be in PERMISSIONS ([...])
  services/api/routes_devices.py:88 → services/api/auth.py:470
```

Đây là hành vi **đúng** (route có quyền chưa đăng ký thì không được boot im lặng mà không có gate),
nên cách sửa là áp IR-D1, không phải nới `require_permission`.

**(b) Hợp đồng WSS ≠ tên frame trong prompt điều phối.** `contracts/schemas/edge-frame.schema.json`
chốt **đúng 10 loại frame**, `additionalProperties:false`. Không có `progress`/`result`/`awaiting_login`/`ping`.
Ánh xạ bắt buộc:

| Prompt gọi là | Trên dây thật là | Ghi chú |
|---|---|---|
| `progress` | `job` với `job.status="running"` | cùng body `edge-job.schema.json` cả 2 chiều |
| `result` | `job` với `job.status ∈ {succeeded, failed}` + `result_ref` | bytes **không** đi qua kênh điều khiển |
| `awaiting_login` | `job` với `status="degraded"`, `degrade_reason="login_required"` | job chờ người, không phải lỗi |
| `ping` | `heartbeat` | `jobs_in_flight` tuỳ chọn |

**(c) Credential trên kênh là DEVICE CREDENTIAL (EdDSA), không phải token Keycloak.**
Prompt wave 2 ghi "xác thực JWT Keycloak". Bốn nguồn độc lập nói khác, và chúng thắng:

| Nguồn | Nói gì |
|---|---|
| ADR-0066 §3 | bootstrap token → **device credential = JWT ký EdDSA** bằng `AGENTOS_EDGE_SIGNING_KEY`, ràng buộc pubkey máy; **cấm HMAC** (A7) |
| ADR-0066 §5 | thu hồi ⇒ **device credential vào denylist**; DDL có `edge_device_denylist(credential_kid)` |
| `contracts/openapi/agentos-core.yaml` | `DeviceEnrollResponse` **bắt buộc** `device_credential` + `credential_kid` + `server_signing_pubkey` + `gateway_url` |
| `apps/cowork/src-tauri/src/edge.rs:9,291` | host gửi `Authorization: Bearer <device_credential>` |

**Keycloak vẫn là cổng của CON NGƯỜI**, chỉ ở chỗ khác: `POST /devices/pairings` + `POST /devices/enroll`
đều chạy dưới token Keycloak (`require_permission(devices.link)`), và credential chỉ được cấp cho người đã
xác thực + đã redeem pairing token dùng-1-lần; `sub` của người đó nằm trong credential và được so với
`edge_devices.user_sub` ở socket (BYOT). Gateway giữ **public key**, nên pod verify được mà không mint được.
`auth.rs::TokenVerifier` (Keycloak RS256 + JWKS) **giữ lại** nhưng **không** nằm trên kênh — một cửa chỉ
nhận đúng một loại credential (xem TD trong §6).

---

## 1. Vị trí trong harness (rules §0)

| Thành phần | Việc | Code |
|---|---|---|
| Governance | danh tính máy, pairing, duyệt capability, thu hồi | `services/api/routes_devices.py`, `services/runtime/devices/{pairings,registry}.py` |
| Security | credential EdDSA, policy pack đã ký, challenge ed25519, denylist, deny mặc định | `services/runtime/devices/{credentials,policy_pack,denylist,enrolment}.py`, `services/edge-gateway/src/auth.rs` |
| Orchestration | placement=device → outbox → kết quả → bước sau | `services/runtime/activities/edge_dispatch.py`, `services/runtime/devices/jobs.py`, `services/edge-gateway/src/channel.rs` |
| Observability | `agentos_edge_*`, audit mọi pairing/enroll/revoke/job | `services/edge-gateway/src/metrics.rs`, `audit_events` |

Fix ở **tầng generic**: không có một dòng nào theo use case; pack mẫu tên generic (`device-sample`),
origin cho policy pack đọc từ `portal_catalog` (registry sẵn có của nền tảng), không hardcode cổng nào.

---

## 2. Files changed

### Tạo mới (wave 2)

| File | LOC | Vai trò |
|---|---|---|
| `services/runtime/devices/config.py` | 206 | **chỗ DUY NHẤT** đọc env của tầng device (khớp allowlist `*config.py` của guardrail §6.3) |
| `services/runtime/devices/credentials.py` | 203 | ký/verify device credential EdDSA + `sign_bytes` cho policy pack (một khoá, một chỗ) |
| `services/runtime/devices/pairings.py` | 257 | bootstrap token 10 phút, dùng 1 lần, buộc vào người xin |
| `services/runtime/devices/enrolment.py` | 237 | cả `POST /devices/enroll` trong MỘT transaction |
| `services/runtime/devices/policy_pack.py` | 348 | build + ký + publish + đọc pack đang hiệu lực |
| `services/runtime/devices/denylist.py` | 102 | `edge_device_denylist` — một chủ sở hữu |
| `services/api/_devices_shapes.py` | 196 | body + projection + error map (tách để `routes_*.py` ≤ 400 LOC) |
| `services/runtime/migrations/edge_pairing_display.py` | 51 | ALTER idempotent: `edge_pairings.display_name` (IR-D5) |
| `services/runtime/workforce_seed/packs/device-sample.json` | 140 | pack mẫu: 1 bước máy + 1 bước server |
| `services/edge-gateway/tests/edge_connect.rs` | 490 | E2E kênh thật: credential → challenge → hello+pack → job → report → revoke |
| `services/tests/test_de_enrolment.py` | 555 | pairing/credential/policy/page/revoke (22 test) |
| `services/tests/test_de_schedule_and_pack.py` | 296 | O-5 lịch chạy + pack mẫu (10 test) |

### Sửa (wave 2)

| File | LOC | Thay đổi |
|---|---|---|
| `services/api/routes_devices.py` | 325 | **viết lại theo hợp đồng**: `+POST /devices/pairings`, `enroll` theo `DeviceEnrollRequest/Response`, `GET /devices` → `DevicePage`, `POST /{id}/revoke` → **`PATCH /{id}`**, giữ `/devices/jobs/{id}/retry` + `/devices/jobs/waiting` |
| `services/api/_devices_internal.py` | 236 | device read trả thêm `credential_kid` + **`policy_pack`**; credential bị denylist ⇒ trả `status:"revoked"` |
| `services/runtime/devices/registry.py` | 465 | `+credential_kid` trong read; `+set_credential_kid`, `+update_device`; `list_devices(cursor=)`; `revoke` thêm denylist + retire pack |
| `services/runtime/devices/ids.py` | 120 | `+pair_…`, `+dck_…`, `+mint_pairing_token`, `+token_fingerprint` |
| `services/runtime/devices/__init__.py` | 133 | export tầng mới |
| `services/runtime/activities/edge_dispatch.py` | 394 | **O-5**: actor qua `session_runner_gate.resolve_run_actor(ctx)` rồi mới tới `runs.initiator` |
| `services/edge-gateway/src/auth.rs` | 687 | `+CredentialVerifier` (EdDSA, public-key-only) + `CredentialClaims` + 2 AuthError mới |
| `services/edge-gateway/src/channel.rs` | 839 | credential thay token; kiểm `device_id` + `jti` vs `credential_kid`; `hello` mang pack đã ký; `approval_request` → `approval_result{rejected}` giữ kênh; `revoke.kid` = **credential_kid** (bug wave 1) |
| `services/edge-gateway/src/core.rs` | 349 | `DeviceRecord` `+credential_kid` `+policy_pack: Option<PolicyPack>` |
| `services/edge-gateway/src/config.rs` | 592 | `+AGENTOS_EDGE_SIGNING_PUBKEY` (required), `+CREDENTIAL_{ISSUER,AUDIENCE}`; Keycloak vars thành optional; **`DEFAULT_CORE_API_URL` 8080 → 8000** |
| `services/edge-gateway/Cargo.toml` | — | `jsonwebtoken` `default-features=false, features=["rust_crypto"]` — **bắt buộc**, xem §6 P0-2 |
| `services/tests/_de_support.py` | 289 | `+device_env`, `+device_keypair`, `+edge_signing_key_b64`, `+ensure_pairing_schema`, `+link_machine` |
| `services/tests/test_de_devices_api.py` | 340 | chuyển sang luồng pairing + `PATCH` + `DevicePage` (test cũ pin shape trái hợp đồng) |
| `services/tests/test_de_gateway_contract.py` | 319 | 1 dòng: revoke qua `PATCH` |

**Không chạm**: `contracts/**`, `infra/**`, `services/api/permissions.py`, `services/api/app.py`,
`services/runtime/workflow.py`, `services/runtime/migrations/__init__.py`, `apps/cowork/**`,
`services/ui-v2/**`, `docs/architecture/**`. Không chạm `kind-ho-agentops`, không chạm port 5433.

---

## 3. HỢP ĐỒNG — chính xác theo byte

### 3.1 HTTP: liên kết máy (2 bước, theo `contracts/openapi/agentos-core.yaml`)

```http
POST /devices/pairings          Authorization: Bearer <Keycloak>   perm devices.link
  → 201 {"pairing_id":"pair_<16hex>",
         "deep_link":"rai-cowork://pair?code=<token>",
         "expires_at":"2026-10-17T12:10:00Z"}          # ĐÚNG 3 field (addProps:false)
  body: {"display_name":"MacBook của Khôi", "requested_caps":["replay_web"]?}
```

* `token` = `secrets.token_urlsafe(32)`; **chỉ** nằm trong `deep_link`. DB giữ `sha256(token)` hex.
* TTL 10 phút (`AGENTOS_EDGE_PAIRING_TTL_MINUTES`, 1–60). Hết hạn/đã dùng ⇒ **409**; của người khác ⇒ **404**.

```http
POST /devices/enroll            Authorization: Bearer <Keycloak>   perm devices.link
  body: {"pairing_token":"<token>",
         "pubkey_ed25519":"<base64url 32 byte, 43 ký tự>",
         "os_info":{"os","ver","arch","app_version","ext_version"}?,
         "proof":"<base64url Ed25519 sig>"}            # addProps:false ⇒ capabilities/user_sub ⇒ 422
  → 201 {"device_id":"dev_<16hex>", "status":"active",
         "approved_caps":["record_web","replay_web"],
         "device_credential":"<JWT EdDSA>", "credential_kid":"dck_<16hex>",
         "expires_at":"<ISO8601 Z>",
         "gateway_url":"wss://agentos.test:8443/edge/connect",
         "server_signing_pubkey":"<base64url 32 byte>"}
```

* **`proof`** = Ed25519 over **`pairing_token ‖ sub`** (nối byte thô, không separator), base64url **không
  padding**. Hai cài đặt, một định nghĩa: `devices/enrolment.py::enrol_proof_payload` ↔
  `apps/cowork/src-tauri/src/device.rs::enroll_proof_payload`. Sai ⇒ **403** và pairing **không bị tiêu**.
* `capabilities` lấy từ **pairing** (người xin), không từ body máy.

```http
GET   /devices?scope=mine|tenant&include_revoked=&limit=&cursor=
  → 200 {"items":[Device], "next_cursor":"<base64url(created_at ISO)>|null", "has_more":bool}
GET   /devices/{device_id}        → 200 Device        (của người khác ⇒ 404)
PATCH /devices/{device_id}        → 200 Device
  body: {"status":"revoked"?, "display_name":?, "capabilities":[…]?, "reason":?}
```

`Device` = **đúng 12 field** (`additionalProperties:false`):
`device_id · display_name · user_sub · os_info · capabilities · status · credential_kid · pubkey_fp ·
last_seen_at · created_at · revoked_at · revoke_reason`.
**KHÔNG** có `tenant_id`, `revoked_by`, `online`, `pubkey_ed25519`, `cancelled_jobs` (xem IR-D2 cho `online`).

O-4 (ngoài hợp đồng OpenAPI — IR-D4): `POST /devices/jobs/{job_id}/retry` → `EdgeJob` (wire shape);
`GET /devices/jobs/waiting` → `{"items":[…]}`.

### 3.2 Device credential (JWT EdDSA)

```
header  {"alg":"EdDSA","typ":"JWT","kid":"<AGENTOS_EDGE_SIGNING_KID>"}     # kid = khoá KÝ
claims  {"iss":"agentos-edge",              # pinned 2 phía
         "aud":"agentos-edge-gateway",      # pinned 2 phía
         "sub":"<user_sub>",                # so với edge_devices.user_sub  (BYOT)
         "iat":…, "exp":…,                  # TTL mặc định 720 h
         "jti":"dck_<16hex>",               # = edge_devices.credential_kid
         "device_id":"dev_<16hex>",         # so với device_id trên query string
         "tenant_id":"…", "pubkey_fp":"<sha256 hex>",
         "caps":["replay_web",…]}           # CHỈ để máy hiển thị — KHÔNG phải authorisation
```

* Ký bằng `AGENTOS_EDGE_SIGNING_KEY` (seed Ed25519 32 byte, base64url) — **chỉ core có**.
  Gateway nhận `AGENTOS_EDGE_SIGNING_PUBKEY` (public) ⇒ verify được, **không mint được**.
* Gateway (`channel.rs::authorize`) kiểm 5 việc, thứ tự: (1) chữ ký + `iss`/`aud`/`exp`;
  (2) `claims.device_id == device_id` trên query ⇒ `CredentialDeviceMismatch`;
  (3) `device.is_usable()` (active + đủ owner/key); (4) `claims.sub == row.user_sub` ⇒ `NotOwner`;
  (5) `claims.jti == row.credential_kid` ⇒ `CredentialSuperseded`.
  Nhờ (5) mà **enrol lại / thu hồi có hiệu lực NGAY**, không chờ `exp`.
* `caps` **không** được đọc để phân quyền: `jobs.lease_next` đọc lại `edge_devices.capabilities` mỗi lần
  lease, nên rút quyền có hiệu lực từ job kế tiếp.

### 3.3 WSS `/edge/connect` — luồng thật

```
device                                                    gateway
  GET /edge/connect?device_id=dev_…   Bearer <device_credential>
                                     ─────────►  authorize() (5 bước trên) · sai ⇒ 401, KHÔNG upgrade
  ◄── {"v":1,"t":"challenge","nonce":"<base64url 32B>","lease_hint":"lease_<16>"}
  ── {"v":1,"t":"auth","sig":"<base64url Ed25519(nonce‖lease_hint)>",
      "last_seq_in":?,"last_seq_out":?} ─────►  verify_strict · sai ⇒ close 4001
  ◄── {"v":1,"t":"hello","lease_id":"lease_…","policy_pack":{…đã ký…},
       "resume_from":0,"server_time":"…"}
  ◄── {"v":1,"t":"job","seq":N,"job":{EdgeJob}}            ← outbox tick (core.lease)
  ── {"v":1,"t":"job","seq":N,"job":{…status:running|succeeded|failed|degraded…}} ─►  core.report
  ── {"v":1,"t":"heartbeat","sent_at":?,"jobs_in_flight":?} ─►
  ── {"v":1,"t":"approval_request",…} ────────►
  ◄── {"v":1,"t":"approval_result","seq":M,"job_id":"ej_…","decision":"rejected",
       "decision_hash":"<echo>","reason":"Chưa bật duyệt trên máy…"}   # fail-closed, GIỮ kênh
  ◄── {"v":1,"t":"revoke","device_id":"dev_…","kid":"dck_…","reason":"device revoked"} ─► close 4003
```

* **Chữ ký `auth.sig`** = Ed25519 over `nonce ‖ lease_hint` (nối **chuỗi thô**, `lease_hint` bỏ nếu null),
  base64url (nhận cả có/không padding, cả standard alphabet). `lease_hint` đổi mỗi lần kết nối ⇒ chống replay.
* **Cơ chế nhận job (đã chọn, ghi rõ): gateway PULL theo timer** — `core.lease` →
  `POST /internal/edge/devices/{id}/lease` mỗi `AGENTOS_EDGE_OUTBOX_POLL_MS` (mặc định 1000 ms, dải 50–10000),
  **một lần cho mỗi máy đang gắn**. Đây là **outbox per-device** của ADR-0066 §4; **không** dùng Redis stream +
  consumer group (A8) vì competing-consumer không route được job tới đúng pod đang giữ WSS. Hệ quả tốt:
  gateway không cần đường thông báo vào, không cần DB connection.
* **Revoke ≤ 5 s**: `presence` poll mỗi `AGENTOS_EDGE_PRESENCE_INTERVAL_SECS` (mặc định 3; **dải cứng 1–5**,
  ngoài dải ⇒ process không start). Reply `{"active":false}` ⇒ gửi `revoke` rồi close. `revoke.kid` =
  **`credential_kid`** (máy xoá secret theo khoá này).
* Close code: `4001` sai chữ ký · `4003` máy không active · `4401` credential sai/không phải chủ ·
  `4408` quá hạn handshake · `1001` core không với được / lỗi protocol.
* Server **không** nhận `challenge`/`hello`/`revoke`/`policy_pack` từ máy ⇒ protocol error.

### 3.4 Policy pack (ký Ed25519)

* **Payload ký** = pack **bỏ member `signature`**, serialise canonical:
  `json.dumps(body, sort_keys=True, separators=(",",":"), ensure_ascii=False)`.
  Hai cài đặt: `devices/policy_pack.py::{canonical_json,signing_payload}` ↔
  `apps/cowork/src-tauri/src/policy.rs::{canonical_json,signing_payload}`.
  `ensure_ascii=False` là bắt buộc — tên thư mục tiếng Việt sẽ làm verify fail nếu escape.
* `signature = {"alg":"Ed25519","kid":"<signing kid>","sig":"<base64url unpadded>"}`.
* Pack mặc định khi enrol: `grants: []` (chưa thư mục nào tới khi người dùng chọn bằng hộp thoại native) ·
  `allowlist.origins` = origin lấy từ `portal_catalog.login_url` của tenant · `max_level: 2` (L3+ không bao giờ
  auto-approve trên máy) · `approval.write_effects` = `ask` nếu máy có `file.write`, ngược lại `deny` ·
  `rules: []` · `expires_at` = +24 h (`AGENTOS_EDGE_POLICY_TTL_HOURS`).
* `policy_version` **monotonic per scope** (`MAX+1` đọc từ bảng, không nhận từ caller); publish mới ⇒
  pack cũ `retired` trong cùng transaction. Scope ưu tiên: device → user → tenant, **không merge**.
* **Không có pack ⇒ `hello.policy_pack = null` ⇒ máy từ chối mọi job** (fail-closed). Gateway log
  `warn` + đếm `agentos_edge_job_events_total{event="policy_missing"}` để không "deny mà không ai biết".

### 3.5 Internal (gateway ↔ core) — `Bearer BROWSER_WORKER_INTERNAL_TOKEN`

| Endpoint | Reply |
|---|---|
| `GET /internal/edge/devices/{id}` | `{device_id,tenant_id,user_sub,pubkey_ed25519,pubkey_fp,credential_kid,status,capabilities,policy_pack}` · máy lạ ⇒ `{device_id,status:"unknown"}` · credential bị denylist ⇒ `{device_id,status:"revoked"}` |
| `POST …/{id}/presence` | `{device_id,active:bool}` — `false` = đóng socket |
| `POST …/{id}/lease` body `{lease_id,lease_pod}` | `{job:EdgeJob|null}` (đã projection qua `jobs.to_wire`, 16 field hợp đồng) |
| `POST /internal/edge/jobs/{id}/report` body `{device_id,status,seq?,result_ref?,error?,degrade_reason?,policy_version?,decision_hash?}` | `{accepted:bool, job?:EdgeJob}` |

### 3.6 Bước `placement=device` trong definition (câu trả lời đầy đủ)

```json
{ "id": "read_file_on_device", "type": "activity", "activity": "edge_dispatch",
  "retry_policy": {"max_attempts": 0, "initial_interval_s": 60, "max_interval_s": 900},
  "inputs": {"run_id":"${run_id}", "step_id":"read_file_on_device",
             "kind":"file_read",            // 1 trong 5: replay_web|record_web|file_read|file_write|desktop_action
             "path":"${file_name}", "filename":"${file_name}", "timeout_s": 43200} }
```

* **Không phải step type mới** (AD-11): từ vựng step đóng vẫn y nguyên, placement nằm ở tên activity —
  đúng như `mcp_call`. **Không có `kind:"op"`**: máy người dùng không chạy interpreter.
* **Cách workflow chờ (không chạy lại bước đã xong).** `edge_dispatch` poll `edge_jobs` tối đa
  `MAX_WAIT_SECONDS` (25 phút, có heartbeat) rồi **raise**:

| Tình huống | Raise | Temporal retry? |
|---|---|---|
| chưa có máy nào online | `EdgeStepWaiting("awaiting_device")` | có |
| cổng đòi OTP (`degrade_reason=login_required`) | `EdgeStepWaiting("awaiting_login")` | có |
| thiếu grant thư mục (`grant_miss`) | `EdgeStepWaiting("awaiting_grant")` | có |
| **không máy nào của người đó có capability** | `EdgeStepGrantMissing` (⊂ `ValueError`) | **không** (chờ bao lâu cũng vô ích) |
| job `failed` / quá `timeout_at` | `EdgeDispatchError` | có, có chặn |
| máy báo `succeeded` nhưng `result_ref` sai key server cấp | `EdgeDispatchError(reason="bad_result")` | — |

  Temporal chạy lại **activity đó**, nó tìm thấy **đúng job cũ** (`UNIQUE (run_id, step_id)` +
  `create_or_reuse` dùng `ON CONFLICT DO NOTHING`) rồi chờ tiếp. Các bước **đã xong** là activity đã
  completed trong history của workflow ⇒ **không chạy lại**. Vì vậy **không cần sửa `workflow.py`** —
  IR net-zero dòng — `services/runtime/workflow.py` vẫn **đúng 2547 LOC** (đã `wc -l` lại). `max_attempts: 0` (unlimited) là DATA trong definition; mặc định 3
  (~90 phút) không đủ cho lịch qua đêm.
* Trả về khi thành công: `{ok, job_id, device_id, kind, status, object_key, sha256, bytes, result_ref}` —
  `object_key` phẳng để bước sau bind `${<step>.object_key}`.

### 3.7 O-5 — lịch chạy có bước máy

`ScheduledRunWorkflow` đóng `runs.initiator = "scheduler"` (machine marker). `edge_dispatch._resolve_run`
giờ lấy chủ sở hữu theo thứ tự:

1. `session_runner_gate.resolve_run_actor(ctx)` → `_on_behalf_of` (người **đặt lịch**, do
   `schedule_identity`/`stamp_schedule_actor` đóng vào run inputs) — **cùng helper** mà BYOT session reads dùng,
   nên một run không thể "dùng phiên của A trên máy của B";
2. `runs.initiator` (`user:<sub>`) cho luồng chạy tay;
3. không có cả hai ⇒ `EdgeDispatchError(reason="no_owner")` **fail loud** (không bao giờ "chạy cho ai cũng được").

Máy tắt lúc 07:00 ⇒ job `queued`, step `awaiting_device`; mở máy lúc 09:00 ⇒ **đúng job đó** được lease.
`"scheduler"` không bao giờ được coi là người (`_person()` lọc).

---

## 4. INTEGRATION REQUESTS (chỉ orchestrator áp)

### IR-D1 — `services/api/permissions.py` · ⛔ **P0, API không boot được nếu thiếu**

Thêm 1 import + 1 dòng splice, đúng khuôn 3 domain đã có (`workforce`/`skill`/`lifecycle`):

```python
# dòng ~38, cạnh các import cùng loại
from ._device_permissions import device_permissions
```
```python
# trong _PERMISSION_LIST, sau dòng 290 `*lifecycle_permissions(Permission, _ALL_ROLES),`
    # ── Máy đã liên kết (spec v3-device-execution O-1/O-6, ADR-0066 §2) ───────
    *device_permissions(Permission, _ALL_ROLES),
```

Kết quả: `devices.link` (open_to_all — liên kết máy của chính mình là self-service) và `devices.manage`
(admin_floor, chỉ `platform.admin` — IT). Factory + metadata đã nằm sẵn ở `services/api/_device_permissions.py`;
`services/tests/_de_support.py::register_device_permissions` gọi **đúng factory đó**, nên roles/labels đã
được test với giá trị sẽ ship.
Verify: `AGENTOS_DB_URL=… .venv/bin/python -c "import services.api.app"` không raise.

### IR-D2 — `contracts/openapi/agentos-core.yaml` (additive, 2 việc nhỏ)

1. `Device`: thêm `online: {type: boolean}` (derived server-side từ `last_seen_at` > NOW()-60s).
   Hiện `additionalProperties:false` nên server **đang phải cắt** field này, trong khi O-1 yêu cầu Portal
   hiện "trạng thái online". Tới khi có, FE suy từ `last_seen_at` (đã trả).
2. `DevicePage` thiếu `additionalProperties` (các schema khác có `false`) — thống nhất cho khỏi lệch.
3. Hai mô tả trỏ path không tồn tại, nên sửa cho khỏi dẫn người đọc sai:
   `DeviceCapability.description` → `services/runtime/devices/capabilities.py` (đang ghi `…/edge/capabilities.py`);
   `policy-pack.schema.json.description` → `services/runtime/devices/policy_pack.py` (đang ghi `…/edge/policy_pack.py`).

### IR-D3 — `infra/helm/**` (env + secret + networkPolicy)

Chart đã kiểm: `infra/helm/agentos-edge-gateway/{Chart.yaml,values.yaml,templates/{deployment,ingress}.yaml}`.
**Ingress `/edge` đã ĐÚNG, không cần sửa**: `path: /edge`, `pathType: Prefix`, host `agentos.test`,
**không có rewrite-target** (nên path trong pod vẫn là `/edge/connect`), `proxy-read/send-timeout: 3600`,
`proxy-buffering: off`. Thiếu **env** — hiện `values.yaml.env` chỉ có `BIND_ADDR/LOG_LEVEL/SHUTDOWN_GRACE_SECS`,
mà 2 biến mới **required** ⇒ pod sẽ refuse-to-start:

```yaml
# infra/helm/agentos-edge-gateway/values.yaml  (mục env:)
  AGENTOS_EDGE_CORE_API_URL: "http://agentos-api.agentos.svc.cluster.local:8000"   # Service port = 8000
  AGENTOS_EDGE_CREDENTIAL_ISSUER: "agentos-edge"
  AGENTOS_EDGE_CREDENTIAL_AUDIENCE: "agentos-edge-gateway"
  AGENTOS_EDGE_OUTBOX_POLL_MS: "1000"
  AGENTOS_EDGE_PRESENCE_INTERVAL_SECS: "3"      # dải cứng 1–5 (lời hứa revoke ≤5 s)
```

```yaml
# templates/deployment.yaml — thêm vào container env (sau vòng range .Values.env)
            - name: AGENTOS_EDGE_POD_NAME
              valueFrom: {fieldRef: {fieldPath: metadata.name}}
            - name: AGENTOS_EDGE_INTERNAL_TOKEN          # = BROWSER_WORKER_INTERNAL_TOKEN của api/worker
              valueFrom: {secretKeyRef: {name: agentos-edge-gateway, key: internalToken}}
            - name: AGENTOS_EDGE_SIGNING_PUBKEY          # PUBLIC half — không bao giờ mount seed vào đây
              valueFrom: {secretKeyRef: {name: agentos-edge-gateway, key: signingPubkey}}
```

```yaml
# api + worker (cả 2, vì worker chạy edge_dispatch): infra/helm/agentos-{api,worker}/values.yaml
  AGENTOS_EDGE_GATEWAY_URL: "wss://agentos.test:8443/edge/connect"   # trả cho máy lúc enrol
  AGENTOS_EDGE_SIGNING_KID: "edge-1"
  # AGENTOS_EDGE_PAIRING_TTL_MINUTES / _CREDENTIAL_TTL_HOURS / _POLICY_TTL_HOURS: để mặc định (10 / 720 / 24)
# secret (gitignored values-local / ExternalSecret), KHÔNG vào chart:
  AGENTOS_EDGE_SIGNING_KEY: "<base64url 32-byte Ed25519 seed>"       # ADR-0066 Rollout
```

Sinh cặp khoá (private vào Secret của api+worker, public vào Secret của gateway):

```bash
.venv/bin/python - <<'PY'
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
k = Ed25519PrivateKey.generate()
b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
print("AGENTOS_EDGE_SIGNING_KEY   =", b64(k.private_bytes_raw()))
print("AGENTOS_EDGE_SIGNING_PUBKEY=", b64(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)))
PY
```

NetworkPolicy của gateway hiện `DNS only` — phải mở egress tới **agentos-api:8000** (gateway chỉ gọi core;
**không** cần Keycloak nữa vì kênh không verify token Keycloak). Nếu muốn giữ đường JWKS cho sau này thì
để `AGENTOS_EDGE_KEYCLOAK_JWKS_URL` trống (đã là optional) và đừng mở egress.

### IR-D4 — `contracts/openapi/agentos-core.yaml` (O-4, additive)

Hai route O-4 chưa có trong hợp đồng, đã chạy và có test:
`POST /devices/jobs/{job_id}/retry` → `EdgeJob` (`perm devices.link`, scope theo `user_scope`) và
`GET /devices/jobs/waiting` → `{items: [EdgeJob-lite]}` (authenticated, self-scoped).
Nếu B muốn giữ hợp đồng đóng, thêm 2 path; nếu không, ghi nợ P3.

### IR-D5 — `services/runtime/migrations/__init__.py` (1 import + 1 dòng gọi)

```python
from .edge_pairing_display import apply_postgres as _apply_edge_pairing_display_postgres
```
```python
# trong hàm apply, SAU khi core DDL đã tạo edge_pairings (cạnh _apply_worker_members_postgres)
    _apply_edge_pairing_display_postgres(conn)
```

Vì sao cần: `DevicePairingCreate.display_name` là **required** trong hợp đồng và Cowork gửi hostname máy,
nhưng `POST /devices/enroll` **không** mang tên ⇒ tên phải sống trên pairing row tới lúc redeem; không có
cột này thì danh sách máy hiện "macos" thay vì "Máy của Khôi" (O-1 yêu cầu tên). ALTER additive, idempotent
(`ADD COLUMN IF NOT EXISTS … DEFAULT ''`), áp 2 lần không lỗi. Test gọi **đúng hàm đó**
(`_de_support.ensure_pairing_schema`) nên không có định nghĩa thứ hai.

### IR-D6 — `docs/techdebt/TECHDEBT.md` (3 dòng, §10)

```
| TD-xxxx | 2026-10-17 | P2 | api    | v3-device-be | `auth.rs::TokenVerifier` (Keycloak RS256+JWKS) giữ lại nhưng KHÔNG dùng trên kênh (kênh nhận device credential EdDSA theo ADR-0066 §3). | Hoặc nối vào long-poll fallback (ADR-0066 §4) hoặc xoá cùng 3 biến `AGENTOS_EDGE_KEYCLOAK_*`. | Open |
| TD-xxxx | 2026-10-17 | P2 | api    | v3-device-be | `approval_request` từ máy bị trả `approval_result{rejected}` (fail-closed) — chưa mirror thành human task (T-12), nên job cần duyệt sẽ degrade. | Mirror sang `human_tasks` + bắn `approval_result` thật khi người duyệt. | Open |
| TD-xxxx | 2026-10-17 | P3 | infra  | v3-device-be | Chưa có job dọn `edge_pairings` hết hạn và `edge_device_denylist` inert (`pairings.expire_overdue`, `denylist.purge_expired` đã có, chưa ai gọi). | Gọi trong sweeper định kỳ của worker. | Open |
```

---

## 5. Test + exit gate (số liệu thật, chạy 2026-10-17)

### Backend (PG-only)

```bash
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test
export AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
.venv/bin/python -m pytest services/tests/test_de_*.py -q -n 2
→ 97 passed, 2 warnings in 32.78s
```

| File | Test | Phủ |
|---|---|---|
| `test_de_enrolment.py` | **22** | pairing 1 lần/10 phút/đúng người · proof · credential verify + pin `credential_kid` · policy pack ký + canonical + version monotonic · `DevicePage` + cursor · revoke ⇒ denylist + retire + audit · thiếu signing key ⇒ 503 |
| `test_de_devices_api.py` | 23 | auth/permission gate · enrol theo hợp đồng · scope mine/tenant · PATCH revoke/rename · 404 vs 403 |
| `test_de_dispatch_byot.py` | 17 | BYOT routing · revoke huỷ job chờ · awaiting_device/login · retry dùng lại job · capability thiếu ⇒ fail fast |
| `test_de_gateway_contract.py` | 25 | 10 frame · wire projection · internal surface · report/audit · presence ⇒ close |
| `test_de_schedule_and_pack.py` | **10** | **O-5** (lịch → người đặt lịch, máy người khác không lease được, không có creator ⇒ fail loud) · pack mẫu (loader, khai báo step, định danh English, seed idempotent, dispatch được) |

Suite liên quan (không regress): `test_workforce_seed_pack.py` **20 passed** ·
`test_migrate_entrypoint.py + test_migration_ddl_guards.py + test_fresh_db_migrate_pg.py` **9 passed** ·
`test_run_terminal_degrade.py` (+`test_workforce_seed_pack`) **30 passed**.

### Edge Gateway (Rust)

```bash
export PATH=$HOME/.cargo/bin:$PATH && cd services/edge-gateway
cargo test   → 52 (lib) + 7 (contracts_edge_job) + 4 (edge_connect) + 5 (http_surface) + 2 (server_lifecycle) = 70 passed, 0 failed
cargo fmt --check                              → clean
cargo clippy --all-targets -- -D warnings      → 0 finding
```

`tests/edge_connect.rs` (**mới**) là bằng chứng kênh **chạy thật**, không chỉ serialise: stub core nói đúng
4 endpoint của `_devices_internal.py`, client WSS thật đóng vai Cowork host.

| Test | Chứng minh |
|---|---|
| `a_machine_authenticates_receives_its_policy_takes_a_job_and_reports_it` | credential → challenge → `auth` → `hello` **mang pack nguyên văn** → `job` (seq=1) → report tới core (`result_ref.object_key` đúng) · 0 call internal thiếu token |
| `revoking_a_machine_sends_revoke_and_closes_the_socket` | presence `false` ⇒ `revoke{kid=dck_…}` **< 5 s** rồi socket đóng |
| `a_credential_for_another_machine_cannot_open_this_channel` | credential ký đúng nhưng `device_id` khác ⇒ chặn **trước** upgrade |
| `a_bogus_credential_is_refused_before_the_upgrade` | không phải JWT ⇒ 401, không có socket |

### Guardrails + scan

* `bash scripts/lint-guardrails.sh` — **0 BLOCKED trong file của lát này**. Mọi file trong budget:
  `registry.py` 465/500 (đã tách `denylist.py` khi vượt 511), `routes_devices.py` 325/400,
  `test_de_enrolment.py` 555/800.
  Còn **3 BLOCKED của lát khác** (orchestrator xử): `services/api/app.py` 505>500 ·
  `services/api/routes_runs.py` 406>400 · `services/tests/conftest.py` 1283>1270 (ceiling legacy).
* `bash scripts/secret-scan.sh <mọi file của lát>` → **BLOCK=0 WARN=0 CLEAN** (INFO=1: DSN test
  `postgresql://agentos:agentos@127.0.0.1:5434/…` trong chính handoff này — dev-cred đã whitelist).
  Khoá trong test là seed hằng số (`[7]*32`, `[3]*32`) — không phải credential thật, không bảo vệ gì.

### Scope ✅/❌ theo từng outcome

| Outcome | Phần server | Trạng thái |
|---|---|---|
| **O-1** máy được liên kết, thu hồi ≤5 s | pairing + enrol + credential + `PATCH` revoke + presence close | ✅ (Portal "màn Thiết bị" là FE, **không thuộc lát này** — xem §7) |
| **O-3** quy trình có bước máy | `edge_dispatch` + outbox + presigned + pack mẫu | ✅ server; E2E máy thật cần Cowork + cụm (§7) |
| **O-4** cần OTP thì hỏi | `degraded/login_required` → `awaiting_login` → `/retry` → đúng job cũ | ✅ |
| **O-5** lịch chạy có bước máy | actor = người đặt lịch qua `resolve_run_actor`, máy tắt ⇒ chờ | ✅ |
| **O-6** an toàn trên máy | grant thư mục trong pack (deny mặc định) · audit pairing/enroll/revoke/job · revoke huỷ job chờ + denylist + retire pack | ✅ server; enforcement thư mục chạy **trên máy** (lát `cowork`) |
| O-2 / O-7 | ghi thao tác (extension) / spike máy công ty | ❌ **không thuộc lát này** (DE-3, DE-1) |

---

## 6. Finding cần B/orchestrator biết (severity theo §8.7)

| # | Sev | Việc |
|---|---|---|
| P0-1 | **P0** | **API không boot**: `app.py` đã mount router nhưng `permissions.py` chưa đăng ký `devices.*` → áp **IR-D1**. Bằng chứng ở §0(a). |
| P0-2 | **P0 (đã sửa)** | `jsonwebtoken 10.3` **không** chọn crypto provider theo mặc định ⇒ **mọi** `decode` **panic** lúc runtime ("Could not automatically determine the process-level CryptoProvider"). Wave 1 không ai gọi tới nên 47 test vẫn xanh. Đã pin `features=["rust_crypto"]` + test chứng minh. |
| P1-1 | **P1 (đã sửa)** | `DEFAULT_CORE_API_URL` trỏ `agentos-api:8080` nhưng Service publish **8000** ⇒ mọi call internal timeout trong cụm. Đã sửa + test `the_default_core_api_url_is_the_services_port`. |
| P1-2 | **P1 (đã sửa)** | `revoke.kid` gửi `pubkey_fp` thay vì `credential_kid` ⇒ máy xoá secret theo khoá sai (xoá nhầm/không xoá). `tests/edge_connect.rs` bắt được. |
| P1-3 | **P1 (đã sửa)** | `approval_request` từ máy bị trả **protocol error ⇒ đóng socket**, trong khi `apps/cowork/.../edge.rs:520` **thật sự gửi** frame này và `runtime.rs:366` chờ reply. Giờ trả `approval_result{rejected}` + giữ kênh (mirror human task = T-12, ghi nợ IR-D6). |
| P1-4 | **P1 (đã sửa)** | `hello.policy_pack = None` cứng ⇒ host fail-closed ⇒ **không job nào chạy được** trên máy thật. Giờ đẩy pack đã ký; không có pack thì vẫn `null` **nhưng** log warn + metric. |
| P2-1 | P2 | 3 BLOCKED guardrail của lát khác (§5). Không sửa (file dùng chung). |
| P2-2 | P2 | `/metrics` của gateway không authenticated (đúng thiết kế, ingress không map tới) — prod overlay phải tiếp tục không expose. |
| P3-1 | P3 | 1 lần chạy `pytest test_de_*.py -n 2` cho 95 error hạ tầng (clone DB của xdist); chạy lại 2 lần (serial + `-n 2`) đều **97 passed**. Không tái hiện. |

---

## 7. Kịch bản E2E cho orchestrator (từng bước, trên `kind-agentos`)

> Điều kiện: áp **IR-D1** (bắt buộc, không thì API không boot), **IR-D5** (migration), **IR-D3** (env/secret),
> rồi `migrate ×2`. Chỉ dùng cluster/context/namespace `agentos` — **không** chạm `kind-ho-agentops`, **không** dùng port 5433.

```bash
# 0. Sinh cặp khoá ký (§IR-D3), đặt private vào Secret api+worker, public vào Secret gateway.
#    Đặt AGENTOS_EDGE_GATEWAY_URL=wss://agentos.test:8443/edge/connect cho api + worker.

# 1. Deploy TRƯỚC khi test (pod vẫn chạy image cũ tới khi restart — rules §5.2)
./scripts/deploy-fast.sh --helm edge-gateway        # values/template đổi ⇒ cần --helm
./scripts/deploy-fast.sh api worker
kubectl --context kind-agentos get pods -n agentos      # tất cả Running, 0 restart
kubectl --context kind-agentos logs deploy/agentos-edge-gateway -n agentos | grep -iE "error|missing|refus"
#   → rỗng. Nếu thấy "AGENTOS_EDGE_SIGNING_PUBKEY is required" ⇒ IR-D3 chưa áp.

# 2. Route reachable qua ingress (404 = sai route · 401/403 = route OK + RBAC · 5xx = backend)
R="--resolve agentos.test:8443:127.0.0.1"
curl -sk $R -o /dev/null -w '%{http_code}\n' https://agentos.test:8443/api/healthz        # 200
curl -sk $R -o /dev/null -w '%{http_code}\n' -X POST https://agentos.test:8443/api/devices/pairings  # 401 (không phải 404!)
curl -sk $R -o /dev/null -w '%{http_code}\n' https://agentos.test:8443/edge/connect       # 400/401 — KHÔNG được 404

# 3. Bảng mới + cột mới có thật
kubectl --context kind-agentos exec deploy/agentos-api -n agentos -- python -c "
import os,psycopg
with psycopg.connect(os.environ['AGENTOS_DB_URL']) as c, c.cursor() as k:
    k.execute(\"select column_name from information_schema.columns where table_name='edge_pairings'\")
    print(sorted(r[0] for r in k.fetchall()))   # phải có display_name
"

# 4. O-1 liên kết máy (JWT thật của user mẫu; realm agentos chưa có seed user ⇒ lấy token qua Cowork PKCE
#    hoặc tạo user tạm). KHÔNG dùng AGENTOS_DEV_AUTH=1 rồi để quên (rules §5.8 — P0).
TOK=…   # access token của người dùng
curl -sk $R -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json' \
     -d '{"display_name":"MacBook của Khôi"}' https://agentos.test:8443/api/devices/pairings
#   → 201 {"pairing_id":"pair_…","deep_link":"rai-cowork://pair?code=…","expires_at":…}
#   Mở deep link ⇒ Cowork enrol (gửi pubkey + proof) ⇒ 201 có device_credential + gateway_url + server_signing_pubkey.
#   Cowork tự dial WSS. Kiểm:
kubectl --context kind-agentos logs deploy/agentos-edge-gateway -n agentos | grep "machine attached"
curl -sk $R -H "Authorization: Bearer $TOK" https://agentos.test:8443/api/devices      # last_seen_at mới
kubectl --context kind-agentos exec deploy/agentos-api -n agentos -- \
  curl -s -H "Authorization: Bearer $INTERNAL" localhost:8000/internal/edge/devices/<dev_id> | jq '.policy_pack.policy_version'
#   → ≥1 (nếu null ⇒ máy sẽ deny mọi job: kiểm AGENTOS_EDGE_SIGNING_KEY ở api)

# 5. O-1 thu hồi ≤5 s
curl -sk $R -X PATCH -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json' \
     -d '{"status":"revoked","reason":"thử thu hồi"}' https://agentos.test:8443/api/devices/<dev_id>
#   → 200 status=revoked. Bấm đồng hồ: log gateway "channel closed: machine revoked" trong ≤5 s,
#     Cowork nhận frame revoke{kid=dck_…} và xoá secret. Job mới bị từ chối (device không active).

# 6. O-3 chạy quy trình có bước máy  (pack mẫu: 1 bước máy + 1 bước server)
kubectl --context kind-agentos exec deploy/agentos-api -n agentos -- python -c "
from services.api.app import get_store
from services.runtime.workforce_seed.loader import seed_worker_pack
print(seed_worker_pack(get_store(),'device-sample',tenant_id='fptshop'))"
#   → chạy wf_device_sample với file_name = tệp trong thư mục đã grant trên máy.
#   Mong đợi: edge_jobs 1 dòng queued→leased→running→succeeded · file lên MinIO theo
#   edge/fptshop/<run>/read_file_on_device/<file> · bước noop nhận object_key · audit có
#   edge.job.dispatched + edge.job.succeeded.

# 7. O-4 cần đăng nhập giữa chừng
#   Xoá cookie/portal session trên máy giữa lúc replay ⇒ máy báo degraded/login_required
#   ⇒ step awaiting_login (run KHÔNG fail). Đăng nhập lại rồi:
curl -sk $R -X POST -H "Authorization: Bearer $TOK" https://agentos.test:8443/api/devices/jobs/<ej_id>/retry
#   → job về queued, chạy tiếp tới succeeded. Kiểm: KHÔNG có bước nào đã xong bị chạy lại
#     (edge_jobs vẫn đúng 1 dòng cho (run, step); workflow history không có activity completed nào lặp).

# 8. O-5 lịch chạy có bước máy
#   Đặt lịch wf_device_sample (người đặt = user mẫu), TẮT Cowork, chờ tới giờ.
#   Mong đợi: run tạo ra, edge_jobs queued với user_scope = người ĐẶT LỊCH (không phải "scheduler"),
#   step awaiting_device. Mở Cowork ⇒ job được lease và chạy xong.
kubectl --context kind-agentos exec deploy/agentos-api -n agentos -- python -c "
from services.api.app import get_store
s=get_store()
with s._conn() as c:
    print([dict(r) for r in s._fetchall(c,'select run_id,user_scope,status,degrade_reason from edge_jobs order by created_at desc limit 5',())])"

# 9. O-6 vượt quyền (phải TỪ CHỐI)
#   a) đọc tệp ngoài grant ⇒ máy trả degraded/grant_miss ⇒ step awaiting_grant (không đọc được)
#   b) người khác gọi PATCH /devices/<dev_id> ⇒ 404
#   c) người khác gọi POST /devices/jobs/<ej_id>/retry ⇒ 404
#   d) credential của máy A trên device_id máy B ⇒ 401, không có socket
#   e) sau revoke: reconnect ⇒ 401/4003; job đang chờ ⇒ degraded device_revoked

# 10. Dọn: nếu có bật AGENTOS_DEV_AUTH thì phải revert về 0 TRƯỚC merge (rules §5.8).
```

**Đừng làm**: E2E bằng `uvicorn`/`pytest`/`port-forward` (bypass ingress + WSS + auth ⇒ false-pass, rules §5.2).

---

## 8. Conformance (rules §0 / §13 self-check)

1. **Map harness**: mọi thay đổi thuộc Governance/Security/Orchestration/Observability — §1. ✅
2. **Reliability từ harness, không từ "LLM đúng hơn"**: 0 lời gọi model trong lát này; độ tin cậy đến từ
   chữ ký deterministic (credential, pack, challenge), unique constraint `(run_id, step_id)`, và fail-closed. ✅
3. **Generic tier, canonical path**: `devices/**` vẫn là chủ duy nhất của bảng `edge_*`; gateway không có DB
   connection; op→agent/LLM/HTTP không mở đường thứ hai; `csv_io`/`workflow.py` không bị chạm. ✅
4. **Fail-loud hoặc degrade-to-resolvable** ở mọi biên: thiếu config ⇒ 503 nêu tên biến · pairing sai ⇒ 404/409 ·
   proof sai ⇒ 403 · credential cũ ⇒ 4401 · không pack ⇒ deny + warn + metric · không owner ⇒ `no_owner` ·
   máy tắt ⇒ `queued` + `awaiting_device`. Không có nhánh nào trả "ok" khi chưa xong. ✅
5. **Outcome đo được**: 97 backend + 70 Rust test; revoke < 5 s đo bằng test; 0 clippy finding; scan CLEAN. ✅
6. **Drift check (§13.4)**: `git diff --stat` chỉ gồm file ở §2; mọi file trace về O-1/O-3/O-4/O-5/O-6 hoặc về
   một finding ở §6. Không thêm cờ/tham số/endpoint ngoài spec (2 route O-4 là của wave 1, đã xin IR-D4).
   File dùng chung: **không chạm** — tất cả thành IR ở §4. ✅
