# v3-cowork-install-app · Agent `cowork-app` — HANDOFF (IN PROGRESS)

> Repo: `/Users/koi/Documents/workspaces/agentos` (origin verified → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git`) · **KHÔNG commit, KHÔNG push**
> Yêu cầu B 2026-10-17: cài RAI Cowork lên máy Mac này, update liên tục, icon RAI, login thật, giữ session, thử lại UC nghỉ phép E2E.
> Quyết định B (OQ-2 local): Keycloak mở cho browser tại `https://agentos.test:8443/auth` (cùng host, không host mới).
> Phạm vi của tôi: `apps/cowork/**` CHỈ. KHÔNG sửa `infra/**`, `scripts/**`.

## 0. SCOPE (cập nhật liên tục)

| ID | Deliverable | Trạng thái |
|---|---|---|
| **D-1** | Icon RAI (SVG nguồn + bộ icon sinh bằng `npx tauri icon`), productName/identifier | ⏳ |
| **D-2** | Bundle macOS `.app` + `.dmg`, build **release**, ad-hoc codesign `-` | ⏳ |
| **D-3** | Updater liên tục (tauri-plugin-updater v2, Ed25519 ngoài repo, feed `/cowork/updates/latest.json`, mở app + mỗi 15 phút) | ⏳ |
| **D-4** | Login thật PKCE S256 → `https://agentos.test:8443/auth/realms/agentos`, client `rai-cowork`; ẩn dev-login trong bản release | ⏳ |
| **D-5** | Giữ phiên: refresh/offline token trong keychain, access in-memory, tự refresh trước hạn, `invalid_grant` ⇒ về login rõ ràng | ⏳ |

## 1. SỰ THẬT ĐÃ KIỂM (lệnh thật, trước khi code)

| # | Sự thật | Lệnh / bằng chứng |
|---|---|---|
| F-1 | Repo đúng | `git remote get-url origin` → `…/aix-bo/agentos.git` |
| F-2 | Toolchain | `rustc 1.99.0`, `cargo 1.99.0`, `node v26.0.0`, `npm 11.12.1`, `tauri-cli 2.12.3`, `uname -m` = `arm64` |
| F-3 | **KHÔNG có** `rsvg-convert` / `magick` / `inkscape` | `which` → rỗng. ⇒ `npx tauri icon` nhận **SVG trực tiếp** (`--help`: "squared PNG or SVG file with transparency") nên không cần tool rasterize ngoài |
| F-4 | **KHÔNG sudo, `/etc/hosts` không ghi được** | `sudo -n true` → `a password is required`; `test -w /etc/hosts` → not writable; `grep -i agentos /etc/hosts` → không có entry |
| F-5 | Ingress kind serve **cert tự ký của ingress-nginx**: `O=Acme Co, CN=Kubernetes Ingress Controller Fake Certificate`, **`CA:FALSE`**, **SAN chỉ `DNS:ingress.local`**, hạn 1 năm, sinh lại mỗi lần controller restart | `openssl s_client -connect 127.0.0.1:8443 -servername agentos.test` + `openssl x509 -text` |
| F-6 | Mọi ingress rule **buộc Host = `agentos.test`** (không có catch-all); chưa có path `/auth`, chưa có `/cowork/updates` | `kubectl --context kind-agentos get ingress -A -o json` |
| F-7 | Cụm chạy: `agentos-api`, `agentos-bff`, `agentos-ui-v2`, `agentos-worker(+browser)`, `agentos-edge-gateway`, 2 mcp-mock | `kubectl --context kind-agentos get pods -n agentos` |
| F-8 | Chưa có `~/.tauri` ⇒ khoá updater sinh mới | `ls ~/.tauri` → No such file |

### Hệ quả của F-5 (quan trọng — đóng một lựa chọn trong brief)
Brief đề xuất "tốt hơn: tin CA của cert kind nếu lấy được". **Không lấy được, và nếu lấy cũng không dùng được:**
1. Cert là **leaf tự ký với `CA:FALSE`** ⇒ không có CA nào để tin.
2. SAN = `ingress.local`, **không có** `agentos.test` ⇒ dù ghim cert làm root anchor thì hostname verification vẫn fail.
3. Cert **sinh lại khi pod ingress restart** (`Not Before: Oct 16 16:36:10 2026`) ⇒ ghim SPKI sẽ vỡ sau mỗi restart.

## 2. FRESHNESS (verify thật 2026-10-17)

| Thành phần | Version chốt | Cách verify |
|---|---|---|
| `tauri-plugin-updater` | **2.14.0** | crates.io API `max_stable_version` = 2.14.0; `npm view @tauri-apps/plugin-updater version` = 2.14.0 |
| `tauri-plugin-process` | 2.4.0 | **KHÔNG dùng** — xem AD-4 |
| `tauri` / `tauri-build` | 2.12.4 / 2.7.3 | crates.io `max_stable_version` — khớp bản đang dùng |
| `@tauri-apps/cli` | 2.12.3 | `npm view` = 2.12.3 (đang dùng) |
| `reqwest` của plugin updater | `^0.13`, default-features off, feats `json,stream`; plugin default = `rustls-tls` + `system-proxy` + `zip` | crates.io `/dependencies` + `/features` ⇒ **cùng 0.13.x với crate này** nên `configure_client` nhận đúng `reqwest::ClientBuilder` của ta (cargo unify) |
| `UpdaterBuilder` API | `endpoints` · `pubkey` · `target` · `timeout` · `header(s)` · `proxy` · `version_comparator` · `on_before_exit` · **`configure_client(Fn(ClientBuilder)->ClientBuilder)`** · `build` | docs.rs `tauri-plugin-updater/2.14.0/.../struct.UpdaterBuilder.html` |
| Updater config | `bundle.createUpdaterArtifacts: true`; `plugins.updater.{pubkey,endpoints}`; static JSON `{version,notes,pub_date,platforms:{"<os>-<arch>":{signature,url}}}` | Context7 `/tauri-apps/tauri-docs` → `plugin/updater.mdx` |
| Ad-hoc sign | `"signingIdentity": "-"` là đường chính thức | Context7 `/tauri-apps/tauri-docs` → `distribute/Sign/macos.mdx` ("provide the pseudo-identity `-`") |
| `reqwest::ClientBuilder::resolve` | `pub fn resolve(self, domain:&str, addr: SocketAddr) -> ClientBuilder` — tồn tại 0.13.5 | docs.rs reqwest 0.13.5. ⚠️ `add_root_certificate` **đã deprecated** ở 0.13 (dùng `tls_certs_merge`) — không dùng |

## 3. AUTONOMOUS DECISIONS

*(điền khi code — xem §Design của spec)*

## 4. ĐANG LÀM

- [x] Đọc `apps/cowork/**`, handoff Golden 2 cowork, SDD ch.4 (CSP/keychain/updater), ADR-0059
- [x] Freshness + sự thật hạ tầng
- [ ] D-1 … D-5

## 5. KẾT QUẢ (cập nhật 2026-10-17 08:50 — orchestrator chốt)

| ID | Trạng thái | Bằng chứng (lệnh thật) |
|---|---|---|
| D-1 icon + tên | ✅ | `icons/source/rai.svg` → bộ icon; `productName "RAI Cowork"`, `identifier vn.frt.raicowork` |
| D-2 bundle release ad-hoc | ✅ | `cowork-release.sh` → `RAI Cowork.app` 16.7 MB + `.dmg` + `.app.tar.gz(.sig)`; `codesign -dv` → `Signature=adhoc`, `flags=adhoc,runtime`; cài ở `/Applications/RAI Cowork.app` (0.1.0) |
| D-3 updater liên tục | ✅ (check) · ⏳ (bấm cài — cần người) | Feed đã phát **0.1.0 → 0.1.1 → 0.1.2** qua MinIO. Chạy app 0.1.0 đã cài: `stage=idle current=0.1.0` khi feed=0.1.0; `stage=available available=0.1.1` sau khi phát 0.1.1; `available=0.1.2` sau 0.1.2. Cài + khởi động lại là nút trong app (B muốn được **hỏi** trước khi restart) |
| D-4 login PKCE thật | ✅ hạ tầng · ⏳ trên máy B | Client `rai-cowork` + issuer công khai chạy thật: `verify-pkce-login.py` ALL PASS (xem handoff `kc` §9). Trình duyệt hệ thống cần `127.0.0.1 agentos.test` trong `/etc/hosts` (cần `sudo`, agent không có) ⇒ thiếu thì app báo `add_hosts_entry` (fail-loud). TD-0469 |
| D-5 giữ phiên | ✅ | refresh trong keychain, access in-memory; `refresh_expires_in=28800` (8h idle) đo được qua `6-refresh`; `cargo test` 74+17 pass |

**Lỗi sản phẩm tìm được khi chạy lại lane E2E (§13.3):** hộp thư duyệt hiện **trùng phiếu** — `inbox.refresh()` xoá DOM trước `await`, hai refresh chồng nhau (lúc đăng nhập + nút "Làm mới") cùng append ⇒ Playwright `strict mode violation: inbox-accept-<id> resolved to 2 elements`. Sửa: đánh số lần đọc, chỉ lần mới nhất được vẽ, thay DOM một lần. `src/inbox.test.ts` (3 test) — **2/3 đỏ khi gỡ bản vá** (đã chạy). Bản vá có trong **0.1.2** trên feed.

**Gate:** `npm run typecheck` sạch · `vitest` **6 file / 68 pass** · `cargo fmt --check` sạch (đã `cargo fmt`) · `cargo clippy -D warnings` sạch · `cargo test` 74 + 17 pass · Playwright 6/6 (sau 90s nghỉ; flake khi chạy dồn = 503/504/429 + LLM ngoài ⇒ TD-0468) · `secret-scan` BLOCK=0 CLEAN. Khoá ký updater ở `~/.tauri/` (ngoài repo, `0600`).

**Version file đã bump** (do `cowork-release.sh`): `package.json`, `tauri.conf.json`, `Cargo.toml` = **0.1.2**.

## 6. E2E qua host Cowork (2026-10-17 10:30)

Máy đang **khoá màn hình** (`CGSSessionScreenIsLocked=Yes`) ⇒ không bấm được UI app native (System Events thấy 0 cửa sổ, `screencapture` lỗi); `/etc/hosts` không ghi được (không `sudo`). Thay vào đó:

- **`src-tauri/tests/golden2_host_e2e.rs`** (mới, `#[ignore]`, chạy `cargo test --test golden2_host_e2e -- --ignored --nocapture`): chạy **đúng code host Rust** mà một cú bấm đi qua — `OidcConfig` (issuer mặc định), `PkcePair`/`authorize_url`, `LoopbackRedirect` 127.0.0.1, `exchange_code` với Keycloak thật, `HostState::adopt/renew/bearer`, `CoreClient` (pin DNS + TLS sandbox) gọi `/api/chat`, `/api/approvals`, `/decide`, `/runs/{id}` qua ingress. Chỉ **giả lập con người trong trình duyệt** (đọc form Keycloak, post demo creds, chuyển redirect về loopback).
- Kết quả **2/2 lần ALL PASS**: login PKCE `finance.lead` → renew → b1–b4 (12 ngày + citation + chip) → b5–b7 (form `start_date=2026-10-20`, derived) → b8 (plan_hash → run) → login PKCE `finance.approver` → b12 (phiếu trong inbox, `manager.source=user_override`; **người xin decide ⇒ 403**) → b13 duyệt → b14–b15 run `succeeded` có `SSC-…`.
- `golden2-leave.sh --negative` (balance=0) PASS.
- App **0.1.2** cài vào `/Applications` (`codesign --verify --deep --strict` OK); chạy ⇒ `stage=idle current=0.1.2`.
- Chưa phủ: chuỗi hiển thị/click trong cửa sổ native (WebView cùng bundle đã phủ bằng Playwright 6/6) và bước trình duyệt hệ thống (cần dòng `/etc/hosts`, TD-0469).
