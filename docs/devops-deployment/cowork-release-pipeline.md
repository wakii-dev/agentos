# Pipeline phát hành RAI Cowork cho Windows (build → ký → feed)

> **Đối tượng:** DevOps dựng job phát hành (D-2, OQ-10) · **Nguồn:** spec `docs/specs/cowork-windows.html` (R-5, §Design 6, OQ-39), `scripts/cowork/build-windows.ps1`, `scripts/cowork-release.sh`, runbook feed `docs/devops-deployment/cowork-updates-runbook.md`
> Tài liệu chỉ ghi **tên** biến và Vault path, không bao giờ ghi giá trị.

## 1. Pipeline chạy gì

Hai bước, gọi nguyên văn hai script trong repo, cùng một commit:

| # | Máy | Lệnh | Ra |
|---|---|---|---|
| 1 | Runner **Windows** (PowerShell 5.1) | `powershell -ExecutionPolicy Bypass -File scripts/cowork/build-windows.ps1 -Channel <kênh>` (thêm `-Unsigned` chỉ cho `local`/`ci` khi chưa có chứng chỉ) | `<target>\release\bundle\nsis\RAI Cowork_<v>_x64-setup.exe` + `…-setup.exe.manifest.json` (artifact, version, channel, sha256, trạng thái Authenticode) |
| 2 | Máy phát hành (macOS hoặc Linux, có `python3`, `curl`, Node + `npm ci` ở `apps/cowork`) | `scripts/cowork-release.sh --channel <kênh> --windows-artifact <setup.exe> --dry-run --out-dir <dir>` | Kiểm manifest, ký minisign, in `windows-x86_64/latest.json`, ghi cây object vào `<dir>/updates/` |
| 3 | Job (credential S3 ghi) | upload `<dir>/updates/windows-x86_64/rai-cowork-<v>-x64-setup.exe` **trước**, rồi `<dir>/updates/windows-x86_64/latest.json` | Feed mới |

`<target>` = `CARGO_TARGET_DIR` nếu đặt (nên đặt để giữ cache), không thì `apps\cowork\src-tauri\target`. Bước 1 tự chạy `npm ci` ở `services/ui-v2`, `apps/cowork`, `apps/cowork-extension` rồi `npx tauri build --bundles nsis` (release). Hai lần build cùng commit cho cùng tên file + version; SHA-256 thì khác giữa hai lần (đã đo 2026-10-22; nguyên nhân nhiều khả năng là dấu thời gian link của PE và thời gian file NSIS ghi vào gói — chưa chứng minh). Không sao: feed ký đúng byte được phát hành, và manifest ghi SHA-256 của chính bản đó.

Với kênh khác `local`, `cowork-release.sh` **không tự upload** (chỉ pipeline ghi feed, OQ-3); nó dừng ở `--dry-run` và để cây object trong `--out-dir`. Kênh `local` (Mac của B, kind) thì bỏ `--dry-run` là script tự upload vào MinIO local.

## 2. Thứ tự ký (bắt buộc)

1. **Authenticode** trong lúc build (bước 1) — ký sửa byte của `.exe`, nên phải trước.
2. **minisign** (khoá updater của kênh) ở bước 2 — phủ byte cuối cùng. Bản Windows build với `createUpdaterArtifacts=false`; chính `-setup.exe` là gói cập nhật (tauri-plugin-updater 2.x cài thẳng file NSIS `.exe`).

Wiring Authenticode (OQ-39, hiện **tắt**): `tauri.windows.conf.json` **không** chứa `bundle.windows.signCommand`. Khi biến `COWORK_WINDOWS_SIGN_COMMAND` có giá trị (một dòng lệnh chứa `%1` = file cần ký, ví dụ `artifact-signing-cli … %1`, `relic sign --file %1 …`), `build-windows.ps1` truyền nó vào `tauri build --config` thành `bundle.windows.signCommand`; Tauri ký exe app và installer. Sau build, script đòi `Get-AuthenticodeSignature` = `Valid`, sai ⇒ `authenticode_invalid`. Lý do không để sẵn trong file JSON: schema Tauri không có cách "tắt" một signCommand đã khai, và một signCommand không có chứng chỉ sẽ làm hỏng mọi bản build `-Unsigned`.

## 3. Luật kênh

| Kênh | Authenticode | Khoá updater | Feed |
|---|---|---|---|
| `local` | `-Unsigned` được phép | file trên Mac của B (`~/.tauri/…`, không vào repo) | MinIO kind, script tự upload |
| `ci` | `-Unsigned` được phép tới khi có D-4 | Vault, **chưa có** (D-3) ⇒ `cowork-release.sh` từ chối `updater_not_configured` | `https://ci-agentos.frt.vn/cowork/updates/…` (D-1) |
| `uat`, `prod` | **bắt buộc** — `build-windows.ps1 -Unsigned` ⇒ `authenticode_required` trước khi build; `cowork-release.sh` từ chối manifest khác `Valid` (và kiểm chéo bảng chứng chỉ PE) | Vault (D-3) | host chưa có (OQ-9) ⇒ từ chối `release_channel_placeholder` |

Lỗi có tên khác của `cowork-release.sh --windows-artifact`: `windows_manifest_missing|invalid`, `windows_channel_mismatch` (build kênh A, phát hành kênh B), `windows_version_mismatch` (artifact khác version của cây), `windows_sha256_mismatch` (file bị đổi sau build), `authenticode_manifest_mismatch`, `updater_key_mismatch` (chữ ký không làm bằng khoá của kênh). Của `build-windows.ps1`: `toolchain_node|npm|rust_msvc|vswhere|vc_tools|webview2`, `authenticode_signer_missing`, `signing_mode_ambiguous`, `sign_command_invalid`, `sandbox_ingress_local_only`, `npm_ci_failed:<dir>`, `tauri_build_failed`, `artifact_missing`.

## 4. Biến môi trường (chỉ tên)

| Biến | Bước | Nguồn |
|---|---|---|
| `CARGO_TARGET_DIR` | 1 | runner (cache) |
| `COWORK_WINDOWS_SIGN_COMMAND` | 1 | cấu hình job + bí mật của công cụ ký (D-4, chưa có) |
| `TAURI_SIGNING_PRIVATE_KEY` (nội dung khoá) | 2 | Vault `kv/agentos/cowork/updater-<kênh>` |
| `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | 2 | Vault, cùng path (nếu khoá có mật khẩu) |
| credential S3 ghi feed | 3 | Vault `kv/agentos/cowork/s3-release` (mỗi môi trường một bản) |

Vault path đề xuất (DevOps chốt theo quy ước): `kv/agentos/cowork/updater-ci`, `…/updater-uat`, `…/updater-prod`, `kv/agentos/cowork/extension-key` (khoá đóng gói tiện ích, giữ ID cố định), `kv/agentos/cowork/s3-release`. Không bao giờ in khoá ra log; script không đưa khoá lên argv.

Runner Windows cần sẵn: Git, Node 24.x, Rust stable `*-msvc`, VS 2022 Build Tools (C++ VCTools, tìm bằng `vswhere`), WebView2 runtime. Thiếu ⇒ script dừng với lỗi `toolchain_*`.

## 5. Kiểm feed sau khi upload

```bash
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' https://<host>/cowork/updates/windows-x86_64/latest.json   # 200 application/json
curl -s -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/windows-x86_64/rai-cowork-<v>-x64-setup.exe  # 200
curl -s -X PUT --data-binary x -o /dev/null -w '%{http_code}\n' https://<host>/cowork/updates/windows-x86_64/latest.json  # 403
```

Kênh `local`: `cowork-release.sh` tự chạy ba kiểm này qua ingress kind sau khi upload.

## 6. Phụ thuộc

- **D-1** DevOps đưa `cowork-updates` lên ci/uat/prod (runbook mục 1). Cổng: lệnh curl đầu ở mục 5 ra `application/json`.
- **D-2** job pipeline + runner Windows đọc được Vault (OQ-10: Jenkins hay GitLab CI — chờ B).
- **D-3** B sinh khoá updater `ci`/`uat`/`prod` + khoá tiện ích vào Vault, rồi điền `updater_pubkey` vào `apps/cowork/release-channels/<kênh>.json` (bỏ `updater_pending`).
- **D-4** chứng chỉ Authenticode (OQ-39, hoãn) ⇒ đặt `COWORK_WINDOWS_SIGN_COMMAND`; tới lúc đó `uat`/`prod` không phát hành được, `ci` chỉ build `-Unsigned`.
