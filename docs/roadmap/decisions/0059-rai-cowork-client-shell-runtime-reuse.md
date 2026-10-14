# ADR-0059 — RAI Cowork client: ADOPT Tauri 2 (shell, updater minisign, sidecar capability) + Python sidecar tái dùng replay/op của AgentOS; LEARN clean-room từ OpenClaw / OpenWork / Eigent / Open Cowork / PAD; AVOID dependency vào các cowork OSS

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce` (trả lời OQ-3, OQ-6, OQ-9)
**Date:** 2026-10-14
**Decider:** KhoiPD (B)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified GitHub/npm/PyPI/docs 2026-10-14)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (phần mềm cài trên máy nhân viên, ký số, chạy thao tác thay người)
**Affected pillars / streams:** Pillar 03 (ui-v2 target desktop) · Pillar 04 (`services/edge_worker/`) · Pillar 05 (ký số, phân phối, MDM) · Pillar 06 (policy pack)
**Related plan(s):** spec R-4, R-8, R-9, R-11, T-8, T-9, T-11 · kiến trúc §2 (A1, C5–C8), §3 F1–F2, §9 · ADR-0066 (liên kết máy & Edge Gateway), ADR-0065 (sổ tay)
**Reuse strategy:** **ADOPT** Tauri 2 (2.12.3, Apache-2.0/MIT) · **ADOPT** Playwright Python + `replay_engine`/`csv_io`/interpreter **của chính AgentOS** đóng gói sidecar · **EXTRACT** helper tìm profile Chrome của browser-use (MIT, vài chục dòng) · **LEARN clean-room**: OpenClaw (pairing: bootstrap token ≠ device credential, duyệt capability surface), OpenWork (catalog policy server-owned; phần MIT), Eigent (vòng đời Electron↔Python sidecar), Open Cowork (sandbox WSL2/Lima, giới hạn thư mục), Goose (taxonomy quyền), Power Automate Desktop (keypair per máy, relay outbound) · **AVOID** phụ thuộc code OpenClaw (8+ CVE 2026, exec mặc định mở), OpenWork `ee/` (license thuê bao), Eigent (Electron 33 EOL, workforce trên máy), browser-use agent core (LLM trong loop, telemetry + cloud-sync bật mặc định), Open Cowork (bus-factor 1, SDK Anthropic).

---

## Context

B hỏi: "RAI Cowork mình sẽ đi clean-room từ OpenWork, OpenClaw hay gì đó không? đâu phải cái nào cũng làm từ đầu". Cần quyết định rõ cho 4 lát: (a) liên kết máy bằng Keycloak PKCE, (b) kênh outbound WSS tới Edge Gateway, (c) runtime cục bộ replay thao tác với profile trình duyệt của user + file trong thư mục được cấp + policy pack ký, (d) sổ tay markdown đồng bộ.

Kết quả rà soát 2026-10-14 (chi tiết trong báo cáo nghiên cứu):

| Ứng viên | License | Bản mới nhất | Điểm lấy được | Không lấy | Phán quyết |
|---|---|---|---|---|---|
| Open Cowork | MIT | v3.3.1 (2026-05) | mẫu sandbox WSL2/Lima | Anthropic SDK loop, SQLite trên máy | LEARN |
| Eigent | Apache-2.0 | v1.0.5 (2026-09) | vòng đời Electron↔Python sidecar | Electron 33 (EOL), CAMEL workforce trên máy, cloud account | LEARN |
| OpenWork | MIT + `ee/` (≤5 user miễn phí) | v0.18.58 (2026-10-13), bus-factor 1 | catalog policy + enforcement server-owned (MIT) | `ee/` (device connect grants, SSO), OpenCode, Sentry | LEARN |
| OpenClaw | MIT (Foundation) | 2026.10.5-beta.3 | thiết kế pairing: bootstrap token 10 phút ≠ credential máy; duyệt capability, mở rộng ⇒ pending mới | code gateway/node (CVE-2026-25253/28472/28466/35634/42431…); exec mặc định `ask: off`; update-check bật mặc định | LEARN clean-room / AVOID |
| Goose | Apache-2.0 (AAIF) | v1.54.0, bus-factor tốt | taxonomy quyền (auto/smart_approve/approve/chat; per-tool allow/ask/never) | agent loop tự chủ | LEARN |
| browser-use | MIT | 0.13.11 | helper `from_system_chrome(profile_directory)` | agent core LLM; `ANONYMIZED_TELEMETRY`/`CLOUD_SYNC` mặc định true | EXTRACT helper |
| Tauri 2 | Apache-2.0/MIT | 2.12.3 (2026-10-10), updater 2.13.3 | updater ký minisign bắt buộc, sidecar `externalBin` + capability allowlist, binary nhỏ | — | **ADOPT** |
| Electron | MIT | 44.7.2 | mô hình ký OS + `verifyUpdateCodeSignature` | nặng, không capability scoping | dự phòng |
| PAD (Microsoft) | proprietary | docs 2025 | keypair sinh tại máy, secret niêm phong bằng pubkey máy, relay outbound 443 | — | LEARN |

Không ứng viên nào phủ đủ (a)+(b)+(c)+(d) với license dùng được; phần liên kết máy hoặc ở `ee/` hoặc đầy CVE. **Engine thực thi (c) ta đã có** (Playwright Python, `replay_engine.py`, `csv_io.py`, interpreter op) — tái dùng là giá trị lớn nhất.

## Decision

1. **Shell = Tauri 2** (`@tauri-apps/cli` 2.12.x): Cowork UI là build desktop của ui-v2 (cùng React); updater qua `tauri-plugin-updater` với chữ ký minisign (không tắt được), khoá ký giữ trong secret của DevOps (mất khoá = mất cập nhật ⇒ quy trình lưu trữ khoá bắt buộc); deep-link `rai-cowork://`; keychain OS cho refresh/offline token. Điều kiện: team chấp nhận host Rust nhỏ; nếu không ⇒ Electron 44 + `electron-updater` với `publisherName` pin (phương án dự phòng, cùng kiến trúc).
2. **Local Runtime = Python sidecar** đóng gói (PyInstaller) từ `services/edge_worker/` + subset `services/runtime` (`replay_engine`, `recording_engine`, `csv_io`, interpreter op, Playwright 1.59 pin); khai báo `bundle.externalBin` + capability `shell:allow-spawn {sidecar:true}` riêng cho binary này. **Không** viết lại "tay" bằng TS/Node (trái DRY, lệch kết quả với cluster).
3. **Replay dùng profile trình duyệt của user** (SSO/OTP không rời máy): EXTRACT helper phát hiện profile Chrome từ browser-use (MIT, ghi nguồn), **không** dùng agent core của nó; mọi telemetry/cloud-sync của thư viện ngoài MUST tắt tường minh và được test.
4. **Policy pack**: catalog policy do server sở hữu và ký (ADR-0066), enforce tại máy bởi Policy Enforcer trong sidecar; taxonomy quyền học Goose (auto / smart_approve / approve / chat ↔ L0–L5), **mặc định ask cho hiệu ứng ghi**, không bao giờ `ask: off` như OpenClaw; policy hỏng ⇒ fail-closed.
5. **Sandbox thư mục**: grant tường minh theo thư mục (LEARN Open Cowork), sidecar chỉ mở path trong grant (`Path(x).name`, reject `..`); không SQLite/state bền trên máy ngoài sổ tay (ADR-0065).
6. **Không fork** bất kỳ repo cowork OSS nào; chỉ đọc để học thiết kế (clean-room, ghi nguồn trong ADR này). Ký số binary Windows/macOS do DevOps cấp chứng chỉ (OQ-6).

## Cập nhật quyết định (B, 2026-10-14)

- **Tauri 2 chốt** (OQ-3) với lý do dài hạn: universal nhiều HĐH **và chạy được trên mobile** (Tauri 2 hỗ trợ iOS/Android cùng codebase; Electron không). Mobile = chế độ UI (chat, duyệt, sổ tay, thông báo); sidecar Python và replay chỉ trên desktop.
- **Cả Windows / macOS / Linux trong một lượt** (OQ-6); ký số 3 nền tảng + MDM/AV/EDR là task T-21, DevOps cấp chứng chỉ.
- **Tự động hoá app desktop ngay phase 1** (OQ-8): kỹ năng `desktop_action` qua cây accessibility (Windows UIA, macOS AX, Linux AT-SPI) + Office COM (Windows); ghi/replay xác định theo selector a11y; vision fallback chỉ khi policy cho phép. Reuse: **LEARN** Microsoft UFO (MIT; UIA + Office COM, Windows-only, git pin) và UI-TARS `@ui-tars/sdk` (Apache-2.0; Operator/action-parser) — không fork; đánh giá `pywinauto`/`uiautomation` (Windows), `pyobjc`/AX (macOS), `pyatspi` (Linux) khi code (freshness check lúc đó).
- Tài liệu datnm11 **không đưa vào git** (OQ-9), chỉ trích dẫn.
- Deep-link scheme và client Keycloak thống nhất `rai-cowork` (OQ-2).

## Consequences

### Positive
- Binary nhỏ, updater ký bắt buộc, sidecar có allowlist — khớp "policy pack ký" + "runtime là sidecar"; tái dùng 100% engine replay/op nên kết quả trên máy = trên cluster (test so hash CSV, R-8).
- Không mang CVE/telemetry/EE-license của bên thứ ba vào máy nhân viên.

### Negative
- Cần kỹ năng Rust tối thiểu (Tauri host) + toolchain ký số 2 nền tảng; PyInstaller cho Playwright cần kiểm AV/EDR doanh nghiệp (spike).
- Tự xây lát (a)/(b)/(d) (nhưng theo mẫu đã kiểm chứng: PAD keypair, OpenClaw pairing, OpenWork policy catalog).

### Neutral
- Electron vẫn là lối thoát nếu Tauri gặp rào cản WebView2/MDM.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Fork OpenClaw gateway/node | 8+ CVE trong 2026, exec mặc định mở, Node runtime + playwright riêng; bus-factor 1. |
| A2 | Dùng OpenWork làm control plane + desktop | Lát device-link nằm trong `ee/` (thuê bao > 5 user); bus-factor 1; engine OpenCode không phải replay xác định. |
| A3 | Electron + Node runtime (phương án datnm11) | Phải port replay/op sang TS; Electron 150 MB; Eigent cho thấy sidecar Python mới là phần tái dùng được. |
| A4 | browser-use làm engine trình duyệt | LLM trong loop (không xác định), telemetry + cloud-sync mặc định bật; ta đã có Playwright record/replay. |
| A5 | Open Cowork làm shell | Bọc SDK Anthropic (trái ADR-0057), SQLite trên máy, 1 maintainer. |

## Implementation Tasks

### Client (`apps/cowork/`, mới)
- Tauri scaffold; updater (pubkey trong `tauri.conf.json`, CI ký bằng `TAURI_SIGNING_PRIVATE_KEY`); deep-link; keychain; capability allowlist cho sidecar (spec T-8).
- ui-v2 `lib/desktop.ts` (bridge Tauri) — không fork UI.

### Sidecar (`services/edge_worker/`, mới)
- WSS client (ADR-0066), Policy Enforcer, grants, replay với profile user (helper EXTRACT từ browser-use, tắt telemetry), evidence → MinIO presigned (spec T-9, T-11); PyInstaller win/mac; test so hash CSV replay máy vs pod.

### Infra
- Ký số (chứng chỉ, OQ-6), quy trình lưu khoá minisign, kênh phân phối (MDM/intranet).

### Tests
- `services/tests/test_edge_worker_policy.py`: grant deny, policy hỏng ⇒ fail-closed, hiệu ứng ghi ⇒ ask; test telemetry bên thứ ba = off.

## References

- Báo cáo nghiên cứu Cowork/Edge (2026-10-14): Tauri updater/sidecar docs, electron-builder security, OpenClaw docs pairing/telemetry + NVD CVE, OpenWork LICENSE/REUSE + desktop-app-policies.md, Eigent/Open Cowork/Goose repos, browser-use config.py + real-browser docs, PAD architecture (Microsoft Learn), Keycloak securing-apps.
- `member-doc/datnm11-agentops-v2-cowork-architecture/01` (market scan) · spec OQ-3/OQ-6/OQ-9 · kiến trúc §2, §9.
