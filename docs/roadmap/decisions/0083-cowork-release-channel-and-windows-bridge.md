# ADR-0083 — RAI Cowork: **kênh phát hành build-time là trust anchor của client** (mỗi kênh một khoá updater), **cầu nối Windows = named pipe + DACL đúng SID** (không TCP), **binary tự đăng ký native host + external-extension** (NSIS chỉ gọi, fallback perMachine), **khoá ký chỉ ở Vault, chỉ pipeline dùng** (Authenticode trước minisign)

**Status:** Proposed — B ký (spec `cowork-windows` đã duyệt 2026-10-22; ADR này codify hình dạng kỹ thuật của §Design 2–6, 10, 13)
**PM revisit deadline:** 2026-11-21
**Date:** 2026-10-22
**Decider:** KhoiPD@fpt.com (B — Builder)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge (rules §11)
**BMAD Delegation Level:** **L3** — đổi trust anchor của client chạy trên máy nhân viên (đăng nhập ở đâu, tin feed/khoá nào), đổi kênh IPC giữa tiện ích trình duyệt và app, và ghi registry máy người dùng (có nhánh leo quyền HKLM)
**Affected pillars / streams:** Pillar 04 (`apps/cowork/src-tauri`, `apps/cowork-extension`) · Pillar 05 (`scripts/cowork-release.sh`, `scripts/cowork/*`, `infra/helm/bootstrap/install-all.sh`, `infra/k8s/local/*`, Vault, pipeline phát hành)
**Related plan(s):** spec `docs/specs/cowork-windows.html` (R-1…R-12; §Design 2–6, 10, 13, 14; OQ-1…OQ-11, OQ-39) · handoff `docs/_handoff/cowork-windows.md` (AD-1…AD-3) · gate T-42 của `docs/specs/v3-digital-workforce.html`
**Related ADRs:** ADR-0059 (Cowork: shell client, Windows + macOS cùng lúc) · ADR-0066 (pairing + Edge Gateway) · ADR-0069 (v2/v3 song song)
**Reuse strategy:** **ADOPT** `tauri-plugin-updater` (`updater_builder().endpoints(…).pubkey(…)` lúc chạy) · tokio `net::windows::named_pipe::ServerOptions` · `ExtensionBridge`/`serve_connection` hiện có (đã generic) · `http.rs::apply_host_policy` (chỗ duy nhất dựng client) · service `cowork-updates` (manifest `infra/k8s/local/cowork-updates.yaml`) · Tauri NSIS `installerHooks` · **AVOID** TCP loopback · cấu hình toạ độ client trong DB/Admin UI · PowerShell/NSIS tự ghi registry · khoá updater dùng chung mọi kênh · chart feed thứ hai

---

## Context

- Cowork chỉ chạy trọn vẹn trên macOS. Trên Windows 11 (dựng tay 2026-10-22, xem spec §Context): cầu nối tiện ích ↔ app chỉ có Unix socket (`bridge.rs`/`native.rs` nhánh `cfg(not(unix))` trả `Unsupported` ⇒ `native_unsupported_platform`); bộ cài NSIS không đăng ký native host; `manifest.json` không có `key` nên mỗi máy *Load unpacked* ra một ID khác; toạ độ môi trường (updater endpoint, `DEFAULT_CORE_BASE_URL`, `DEFAULT_ISSUER`) code cứng cho local, đổi được bằng env của process, và mọi kênh dùng chung một khoá updater.
- ADR-0059 chốt "Windows + macOS cùng lúc"; T-42 (spike đóng gói) là cổng vào chặng 2. Muốn phát hành cho CI/UAT/prod cần (a) một cách định nghĩa *client này tin ai* không đi qua server, (b) một kênh IPC trên Windows có cùng mức cô lập với thư mục socket 0700 + kiểm owner trên Unix, (c) bộ cài không cần người dùng sửa tay registry/manifest/ID.
- Luật repo "giá trị cấu hình có SoT ở DB + Admin UI" là luật cho cấu hình **phía server**. Toạ độ của client nằm *trước* lần nói chuyện đầu tiên với server — cần quyết định rõ vì sao chúng là ngoại lệ, để không ai "sửa" về sau theo luật chung.

## Decision

1. **Kênh phát hành quyết định lúc build và là trust anchor của client.**
   - SoT: `apps/cowork/release-channels/{local,ci,uat,prod}.json` — `core_base_url`, `oidc_issuer`, `updater_endpoint` (`https://<host>/cowork/updates/{{target}}-{{arch}}/latest.json`), `updater_pubkey`, `extension_ids[]` (gắn trình duyệt + nguồn store/unpacked), `browser_order`, `sandbox` (chỉ `local`). `build.rs` đọc `COWORK_RELEASE_CHANNEL`, validate (https, không placeholder, sandbox chỉ cho host `.test`/`.localhost`, pubkey parse được) và phát hằng số cho `src/release_channel.rs`. Bản release thiếu kênh ⇒ build **MUST** fail có tên; kênh có placeholder (`uat`/`prod` tới khi có host thật — OQ-9) ⇒ build từ chối.
   - Không host nào được code cứng ngoài file kênh. Ngoại lệ sandbox (pin ingress, chấp nhận chứng chỉ tự ký) và mọi env override **MUST** chỉ tồn tại dưới `cfg(cowork_sandbox)`, chỉ bật cho kênh `local`. Bản `ci` không được chứa `agentos.test`/`agentos.localhost` và env không đổi được đích.
   - **Vì sao build-time, không DB/Admin UI:** toạ độ kênh trả lời *đăng nhập ở đâu, tin feed nào và khoá nào, ngoại lệ TLS nào* — client phải biết trước khi nói chuyện được với server; lấy từ server thì lại cần một trust anchor khác cho chính lần lấy đó. Gắn vào binary và bọc bằng chữ ký updater của chính kênh ⇒ đổi kênh = một bản ký mới, audit theo bản phát hành. Sau đăng nhập mọi thứ còn lại vẫn do server cấp (`gateway_url`, policy pack có chữ ký) và vẫn theo luật DB + Admin UI.
   - **Mỗi kênh một khoá updater (OQ-5).** `local` giữ khoá hiện tại; `ci`, `uat`, `prod` mỗi kênh một khoá mới (B/DevOps sinh bằng `tauri signer generate`). Bản ký bằng khoá kênh A **MUST** bị app kênh B từ chối. Kênh có host thật nhưng chưa có khoá (AD-1: `ci` tới khi D-3) khai tường minh `"updater_pubkey": null` + `"updater_pending": "D-3"` ⇒ build qua, updater trả lỗi có tên `updater_not_configured`, `cowork-release.sh` từ chối phát hành kênh đó. Không bịa khoá.
2. **Cầu nối Windows = named pipe per-user, không TCP.**
   - Một hợp đồng `ExtensionBridge`/`serve_connection` cho mọi OS; phần khác nhau nằm ở **một** module `transport.rs` (+ `transport_windows.rs` cho Win32): `bridge_endpoint()`, `listen()`, `connect()`.
   - Tên pipe `\\.\pipe\vn.frt.raicowork.native.<SID>` (namespace pipe là toàn máy ⇒ SID trong tên tránh hai user đụng nhau; quyền nằm ở DACL). Security descriptor SDDL `D:P(A;;GA;;;<SID>)` — protected, đúng **1 ACE** cho SID của user đang đăng nhập — áp cho **mọi** instance trong vòng accept; không dùng `OW` vì owner mặc định của user admin có thể là nhóm Administrators.
   - `first_pipe_instance(true)` (đã có người giữ tên ⇒ `native_transport:pipe_taken` vào `DeviceStatus.last_error`), `reject_remote_clients(true)`. Kiểm ngược hai chiều: bridge so SID của server (`GetNamedPipeServerProcessId`), app so SID của client (`GetNamedPipeClientProcessId`); khác SID **hoặc không mở được process/token** ⇒ từ chối (fail-closed, `native_transport:pipe_foreign_owner`).
   - **Vì sao không TCP loopback:** cổng loopback mở cho mọi process của mọi user trên máy, không có tương đương DACL; muốn cô lập phải thêm token chia sẻ — tức một bí mật mới phải cất ở đâu đó. Pipe + DACL cho đúng mức cô lập của thư mục socket 0700 + kiểm owner trên Unix mà không thêm bí mật.
3. **Binary tự đăng ký native host (Chrome **và** Edge) + external-extension; NSIS chỉ gọi.**
   - Một đường code: `src/native_install.rs`, gọi qua `cowork --register-native-host [--machine]` / `--unregister-native-host`. Rust viết manifest bằng `serde_json` ⇒ UTF-8 không BOM, đường dẫn tiếng Việt và `\` escape đúng (NSIS `FileWrite` ghi theo codepage ANSI ⇒ không dùng). NSIS hook (`POSTINSTALL`/`PREUNINSTALL`) chỉ `ExecWait` chính binary và đẩy mã lỗi ra; **MUST NOT** có PowerShell/NSIS tự ghi registry.
   - Per-user mặc định: khoá `HKCU\Software\{Google\Chrome,Microsoft\Edge}\NativeMessagingHosts\vn.frt.raicowork.host` → manifest ở `%LOCALAPPDATA%\RAI Cowork\native-messaging\`. macOS: thư mục `NativeMessagingHosts` per-user của Chrome và Edge; `scripts/cowork/install-native-host.sh` chỉ còn gọi binary.
   - **Fallback perMachine (OQ-8):** policy `NativeMessagingUserLevelHosts = 0` (Chrome hoặc Edge) ⇒ trình duyệt đó dùng nhánh `HKLM` + manifest ở `%ProgramData%\RAI Cowork\native-messaging\` (thư mục chỉ admin ghi; manifest trỏ tới exe per-user của người cài — máy một người dùng là trường hợp chính). Cài tương tác ⇒ hook chạy lại với `--machine` qua `runas` (UAC một lần); cài `/S` không có quyền ⇒ **exit 3** + `needs_machine_registration` để IT chạy lại lệnh trong ngữ cảnh admin. App đã cài tự sửa đăng ký lệch lúc khởi động (chỉ bản release nằm trong thư mục cài), nhưng **không tự leo quyền**.
   - External-extension (dự phòng khi không có IT, R-11): binary ghi khoá `…\Extensions\<id_store>` với `update_url` của store ⇒ người dùng bấm "Bật" một lần. Kênh chưa có ID store ⇒ **không ghi** (không trỏ tới item không tồn tại). Đường chính vẫn là IT force-install theo ID (`ExtensionInstallForcelist`).
4. **Khoá ký chỉ ở Vault, chỉ pipeline phát hành dùng.**
   - Private key tiện ích (cặp RSA 2048 do B/DevOps sinh một lần trên máy tin cậy): Vault, đề xuất path `kv/agentos/cowork/extension-key`. Public key (base64 DER một dòng) vào `manifest.json` `key` ⇒ ID cố định; ID dẫn xuất là nguồn duy nhất cho `allowed_origins` + pin origin của host. Tới khi có khoá chính thức (D-3), manifest mang khoá **dev-only** (AD-2), private half không vào repo.
   - Private key updater theo kênh: Vault, đề xuất path `kv/agentos/cowork/updater-<kênh>` (`ci`, `uat`, `prod`). `cowork-release.sh` nhận khoá qua `TAURI_SIGNING_PRIVATE_KEY` (nội dung) do pipeline cấp, không tự tìm file ngoài kênh `local`. ADR chỉ ghi **path**, không bao giờ ghi giá trị; agent không sinh, không đọc các khoá này.
   - **Thứ tự ký bắt buộc: Authenticode trước, minisign sau.** Authenticode sửa byte của `.exe` ⇒ ký trước; chữ ký updater (minisign) phủ byte cuối cùng. Bản Windows build với `createUpdaterArtifacts=false`; `-setup.exe` đã ký Authenticode chính là gói cập nhật được ký updater sau. Authenticode cắm qua `bundle.windows.signCommand` (`%1` = file) — wiring giữ nguyên dù chọn CA nội bộ, OV công khai qua HSM đám mây hay Azure Trusted Signing.
   - Feed theo môi trường do service `cowork-updates` phục vụ (chỉ GET/HEAD; PUT/DELETE ⇒ 403); **chỉ pipeline ghi** qua credential S3 của môi trường (OQ-3). Đưa service vào GitOps ci/uat/prod là phụ thuộc DevOps D-1.
5. **Hoãn ký Authenticode/Apple (OQ-39).** B quay lại với chứng chỉ cho cả Mac lẫn Windows; chưa có pilot. Trong lúc chờ: `signCommand` có wiring nhưng tắt; `local`/`ci` chỉ build bản chưa ký khi có cờ tường minh `-Unsigned` (thiếu cờ mà không có chứng chỉ ⇒ fail có tên); `uat`/`prod` **MUST** từ chối bản chưa ký.
6. **Mô hình đe doạ của key công khai.** `key` trong manifest là public ⇒ máy bật Developer mode nạp được tiện ích unpacked **cùng ID** và qua được `allowed_origins`. **ID là định danh, không phải xác thực.** Tầng chặn thật: bridge chỉ relay frame đã validate; host không cấp token/URL cho tiện ích; job do server ký và policy pack kiểm. Pilot kèm policy tắt Developer mode (`ExtensionDeveloperModeSettings`) trong tài liệu cho IT (`apps/cowork-extension/README.md` mục "Triển khai cho IT").
7. **Issuer local một giá trị: `https://agentos.test:8443/auth/realms/agentos`** cho toàn realm local (Cowork, BFF, API, worker, mcp-gateway). Trình duyệt Windows ép `*.localhost` về loopback ⇒ issuer `agentos.localhost` trỏ sai máy khi cụm kind chạy trên Mac. API kiểm một `iss` (TD-0426: lệch là 401 toàn bộ) ⇒ không giữ hai issuer song song; trước go-live đổi thẳng (rules §13.1). Áp lên cụm kind dùng chung chỉ khi các nhánh khác nhả kind (AD-3).

## Consequences

### Positive
- Bước máy chạy được trên Windows: từ 0 % lên 100 % lane L0–L10 (R-7); thao tác người dùng khi cài từ 4 (manifest, registry, ID, env) xuống 0 khi có force-install, 1 cú bấm "Bật" khi không có IT (R-11).
- Một bản build không thể bị env của process chuyển sang server khác; lộ khoá updater của một kênh không ký được bản cho kênh khác.
- Một đường đăng ký host cho cài, gỡ, self-heal và IT (cùng lệnh), test được với registry tiêm được.

### Negative
- Đổi toạ độ của một kênh = phát hành bản mới (không sửa nóng được) — chủ ý.
- Bốn khoá updater + một khoá tiện ích phải quản ở Vault và xoay vòng theo kênh; mất khoá kênh ⇒ client kênh đó không tự cập nhật được nữa (phải cài lại bằng bộ cài).
- Fallback perMachine cần quyền admin; cài im lặng không quyền dừng ở exit 3 cho IT xử lý.
- Tới khi có Authenticode (OQ-39), bản `local`/`ci` chưa ký sẽ bị SmartScreen cảnh báo; `uat`/`prod` bị chặn phát hành.

### Neutral
- macOS giữ Unix socket qua cùng module `transport.rs`; PAC, perMachine và external-extension per-user trên macOS chưa kiểm (OQ-11).
- Giữ ID của mình khi upload store lần đầu và nhánh `HKCU` của external-extension là **unverified** (spec §Design 4) — T-5 và lane L2c đo; không đạt ⇒ dùng ID store cấp và cập nhật `extension_ids` của kênh.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|---|---|
| A1 | Toạ độ client trong DB + Admin UI, client tải lúc khởi động | Cần một trust anchor khác cho chính lần tải đó (đăng nhập ở đâu, tin chứng chỉ nào); vòng lặp tin cậy. Luật DB + Admin UI áp cho cấu hình server. |
| A2 | Toạ độ qua env của process (như hiện nay) | Process/shortcut sửa được ⇒ bản prod trỏ được sang server lạ; không audit theo bản phát hành. |
| A3 | Một khoá updater chung mọi kênh | Lộ một khoá ⇒ ký được bản cho mọi môi trường; bản ci cài đè được lên máy prod. |
| A4 | TCP loopback + token chia sẻ | Cổng mở cho mọi user trên máy; token là bí mật mới phải cất và xoay. |
| A5 | NSIS/PowerShell tự ghi registry + manifest | NSIS `FileWrite` ghi ANSI (vỡ đường dẫn tiếng Việt, BOM); hai đường code cho cài vs self-heal; không test được. |
| A6 | Khoá ký trong repo hoặc trên máy dev | Lộ vĩnh viễn qua history; trái rules §9. |
| A7 | Minisign trước, Authenticode sau | Authenticode sửa byte ⇒ chữ ký updater mất hiệu lực. |
| A8 | Giữ issuer `agentos.localhost` + thêm alias | API kiểm một `iss` (TD-0426); hai issuer = 401 ngẫu nhiên theo đường vào. |

## Implementation Tasks

Theo spec `docs/specs/cowork-windows.html` §Tasks (DAG 5 stage):

- `apps/cowork/src-tauri/src/{transport,transport_windows,browser_detect}.rs` (mới), `bridge.rs`, `native.rs` — T-1, T-2 (R-1).
- `apps/cowork/src-tauri/build.rs`, `src/release_channel.rs` (mới), `http.rs`, `auth.rs`, `updater.rs`, `tauri.conf.json`, `apps/cowork/release-channels/*.json` — T-3, T-4 (R-4).
- `apps/cowork-extension/manifest.json` (`key`), `scripts/package.mjs`, README "Triển khai cho IT" — T-5 (R-3, R-11).
- `apps/cowork/src-tauri/src/native_install.rs` (mới), `windows/hooks.nsh`, `tauri.windows.conf.json` — T-8, T-9 (R-2, R-10, R-11).
- `scripts/cowork/build-windows.ps1`, `scripts/cowork-release.sh` (`--channel`, `--windows-artifact`), `docs/devops-deployment/cowork-release-pipeline.md` — T-12 (R-5).
- Issuer local + CA local: `infra/helm/bootstrap/install-all.sh`, `infra/k8s/local/keycloak-ingress.yaml`, 4 `values-local.yaml`, `scripts/local-ca.sh` — T-7 (R-8).
- `scripts/cowork/win-remote.sh` — đẩy cây làm việc sang máy Windows và chạy lệnh (công cụ cho cổng Windows) — T-6.

## Responsible AI Checklist

L3 ⇒ A hoàn tất `docs/governance/responsible-ai-checklist.md` (AIMS-RAI-001) trước merge MR `cowork-windows`. Trọng tâm: kênh tiện ích ↔ host chỉ cho đúng user và đúng tiện ích (test DACL/SID đỏ-khi-gỡ); không khoá ký nào trong repo (`scripts/secret-scan.sh --all` sạch); bản `uat`/`prod` không build/phát hành được khi thiếu host thật, khoá kênh hoặc Authenticode.

## References

- Spec `docs/specs/cowork-windows.html` (§Design 2–6, 10, 12, 13, 14) · handoff `docs/_handoff/cowork-windows.md`
- tauri.app (Context7, 2026-10-22): plugin updater (`updater_builder`, `{{target}}-{{arch}}`), windows-installer (NSIS `installerHooks`), sign/windows (`signCommand`)
- docs.rs tokio `net::windows::named_pipe::ServerOptions` (`first_pipe_instance`, `reject_remote_clients`, `create_with_security_attributes_raw`)
- developer.chrome.com: native-messaging, manifest `key`, install-extensions; learn.microsoft.com: Edge native-messaging, alternate distribution options
