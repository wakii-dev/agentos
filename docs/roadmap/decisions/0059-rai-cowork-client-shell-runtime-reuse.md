# ADR-0059 — RAI Cowork client: ADOPT Tauri 2 (shell + updater minisign + capability); desktop automation viết **Rust trong Tauri**; điều khiển trình duyệt bằng **extension TS MV3 + native messaging**; **BỎ sidecar Python/PyInstaller**; đăng nhập theo mô hình A+B (không clone profile); LEARN clean-room OpenClaw / OpenWork / Eigent / Open Cowork / PAD

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce` (trả lời OQ-3, OQ-6, OQ-8, OQ-9, OQ-33)
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified GitHub/npm/PyPI/docs 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** + **đồng thuận replay/desktop automation** (phần mềm chạy thao tác thay người trên máy nhân viên) và **DPIA Cowork**. Miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (phần mềm cài trên máy nhân viên, ký số, chạy thao tác thay người)
**Affected pillars / streams:** Pillar 03 (`services/ui-v2` build desktop/mobile) · Pillar 04 (host Tauri + extension; Edge Gateway ở ADR-0066) · Pillar 05 (ký số, phân phối, MDM/EDR) · Pillar 06 (policy pack)
**Related plan(s):** spec R-4, R-8, R-9, R-11, T-8, T-9, T-11 · kiến trúc §2 (A1, C5–C8), §3 F1–F2, §9 · **ADR-0067** (ngôn ngữ theo tầng), ADR-0066 (liên kết máy & Edge Gateway), ADR-0065 (sổ tay), ADR-0068 (token không nằm trong trình duyệt)
**Reuse strategy:** **ADOPT** Tauri 2 (Apache-2.0/MIT; `@tauri-apps/cli` **2.12.2** — verified `npm view` 2026-10-14) · **ADOPT** nền tảng sẵn có của máy: UI Automation/COM trên Windows qua crate `windows`, Accessibility (AX) trên macOS, `chrome.debugger`/`chrome.downloads` trong extension MV3 · **LEARN clean-room**: OpenClaw (pairing bootstrap-token ≠ device credential; duyệt capability surface), OpenWork (catalog policy server-owned; phần MIT), Eigent (vòng đời host↔process con), Open Cowork (giới hạn thư mục), Goose (taxonomy quyền), Power Automate Desktop (keypair per máy, relay outbound), Microsoft UFO (UIA + Office COM), UI-TARS SDK (action parser) · **AVOID** phụ thuộc code OpenClaw (8+ CVE 2026, exec mặc định mở), OpenWork `ee/` (license thuê bao), Eigent (Electron 33 EOL), browser-use agent core (LLM trong loop, telemetry/cloud-sync bật mặc định), Open Cowork (bus-factor 1, SDK Anthropic).

---

## Changelog

| Vòng | Ngày | Thay đổi |
|---|---|---|
| 1 | 2026-10-14 | Tauri 2 shell + **sidecar Python (PyInstaller)** đóng gói `replay_engine`/`csv_io`/interpreter op; replay trên **bản sao profile Chrome** của user; EXTRACT helper tìm profile của browser-use. |
| 2 | 2026-10-14 | B chốt Tauri 2 (lý do mobile); Win/mac/Linux một lượt; desktop automation ngay phase 1. |
| **3** | **2026-10-14** | **Bỏ hẳn sidecar Python/PyInstaller** (B-P0-7 + rủi ro EDR): desktop automation viết **Rust trong Tauri**, trình duyệt do **extension TS MV3** điều khiển qua native messaging; **op xác định chạy ở server** (ADR-0067). **Không clone profile Chrome** — đăng nhập theo **mô hình A+B** (OQ-33). **Windows + macOS trước, Linux sau** (chỉ trình duyệt + file, không desktop automation). **Mobile Tauri làm ngay trong v3** (chế độ UI). Thêm hàng rào B-P0-5: overlay duyệt là cửa sổ **native**, CSP chặt, `withGlobalTauri=false`, token **không** vào `localStorage`. |

## Context

B hỏi: "RAI Cowork mình sẽ đi clean-room từ OpenWork, OpenClaw hay gì đó không? đâu phải cái nào cũng làm từ đầu". Cần quyết định rõ cho 4 lát: (a) liên kết máy bằng Keycloak PKCE, (b) kênh outbound WSS tới Edge Gateway, (c) runtime cục bộ chạy thao tác tay (trình duyệt + file + app desktop), (d) sổ tay markdown đồng bộ.

Rà soát OSS 2026-10-14 (chi tiết trong báo cáo nghiên cứu): không ứng viên nào phủ đủ (a)+(b)+(c)+(d) với license dùng được — phần liên kết máy hoặc nằm trong `ee/` (OpenWork) hoặc đầy CVE (OpenClaw). Tauri 2 là shell duy nhất có **updater ký minisign bắt buộc**, **capability allowlist**, binary nhỏ và **chạy cả mobile** (iOS/Android cùng codebase; Electron không).

**Hai phát hiện của vòng 3 làm đổi quyết định về runtime cục bộ:**

1. **B-P0-7 — chưa có bằng chứng client chạy được trên PC công ty.** Repo không có `apps/` (verified: `apps/` MISS, `services/edge_worker/` MISS); thư viện desktop-automation chỉ xuất hiện trong denylist của `services/runtime/tools/sandbox.py`. Một **PyInstaller-packed Playwright + process con mở Chrome trên bản sao profile user** là mẫu cảnh báo EDR điển hình (cách làm giống hành vi đánh cắp cookie).
2. **Clone profile Chrome đã hết đường** (OQ-33): Chrome 136+ chặn CDP trên profile mặc định; bản copy đổi khoá ⇒ mất cookie; Windows có App-Bound Encryption; EDR coi thao tác đọc/copy profile là đánh cắp cookie.

Hệ quả: giá trị "tái dùng engine Python trên máy" **không bù được** rủi ro đóng gói/EDR + hai interpreter trên máy nhân viên. Chốt lại ranh giới: **máy làm tay — server làm op** (ADR-0067).

## Decision

1. **Shell = Tauri 2** (`@tauri-apps/cli` 2.12.2): Cowork là build desktop của `services/ui-v2` (cùng React/TS). Updater qua `tauri-plugin-updater` với chữ ký **minisign** (không tắt được); khoá ký giữ trong secret của DevOps, có quy trình lưu trữ khoá. Deep-link + client Keycloak thống nhất tên `rai-cowork` (OQ-2). Refresh/offline token **chỉ** trong keychain OS; **mobile (iOS/Android) làm ngay trong v3** ở chế độ UI (chat, duyệt, sổ tay, thông báo) — không replay, không desktop automation.
2. **KHÔNG có sidecar Python trên máy. KHÔNG PyInstaller.** Năng lực "tay" của máy được cài bằng:
   - **Desktop automation = Rust trong host Tauri**: Windows qua crate `windows` (UI Automation + COM, gồm Office COM); macOS qua Accessibility (AX). Ghi/replay **xác định theo selector a11y**; vision fallback **hoãn** (B, vòng 3). Crate/binding cụ thể + version chốt lúc code kèm freshness check (§2) — **chưa verify trong lượt này**.
   - **Trình duyệt = extension TS MV3** (`chrome.debugger` cho CDP, `chrome.downloads` cho file tải về, `DOM.setFileInputFiles` cho upload) + **native messaging** tới host Tauri. Một engine duy nhất cho cả hai chế độ đăng nhập ở §4.
   - **File = Rust trong Tauri** với **grant theo thư mục** (`tauri-plugin-fs` + `scope.allow_directory` — verified Context7 2026-10-14); mở path chỉ trong grant, lấy `basename`, reject `..`; hash + upload S3 presigned làm input/evidence.
   - **Op xác định chạy ở SERVER** (ADR-0067): không mang interpreter Python lên máy; "làm tối đa theo use case" nghĩa là mở rộng năng lực tay của máy, không mang op lên máy. Enum `edge_jobs.kind` **không có** `'op'` (ADR-0066).
3. **Linux sau Windows/macOS** (B, vòng 3): Win + mac cùng lúc trước; Linux trong v3 nhưng **chỉ trình duyệt + file**, không desktop automation (board review: không dự án OSS nào phủ cả 3 stack a11y; AT-SPI không có ứng viên đáng tin ⇒ net-new hoặc hoãn).
4. **Đăng nhập khi replay = mô hình A+B** (OQ-33, thay "clone profile"):
   - **(B) Extension trong Chrome/Edge user đang dùng = MẶC ĐỊNH** khi user đang làm việc: dùng phiên sẵn có (kể cả trang không-SSO như cổng thuế), thanh báo điều khiển hiển thị rõ, user approve khi chạy.
   - **(A) Profile riêng do Cowork quản** cho bước chạy theo lịch khi user không mở Chrome: user đăng nhập từng trang **một lần**, phiên lưu lâu; **cùng extension** cài trong profile đó.
   - **Không bao giờ copy/clone profile mặc định của user.** Secret giao cho máy (ví dụ cookie phiên) niêm phong bằng pubkey máy (ADR-0066), server không giữ bản rõ.
5. **Hàng rào WebView (B-P0-5, board review §8 dòng 16–17):** overlay duyệt là **cửa sổ native của host** (`tauri-plugin-dialog` — verified Context7); **bỏ `approve_task` khỏi IPC mà WebView gọi được**; CSP chặt trong `tauri.conf.json` (no inline, no remote script — verified Context7 `security/csp`); capability **per-window**; `withGlobalTauri=false`; giới hạn command lúc build (`tauri_build::AppManifest::new().commands(&[…])` — verified Context7). **Access token không bao giờ vào `localStorage`**: host giữ in-memory + keychain; web dùng cookie qua BFF (ADR-0068). Test: fixture `<img onerror=…>` trong file sổ tay ⇒ không gọi được IPC.
6. **Policy pack**: catalog policy do server sở hữu và **ký** (ADR-0066), enforce tại máy bởi Policy Enforcer **trong host Tauri (Rust)**; taxonomy quyền học Goose (auto / smart_approve / approve / chat ↔ L0–L5); **mặc định ask cho hiệu ứng ghi**; policy hỏng ⇒ **fail-closed**. `devices.manage` = chỉ IT; capability `screen`/`desktop_action` = **user tự duyệt trên máy của họ** (ADR-0066).
7. **Không fork** bất kỳ repo cowork OSS nào; chỉ đọc để học thiết kế (clean-room, ghi nguồn trong ADR này). Mọi telemetry/cloud-sync của thư viện ngoài MUST tắt tường minh và **có test**.
8. **Ký số & phát hành (OQ-6, còn mở):** có account enterprise iOS/Android. **Còn phải kiểm**: chứng chỉ **Windows Authenticode** (riêng) + **Apple Developer ID** để notarize macOS (B kiểm) — chỉ chặn **phát hành pilot**, dev chạy bản chưa ký. **Gate M1 (B-P0-7):** spike đóng gói 1 tuần — installer ký số + enrol + replay 1 recording có sẵn trên 3 laptop Windows image FRT dưới AV/EDR/GPO thật, qua proxy công ty (WSS + presigned PUT). Fail ⇒ phương án B: chỉ extension trình duyệt (phiên user) hoặc pool server.

## Consequences

### Positive
- Bỏ được rủi ro lớn nhất của vòng 1: **không PyInstaller, không bản sao profile** ⇒ bề mặt EDR nhỏ hơn nhiều, không mang Python + Playwright + Chromium lên máy nhân viên.
- Binary nhỏ, updater ký bắt buộc, capability allowlist, CSP + overlay native ⇒ một XSS trong WebView **không** duyệt được hiệu ứng ghi.
- Extension dùng **phiên thật của user** ⇒ SSO/OTP không rời máy, không cần giải mã cookie store (hết hẳn lớp lỗi App-Bound Encryption).
- Cùng codebase UI cho desktop + mobile (Tauri 2).

### Negative
- **Hai môi trường automation** (Rust cho desktop/file, TS cho trình duyệt) + host Tauri ⇒ cần kỹ năng Rust và một hợp đồng native-messaging rõ (schema trong repo, ADR-0067 contract-first).
- Mất "tái dùng y nguyên engine replay Python trên máy" ⇒ **parity phải đo lại theo cách khác**: so kết quả bước máy (hash file/evidence) với op server trên cùng input, không so hai bản cùng code.
- Desktop automation Rust cho macOS AX ít tiền lệ OSS hơn Python/UFO ⇒ phải tự viết lớp selector a11y; Linux desktop automation hoãn.
- Pilot bị chặn bởi chứng chỉ Authenticode/Developer ID (ngoài tầm M).

### Neutral
- Electron vẫn là lối thoát kiến trúc nếu Tauri gặp rào cản WebView2/MDM (cùng mô hình: host native + extension + server-side op), nhưng không còn lý do "để dùng sidecar Python".
- Tài liệu datnm11 không đưa vào git (OQ-9), chỉ trích dẫn.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Fork OpenClaw gateway/node | 8+ CVE trong 2026, exec mặc định mở, Node runtime + playwright riêng; bus-factor 1. |
| A2 | OpenWork làm control plane + desktop | Lát device-link nằm trong `ee/` (thuê bao > 5 user); bus-factor 1; engine không phải replay xác định. |
| A3 | Electron + Node runtime | Không chạy mobile; 150 MB; không capability scoping per-window. |
| A4 | browser-use làm engine trình duyệt | LLM trong loop (không xác định), telemetry + cloud-sync mặc định bật. |
| A5 | Open Cowork làm shell | Bọc SDK Anthropic (trái ADR-0057), SQLite trên máy, 1 maintainer. |
| **A6** | **Sidecar Python (PyInstaller) đóng gói `replay_engine`/op — quyết định của vòng 1** | **B-P0-7**: chưa có bằng chứng chạy trên PC công ty; PyInstaller-packed Playwright + process con mở Chrome = mẫu cảnh báo **EDR** điển hình; mang interpreter thứ hai + Chromium lên máy nhân viên; op xác định chạy ở server thì giá trị tái dùng gần như biến mất. |
| **A7** | **Clone/copy profile Chrome của user để replay** | Chrome 136+ chặn CDP trên profile mặc định; bản copy đổi khoá ⇒ mất cookie; **App-Bound Encryption** trên Windows; EDR coi là đánh cắp cookie. Thay bằng mô hình A+B (Decision §4). |
| A8 | Viết lại "tay" bằng TS/Node toàn bộ (kể cả file/desktop) | Desktop automation UIA/AX qua Node là đường vòng (binding kém, hiệu năng/độ ổn định thấp hơn crate `windows`); host Tauri đã là Rust. |

## Implementation Tasks

### Client (`apps/cowork/`, **mới**)
- Tauri scaffold (host Rust): updater (pubkey trong `tauri.conf.json`, CI ký bằng khoá minisign), deep-link `rai-cowork://`, keychain, capability **per-window**, CSP chặt, `withGlobalTauri=false`, giới hạn command lúc build.
- WSS client + Policy Enforcer + grant thư mục + hash/upload evidence (hợp đồng frame: ADR-0066).
- Desktop automation Rust: Windows UIA/COM qua crate `windows`; macOS AX. Ghi/replay theo selector a11y.
- Overlay duyệt **native** (`tauri-plugin-dialog`); bridge `services/ui-v2/src/lib/desktop.ts` (mới) — không fork UI.

### Extension (`apps/cowork-extension/`, **mới**, TS MV3)
- Thanh báo điều khiển; `chrome.debugger` (CDP), `chrome.downloads` → native messaging báo path; `DOM.setFileInputFiles` cho upload; chế độ (B) profile user / (A) profile do Cowork quản — **một engine**.

### Infra
- Ký số: Windows Authenticode + Apple Developer ID (notarize) — **OQ còn mở**; quy trình lưu khoá minisign; kênh phân phối (MDM/intranet). Spike đóng gói/EDR/proxy **trước** gate M1 (B-P0-7).

### Tests
- Policy: grant deny, policy pack chữ ký sai ⇒ fail-closed, hiệu ứng ghi ⇒ ask; telemetry thư viện ngoài = off.
- Bảo mật WebView: fixture `<img onerror>` trong file sổ tay ⇒ 0 lời gọi IPC; `approve_task` không tồn tại trong IPC surface.
- Parity bước máy: cùng input ⇒ hash file kết quả khớp op server (thay test "sidecar vs pod" của vòng 1).

## References

- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3, §5, §7
- Board review: `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 16, 17, 18, 19 · B-P0-5, B-P0-7
- Context7 (2026-10-14): Tauri v2 docs — `security/csp`, `security/capabilities` (`AppManifest::commands`), `plugin/file-system` (`scope.allow_directory`), `plugin/dialog` (native dialog từ Rust). `npm view @tauri-apps/cli version` = **2.12.2**.
- Báo cáo nghiên cứu Cowork/Edge (2026-10-14): Tauri updater/sidecar docs, OpenClaw pairing/telemetry + NVD CVE, OpenWork LICENSE + desktop-app-policies, Eigent/Open Cowork/Goose repos, browser-use config, PAD architecture (Microsoft Learn), Microsoft UFO, UI-TARS SDK, Keycloak securing-apps.
- Related ADRs: **0067** (ngôn ngữ theo tầng), 0066 (pairing/Edge Gateway), 0065 (sổ tay), 0068 (BFF token-handler), 0057 (self-host model)
