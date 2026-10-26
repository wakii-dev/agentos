# RAI Cowork — host (Tauri 2)

Vỏ máy trạm của AgentOS: host Rust + WebView, chạy trên máy nhân viên.
**Trạng thái (2026-10-19): có tính năng, có test** — `cargo test --offline` →
**282 passed** (1 ignored: `golden2_host_e2e` cần cụm kind sống). 22 module gồm
`device`, `edge`, `enforcer`, `jobs`, `runtime`, `supervisor`, `native`, `bridge`,
`journal`, `policy`, `keychain`, `updater`. Còn: tray + màn liên kết máy trên UI
(T-8 🟡), và E2E chặng native-messaging với Chrome thật (kiểm tay).

Quyết định nền: [ADR-0059](../../docs/roadmap/decisions/0059-rai-cowork-client-shell-runtime-reuse.md)
(Tauri 2, không sidecar Python) · [ADR-0066](../../docs/roadmap/decisions/0066-device-link-edge-gateway-pairing-clean-room.md)
(pairing, WSS ra) · [ADR-0067](../../docs/roadmap/decisions/0067-polyglot-language-placement.md)
(Rust ở tầng này) · thiết kế chi tiết: `docs/design/v3-digital-workforce-sdd.html` ch.4.

## Lệnh

```bash
export PATH=$HOME/.cargo/bin:$PATH

cd src-tauri && cargo clippy --all-targets -- -D warnings && cargo test   # gate Rust
cd apps/cowork && npm install && npx tsc --noEmit                        # gate WebView
npm run dev                                                              # Vite :1420
npx tauri dev                                                            # host + WebView
```

`cargo test` không cần máy ảo/WebView: phần kiểm được giữ trong `src/lib.rs` và
`tests/ipc_surface.rs` (đọc chính file cấu hình đã ship).

## Dạy việc trên Cowork (luồng)

Phiên tạo từ Cowork đi: **Bắt đầu dạy** (`POST /teach/from-requirement`) →
`analyzed` → **Dựng đội** (`teach_propose` → `POST /teach/{id}/propose`, route duy
nhất ghi `team_proposal`/`skill_specs`/`current_graph`) → **Kích hoạt**
(`POST /teach/{id}/activate`, bắt buộc có nhân viên số chủ). Nút "Kích hoạt" bị
khoá tới khi bản nháp có bước (tránh 422 mù); lỗi 4xx/5xx từ core hiện lý do tiếng
Việt của server (trích từ `application/problem+json`, giữ tiền tố `status_{N}:`).
Spec: `docs/specs/cowork-teach-propose.html`.

## Cấu trúc

| Path | Việc |
|---|---|
| `src-tauri/tauri.conf.json` | CSP nghiêm, `withGlobalTauri=false`, 2 cửa sổ (`main`/`approval`), identifier `vn.frt.raicowork`, scheme `rai-cowork://` |
| `src-tauri/capabilities/{main,approval}.json` | Capability **theo từng cửa sổ** — không dùng chung |
| `src-tauri/build.rs` | `AppManifest::commands` = allowlist IPC **lúc build** |
| `src-tauri/src/ipc.rs` | Bề mặt IPC + danh sách command **bị cấm** |
| `src-tauri/tests/ipc_surface.rs` | Khoá các bất biến dưới đây bằng test |
| `index.html`, `src/{main,ipc}.ts` | WebView tối thiểu; `src/ipc.ts` là **cửa duy nhất** gọi host |

## Bất biến (có test, đỏ khi gỡ)

1. **Không có command duyệt trong IPC** — `approve_task`, `run_taught_action`
   không tồn tại. Duyệt là cửa sổ native của host (B-P0-5, SDD §4.7). WebView
   render markdown từ KB/sổ tay/A2A/MCP, nên một `<img onerror>` không được phép
   trở thành một lần tự duyệt.
2. **`withGlobalTauri = false`** — không có `window.__TAURI__` cho script trong trang.
3. **CSP không inline, không script từ xa**, `connect-src` chỉ `ipc:`. WebView
   không tự ra mạng; kênh WSS do host giữ (ADR-0066) nên token không phải vào WebView.
4. **Capability theo cửa sổ** — cửa sổ `approval` giữ **đúng ba lệnh quyết định**
   và không gì khác của app; cửa sổ `main` không giữ lệnh nào trong ba lệnh đó
   (`capabilities/approval.json`, `ipc::APPROVAL_WINDOW_COMMANDS`, host kiểm lại nhãn
   cửa sổ lúc chạy bằng `ipc::assert_decision_window`):
   - `approvals_decide_native` — duyệt một bước phê duyệt của quy trình;
   - `write_confirm_decide_native` — Xác nhận/Huỷ một lần gửi biểu mẫu đang dừng trên
     máy (spec mcp-enablement R-13);
   - `site_grant_decide_native` — cho phép Cowork **đọc** một trang (spec
     cowork-sheet-row-enrich, mức Q1). Chỉ trả lời câu hỏi chính host đã hỏi
     (`site_grant_review` từ cửa sổ `main` chỉ mở câu hỏi, không quyết); host tự gọi
     `POST /devices/site-grants`. Quyền đọc chỉ áp cho job có `effect = "read"`, không
     bao giờ mở rộng cho job ghi.
5. **IPC surface = một allowlist, hai nửa khớp nhau** — `build.rs` (sinh permission)
   và `ipc::IPC_COMMANDS` (đăng ký handler) phải trùng.

Hành vi runtime của B-P0-5 (fixture XSS không gọi được IPC) là cổng Playwright
`--project=cowork --grep csp` ở T-8; test ở đây khoá phần **cấu hình**.

## Phiên bản đã verify (2026-10-15)

| Thành phần | Pin | Nguồn |
|---|---|---|
| `tauri` | 2.12.4 | crates.io `max_stable_version` |
| `tauri-build` | 2.7.3 | crates.io `max_stable_version` |
| `tauri-plugin-deep-link` | 2.6.2 | crates.io `max_stable_version` |
| `@tauri-apps/cli` | 2.12.3 | `npm view` |
| `@tauri-apps/api` | 2.12.4 | `npm view` |
| `vite` | 8.3.4 | `npm view` |
| `typescript` | 7.0.2 | `npm view` (`dist-tags.latest`) |

`cargo search tauri` trả `3.0.0-alpha.5` — **không dùng**: ADR-0059 chốt Tauri 2,
nên pin theo `max_stable_version` của crates.io. Lock: `src-tauri/Cargo.lock`
(commit) + `package-lock.json`.

## Còn thiếu (đừng tưởng là xong)

- `crates/{edge,enforcer,grants,desktop,nativehost}/` — WSS client, policy
  enforcer, grant thư mục, UIA/AX, native-messaging host (T-9/T-11/T-22).
  Chưa tạo khung rỗng: crate không có người dùng là nợ, không phải tiến độ.
- `device_status` hiện trả lỗi `not_implemented:T-8` (fail-loud, không bịa
  `linked: false`); các command còn lại của SDD §4.3 chưa có.
- `build.frontendDist` đang trỏ `../dist` của WebView tối thiểu này. T-8 trỏ sang
  bản build `services/ui-v2` và xoá `index.html` + `src/` ở đây.
- `capabilities/mobile.json`, updater minisign, icon thật, ký số
  (Authenticode/Developer ID): T-8/T-43 + OQ-6. `src-tauri/icons/icon.png` hiện
  là ô màu 32×32 sinh bằng script — Tauri bắt buộc phải có một PNG để nhúng làm
  icon cửa sổ, không phải lựa chọn thiết kế.
