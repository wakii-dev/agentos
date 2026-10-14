# ADR-0066 — Liên kết Bàn làm việc & Edge Gateway: Keycloak public client PKCE S256 + loopback `http://127.0.0.1` (Device Grant dự phòng); keypair per máy (PAD); pairing bootstrap-token → device credential + duyệt capability (OpenClaw, clean-room); policy catalog server-owned (OpenWork); WSS outbound, lease Redis — BUILD trong AgentOS

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified Keycloak/Tauri/OpenClaw/OpenWork/PAD docs 2026-10-14)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (danh tính thiết bị, thu hồi, kênh điều khiển máy nhân viên)
**Affected pillars / streams:** Pillar 05 (Keycloak client, Helm `agentops-edge-gateway`, ingress WSS) · Pillar 04 (`services/edge_gateway/`, `migrations/edge_devices.py`, `routes_v3_devices.py`, placement seam) · Pillar 06 (policy pack, audit)
**Related plan(s):** spec R-5, R-6, R-7, R-9, R-11, T-5, T-6, T-7, T-10, T-12 · kiến trúc §2 (C4–C6), §3 F1–F2, D3 · ADR-0052/0056 (Keycloak hub), ADR-0059 (client), ADR-0065 (sổ tay)
**Reuse strategy:** **ADOPT** Keycloak sẵn có (PKCE S256 per-client, redirect đặc biệt `http://127.0.0.1` mọi port, Device Authorization Grant per-client) · **BUILD** Edge Gateway (deployment mới, theo khuôn `sse_bus_redis.py` + `_ws_ticket.py`) · **LEARN clean-room**: Power Automate Desktop (keypair sinh tại máy, server giữ pubkey, secret niêm phong bằng pubkey máy, outbound-only 443 + long-poll fallback, service identity riêng), OpenClaw (`oc-pair://` setup code = endpoint + token 10 phút dùng 1 lần + cert pin; token bootstrap ≠ credential máy; duyệt capability, mở rộng ⇒ pending mới, không leo thang im lặng), OpenWork (policy catalog typed, enforcement server-owned, không phải host list do renderer đẩy) · **AVOID** nhúng code OpenClaw/OpenWork `ee/`.

---

## Context

R-5/R-6: máy user liên kết bằng danh tính Keycloak không mật khẩu trong app; máy nối **ra**, server không vào máy; thu hồi có hiệu lực ngay; không mất job khi 1 pod gateway chết. Hôm nay chưa có gì (0 code). Đã kiểm 2026-10-14: Keycloak 26.8.1; per-client "PKCE method = S256", toggle "OAuth 2.0 Device Authorization Grant" (RFC 8628), redirect đặc biệt `http://127.0.0.1` cho phép mọi port (RFC 8252 §8.3; docs khuyên **không** dùng `localhost`), `urn:ietf:wg:oauth:2.0:oob` cho máy không có trình duyệt; realm template hiện có client `agentops-web` (PKCE S256 + ROPC) nhưng chưa có client desktop.

## Decision

1. **Client Keycloak mới `rai-cowork`** (public, PKCE S256 bắt buộc, `standardFlowEnabled`, redirect `http://127.0.0.1`, **không** `directAccessGrants`), bật Device Authorization Grant làm dự phòng cho máy chặn loopback. Token refresh/offline cất keychain OS; access token ngắn hạn.
2. **Keypair per máy**: khi liên kết, sidecar sinh keypair (Ed25519) trong keychain, gửi **chỉ pubkey** lên `POST /v3/devices/enroll` cùng token Keycloak; bản ghi `edge_devices(tenant_id, user_sub, device_id, pubkey, status, capabilities, last_seen)`; secret giao cho máy (ví dụ cookie session replay) MUST niêm phong bằng pubkey máy (PAD) — server không giữ bản rõ.
3. **Pairing (OpenClaw, viết lại clean-room)**: liên kết lần đầu qua deep-link `rai-cowork://pair?code=…` chứa endpoint + **bootstrap token 10 phút, dùng 1 lần** + pin cert; bootstrap token đổi lấy **device credential** (JWT ký bởi server, ràng buộc pubkey máy); **capability surface** (replay, file, screen…) phải được duyệt theo policy; mở rộng surface ⇒ yêu cầu pending mới, không leo thang im lặng; mặc định duyệt thủ công bởi quản lý/người dùng theo policy (không auto-approve theo CIDR ở v3).
4. **Kênh**: sidecar mở **WSS outbound** `wss://…/edge/connect` qua ingress (proxy-read-timeout 600 đã có) tới `agentops-edge-gateway` (deployment mới ≥2 replica); xác thực = JWT Keycloak + chữ ký device; **lease** trong Redis (device online, job đang chạy, seq/ack); reconnect backoff+jitter, long-poll HTTPS fallback (PAD); frame có `seq`, `ack`, `lease_id`; kill 1 pod ⇒ lease chuyển pod khác, job không mất (R-6 chaos).
5. **Thu hồi**: `PATCH /v3/devices/{id} status=revoked` ⇒ gateway đóng WSS ≤5 s, từ chối reconnect, device credential vào denylist Redis + PG; job chờ ⇒ `degraded` resolvable.
6. **Policy pack** (OpenWork, clean-room): catalog policy **typed** (`desktop_policies` schema: grants thư mục, allowlist domain/app, trần L, chế độ duyệt), do server sở hữu và **ký** bằng khoá server; sidecar verify chữ ký trước khi áp; không bao giờ nhận host list/quyền từ UI renderer; "luật chặt hơn thắng" giữa policy tenant/user/device.
7. **Placement seam** (AD-09): `RunWorkflow` gặp bước `placement: device` ⇒ activity `edge_dispatch` → gateway chọn máy online theo `agent_id/user_sub` → job → kết quả qua signal `edge_job_update` (pattern approve signal + `request_id` đã có); timeout theo policy.
8. **Audit/metrics**: mọi enroll/pair/revoke/job ghi audit; Prometheus `agentops_edge_*` (kết nối, lease, job latency, lỗi).

## Consequences

### Positive
- Không mật khẩu/secret dùng chung trong binary; thu hồi per máy; secret niêm phong per máy; server không bao giờ mở cổng vào máy nhân viên.
- Tái dùng Keycloak (ADR-0052/0056), Redis, Temporal signal; gateway là dịch vụ nhỏ, khuôn code có sẵn.

### Negative
- Thêm deployment + chart + runbook; cần test chaos (kill pod, rút mạng) và test bảo mật pairing (token tái sử dụng, cert pin).
- Device Grant/loopback phụ thuộc cấu hình realm công ty (`ain-dev`) — cần đội Keycloak bật per-client.

### Neutral
- Khi Kong (ADR-0056) nhận WSS, route `/edge` có thể dời sau Kong mà không đổi giao thức.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | ROPC (`/auth/login` như ui-v2) cho desktop | Mật khẩu đi qua app; không MFA/SSO broker; Keycloak khuyến nghị bỏ. |
| A2 | Nhúng gateway/node OpenClaw | CVE 2026 hàng loạt, exec mặc định mở, telemetry mặc định bật. |
| A3 | OpenWork control plane (`ee/`) | License thuê bao > 5 user; bus-factor 1. |
| A4 | Server mở kết nối vào máy (VPN/ngrok/remote control) | Trái AD-08, mở bề mặt tấn công máy nhân viên. |
| A5 | Đặt WSS trong `agentops-api` (replica 1) | SPOF; mất job khi restart; gateway riêng ≥2 replica theo plan. |

## Implementation Tasks

### Infra
- `infra/keycloak/agentops-realm.template.json` + `provision-keycloak.sh`: client `rai-cowork` (PKCE S256, redirect `http://127.0.0.1`, device grant ON) (spec T-5).
- `infra/helm/agentops-edge-gateway/` (≥2 replica, Redis), ingress path `/edge` WSS.

### Backend
- `services/runtime/migrations/edge_devices.py` (+ `edge_jobs`, denylist) idempotent; `services/api/routes_v3_devices.py` (enroll/pair/list/revoke, auth DENY mặc định) (T-6).
- `services/edge_gateway/` (WSS, verify JWT + chữ ký device, lease Redis, dispatcher, policy pack ký) (T-7).
- `services/runtime/edge/placement.py`, `activities/edge_dispatch.py`, signal `edge_job_update` trong `workflow.py` (T-10); `edge/policy_pack.py` (T-12).

### Tests
- Hợp đồng frame `edge_job.schema.json` 2 phía; pairing: bootstrap token dùng 2 lần ⇒ từ chối, cert pin sai ⇒ từ chối; revoke ≤5 s; chaos kill pod giữa job; policy pack chữ ký sai ⇒ fail-closed.

## References

- Keycloak docs (securing-apps OIDC layers; server_admin client settings PKCE/Device Grant/redirect 127.0.0.1) · Tauri deep-link/updater · Microsoft Learn PAD architecture · OpenClaw docs `gateway/pairing.md`, `nodes/index.md`, `gateway/telemetry.md` · OpenWork `docs/desktop-app-policies.md` · spec R-5/R-6/R-9 · kiến trúc §3 F1–F2, D3 · ADR-0052, 0056, 0059.
