# cowork-windows — Stage 1 done (T-1…T-7)

> Spec `docs/specs/cowork-windows.html` · exec prompt `docs/_handoff/cowork-windows.md` · 2026-10-22 · nhánh `feat/v3-cowork-windows`

## Kết quả theo task

| T | Agent | Trạng thái | Ghi chú |
|---|---|---|---|
| T-1 | S1-A | ✅ | `transport.rs` (Unix dời từ native.rs) + `transport_windows.rs` (pipe `\\.\pipe\vn.frt.raicowork.native.<SID>`, SDDL `D:P(A;;GA;;;SID)` mọi instance, `first_pipe_instance`, `reject_remote_clients`, kiểm SID hai chiều fail-closed) · `browser_detect.rs` · `bridge.hello` · `connected_browser()` · pin origin qua `release_channel::is_allowed_extension`. **Còn hở:** `pipe_taken` chưa vào `DeviceStatus.last_error` — giao S2-B (`supervisor.rs::spawn_bridge`). |
| T-2 | S1-A | ✅ | Test pipe/DACL/SID/argv/hello; đỏ-khi-gỡ đã thử (bỏ hello, mở admit, bỏ SDDL). |
| T-3 | S1-B | ✅ | `release-channels/{local,ci,uat,prod}.json`, `build.rs` sinh `$OUT_DIR/release_channel_gen.rs`, `release_channel.rs`; http.rs 544/551, auth.rs 534/535 (non-test LOC). |
| T-4 | S1-B | ✅ | Updater theo kênh; `updater_not_configured` (AD-1); test chữ ký khoá khác bị từ chối; `cowork-release.sh --channel`, feed `updates/<target>-<arch>/latest.json` + legacy `updates/latest.json` chỉ local. |
| T-5 | S1-C | ✅ (phần M) | `manifest.json` `key` = khoá DEV (AD-2), ID `ljgmklfooocbibfinifilbonbheiopkh`; test ID; `npm run package` → `build/package/{dev,store}.zip` (gitignored); README "Triển khai cho IT". **HUMAN B:** thử giữ ID trên item store nháp. |
| T-6 | S1-D | ✅ (B ký ADR) | ADR-0083 Proposed; `scripts/cowork/win-remote.sh` (zip trong tar — bsdtar Windows không giải được tên file tiếng Việt). |
| T-7 | S1-E | 🔄 code ✅ · kind ❌ BLOCKED (AD-3) | Issuer toàn realm local → `https://agentos.test:8443/auth/realms/agentos`; `scripts/local-ca.sh generate|apply`; install-all gắn default cert ingress. Chưa áp lên kind dùng chung. |

## Hợp đồng (shape) cho Stage 2

- `release_channel`: `NAME, CORE_BASE_URL, OIDC_ISSUER, UPDATER_ENDPOINT, UPDATER_PUBKEY: Option<&str>, Browser{Chrome,Edge}.as_str(), IdSource{Store,Unpacked}, ExtensionId{id,browser:Option<Browser>,source}, EXTENSION_IDS, BROWSER_ORDER, is_allowed_extension(), store_id(Browser)`; `#[cfg(cowork_sandbox)] SANDBOX_HOSTS, SANDBOX_INGRESS`.
- `transport`: `bridge_endpoint() -> Result<Endpoint,_>`, `listen(endpoint, on_conn)`, `connect(&endpoint)`; lỗi `native_transport:pipe_taken|pipe_foreign_owner`, `native_app_not_running`.
- `browser_detect::detect() -> Option<Browser>`; `ExtensionBridge::connected_browser() -> Option<Browser>`.
- `native::BRIDGE_HELLO`, `bridge_hello(browser,id)`, `parse_bridge_hello(raw)`, `admit_origin(origin)`. `NativeError::Unsupported` đã xoá.
- `updater::channel_feed()`; `http::{accepts_self_signed, sandbox_address, sandbox_pins, apply_host_policy}` giữ chữ ký (bản không-local = identity/None/&[]).
- `auth::DEFAULT_ISSUER` = alias `release_channel::OIDC_ISSUER`.
- Cargo: `windows-sys 0.61.2` (target windows, 10 feature §Design 12), `tauri-plugin-single-instance 2.5.4` (`deep-link`, chưa wire — S2-A), reqwest `system-proxy`, `libc` (macOS), `[build-dependencies] serde_json/sha2/base64`, `[dev-dependencies] minisign-verify 0.3.0`, `[lints.rust] check-cfg cowork_sandbox`.
- `tauri.conf.json`: `plugins.updater.pubkey = ""`, không endpoints; pubkey kênh vào qua `tauri build --config` (cowork-release.sh).

## Exit gate (orchestrator chạy lại trên worktree chính sau ghép)

| Cổng | Kết quả |
|---|---|
| Mac `cargo fmt --check` · `clippy --all-targets -D warnings` · `cargo test` (local) | ✅ lib 354 · ipc_surface 20 · native_bridge 8 · golden2 1 ignored |
| Mac kênh ci: `clippy` + `cargo test` | ✅ lib 348 (test sandbox ở jobs.rs gắn `cfg(cowork_sandbox)` — sửa nhỏ orchestrator) |
| `COWORK_RELEASE_CHANNEL=uat|prod cargo check --release` | ✅ fail `release_channel_placeholder: uat|prod …` |
| `COWORK_RELEASE_CHANNEL=ci npx tauri build --debug --no-bundle` + `! grep agentos.(test|localhost)` exe + dist | ✅ build 0 · grep 0 match |
| webview vitest | ✅ 133/133 |
| extension typecheck + lint + vitest | ✅ 204/204 |
| `services/bff npm run check` | ✅ 229/229 |
| `grep Unsupported("bridge_` | ✅ rỗng |
| Windows `cargo fmt/clippy/test` (cây đã ghép, qua win-remote.sh) | ✅ lib 352 · ipc_surface 20 · native_bridge 8 |
| Kind (S1-E) | ❌ BLOCKED — AD-3, chờ 2 nhánh khác nhả kind |

## Windows (cây đã ghép)

`scripts/cowork/win-remote.sh` (5503 path → `C:\build\cw-wt`, `CARGO_TARGET_DIR=C:\build\cw-target`): `cargo fmt --check` ✅ · `cargo clippy --all-targets -D warnings` ✅ · `cargo test` ✅ lib 352 · ipc_surface 20 · native_bridge 8 (gồm relay qua pipe + test `transport::windows`: pipe_taken, DACL 1 ACE sau N kết nối, SID lạ ⇒ từ chối) · golden2 1 ignored · exit 0.

## Lệnh áp kind khi được phép (S1-E)

1. `bash infra/helm/bootstrap/install-all.sh` (gồm `local-ca.sh apply`, ingress default cert, frontendUrl, mcp-gateway)
2. `./scripts/deploy-fast.sh --helm api worker bff` (copy `secret.yaml` tạm từ checkout chính, xoá sau)
3. `scripts/local-ca.sh apply`
4. openid-configuration issuer = `https://agentos.test:8443/auth/realms/agentos`
5. `curl --cacert ~/.agentos/local-ca/ca.crt --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz`
6. `python3 infra/keycloak/verify-pkce-login.py` → `make e2e-local-quick`

## Autonomous Decisions (Stage 1)

AD-1/2/3 (exec prompt) · S1-A: hậu tố pipe + env override chỉ dưới `cowork_sandbox`; app chỉ kiểm shape `extension_id` trong hello; mở pipe `PermissionDenied` ⇒ `pipe_foreign_owner`; macOS cha qua `proc_pidinfo`; bỏ `NativeError::Unsupported` · S1-B: `plugins.updater.pubkey=""` + pubkey qua `--config` (plugin 2.14 không có default, thiếu khoá ⇒ plugin không khởi tạo); `browser_dns` chỉ gợi dòng hosts cho tên sandbox; host `.test/.localhost` bị từ chối ở mọi kênh ngoài local · S1-C: zip ra `build/package/` (đã ignore), dùng `zip` hệ thống · S1-D: win-remote đẩy zip (bsdtar Windows hỏng tên tiếng Việt), `--pull` chỉ khi lệnh thành công · S1-E: guard host 5 script Keycloak chỉ nhận `agentos.test`; `local-ca.cer` DER; leaf 397 ngày.

## Context7 / version

windows-sys 0.61.2 (tên hàm Win32 xác nhận bằng grep nguồn crate + compile trên Windows) · tauri-plugin-single-instance 2.5.4 (crates.io; Context7 không có ⇒ `unverified (Context7)`) · tauri-plugin-updater 2.14.0 (`updater_builder().endpoints().pubkey()`; pubkey không default — đọc `config.rs:169`) · minisign-verify 0.3.0 (đã trong lock) · Chrome `ExtensionDeveloperModeSettings` (Context7: 0 Allow / 1 Disallow; Edge unverified).

## Nợ mới (ledger)

TD-1100…TD-1109 trong `docs/techdebt/TECHDEBT.md` (cùng commit).

## Cho Stage 2

- S2-B: nối `pipe_taken` vào `DeviceStatus.last_error` trong `supervisor.rs::spawn_bridge` (log `{err}`, không `err.code()`), kiểm `set_error(None)` của vòng channel không ghi đè; sửa doc `journal.rs:192` trỏ `transport::prepare_socket_dir`.
- S2-A: build.rs đối chiếu ID-từ-key ∈ `extension_ids`; wire single-instance (đăng ký đầu tiên); khai `native_install`, `proxy`, `proxy_windows` trong lib.rs (lib.rs đang 518/520 — phải giữ ≤ 520).
- Windows: dùng `scripts/cowork/win-remote.sh` với `CARGO_TARGET_DIR=C:\build\cw-target` để giữ cache khi đẩy lại.
