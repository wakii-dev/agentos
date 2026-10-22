# cowork-windows — Stage 2 done (T-8…T-11)

> Đọc trước: `cowork-windows-stage-1-done.md` · 2026-10-22 · nhánh `feat/v3-cowork-windows`

## Kết quả theo task

| T | Agent | Trạng thái | Ghi chú |
|---|---|---|---|
| T-8 | S2-A | ✅ | `native_install.rs` (+ `native_install_store.rs`, `native_install_windows.rs` qua `#[path]`): `--register-native-host [--machine]` / `--unregister-native-host` trước khi Tauri chạy; HKCU Chrome + Edge, policy `NativeMessagingUserLevelHosts=0` ⇒ HKLM + `%ProgramData%` (exit 3 `needs_machine_registration` khi không admin); external-extension chỉ khi kênh có ID store; macOS per-user; self-heal chỉ bản release + exe trong thư mục cài; `build.rs` đối chiếu ID-từ-key ∈ `extension_ids` (`extension_id_mismatch`). |
| T-9 | S2-A | ✅ | `windows/hooks.nsh` (POSTINSTALL đăng ký + `ExecShellWait runas` khi exit 3; PREINSTALL/PREUNINSTALL dừng bridge `$INSTDIR\cowork.exe chrome-extension://…`; PREUNINSTALL gỡ host), `tauri.windows.conf.json` (nsis, `createUpdaterArtifacts:false`, installerHooks, `installMode passive`), single-instance đăng ký đầu tiên trong `plugins.rs`. |
| T-10 | S2-B | ✅ (round-trip Credential Manager ⏳ L6) | Downloads Known Folder; journal → `app_local_data_dir()` + chuyển một lần (fail-loud); `pipe_taken` → `last_error` giữ qua `BridgeFault`; `recording::launch_browser(connected_browser())` → `BROWSER_ORDER`, App Paths + `CREATE_NO_WINDOW`, macOS `open -a`; giới hạn Credential Manager `keychain_value_too_large`; test junction/ACL Windows. Sửa ngoài list: `ipc_device.rs` 2 dòng (gọi `launch_browser`). |
| T-11 | S2-C | ✅ (PAC thật ⏳ L6) | `proxy.rs` + `proxy_windows.rs` (WinHTTP IE config → `WinHttpGetProxyForUrl`, cache 5 phút, timeout 10 s, lỗi `proxy_pac_failed:<code>` báo một lần/đợt); `apply_host_policy` gắn `Proxy::custom`, sandbox ⇒ DIRECT; fallback `Matcher::from_system()` vì `ClientBuilder::proxy` tắt system-proxy của reqwest; test ghim `rustls` (kho hệ thống). Orchestrator: thêm `hyper-util 0.1.21` vào Cargo.toml, nối `proxy::set_error_hook` → `last_error` trong `supervisor::spawn_bridge`. |

## Hợp đồng mới

- CLI: exit 0 / 3 (`needs_machine_registration`) / 1 (lỗi có tên `registry_*_failed`, `manifest_*_failed`, `exe_path_not_utf8`, `known_folder_failed`).
- `native_install::{cli, self_heal, Installer, Roots, Registry, MemoryRegistry, WinRegistry, InstallError, EXIT_NEEDS_MACHINE}`.
- `recording::launch_browser(Option<Browser>) -> Result<(), String>` (thay `launch_chrome`); `KeychainError::TooLarge`.
- `proxy::{Decision, ProxySource, PacAnswer, CachedPac, host_proxy, set_error_hook, CACHE_TTL, PAC_FAILED}`.
- Máy Windows: proxy = auto-detect bật, không PAC URL, không proxy tĩnh, WinHTTP direct.

## Exit gate (worktree chính sau ghép)

| Cổng | Kết quả |
|---|---|
| Mac kênh local: fmt · clippy -D warnings · test | ✅ lib 373 · ipc_surface 20 · native_bridge 8 · native_install 10 · golden2 1 ignored |
| Mac kênh ci: clippy · test | ✅ lib 367 · 20 · 8 · 10 |
| Mac `clippy --release --lib --bins` (local) | ✅ |
| Windows (win-remote, cây đã ghép): fmt · clippy · test | ✅ lib 381 (+1 ignored: round-trip Credential Manager → L6) · 20 · 8 · native_install 11 (gồm test registry thật) |
| Windows `npx tauri build --bundles nsis --debug` (local) | ✅ `RAI Cowork_0.1.17_x64-setup.exe` 6.68 MiB, không lỗi hook |
| Windows cài/gỡ `/S` thật (S2-A, cây của S2-A) | ✅ cài exit 0: 2 khoá HKCU → manifest, không BOM, path = exe, origin `ljgm…`; gỡ exit 0: 0 khoá, 0 manifest. Máy hiện **không cài Cowork** (bản tay 0.1.17 cũ đã bị thay rồi gỡ). |

Đỏ-khi-gỡ đã thử: sticky bridge error, chuyển journal, connected-browser, bỏ qua trình duyệt chưa cài, giới hạn keychain, Known Folder (Windows), sandbox-DIRECT, report-once PAC, ID mismatch build.rs.

## Chưa kiểm (chuyển lane)

Đường không-admin exit 3 → UAC trên máy thật (phiên SSH là admin elevated) — L2b/HUMAN; cài `/S` khi app đang chạy ⇒ exit 2 (TD-1113, L7); HKCU external-extension (L2c); mở trình duyệt thật (L5); PAC thật (L6); round-trip Credential Manager (L6).

## Autonomous Decisions

AD-8…AD-12 trong spec §Design 14.

## Nợ mới

TD-1110…TD-1119.

## Cho Stage 3 (S3-A)

- `tauri.windows.conf.json` đã có; S3-A chỉ thêm `bundle.windows.signCommand` (tắt tới OQ-39).
- `cowork-release.sh` đã có `--channel`, feed `updates/<target>-<arch>/latest.json`, pubkey qua `--config`; S3-A thêm `--windows-artifact`, từ chối uat/prod chưa Authenticode.
- Build Windows cần `npm ci` ở `services/ui-v2` và `apps/cowork` (beforeBuildCommand); cache Cargo ở `C:\build\cw-target-s2a`.
