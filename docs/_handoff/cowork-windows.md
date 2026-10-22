# cowork-windows — Execution Prompt
> Plan: `docs/specs/cowork-windows.html` (B duyệt 2026-10-22) · Stages: 5 · Deliverables: T-1…T-14
> Spec handoff: `docs/_handoff/cowork-windows-spec-done.md` · Owner KhoiPD@fpt.com

## TASK
Cho RAI Cowork (Tauri 2) + tiện ích MV3 chạy trên Windows: bridge named pipe per-user, kênh phát hành
build-time, binary tự đăng ký native host (Chrome + Edge, HKCU/HKLM), NSIS, proxy/PAC, build + lane trên máy thật.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-cowork-win`, nhánh `feat/v3-cowork-windows` (cắt từ `origin/ci` b69feb8).
Stage 1 có 2 agent Rust cùng một crate ⇒ mỗi agent Rust làm trong **worktree tách** (`tmp/wt-cw-<agent>`, detached tại
HEAD nhánh, `target/` clone APFS) để không làm gãy compile của nhau; orchestrator chép đúng file-list của agent về
worktree chính rồi chạy cổng. Agent không-Rust làm thẳng trong worktree chính (file không trùng).

## CONTEXT
- Code: `apps/cowork/src-tauri` (crate `cowork`, edition 2024, LOC .rs không tính khối `#[cfg(test)]`; trần
  `scripts/.code-health-size-baseline.tsv`: http.rs 551, auth.rs 535, lib.rs 520 — chỉ được nhỏ đi; file mới ≤ 500).
- Máy Windows: `/Users/koi/.config/agentos-win/ssh.sh '<lệnh PowerShell 5>'` (không `&&`). Đẩy cây sang Windows:
  `git ls-files -co --exclude-standard -z | COPYFILE_DISABLE=1 tar --null -T - -czf - | ssh.sh 'cmd /c "tar -xzf - -C C:\build\<dir>"'`
  (đã kiểm 2026-10-22: hash khớp). Toolchain Windows: Node 24.20, `stable-x86_64-pc-windows-msvc`.
- ID tiện ích dev (khoá **dev-only** do orchestrator sinh ở `~/.config/agentos-cowork-keys/extension-dev.pem`, 0600, không
  vào repo): `ljgmklfooocbibfinifilbonbheiopkh`; public key base64 DER một dòng ở `~/.config/agentos-cowork-keys/extension-dev.pub.b64`
  (public, được đưa vào `manifest.json`). Khoá chính thức = D-3 (B → Vault) sẽ thay khoá này.
- Khoá updater: `local` = pubkey hiện có trong `tauri.conf.json` (private `~/.tauri/rai-cowork-updater.key`, không đọc nội dung);
  `ci/uat/prod` = D-3 ⇒ chưa có.
- LAN: Mac `en0` = 10.97.57.5; Windows = 172.30.39.5 (khác subnet — L0/L9 cần B xác nhận đường mạng).

## QUYẾT ĐỊNH B (OQ đã chốt — bắt buộc phản ánh)
OQ-1 store unlisted + force-install, dự phòng external-extension · OQ-2 khoá tiện ích ở Vault · OQ-3 feed `cowork-updates`
theo môi trường, chỉ pipeline ghi (D-1) · OQ-4 R-8 Must · OQ-5 mỗi kênh một khoá updater · OQ-6 Edge ngang Chrome ·
OQ-7 proxy/PAC · OQ-8 fallback perMachine · OQ-39 ký Authenticode/Apple hoãn; `local/ci` chưa ký chỉ với `-Unsigned`.

## AUTONOMOUS DECISIONS (orchestrator, ghi vào spec §Design 14)
- AD-1: Kênh `ci` có host thật nhưng chưa có pubkey updater (D-3) ⇒ `updater_pubkey: null` được chấp nhận **chỉ khi**
  khai tường minh `"updater_pubkey": null` + `"updater_pending": "D-3"`; build qua, updater trả lỗi có tên
  `updater_not_configured` (fail-loud, không âm thầm), `cowork-release.sh` từ chối phát hành kênh đó. `uat/prod` giữ
  placeholder host (OQ-9) ⇒ build từ chối. Không bịa khoá.
- AD-2: `manifest.json` `key` = khoá dev tới khi D-3; mọi kênh có `{id: ljgm…, browser: any, source: unpacked}`; chưa kênh
  nào có ID store ⇒ không ghi khoá external-extension (R-11 "kênh chưa có ID store ⇒ không ghi").
- AD-3: Đổi issuer toàn realm + default cert ingress trên cụm kind **dùng chung** chỉ áp khi hai nhánh kia nhả kind
  (hỏi conversation chính trước). Code + unit test làm ngay; cổng kind của S1-E để BLOCKED-chờ tới lúc đó.

## HỢP ĐỒNG GHÉP TRONG STAGE 1 (cố định trước khi chạy song song)
`src/release_channel.rs` (S1-B tạo; S1-A khai `pub mod release_channel;` trong lib.rs và dùng):
```rust
pub const NAME: &str;                       // "local" | "ci" | "uat" | "prod"
pub const CORE_BASE_URL: &str;
pub const OIDC_ISSUER: &str;
pub const UPDATER_ENDPOINT: &str;           // https://<host>/cowork/updates/{{target}}-{{arch}}/latest.json
pub const UPDATER_PUBKEY: Option<&str>;     // None ⇔ AD-1
#[derive(Clone, Copy, Debug, PartialEq, Eq)] pub enum Browser { Chrome, Edge }   // as_str(): "chrome" | "edge"
#[derive(Clone, Copy, Debug, PartialEq, Eq)] pub enum IdSource { Store, Unpacked }
pub struct ExtensionId { pub id: &'static str, pub browser: Option<Browser> /* None = any */, pub source: IdSource }
pub const EXTENSION_IDS: &[ExtensionId];
pub const BROWSER_ORDER: &[Browser];
pub fn is_allowed_extension(id: &str) -> bool;
pub fn store_id(browser: Browser) -> Option<&'static str>;
#[cfg(cowork_sandbox)] pub const SANDBOX_HOSTS: &[&str];
#[cfg(cowork_sandbox)] pub const SANDBOX_INGRESS: &str;  // "ip:port", COWORK_SANDBOX_INGRESS lúc build, mặc định 127.0.0.1:8443
```
- S1-A khai trong `Cargo.toml`: `[build-dependencies] serde_json, sha2, base64` (cùng version với `[dependencies]`) và
  `[lints.rust] unexpected_cfgs = { level = "warn", check-cfg = ['cfg(cowork_sandbox)'] }`; build.rs của S1-B phát
  `cargo:rustc-cfg=cowork_sandbox` cho kênh `local`. Trong worktree riêng, mỗi agent được tạo stub/tạm phần của agent kia
  để compile — **không nộp** file ngoài file-list.
- `browser_detect.rs` (S1-A) trả `Option<release_channel::Browser>` (None = unknown); `ExtensionBridge::connected_browser()
  -> Option<Browser>`.
- `native.rs` pin origin: `release_channel::is_allowed_extension`; env `AGENTOS_COWORK_EXTENSION_ID` chỉ còn dưới `cowork_sandbox`.

## CONSTRAINTS (lặp lại trong mọi brief)
§0, §1.10, §2, §5, §6 (size/env/DRY), §9, §12, §13 của `.kiro/steering/rules.md`. Không commit trong stage (orchestrator
commit ở biên stage, `--author="KhoiPD <KhoiPD@fpt.com>"`, 3–5 dòng, không AI attribution, không `--no-verify`).
Không `git stash`; không chạm `ci`/`main`; không push. Không in/đọc `.env.ci`, `secret.yaml`, khoá; không thử endpoint
bằng credential; 401/403 ⇒ dừng + báo. Kind: chỉ khi giữ mutex `/private/tmp/claude-501/kind-lock`, luôn `--context
kind-agentos`, không chạm `*agentops*`. PG test: chỉ cổng 5434 `-n 0` (5433 CẤM). Windows: được build, cài/gỡ Cowork,
chạy lane, đọc registry; CA/hosts/proxy/policy = HUMAN qua B.

## STAGES (DAG)
### Stage 1: nền — 5 agent song song
| Agent | T | FILES TO WRITE | Nơi làm |
|---|---|---|---|
| S1-A | T-1, T-2 | src/{transport,transport_windows,browser_detect}.rs (mới), src/{bridge,native,lib}.rs, tests/native_bridge.rs, Cargo.toml, Cargo.lock | `tmp/wt-cw-s1a` |
| S1-B | T-3, T-4 | build.rs, src/release_channel.rs (mới), src/{http,auth,updater}.rs, tauri.conf.json, apps/cowork/release-channels/*.json, apps/cowork/src/session.ts, scripts/cowork-release.sh | `tmp/wt-cw-s1b` |
| S1-C | T-5 | apps/cowork-extension/{manifest.json, tests/extension-id.test.ts, scripts/package.mjs, package.json, README.md} | chính |
| S1-D | T-6 | docs/roadmap/decisions/0083-cowork-release-channel-and-windows-bridge.md, scripts/cowork/win-remote.sh | chính |
| S1-E | T-7 | infra/helm/bootstrap/install-all.sh, infra/k8s/local/keycloak-ingress.yaml, infra/helm/{agentos-api,agentos-worker,agentos-bff,agentos-mcp-gateway}/values-local.yaml, infra/keycloak/{provision-realm-settings,verify-pkce-login,seed-local-users,provision-rai-cowork,provision-idp-sim}.py, services/bff/src/oidc.ts, services/bff/test/{config,sso}.test.ts, apps/cowork/src-tauri/tests/golden2_host_e2e.rs, scripts/local-ca.sh, docs/devops-deployment/agentos-v3-environment.md | chính |
- Exit gate (Mac): spec §Verification Stage 1 (fmt, clippy -D warnings, cargo test; `COWORK_RELEASE_CHANNEL=uat|prod cargo check --release` fail có tên; ci build + grep host rỗng; extension typecheck/lint/vitest; grep `Unsupported("bridge_` rỗng; `cd services/bff && npm run check`).
- Exit gate (Windows): `cargo test` trong crate trên máy Windows (gồm test pipe T-2).
- Exit gate kind (S1-E): BLOCKED-chờ AD-3.
- Handoff: `docs/_handoff/cowork-windows-stage-1-done.md`.

### Stage 2 — đọc stage-1-done
| S2-A | T-8, T-9 | src/native_install.rs (mới), src/main.rs, src/lib.rs, build.rs, tests/native_install.rs (mới), windows/hooks.nsh (mới), tauri.windows.conf.json (mới), scripts/cowork/install-native-host.sh, apps/cowork-extension/native-messaging/vn.frt.raicowork.host.json |
| S2-B | T-10 | src/{downloads,supervisor,journal,recording,enforcer,keychain}.rs |
| S2-C | T-11 | src/proxy.rs (mới), src/proxy_windows.rs (mới), src/http.rs |
- Exit gate: như Stage 1 trên cả hai OS + `cargo test --test native_install` + `npx tauri build --bundles nsis --debug` trên Windows.

### Stage 3 — S3-A T-12: scripts/cowork/build-windows.ps1, scripts/cowork-release.sh, tauri.windows.conf.json (signCommand), docs/devops-deployment/cowork-release-pipeline.md
- Exit gate: spec §Verification Stage 3.

### Stage 4 — S4-A T-13: scripts/cowork/win-verify.{sh,ps1}; lane L0–L10 (ci + local); bước HUMAN/D-x ghi BLOCKED + bằng chứng.

### Stage 5 — T-14: senior review loop (model mạnh nhất) tới 0 P0–P1 → scan §9 → đồng bộ tracker/spec/TECHDEBT/README/guide → commit → push → MR vào `ci`.

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3 trong stage đó ·
ghi handoff · commit ở biên stage · stage kế.
## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu hẹp · hạ tầng chết ⇒ khởi động lại, không mock · việc lâu ⇒ nền ·
Context7 không có ⇒ `unverified`.
## FINAL EXIT
R/T 100 % ✅ (hoặc BLOCKED-D-x có bằng chứng) · lane Windows · review 0 P0–P1 · scan CLEAN · push · MR · `cowork-windows-done.md`.
