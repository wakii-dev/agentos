# cowork-windows — Stage 3 done (T-12)

> Đọc trước: `cowork-windows-stage-2-done.md` · 2026-10-22

## Kết quả

| T | Trạng thái | Ghi chú |
|---|---|---|
| T-12 | ✅ (ký Authenticode chờ D-4) | `scripts/cowork/build-windows.ps1` (PS 5.1), `scripts/cowork-release.sh --windows-artifact … [--dry-run] [--out-dir]`, `docs/devops-deployment/cowork-release-pipeline.md`. `tauri.windows.conf.json` không đổi (AD-13). |

## Hợp đồng

- `build-windows.ps1 -Channel local|ci|uat|prod [-Unsigned] [-SandboxIngress ip:port]` → `…\release\bundle\nsis\RAI Cowork_<v>_x64-setup.exe` + `<setup.exe>.manifest.json` `{artifact, version, channel, target:"windows-x86_64", sha256, authenticode:{status, signer}}`. Lỗi có tên: `authenticode_required`, `authenticode_signer_missing`, `signing_mode_ambiguous`, `sign_command_invalid`, `sandbox_ingress_local_only`, `toolchain_*`, `npm_ci_failed:<dir>`, `tauri_build_failed`, `artifact_missing`, `authenticode_invalid`.
- Signer: env `COWORK_WINDOWS_SIGN_COMMAND` (có `%1`) → `bundle.windows.signCommand` qua `--config`.
- Feed: `updates/windows-x86_64/latest.json` → url `<feed>/windows-x86_64/rai-cowork-<v>-x64-setup.exe`; artifact upload trước `latest.json`.
- Từ chối: `updater_not_configured` (ci, D-3), `windows_channel_mismatch`, `windows_version_mismatch`, `windows_sha256_mismatch`, `authenticode_required`, `authenticode_manifest_mismatch`, `updater_key_mismatch`.

## Exit gate

| Cổng | Kết quả |
|---|---|
| Windows `-Channel ci -Unsigned` ×2 (cùng cây) | ✅ exit 0 · cùng tên `RAI Cowork_0.1.17_x64-setup.exe` + version 0.1.17; SHA khác (`c1ffc126…`, `9fb55dc2…`) — TD-1120 |
| Windows `-Channel local -Unsigned` | ✅ `c31b9164…` NotSigned |
| `-Channel uat -Unsigned` · `prod` · `ci` không `-Unsigned` · `-SandboxIngress` với ci | ✅ exit 1 đúng tên lỗi |
| `cowork-release.sh --channel local --windows-artifact … --dry-run --out-dir` | ✅ feed `windows-x86_64`; orchestrator verify độc lập chữ ký Ed25519 bằng pubkey kênh local: OK, key id `85E33370FFA1F4FE`, `version:0.1.17` |
| `--channel ci` / `uat` / manifest giả | ✅ bị từ chối (`updater_not_configured`, `windows_channel_mismatch`, `authenticode_required`, `windows_sha256_mismatch`, `authenticode_manifest_mismatch`) |
| `bash -n` + shellcheck · PowerShell parser · secret-scan | ✅ |
| macOS `--channel local --no-build --dry-run` | ✅ feed `darwin-aarch64`, không đụng kind |

Máy Windows: không cài Cowork (chỉ build).

## Chưa kiểm

Build có Authenticode thật (D-4) · upload MinIO local thật (kind chưa được dùng) · cập nhật N → N+1 trên máy (L7, cần D-1/feed).

## Báo main

Runbook `cowork-updates-runbook.md` (main sở hữu) lệch 5 điểm — đã gửi main qua SendMessage.

## Nợ mới

TD-1120, TD-1121.
