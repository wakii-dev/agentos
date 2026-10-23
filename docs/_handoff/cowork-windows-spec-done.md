# cowork-windows — spec done (rev 2, đã duyệt, chưa implement)

> Spec: `docs/specs/cowork-windows.html` · Owner KhoiPD@fpt.com · 2026-10-22 · nhánh `feat/v3-cowork-windows` (worktree `tmp/wt-cowork-win`, cắt từ `origin/ci` b69feb8) · **chưa commit**.
> **B duyệt 2026-10-22** (orchestrator chuyển lời: "approve làm việc thôi"). Rev 2 đã áp quyết định OQ-1…OQ-8 + OQ-39 (hoãn ký số). Chưa sửa dòng code nào.

## Tóm tắt

Làm cho RAI Cowork (Tauri 2) + tiện ích MV3 chạy trên Windows. Đây là cổng T-42 / O-7 / DE-1.

Máy thử là Windows 11 build 10.0.26300, Chrome 155.0.8059.85, Edge 155.0.4283.62, WebView2 155 (đã kiểm read-only qua SSH). App đang cài per-user ở `%LOCALAPPDATA%\RAI Cowork\`.

### Yêu cầu

| R | Nội dung | Ưu tiên |
|---|---|---|
| R-1 | Bridge qua named pipe `\\.\pipe\vn.frt.raicowork.native.<SID>`, chỉ user đó truy cập được (DACL theo SID), `first_pipe_instance`, `reject_remote_clients`, hai phía kiểm SID của nhau (lỗi thì từ chối). Thêm frame nội bộ `bridge.hello {browser}` báo trình duyệt đang nối | Must |
| R-2 | Chính binary đăng ký native host cho Chrome **và** Edge (HKCU, manifest không BOM), NSIS gọi binary; macOS dùng thư mục per-user; bản release tự sửa đăng ký khi chạy | Must |
| R-3 | ID tiện ích cố định bằng `key`; khoá B sinh ngay, cất ở Vault; giữ ID khi lên store (một phần `unverified`) | Must |
| R-4 | 4 kênh phát hành `local/ci/uat/prod` cố định lúc build: URL, issuer, updater endpoint + **pubkey riêng mỗi kênh**, ID tiện ích theo trình duyệt, `browser_order`, ingress sandbox (chỉ `local`) | Must |
| R-5 | Build Windows tái lập được; minisign bằng khoá của kênh, khoá lấy từ Vault và chỉ pipeline dùng; feed theo nền tảng do `cowork-updates` phục vụ, chỉ pipeline ghi; `uat/prod` từ chối bản chưa ký Authenticode | Must |
| R-6 | Audit nền tảng: single-instance, Downloads theo Known Folder, LocalAppData, không nháy console, giới hạn Credential Manager | Should |
| R-7 | Lane L0–L10 trên máy thật; app chạy qua scheduled task Interactive vì phiên SSH không phải desktop của user | Must |
| R-8 | Windows chạy được với kind trên Mac: issuer `agentos.test` cho **toàn realm local**, `COWORK_SANDBOX_INGRESS` trỏ IP LAN, CA local cài vào CurrentUser\Root | Must |
| R-9 | Proxy hệ thống (bật `system-proxy` của reqwest) + PAC/WPAD qua WinHTTP; TLS dùng kho tin cậy hệ thống (đã có qua `rustls-platform-verifier`) | Must |
| R-10 | Policy `NativeMessagingUserLevelHosts=0` ⇒ tự chuyển sang perMachine (HKLM, UAC); cài `/S` không có quyền ⇒ exit 3 | Must |
| R-11 | Phân phối tiện ích: store + IT force-install; dự phòng là khoá external-extension (người dùng bấm "Bật" một lần); dev dùng unpacked | Must |
| R-12 | Edge ngang Chrome: "Bắt đầu ghi" mở đúng trình duyệt đang nối, nếu không có thì theo `browser_order` | Must |

## Stages (DAG)

**Stage 1** — 5 agent song song:

| Agent | Task | Nội dung |
|---|---|---|
| S1-A | T-1, T-2 | transport + `bridge.hello` + `Cargo.toml` + `lib.rs` |
| S1-B | T-3, T-4 | kênh phát hành + updater + `cowork-release.sh` |
| S1-C | T-5 | key tiện ích + script đóng gói |
| S1-D | T-6 | ADR-0083 + `win-remote.sh` |
| S1-E | T-7 | issuer/CA local: hạ tầng + BFF |

**Stage 2** — 3 agent song song:

| Agent | Task | Nội dung |
|---|---|---|
| S2-A | T-8, T-9 | `native_install` + NSIS + single-instance |
| S2-B | T-10 | audit + Edge khi ghi |
| S2-C | T-11 | proxy/TLS |

**Stage 3** — S3-A làm T-12: `build-windows.ps1`, phát hành theo kênh.

**Stage 4** — S4-A làm T-13: lane trên máy thật, cùng B.

**Stage 5** — T-14: review, scan, đồng bộ tài liệu.

Danh sách file của từng agent và lệnh exit gate từng stage có trong spec §Tasks / §Verification.

**Phụ thuộc ngoài:**

| ID | Việc | Chặn |
|---|---|---|
| D-1 | DevOps đưa `cowork-updates` lên ci/uat/prod | L7 |
| D-2 | pipeline phát hành + runner Windows | — |
| D-3 | B đưa khoá tiện ích + 3 khoá updater vào Vault | — |
| D-4 | chứng chỉ Authenticode/Apple (hoãn) | — |
| D-5 | client `rai-cowork` trên realm `ain-dev` | L6 |

## Quyết định của B (2026-10-22)

| OQ | Quyết định | Vào spec |
|---|---|---|
| OQ-1 | Store unlisted + force-install theo ID; dự phòng khoá external-extension; dev dùng unpacked | R-11 |
| OQ-2 | Tự sinh khoá ngay, cất ở Vault | R-3 |
| OQ-3 | Feed theo từng môi trường qua `cowork-updates`, chỉ pipeline ghi. **Lệch thực tế:** repo chưa có chart; `GET https://ci-agentos.frt.vn/cowork/updates/latest.json` trả trang Portal (`text/html`) ⇒ D-1 | R-4, R-5 |
| OQ-4 | Có | R-8 lên Must |
| OQ-5 | Có, mỗi kênh một khoá | R-4, R-5 |
| OQ-6 | Có | R-12 |
| OQ-7 | Làm | R-9 |
| OQ-8 | Tự fallback sang perMachine | R-10 |
| OQ-39 | **Hoãn** ký Authenticode + Apple sang tuần sau, chưa có pilot. Wiring `signCommand` giữ nhưng tắt; `local/ci` build chưa ký phải có cờ `-Unsigned`; `uat/prod` từ chối bản chưa ký | R-5 |

## OQ mới (còn mở)

- **OQ-9:** host thật của uat/prod. Chặn build uat/prod; không chặn local/ci.
- **OQ-10:** pipeline phát hành chạy ở đâu (Jenkins hay GitLab), ai sở hữu runner Windows.
- **OQ-11:** trên macOS chưa kiểm PAC, perMachine và external-extension. Đề xuất làm Windows trước.

## ADR

**ADR-0083** `0083-cowork-release-channel-and-windows-bridge.md` (viết ở T-6). Số đã kiểm trên mọi nhánh: decisions tới 0082; 0072 là ADR local của B; teach dùng 0090/0091.

## Nợ phát hiện (orchestrator ghi vào TECHDEBT.md, chưa ghi)

| Sev | Area | Mô tả | Fix |
|---|---|---|---|
| P2 | apps/cowork | `supervisor.rs::open_journal` dùng `app_data_dir()` — trên Windows là Roaming | T-10 |
| P2 | apps/cowork | Deep link trên Windows mở process mới vì chưa có single-instance | T-9 |
| P2 | apps/cowork | `Cargo.toml` reqwest `default-features=false` ⇒ `system-proxy` đang tắt, app bỏ qua proxy hệ thống | T-1/T-11 |
| P3 | apps/cowork | `downloads_root` ưu tiên `HOME`, không theo Known Folder | T-10 |
| P3 | apps/cowork | `recording.rs` gọi `cmd /C start "" chrome` (nháy console, chỉ Chrome) | T-10 |
| P3 | apps/cowork | Test symlink/ACL chỉ chạy trên Unix | T-2/T-10 |
| P2 | release | `cowork-release.sh` chỉ hỗ trợ darwin-aarch64, một khoá, đọc endpoint trong `tauri.conf.json` | T-4/T-12 |
| P2 | infra | `cowork-updates` chỉ có manifest local, chưa có chart/GitOps; CI chưa phục vụ feed | D-1 (DevOps) |
| — | ci | TD-0423 vẫn mở | ngoài phạm vi |

## Context7 / version đã kiểm (2026-10-22)

| Thư viện | Lock | Latest | Pattern |
|---|---|---|---|
| tokio | 1.53.3 | 1.54.1 | named_pipe `ServerOptions` (`first_pipe_instance`, `reject_remote_clients`, `create_with_security_attributes_raw`) |
| windows-sys | 0.61.2 | 0.61.2 | Danh sách feature trong spec §Design 12; tên hàm Win32 **unverified** — xác nhận bằng `cargo doc` khi code |
| reqwest | 0.13.5 | — | Đọc mã crate: `rustls` ⇒ `rustls-platform-verifier`; `system-proxy` là feature mặc định nhưng đang tắt |
| hyper-util | 0.1.21 | — | Proxy Windows chỉ đọc `ProxyServer`/`ProxyOverride`, không PAC |
| tauri / cli | 2.12.4 / 2.12.3 | 2.12.5 / 2.12.4 | `tauri.windows.conf.json` merge RFC 7396; `--config`; `build --no-bundle` |
| tauri-bundler | — | 2.10.4 | NSIS `installerHooks`, `currentUser`, `/S`; `ExecShellWait` **unverified** |
| tauri-plugin-updater | 2.14.0 | 2.14.0 | `updater_builder().endpoints().pubkey()` lúc chạy; `{{target}}-{{arch}}`; `installMode passive`; `signer sign --app-version` |
| tauri-plugin-single-instance | — | 2.5.4 | feature `deep-link`, đăng ký đầu tiên |
| Ký Windows | — | — | `signCommand`; Azure Artifact Signing (`artifact-signing-cli`); Azure Key Vault + `relic`; chi phí **unverified** |
| Chrome / Edge | 155 | — | Native host qua registry; external extension theo tài liệu chỉ có HKLM (`Wow6432Node`) + `update_url` store, user phải bấm "Bật"; HKCU **unverified** |
| CWS key | — | — | Tài liệu: lấy key từ Dashboard; upload `key.pem` để giữ ID của mình **unverified**; Edge tự cấp ID |

## Review

| Pass | Kết quả |
|---|---|
| Pass 1 (reviewer độc lập) | 16 finding — tất cả đã vá hoặc thành OQ |
| Pass 2 (đọc lại sau quyết định B) | 10 finding (4 P1) — đã vá. 0 P0/P1 còn mở |

Exit gate rev 2:

- 9 `<h2>` đúng thứ tự
- 0 chuỗi `mermaid`
- `html.parser` không tag mở/lệch
- Pass 1 giữ nguyên văn, Pass 2 nối sau
- `secret-scan.sh` CLEAN

## Ghi chú cho orchestrator khi chạy implement

- **Stage 1:**
  - S1-E đổi issuer cho **toàn realm local** ⇒ phải chạy lại `install-all.sh` + `deploy-fast.sh --helm api worker bff` (+ mcp-gateway) trước cổng `e2e-local-quick`.
  - Máy dev Mac cần phân giải được `agentos.test` trong trình duyệt hệ thống (chưa kiểm trên mọi máy).
- **Agent không được:**
  - sinh/đọc khoá tiện ích hay khoá updater của ci/uat/prod (D-3);
  - thay đổi máy Windows ngoài cài/gỡ Cowork mà không có B (CA, hosts, proxy, policy là bước `HUMAN`).
