# ADR-0066 — Liên kết Bàn làm việc & Edge Gateway: Keycloak public client PKCE S256 + loopback `http://127.0.0.1` (Device Grant dự phòng); keypair per máy (PAD); pairing bootstrap-token → device credential **EdDSA** + duyệt capability (OpenClaw, clean-room); policy catalog server-owned một schema (OpenWork); WSS outbound + **outbox per-device**; **Edge Gateway viết Rust (tokio + axum)**

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified Keycloak/Tauri/OpenClaw/OpenWork/PAD docs 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** + **đồng thuận replay/desktop automation** + **DPIA Cowork** trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (danh tính thiết bị, thu hồi, kênh điều khiển máy nhân viên)
**Affected pillars / streams:** Pillar 05 (Keycloak client, Helm `agentos-edge-gateway`, ingress WSS) · Pillar 04 (`services/edge_gateway/` **Rust**, migrations `edge_devices`/`edge_jobs`, `routes_devices.py`, placement seam) · Pillar 06 (policy pack, audit)
**Related plan(s):** spec R-5, R-6, R-7, R-9, R-11, T-5, T-6, T-7, T-10, T-12 · kiến trúc §2 (C4–C6), §3 F1–F2, D3 · ADR-0052/0056 (Keycloak hub), ADR-0059 (client Tauri/Rust + extension), ADR-0065 (sổ tay), **ADR-0067** (ngôn ngữ theo tầng), **ADR-0069** (deployment mới, API không tiền tố version)
**Reuse strategy:** **ADOPT** Keycloak sẵn có (PKCE S256 per-client, redirect đặc biệt `http://127.0.0.1` mọi port, Device Authorization Grant per-client) · **BUILD** Edge Gateway **bằng Rust (tokio + axum)** trong deployment mới — *mẫu thiết kế* lấy từ fan-out của `services/api/sse_bus_redis.py` và `services/api/_ws_ticket.py` (ticket ngắn hạn, resource-scoped), **không copy code**, hợp đồng bằng schema trong repo (ADR-0067) · **LEARN clean-room**: Power Automate Desktop (keypair sinh tại máy, server giữ pubkey, secret niêm phong bằng pubkey máy, outbound-only 443 + long-poll fallback, service identity riêng), OpenClaw (`oc-pair://` setup code = endpoint + token 10 phút dùng 1 lần + cert pin; token bootstrap ≠ credential máy; duyệt capability, mở rộng ⇒ pending mới, không leo thang im lặng), OpenWork (policy catalog typed, enforcement server-owned, không phải host list do renderer đẩy) · **AVOID** nhúng code OpenClaw/OpenWork `ee/`; **AVOID** credential đối xứng kiểu HMAC cho thiết bị.

---

## Context

R-5/R-6: máy user liên kết bằng danh tính Keycloak không mật khẩu trong app; máy nối **ra**, server không vào máy; thu hồi có hiệu lực ngay; không mất job khi 1 pod gateway chết. Hôm nay chưa có gì (0 code). Đã kiểm 2026-10-14: Keycloak 26.8.1; per-client "PKCE method = S256", toggle "OAuth 2.0 Device Authorization Grant" (RFC 8628), redirect đặc biệt `http://127.0.0.1` cho phép mọi port (RFC 8252 §8.3; docs khuyên **không** dùng `localhost`), `urn:ietf:wg:oauth:2.0:oob` cho máy không có trình duyệt; realm template hiện có client `agentops-web` (PKCE S256 + ROPC) nhưng chưa có client desktop.

## Decision

1. **Client Keycloak mới `rai-cowork`** (public, PKCE S256 bắt buộc, `standardFlowEnabled`, redirect `http://127.0.0.1`, **không** `directAccessGrants`), bật Device Authorization Grant làm dự phòng cho máy chặn loopback. Token refresh/offline cất keychain OS; access token ngắn hạn, **không bao giờ vào `localStorage`** (ADR-0059 §5, ADR-0068).
2. **Keypair per máy**: khi liên kết, host Tauri sinh keypair **Ed25519** trong keychain, gửi **chỉ pubkey** lên `POST /devices/enroll` (không tiền tố version) cùng token Keycloak; bản ghi `edge_devices(tenant_id, user_sub, device_id, pubkey, status, capabilities, last_seen)`; secret giao cho máy (ví dụ cookie phiên replay) MUST **niêm phong bằng pubkey máy** (PAD) — server không giữ bản rõ.
3. **Pairing (OpenClaw, viết lại clean-room)**: liên kết lần đầu qua deep-link `rai-cowork://pair?code=…` chứa endpoint + **bootstrap token 10 phút, dùng 1 lần** + pin cert; bootstrap token đổi lấy **device credential** = **JWT ký EdDSA** bằng khoá ký riêng của Edge (`AGENTOS_EDGE_SIGNING_KEY`, **mới** — prefix theo ADR-0069), **ràng buộc pubkey máy**. **KHÔNG dùng HMAC/HS256**: `services/api/_ws_ticket.py` (ticket WS, HMAC-SHA256 dẫn xuất từ khoá vault) là **tiền lệ đối xứng cần tránh lan** sang credential thiết bị (board review §8 dòng 21) — credential máy phải verify được bằng **public key** và không cho phép bên verify tự mint. **Capability surface** (replay, file, screen, desktop_action…) phải được duyệt theo policy; mở rộng surface ⇒ **yêu cầu pending mới**, không leo thang im lặng; không auto-approve theo CIDR ở v3.
4. **Kênh + dispatch**: host Tauri mở **WSS outbound** `wss://…/edge/connect` qua ingress tới `agentos-edge-gateway` (**≥ 2 replica**); xác thực = JWT Keycloak + chữ ký device; **lease** trong Redis (device online, job đang chạy, seq/ack); reconnect backoff + jitter; long-poll HTTPS fallback ≤ 5 s + hold (PAD). **Giao job bằng OUTBOX PER-DEVICE** (bảng/`stream` riêng cho từng `device_id`) — **không** dùng Redis stream + consumer group kiểu competing-consumers, vì nhóm cạnh tranh **không** route được job tới đúng pod đang giữ WSS của máy đó (board review §8 dòng 22). Frame có `seq`, `ack`, `lease_id`; **`edge_jobs.seq_last` là BIGINT** (dòng 39); kill 1 pod ⇒ lease chuyển pod khác, job không mất (R-6 chaos).
5. **Thu hồi (≤ 5 s)**: `PATCH /devices/{id} status=revoked` ⇒ gateway đóng WSS ≤ 5 s, từ chối reconnect, device credential vào denylist Redis + PG; **đồng thời thu hồi offline session của user/thiết bị trên Keycloak**; **client MUST huỷ job đang chạy + xoá secret đã niêm phong** trên máy (board review §8 dòng 23); job chờ ⇒ `degraded` resolvable.
6. **Policy pack** (OpenWork, clean-room): **MỘT schema duy nhất** do module `policy_pack` sở hữu (`desktop_policy.schema.json` trong repo, contract-first ADR-0067): grant thư mục, allowlist domain/app, trần L, chế độ duyệt. Server sở hữu và **ký** bằng khoá server; client verify chữ ký trước khi áp; **không bao giờ** nhận host list/quyền từ WebView; "luật chặt hơn thắng" giữa policy tenant/user/device; policy hỏng ⇒ **fail-closed**.
7. **Placement seam** (AD-09): `RunWorkflow` gặp bước `placement: device` ⇒ activity `edge_dispatch` → gateway chọn máy online theo `worker_id`/`user_sub` → job → kết quả qua signal `edge_job_update`; timeout theo policy. **Enum `edge_jobs.kind` KHÔNG có `'op'`** (OQ-28 + ADR-0067: op xác định chạy ở server; máy chỉ làm tay) và chỉ được khai trong **một** schema `edge_job.schema.json` (board review §8 dòng 19 — không enum thứ hai cho sổ tay/brain sync).
8. **Audit/metrics**: mọi enroll/pair/revoke/job ghi audit; Prometheus `agentos_edge_*` (kết nối, lease, job latency, lỗi). Bảng `edge_*` ghi nhiều ⇒ **partition tháng + DETACH** theo khuôn `services/runtime/migrations/domain_period_dataset.py` (dòng 40).

## Cập nhật quyết định (B, 2026-10-14 — vòng 3)

1. **Edge Gateway viết RUST (tokio + axum)**, không phải Python (SoT §3). Lý do: fan-out WSS nhiều kết nối dài là đúng chỗ Rust mạnh, và baseline đo được của tầng Python là **~5,3 rps/pod do CPU của một event-loop** (`docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md`). Khuôn code Python hiện có (`sse_bus_redis.py`, `_ws_ticket.py`) chỉ dùng làm **mẫu thiết kế**, không phải nguồn copy; hợp đồng frame/policy là **schema trong repo** (contract-first, ADR-0067) nên hai phía (Rust gateway ↔ Rust client ↔ Python core) không lệch.
2. **Phân quyền capability** (SoT §7): `devices.manage` (xem/thu hồi/liên kết máy của người khác) = **chỉ IT**; capability **`screen` và `desktop_action` = USER TỰ DUYỆT trên máy của họ** (không cần IT, nhưng vẫn ghi audit và vẫn dưới trần policy tenant). **Vision fallback: hoãn.**
3. **Client phía máy là Rust trong host Tauri** (ADR-0059 vòng 3): không sidecar Python, không PyInstaller ⇒ WSS client, policy enforcer, grant thư mục, hash/upload đều ở host Rust; trình duyệt do extension TS điều khiển qua native messaging.
4. **Tên hạ tầng theo deployment mới** (ADR-0069): chart/deployment `agentos-edge-gateway`, namespace `agentos`, host `agentos.test` (local), env prefix `AGENTOS_*`; path `/devices`, `/edge/connect` **không tiền tố version**.

## Cập nhật quyết định (B, 2026-12-17 — #3346)

- **Một máy một người.** Máy chỉ chạy việc của người đã liên kết. Người khác đăng nhập trên máy thì host ngắt kênh và dừng việc đang chạy.
- **Đổi chủ:** `POST /devices/enroll` nhận thêm `replaces {pubkey_ed25519, proof}`; `proof` là chữ ký bằng **khóa cũ** trên `replace ⏎ pairing_token ⏎ sub ⏎ pubkey mới`. Core thu hồi liên kết cũ trong cùng giao dịch và ghi audit ở tenant của liên kết cũ. Khóa không được dùng lại cho người mới.

## Consequences

### Positive
- Không mật khẩu/secret dùng chung trong binary; thu hồi per máy (có cả offline session Keycloak); secret niêm phong per máy; server không bao giờ mở cổng vào máy nhân viên.
- Credential thiết bị **EdDSA** (verify bằng public key) ⇒ pod verify không thể tự mint credential; không lan tiền lệ HMAC của `_ws_ticket.py`.
- Tái dùng Keycloak (ADR-0052/0056), Redis, Temporal signal; gateway là dịch vụ nhỏ, một mục đích.
- Outbox per-device làm việc dispatch **đúng pod đang giữ WSS** ⇒ không mất job vì competing-consumers.

### Negative
- Thêm deployment + chart + runbook **và một ngôn ngữ ở tầng này (Rust)**: cần CI Rust (clippy, test), image base, kỹ năng vận hành; hợp đồng frame phải là schema trong repo để không lệch với core Python (ADR-0067).
- Cần test chaos (kill pod, rút mạng) và test bảo mật pairing (token tái sử dụng, cert pin, credential giả chữ ký).
- Device Grant/loopback phụ thuộc cấu hình realm của công ty — cần đội Keycloak bật per-client.

### Neutral
- Khi Kong (ADR-0056) nhận WSS, route `/edge` có thể dời sau Kong mà không đổi giao thức.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | ROPC (`/auth/login` như ui-v2) cho desktop | Mật khẩu đi qua app; không MFA/SSO broker; Keycloak khuyến nghị bỏ. |
| A2 | Nhúng gateway/node OpenClaw | CVE 2026 hàng loạt, exec mặc định mở, telemetry mặc định bật. |
| A3 | OpenWork control plane (`ee/`) | License thuê bao > 5 user; bus-factor 1. |
| A4 | Server mở kết nối vào máy (VPN/ngrok/remote control) | Trái AD-08, mở bề mặt tấn công máy nhân viên. |
| A5 | Đặt WSS trong `agentos-api` | SPOF; mất job khi restart; gateway riêng ≥ 2 replica theo plan. |
| A6 | **Viết Edge Gateway bằng Python** (khuôn `sse_bus_redis.py`) | Tầng này là fan-out WSS + nhiều kết nối dài; baseline Python đo được ~**5,3 rps/pod** vì CPU một event-loop (`docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md`); Rust (tokio+axum) cho cùng số pod nhiều kết nối hơn, và đây là service nhỏ, biên rõ, hợp đồng bằng schema ⇒ chi phí polyglot thấp (ADR-0067). |
| A7 | **HMAC/HS256 cho device credential** (như `_ws_ticket.py`) | Khoá đối xứng dùng chung: mọi bên verify đều có thể **mint**; không thu hồi/rotate theo thiết bị được rõ ràng (board review §8 dòng 21). |
| A8 | Redis stream + consumer group để giao job | Competing-consumers không route tới **pod đang giữ WSS** của máy đó ⇒ job treo hoặc mất (board review §8 dòng 22). |

## Implementation Tasks

### Infra
- Keycloak realm/provision (deployment mới): client `rai-cowork` (PKCE S256, redirect `http://127.0.0.1`, device grant ON) (spec T-5).
- `infra/helm/agentos-edge-gateway/` (**mới**, ≥ 2 replica, Redis), ingress path `/edge` WSS (timeout dài), namespace `agentos` (ADR-0069).
- Secret `AGENTOS_EDGE_SIGNING_KEY` (khoá EdDSA ký device credential) qua Secret/ExternalSecrets — **không** nằm trong chart.

### Backend
- `services/runtime/migrations/` (deployment mới) — `edge_devices`, `edge_jobs` (`seq_last` **BIGINT**, `kind` **không** có `'op'`, partition tháng), denylist; idempotent.
- `services/api/routes_devices.py` (mới) — `/devices` enroll/pair/list/revoke (auth default DENY; `devices.manage` **chỉ IT**; `screen`/`desktop_action` user tự duyệt) (T-6).
- `services/edge_gateway/` (**mới, Rust: tokio + axum**) — WSS, verify JWT Keycloak + chữ ký device EdDSA, lease Redis, **outbox per-device**, policy pack đã ký (T-7).
- `services/runtime/edge/placement.py` (mới), `services/runtime/activities/edge_dispatch.py` (mới), signal `edge_job_update` trong `services/runtime/workflow.py` (hiện có) (T-10); `services/runtime/edge/policy_pack.py` (mới) — **sở hữu duy nhất** `desktop_policy.schema.json` (T-12).
- Schema contract-first trong repo: `edge_job.schema.json`, `desktop_policy.schema.json` (mới) — codegen/validate cho Rust (serde) + Python (pydantic) + TS, CI fail khi lệch (ADR-0067).

### Tests
- Hợp đồng frame `edge_job.schema.json` **cả hai phía** (Rust ↔ Python); pairing: bootstrap token dùng 2 lần ⇒ từ chối, cert pin sai ⇒ từ chối, credential HMAC-style ⇒ từ chối (đỏ-khi-gỡ); revoke ≤ 5 s **+ offline session Keycloak bị thu hồi + client xoá secret**; chaos kill pod giữa job (outbox giữ job); policy pack chữ ký sai ⇒ fail-closed; `edge_jobs.kind='op'` ⇒ schema từ chối.

## References

- Keycloak docs (securing-apps OIDC layers; server_admin client settings PKCE/Device Grant/redirect 127.0.0.1) · Tauri deep-link/updater/capabilities · Microsoft Learn PAD architecture · OpenClaw docs `gateway/pairing.md`, `nodes/index.md` · OpenWork `docs/desktop-app-policies.md`
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3, §7, §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 19, 20, 21, 22, 23, 39, 40
- Baseline hiệu năng: `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md` (~5,3 rps/pod, event-loop CPU-bound)
- spec R-5/R-6/R-9 · kiến trúc §3 F1–F2, D3 · ADR-0052, 0056, 0059, 0065, **0067**, **0069**
