# v3-stage2-review-device — Senior review + tự patch (vùng THIẾT BỊ: server · Edge Gateway · hạ tầng)

> Spec: `docs/specs/v3-device-execution.html` (B duyệt 2026-10-17 18:21) · ADR-0066
> (`docs/roadmap/decisions/0066-device-link-edge-gateway-pairing-clean-room.md`)
> Handoff đã đọc: `v3-device-be-done.md`, `v3-e2e-device-done.md`, `v3-fix-device-done.md`
> Reviewer: senior architect (model cao nhất đang có) · Ngày: 2026-10-18 · Branch: `feat/v3-golden2-leave-cowork`
> Phạm vi file: đúng danh sách được giao. **Không commit, không push, không deploy, không chạm cụm kind.**

---

## 1. Finding

Mức độ theo rules §8.7. **Tất cả P0–P3 actionable trong phạm vi file đã được tự patch**; mục “→ B / ledger”
là những thứ cố ý KHÔNG tự sửa (ngoài phạm vi file, hoặc là quyết định thiết kế).

| # | Sev | File:dòng | Mô tả | Hành động |
|---|-----|-----------|-------|-----------|
| **P1-1** | P1 | `services/runtime/devices/policy_pack.py::publish` (+ `routes_devices.py::update_device`) | **Đổi quyền cho máy XOÁ TRẮNG thư mục đã cấp.** Pack được thay *toàn bộ*; `PATCH /devices/{id}` (capabilities) gọi `publish` mà không nêu `grants` ⇒ `build_pack(grants=None)` ⇒ `"grants": []`. Người dùng cấp `/Users/.../Downloads` rồi bấm duyệt thêm `file.write` là mất quyền thư mục, bước `file_read` sau đó degrade `grant_miss` — **không ai quyết định việc đó** (silent-wrong, rules §0 inv.4). Đo được: probe in ra `GRANTS AFTER PATCH: []`. | **ĐÃ PATCH** ở tầng generic: `publish` kế thừa `grants` của pack đang active khi caller truyền `None`; `[]` tường minh vẫn là “thu hồi hết”. Thêm `scope_pack()` + `_decode_policy()` (DRY với `active_pack`). Test đỏ-khi-gỡ: `test_de_grants.py::test_changing_the_capabilities_keeps_the_folders`. |
| **P1-2** | P1 | `services/runtime/devices/jobs.py::report` | **Máy đã thu hồi vẫn hoàn thành được việc.** `revoke` đẩy job về `degraded(device_revoked)`, gateway đóng socket ở nhịp presence kế (≤5 s) — nhưng frame đang bay tới trong khoảng đó vẫn được nhận, và `degraded` *cố ý* không terminal ⇒ job chuyển `succeeded` kèm `result_ref`. Laptop báo mất vẫn kết thúc bước, và bước sau đọc artifact nó vừa upload (presigned còn hiệu lực 900 s). Đo được: probe `STATUS AFTER REVOKE: degraded device_revoked` → `STATUS AFTER REPORT: succeeded`. | **ĐÃ PATCH**: `report` từ chối khi hàng `edge_devices` không còn `active` (reason `conflict`), đọc trạng thái qua `_device_status` đặt cạnh cùng chỗ `lease_next` đọc bảng đó (không đảo chiều import `registry` → `jobs`). Test đỏ-khi-gỡ: `test_de_gateway_contract.py::test_a_revoked_machine_cannot_report_a_result`. |
| **P1-3** | P1 | `services/api/routes_devices.py::list_my_devices` ↔ `contracts/openapi/agentos-core.yaml` `/devices` get | **Hợp đồng công bố 2 query param mà handler không đọc.** OpenAPI khai `status` + `user_sub` (và mô tả vừa được viết lại trong chính thay đổi này nói “`user_sub=` filter additionally require `devices.manage`”), handler chỉ có `scope` + `include_revoked`. FastAPI **bỏ im lặng** query param lạ ⇒ IT gọi generated client với `user_sub=<người khác>` nhận **máy của chính mình**, body hợp lệ 100%. Ngược lại `scope`/`include_revoked` không được khai ⇒ generated client không gọi được view toàn đơn vị. | **ĐÃ PATCH cả hai phía**: handler nhận `user_sub` (IT-only, 403) + `status` (filter chính xác, ghi đè loại-trừ revoked, giá trị lạ → 400); contract khai thêm `scope` + `include_revoked`; `scripts/contracts/gen.sh` chạy lại cho 3 ngôn ngữ. **Chống tái diễn ở tầng lớp**: `test_de_enrolment.py::test_every_device_query_parameter_in_the_contract_is_implemented` so *mọi* op `/devices*` giữa contract và chữ ký handler — đỏ-khi-gỡ in đúng `['status', 'user_sub']`. |
| **P2-1** | P2 | `contracts/openapi/agentos-core.yaml` `DeviceGrant.patterns` / `DeviceGrantsReplace.grants` | Contract cho `maxItems` 32/64 trong khi server chặn 20/20 (`MAX_PATTERNS`/`MAX_GRANTS`) ⇒ client gửi đúng hợp đồng vẫn ăn 422 không đoán được. | **ĐÃ PATCH**: contract về 20/20 (giữ lý do server: pack đi theo mọi lần handshake) + regenerate. Test ghim hai phía: `test_de_grants.py::test_the_server_bound_matches_the_published_bound`. |
| **P2-2** | P2 | `services/api/routes_device_grants.py` (230 LOC) | **Toàn bộ bề mặt grant thư mục ship với 0 test** — mà đây là đường DUY NHẤT để một thư mục trở thành đọc được trên máy người khác, và nó ghi ra *policy đã ký* mà host thực thi deny-by-default. Không có gì ở dưới bắt lỗi được một grant sai. | **ĐÃ PATCH**: thêm `services/tests/test_de_grants.py` (20 test): grant → pack đã ký + verify chữ ký; audit ghi đúng roots; replace/narrow/clear; grant id suy ra từ `root+mode` (idempotent); từ chối path tương đối / `..` / ký tự điều khiển / rỗng; chấp nhận root Windows; mode lạ → 422; quá `MAX_GRANTS` → 422; máy revoked → 409; máy người khác → 404; không token → 401; IT làm hộ được. |
| **P2-3** | P2 | `services/edge-gateway/src/app.rs::edge_connect` | **WSS không giới hạn kích thước message.** Mặc định transport là **64 MiB/message, 16 MiB/frame, write buffer KHÔNG giới hạn** (xác nhận trong `tungstenite-0.30.0/src/protocol/mod.rs:101-102` + docs axum). Mỗi frame của giao thức này là JSON điều khiển vài KB; một máy đã xác thực có thể bắt pod giữ 64 MiB, vài trăm máy là hết pod — mà fan-out nhiều kết nối chính là lý do service này tồn tại. | **ĐÃ PATCH**: `max_message_size` 1 MiB, `max_frame_size` 512 KiB, `max_write_buffer_size` 2 MiB (hằng số có tài liệu trong `channel.rs`), ràng buộc giữa 3 hằng số kiểm ở **compile time** (`const _: () = assert!(…)` — build fail `E0080` khi vi phạm, đã thử). Test hành vi đỏ-khi-gỡ: `a_frame_larger_than_the_ceiling_ends_the_connection` (frame hợp lệ về schema, chỉ sai kích thước — dùng `payload` free-form để không có lý do khác). |
| **P2-4** | P2 | `services/edge-gateway/src/channel.rs::pump` | Một lần lỗi thoáng qua của core API khi đọc outbox (`?` trên `core.lease`) **đóng kênh của mọi máy đang gắn**; core API restart 1 giây ⇒ toàn bộ laptop rụng cùng lúc rồi reconnect cùng lúc. | **ĐÃ PATCH**: lease lỗi ⇒ “không có việc nhịp này”, giữ kênh, đếm `agentos_edge_jobs_total{event="lease_error"}` + `debug!` (metric `agentos_edge_core_requests_total{op="lease"}` đã có sẵn cho khả kiến). **Nhánh presence GIỮ fail-closed** (thu hồi đi trong reply của nó — nới ở đó mới là phá lời hứa ≤5 s). Test đỏ-khi-gỡ: `a_transient_outbox_failure_keeps_the_channel_and_the_job_still_arrives`. |
| **P2-5** | P2 | `infra/helm/agentos-edge-gateway/values.yaml` | `replicaCount: 1` trái ADR-0066 §4 (“≥ 2 replica”) và alternative A5 (lý do gateway KHÔNG nằm trong `agentos-api`); exit gate chaos R-6 “kill 1 pod ⇒ lease chuyển pod khác” không có chỗ để chuyển, và mọi máy rụng khi restart. | **ĐÃ PATCH**: `replicaCount: 2` + ghi rõ vì sao outbox-per-device làm nhiều pod an toàn. Test: `test_de_chart_values.py::test_the_gateway_runs_more_than_one_replica`. |
| **P2-6** | P2 | `infra/helm/agentos-{api,worker}/values.yaml` | `AGENTOS_EDGE_GATEWAY_URL` để `wss://agentos.test:8443/...` **trong values.yaml nền** — cổng hostPort chỉ có trên cụm kind của máy dev, trong khi cùng thay đổi này đã áp đúng luật nền/overlay cho `AGENTOS_CORS_ALLOWED_ORIGINS` và `AGENTOS_S3_EXTERNAL_URL`. Đây đúng là lớp lỗi AD-2 (default nền trỏ host/cổng của môi trường khác), và giá trị này được **trao cho mọi máy lúc enrol**. | **ĐÃ PATCH**: nền `wss://agentos.test/edge/connect`, overlay local giữ `:8443` cho cả api và worker (hành vi local không đổi vì `deploy-fast --helm` truyền overlay sau). Test: `test_de_chart_values.py` (4 test: nền không có cổng dev, overlay có `:8443`, hai overlay không lệch, URL khớp `ingress.path` của chart gateway). |
| **P2-7** | P2 | `services/runtime/activities/edge_dispatch.py::_job_payload` | Payload gửi ra khỏi cụm (và lưu `edge_jobs.payload`) lọc input bằng **danh sách cứng** `_CONTROL_KEYS`. Mọi khoá engine đều có tiền tố `_`; engine thêm khoá mới (session ref, credential đã bind, approval id) là nó **im lặng đi tới laptop người dùng** — sai chiều fail (`devices/__init__.py` invariant 5). | **ĐÃ PATCH** bằng *luật tiền tố* thay vì danh sách: bỏ mọi khoá bắt đầu `_`. Test đỏ-khi-gỡ: `test_de_dispatch_byot.py::test_engine_private_inputs_never_travel_to_the_machine` (in `assert not ['_session_ref']`). |
| **P3-1** | P3 | `services/runtime/devices/__init__.py` | Docstring invariant 4 nói `requeue` bị chặn bởi “`timeout_at` và một requeue ceiling”; `jobs.requeue` ghi rõ **không có** knob retry-count. Doc nói sai về chính mình. | **ĐÃ PATCH**: nêu đúng — `timeout_at` là bound DUY NHẤT, và vì sao. |
| **P3-2** | P3 | `services/api/_devices_internal.py::report_job` | Tự viết `INSERT INTO audit_events` trong khi module đã có writer dùng chung `_devices_shapes.audit` (§6.4 DRY) — và bản tự viết **bỏ mất `decision_hash`**, tức bằng chứng quyết định của enforcer mà docstring `jobs.report` nói “được caller ghi vào audit row (IR-D4)” thực ra không được ghi. | **ĐÃ PATCH**: đi qua `audit()` dùng chung, trong cùng transaction, và ghi cả `decision_hash`. |

**Không tìm thấy** (đã kiểm, không phải bỏ qua): SQL ghép f-string · `os.getenv` ngoài module config · route mang tiền tố `/api/` · endpoint không auth · CORS `*` · SQLite · migration không idempotent · hardcode secret trong chart committed · HMAC cho credential thiết bị · `op` trong `edge_jobs.kind`.

---

## 2. Bốn câu bắt buộc (rules §8.2.5)

**(a) Có chỗ nào vá triệu chứng thay vì nguyên nhân, hoặc “case đặc biệt” cho một mẫu không?**
Có, và đó chính là P1-1/P1-3/P2-7 — cả ba đều là **danh sách/caller cụ thể** đứng thay cho một luật:
grants chỉ đúng khi *caller nào đó* nhớ nêu lại; param chỉ đúng với *client nào đó* biết dùng `scope`;
payload chỉ sạch với *những khoá đã kịp liệt kê*. Bản sửa đặt luật ở tầng generic (kế thừa trong `publish`,
test hợp đồng cho mọi op `/devices*`, luật tiền tố `_`) nên đóng cả lớp lỗi, không đóng một mẫu.
Sau khi patch, trong phạm vi file **không còn** nhánh `if` riêng cho một use case, không có fallback im lặng,
không có `skip`/`xfail`, không có assertion nào bị nới.

**(b) Có file/dòng nào không trace được về spec (drift, vẽ vời) không?**
Không. Mọi file trong phạm vi map được về O-1…O-6 / DE-2…DE-5 và ADR-0066 §2–§8. Ba thứ *suýt* là drift
và đã xử lý: `scope`/`include_revoked` (có thật trong code, **thiếu trong hợp đồng** → đã khai, không xoá
tính năng người dùng đang cần); `status`/`user_sub` (có trong hợp đồng, **thiếu trong code** → đã làm);
`replicaCount`/gateway URL (chart lệch ADR/lệch luật nền-overlay → đã sửa). Patch của tôi không thêm cờ,
tham số, endpoint, trang hay thư viện nào ngoài hai param mà hợp đồng đã công bố.

**(c) Có symbol/API/field nào chưa chắc tồn tại?**
Không — đã xác nhận bằng grep/đọc/compile, không dựa vào trí nhớ: `recording.manage` (`permissions.py:180`),
`RECORDED_STEPS_ARRAY_SCHEMA`, `login_boundary_seq`, `recording_lifecycle.next_version`,
`session_runner_gate.resolve_run_actor`, `edge_pairing_display.apply_postgres` (đã đăng ký trong
`migrations/__init__.py::_apply_all`), nhãn pod `app: agentos-api` (= `{{ .Release.Name }}`) cho NetworkPolicy,
`{{ .Release.Name }}-secret` (template `secret.yaml` có thật),
`WebSocketUpgrade::{max_message_size,max_frame_size,max_write_buffer_size}` (đọc trực tiếp
`axum-0.8.9/src/extract/ws.rs:189-204` + Context7). Phát hiện **một** chỗ doc nói về thứ không tồn tại
(“requeue ceiling”, P3-1) → đã sửa doc, không bịa code theo doc.

**(d) Code mới có theo khuôn và canonical path của module không?**
Có. Mọi patch nằm trong đường chuẩn đã có, không mở đường thứ hai: publish policy vẫn chỉ qua
`policy_pack.publish` (3 call site, không ai tự ký pack); ghi `edge_jobs.status` vẫn chỉ trong `jobs.py`;
đọc device cho HTTP vẫn một `_READ_COLUMNS`; audit của bề mặt `/devices` vẫn một writer
(`_devices_shapes.audit`); gateway vẫn **không có kết nối DB** (chỉ 4 call qua `core.rs`); test mới đặt cạnh
test cùng module, cùng kiểu “đỏ-khi-gỡ”, dùng `pg_store` thật — không dựng harness riêng, không mock hạ tầng.

---

## 3. Boundary (đọc CẢ HAI PHÍA, so field-by-field)

| Hợp đồng | Hai phía | Kết quả |
|---|---|---|
| `GET /devices` query params | `agentos-core.yaml` ↔ `routes_devices.list_my_devices` ↔ `generated/ts/openapi.ts` | **LỆCH → đã sửa cả hai phía + regenerate** (P1-3). Giờ: `scope`, `status`, `user_sub`, `include_revoked`, `cursor`, `limit` khớp 1-1; có test hợp đồng cho mọi op. |
| `Device` (response) | `components.Device.properties` ↔ `_devices_shapes.DEVICE_FIELDS` | KHỚP (13 field, `additionalProperties:false`, `online` bool bắt buộc). Đã có test suy từ contract, không phải literal. |
| `DeviceEnrollRequest/Response` | contract ↔ `DeviceEnrollBody` / `enrol_with_pairing` ↔ `apps/cowork/src-tauri/src/device.rs` | KHỚP. `proof` = Ed25519 over `pairing_token‖sub`, một hàm mỗi phía (`enrol_proof_payload` ↔ `device.rs::enroll_proof_payload`), pubkey base64url-no-pad cả hai. |
| `DeviceGrant` / `DeviceGrantsReplace` / `DeviceGrantsAck` | contract ↔ `routes_device_grants` ↔ `policy-pack.schema.json` grants | `maxItems` **LỆCH → đã sửa** (P2-1). Còn lại khớp: `id` suy server-side, `mode` enum, `max_bytes ≥ 1`, ack 4 field. |
| `EdgeJob` (control channel) | `edge-job.schema.json` ↔ `jobs.to_wire` (whitelist 16 field) ↔ `generated/rust` `EdgeJob` (`deny_unknown_fields`) | KHỚP. `lease_pod`/`tenant_id` bị chiếu ra ngoài; test Rust chứng minh `lease_pod` bị từ chối ở biên và `kind:"op"` không tồn tại. |
| `EdgeFrame*` | `edge-frame.schema.json` ↔ `channel.rs` (type generated) ↔ `test_de_gateway_contract` (10 frame) | KHỚP, bộ frame đóng. `heartbeat` là `deny_unknown_fields` — chính điều này làm bản test size đầu tiên của tôi “xanh vì lý do sai”, đã viết lại để chỉ phân biệt kích thước. |
| Device credential (JWT) | `credentials.py` (mint, EdDSA, `iss/aud/jti/device_id/pubkey_fp/caps`) ↔ `auth.rs::CredentialVerifier` | KHỚP; pin `alg=EdDSA` + `iss` + `aud` hai phía, HS256 bị từ chối (test Rust), `jti` ↔ `edge_devices.credential_kid`. |
| Policy pack signature | `policy_pack.canonical_json` (`sort_keys`, `separators`, `ensure_ascii=False`) ↔ `cowork/policy.rs::canonical_json` | KHỚP theo test hiện có; thêm xác nhận E2E-nhỏ: pack sau khi kế thừa grants **vẫn verify** (`verify_pack` trong 3 test mới). |
| `/internal/edge/*` | `_devices_internal` (4 route, `extra="forbid"`) ↔ `core.rs::CoreClient` (4 call) | KHỚP field-by-field (`lease_id`/`lease_pod`, `ReportBody` ↔ `JobReport`). Mới: `report` trả `accepted:false, error:"conflict"` cho máy đã thu hồi — `core.rs` đã xử lý `accepted:false` là “thông tin, không retry”, nên không cần đổi phía Rust. |
| Chart ↔ code (env) | `values*.yaml` ↔ `devices/config.py` + `edge-gateway/src/config.rs` | `AGENTOS_EDGE_GATEWAY_URL` **LỆCH luật nền/overlay → đã sửa** (P2-6). `AGENTOS_EDGE_INTERNAL_TOKEN` (gateway) phải bằng `BROWSER_WORKER_INTERNAL_TOKEN` (api/worker) — chỉ comment trong chart gateway nói, xem §7. |
| Trace một giá trị E2E | `grn_<sha256(mode\nroot)[:12]}` → pack đã ký → `active_pack` → giữ nguyên qua `PATCH` → verify chữ ký | Trace được qua test thật (HTTP TestClient + Postgres thật), không mock hai đầu rời. **Chưa trace qua ingress/kind** (xem §5 “chưa kiểm”). |

---

## 4. Tech-freshness (§8.4 — verify version resolve THẬT, không tin spec)

Phương pháp: `crates.io/api/v1/crates/<c>` → `max_stable_version`; `pip index versions`; Context7
(`/websites/rs_axum_axum`) cho API + mặc định của `WebSocketUpgrade`, đối chiếu lại source vendored.

| Dep | Đang pin | Latest (đã verify) | Verdict |
|---|---|---|---|
| axum | 0.8.9 | 0.8.9 | ✅ |
| tokio | 1.53.3 | 1.53.3 | ✅ |
| tokio-tungstenite (dev) | 0.30.0 | 0.30.0 | ✅ |
| ed25519-dalek | 3.0.0 | 3.0.0 | ✅ (dùng `verify_strict` — đúng khuyến nghị cho key từ ngoài) |
| reqwest | 0.13.5 | 0.13.5 | ✅ (`rustls`, không OpenSSL hệ thống) |
| prometheus | 0.14.0 | 0.14.0 | ✅ |
| base64 / getrandom / thiserror | 0.23.1 / 0.4.3 / 2.0.21 | giống | ✅ |
| **jsonwebtoken** | **10.3.0** | **11.1.0** | ⚠️ **chậm 1 major** — breaking (crate này đổi backend theo feature; đã thấy `fetch_update`→`try_update` kiểu deprecation của toolchain), **report, không tự nâng trong review** (§8.4: breaking ⇒ report). Ledger. |
| PyJWT | 2.15.1 | 2.15.1 | ✅ |
| cryptography | 48.0.1 | 50.0.2 | ⚠️ chậm 2 major — `requirements*.txt` **ngoài phạm vi file**, report + ledger. |
| API deprecated trong code mới | — | — | ✅ không có. (Phát sinh 1 lần trong test tôi viết: `AtomicUsize::fetch_update` đã deprecated ở toolchain hiện tại → đã đổi sang mutex, `clippy -D warnings` xanh.) |

---

## 5. Test thật (output dán nguyên)

**Backend (PG-only, không xdist, từng file)** — `AGENTOPS_TEST_PG_URL=…@127.0.0.1:5434/agentos_test`:

```
test_de_chart_values.py                            8 passed     (mới)
test_de_devices_api.py                             25 passed    (21 → +4)
test_de_dispatch_byot.py                           16 passed    (15 → +1)
test_de_enrolment.py                               26 passed    (25 → +1, 3 test dọn sang devices_api)
test_de_gateway_contract.py                        30 passed    (29 → +1)
test_de_grants.py                                  20 passed    (mới — bề mặt grant trước đó 0 test)
test_de_recordings.py                              15 passed
test_de_s3_external_url.py                         9 passed
test_de_schedule_and_pack.py                       10 passed
TOTAL_DEVICE_TESTS=159                             (baseline đầu phiên: 124)
```

Suite lân cận (chống hồi quy do đổi contract + permissions): `test_rbac_matrix.py` 36 · `test_rbac_open_to_all.py` 18 ·
`test_workforce_contract.py` 15 · `test_workforce_workers_api.py` 32 · `test_chat_cards_schema.py` 34 ·
`test_sot_guard.py` 7 · `test_config_sot_p5_clean.py` 65 — **tất cả passed**.

**Đỏ-khi-gỡ (đã thực sự gỡ rồi phục hồi, bằng chứng in ra):**

```
P1-1  AssertionError: đổi quyền không được xoá thư mục đã cấp            (1 failed, 19 passed)
P1-2  assert body["accepted"] is False → assert True is False            (1 failed)
P1-3  AssertionError: GET /devices: the contract publishes query parameters
      the handler never reads: ['status', 'user_sub']                    (4 failed)
P2-3  "an oversized frame must not be forwarded to the core"             (1 failed)
P2-4  panicked at tests/edge_connect.rs:277 (closed while waiting for `job`)
P2-7  assert not ['_session_ref']                                        (1 failed)
P2-3b const invariant: error[E0080] assertion failed: MAX_FRAME_BYTES < 16 << 20  (build fail)
```
Mỗi lần đều `diff` lại file sau khi phục hồi → `RESTORED_IDENTICAL`.

**Rust (`services/edge-gateway`)**:
```
cargo fmt --check            → FMT_OK
cargo clippy --all-targets -- -D warnings → Finished (0 warning)
cargo test                   → 52 (lib) + 7 (contracts_edge_job) + 6 (edge_connect) + 5 (http_surface) + 2 (server_lifecycle) = 72 passed, 0 failed
```

**Contract codegen**: `bash scripts/contracts/gen.sh` → `ts typecheck ok` · `py import ok` · `rs parse ok`,
và **idempotent** (md5 của 3 file generated không đổi khi chạy lại → `GEN_IDEMPOTENT`).
⚠️ `scripts/contracts/check.sh` so **worktree ↔ index**, nên khi file generated còn *unstaged* nó báo drift
(exit 2) dù hoàn toàn đúng — chứng minh: `git diff --stat contracts/generated` trước và sau khi regenerate
y nguyên. **Người commit phải `git add contracts/ contracts/generated/` rồi mới chạy `make contracts-check`.**

**Guardrails / scan**:
```
bash scripts/lint-guardrails.sh → FAILED: 1 error(s), 61 warning(s)
  BLOCKED: services/api/routes_sessions.py (405 LOC > 400 budget; no legacy baseline)
```
Lỗi duy nhất này **KHÔNG thuộc phạm vi review và không do thay đổi này**: file ở `HEAD` là 377 LOC
(`git show HEAD:services/api/routes_sessions.py | wc -l`), bị đẩy lên 405 bởi phần `v3-teach-byot` đang
nằm trong working tree (hunk thêm `_resume_shifts_awaiting_login`). Không sửa (ngoài FILES, file của lát khác) → §7 ledger.

```
bash scripts/secret-scan.sh <mọi file đã sửa> → BLOCK=0  WARN=0  INFO=5  CLEAN
```
(5 INFO đều là placeholder/fixture: `INTERNAL_TOKEN` trong test Rust, 4 dòng comment dạng DB-URL mẫu.)

**Kích thước file (§6.2)**: `routes_devices.py` 352/400 · `policy_pack.py` 401/500 · `jobs.py` 473/500 ·
`registry.py` 486/500 · `test_de_enrolment.py` 715/800 · `test_de_devices_api.py` 409/800 · `test_de_grants.py` 334/800.
Không file nào vượt budget (3 test mới được **dọn sang** `test_de_devices_api.py` để không đẩy
`test_de_enrolment.py` sát trần). `jobs.py`/`registry.py` còn rất ít khoảng trống → §7.

**Chưa kiểm (nói rõ, không trình bày như đã kiểm)**: không chạy E2E trên cụm kind (được yêu cầu không chạm cụm)
⇒ lời hứa “thu hồi ≤ 5 s” qua WSS thật, đường ingress `/edge/connect`, `replicaCount: 2` khi apply, và
`AGENTOS_EDGE_GATEWAY_URL` sau khi dời cổng sang overlay **đều chưa verify trên cụm**. `services/bff` và
`services/ui-v2` không typecheck lại — đã grep: hai cây này **không tham chiếu** `/devices`, và thay đổi
contract là thuần cộng thêm (query param optional + `maxItems`, thứ `openapi-typescript` chỉ sinh ra comment).

---

## 6. File đã sửa

**Production (7)**
- `services/runtime/devices/policy_pack.py` — kế thừa `grants` (P1-1); `scope_pack()`, `_decode_policy()`; giữ nguyên fail-closed của `active_pack` khi hàng không đọc được.
- `services/runtime/devices/jobs.py` — `report` từ chối máy không `active` (P1-2); `_device_status()`.
- `services/runtime/devices/registry.py` — `list_devices(status=…)` + `STATUS_VALUES` (P1-3).
- `services/runtime/devices/__init__.py` — sửa invariant 4 nói sai (P3-1).
- `services/api/routes_devices.py` — `user_sub`/`status` trên `GET /devices` (P1-3).
- `services/api/_devices_internal.py` — audit qua writer dùng chung + `decision_hash` (P3-2).
- `services/runtime/activities/edge_dispatch.py` — luật tiền tố `_` cho payload (P2-7).

**Edge Gateway (3)**
- `services/edge-gateway/src/channel.rs` — 3 hằng số ceiling + `const _: () = assert!` ; lease lỗi không đóng kênh (P2-3, P2-4).
- `services/edge-gateway/src/app.rs` — áp ceiling lên `WebSocketUpgrade`.
- `services/edge-gateway/tests/edge_connect.rs` — 2 test mới + failure-injection cho stub core.

**Contract (1 + generated)**
- `contracts/openapi/agentos-core.yaml` — khai `scope`/`include_revoked`; `maxItems` 20/20.
- `contracts/generated/{ts,python,rust}/*` — regenerate bằng `scripts/contracts/gen.sh` (không sửa tay).

**Hạ tầng (5)**
- `infra/helm/agentos-edge-gateway/values.yaml` — `replicaCount: 2`.
- `infra/helm/agentos-{api,worker}/values.yaml` — gateway URL không cổng dev.
- `infra/helm/agentos-{api,worker}/values-local.yaml` — gateway URL `:8443`.

**Test (5)**
- `services/tests/test_de_grants.py` **(mới, 20 test)** · `services/tests/test_de_chart_values.py` **(mới, 8 test)**
- `services/tests/test_de_enrolment.py` (+ test hợp đồng query param) · `test_de_devices_api.py` (+4 test filter)
- `test_de_gateway_contract.py` (+1) · `test_de_dispatch_byot.py` (+1)

**Không chạm** (theo yêu cầu): `docs/techdebt/TECHDEBT.md`, `docs/specs/**`, `services/api/config.py`,
`config_fallback.py`, `scripts/set_minio_cors.py`, `_device_permissions.py`, `_devices_shapes.py`,
`routes_device_grants.py`, `routes_device_recordings.py`, `migrations/*`, `operations/base.py`,
`workforce_seed/packs/device-sample.json` (đã đọc hết, không có finding cần sửa), và `tmp/wt-head/**`.

---

## 7. Ledger (§10 — người gộp commit ghi vào `docs/techdebt/TECHDEBT.md`, tôi không được sửa file đó)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | api | **`routes_sessions.py` 405 LOC > budget 400** — guardrail BLOCK, fail sẵn trong working tree, **không do review này** (HEAD = 377). | Tách theo khuôn `routes_sessions_resume` mà chính diff đó đã tạo. |
| P2 | infra | Gateway dùng chung secret nội bộ của browser-worker: `AGENTOS_EDGE_INTERNAL_TOKEN` phải **bằng** `BROWSER_WORKER_INTERNAL_TOKEN` (tên thời v2, trái tiền tố `AGENTOS_*` của ADR-0069) và chỉ một comment trong chart gateway nói ra điều đó. | Cho gateway token riêng + dependency `verify_edge_token` khi `services/api/{auth,config}.py` mở để sửa (đúng follow-up `_devices_internal` docstring đã ghi). |
| P2 | contracts | `PATCH /devices/{id}`: contract cho `status` cả enum `DeviceStatus` (server chỉ nhận `revoked` — đúng theo ADR-0066 §5), và mô tả path nói “widening capabilities returns the device to `pending`” — hành vi **không tồn tại**. Nằm ngoài phần đã đổi của `contracts/**` nên không tự sửa. | Siết `DevicePatch.status` còn `enum: [revoked]`, bỏ câu `pending`, regenerate. |
| P2 | infra | `agentos-edge-gateway` deployment **không có** annotation `checksum/secret` như chart api ⇒ đổi Secret không tự rollout (deploy-fast có restart nên chưa lộ). | Thêm annotation như `agentos-api/templates/deployment.yaml:28`. |
| P2 | deps | `jsonwebtoken` 10.3.0 → 11.1.0 (breaking). | Nâng trong một thay đổi riêng, chạy lại toàn bộ test credential. |
| P2 | deps | `cryptography` 48.0.1 → 50.0.2 (repo-wide). | Batch nâng dependency Python. |
| P3 | api | `POST /devices/pairings` không chặn số pairing mở trên mỗi người (ghi hàng không giới hạn bởi một người đã đăng nhập; token 256-bit nên không phải lỗ brute-force). | Cap ví dụ 10 pairing `issued` mỗi user, hoặc `expire_overdue` theo lịch. |
| P3 | api | `POST /devices/recordings` lưu `target_url` không kiểm scheme (`javascript:` lưu được). **Không phải hồi quy của lát này** — `routes_recording.py` cũng vậy; hiện không consumer nào render nó thành href (`sessions.target_url` mới là chỗ được render, bề mặt khác). | Validate `^https?://` ở cả hai writer. |
| P3 | runtime | `jobs.py` 473/500 và `registry.py` 486/500 LOC — gần trần, thêm một hàm là vỡ budget. | Tách `jobs.py` thành `jobs_read`/`jobs_write` khi cần chạm lần tới. |
| P3 | gateway | `channel.rs` 868 LOC (luật §6.2 chỉ áp `.py/.ts/.tsx` nên không BLOCK, nhưng là file lớn nhất crate). | Tách `pump`/`handle_frame` sang `channel_pump.rs` khi chạm lần tới. |

---

## 8. Cần B quyết (không tự làm)

1. **Presence fail-closed vs bão reconnect.** Tôi đã giữ nguyên: lỗi `presence` ⇒ đóng socket (đúng, vì thu hồi
   đi trong reply của nó, và nới ra là phá lời hứa ≤5 s của O-1). Hệ quả còn lại: core API chết ~10 s làm **mọi**
   máy rụng gần như đồng thời, và phía server không có jitter — việc giãn reconnect nằm ở client Cowork.
   Cần B chốt: (a) giữ nguyên + yêu cầu backoff-jitter ở client là exit gate của DE-2, hay (b) cho phép bỏ qua
   N nhịp presence lỗi liên tiếp (nới trần thu hồi thành `N × presence_interval`, phải ghi vào ADR-0066).
2. **`replicaCount: 2` trên cụm local.** Tôi sửa chart theo ADR nhưng **không deploy**. Nếu B muốn kind chỉ chạy
   1 pod cho tiết kiệm, chỗ đúng là `values-local.yaml` (và `test_de_chart_values` chỉ ghim values nền).
3. **`scope=tenant` có nên tồn tại song song với `user_sub`?** Hiện cả hai đều IT-only và cùng trả về roster.
   Tôi khai cả hai vào hợp đồng để code và contract khớp *đúng hiện trạng*. Nếu B muốn một đường duy nhất,
   bỏ `scope` là breaking với FE tương lai — chốt trước khi màn “Thiết bị” (DE-2) được viết.

---

## VERDICT

**SẴN SÀNG (có điều kiện)** cho phần *server + Edge Gateway + hạ tầng* của `v3-device-execution`:

- 0 finding P0–P1 còn lại · 0 P2–P3 actionable còn lại trong phạm vi file (mọi mục còn lại đã vào ledger/§8 với lý do).
- 159 test backend device + 72 test Rust + 7 suite lân cận **xanh**; mỗi bản sửa có test **đỏ-khi-gỡ đã chứng minh bằng output thật**.
- `secret-scan` **CLEAN** (BLOCK=0, WARN=0). `cargo fmt/clippy -D warnings` sạch. Codegen 3 ngôn ngữ in-sync + idempotent.
- `lint-guardrails` còn **1 error pre-existing ngoài phạm vi** (`routes_sessions.py` 405 LOC, đã chứng minh có sẵn ở HEAD).

**Điều kiện trước khi gọi DE-2…DE-5 là done** (nằm ngoài quyền của review này):
1. E2E trên kind qua ingress thật: thu hồi ≤ 5 s, `/edge/connect` sau khi dời cổng sang overlay, `replicaCount: 2`
   (cần `deploy-fast.sh --helm api worker edge-gateway` rồi kiểm 3 tầng env như AD-2 đã làm).
2. `git add contracts/ contracts/generated/` **rồi** `make contracts-check` (xem §5).
3. Ghi 10 dòng ledger ở §7 vào `docs/techdebt/TECHDEBT.md`, và §Reviewer Log của spec (append-only, `Pass 1 — 2026-10-18`).
4. Bề mặt Portal “Thiết bị”/“Cấp thư mục” (FE, O-1/O-6) **không thuộc review này** — `services/ui-v2` chưa tham chiếu `/devices`.
