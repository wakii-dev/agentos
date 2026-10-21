# RAI Cowork — extension trình duyệt (MV3)

Phần điều khiển Chrome/Edge của RAI Cowork: **ghi** và **chạy lại** các bước đã dạy
**trong chính phiên đăng nhập của user** — không sao chép profile, không chạm cookie
store, không gửi cookie lên server.

Nền: [ADR-0059](../../docs/roadmap/decisions/0059-rai-cowork-client-shell-runtime-reuse.md) §4
(hai chế độ, một engine) · [ADR-0067](../../docs/roadmap/decisions/0067-polyglot-language-placement.md)
(TS là ngôn ngữ bắt buộc của tầng này) · `docs/design/v3-digital-workforce-sdd.html` §4.4, §4.8 ·
spec `docs/specs/v3-device-execution.html` (O-2, O-3, O-4).

## Có gì trong này

| File | Việc |
|---|---|
| `src/native.ts` | envelope native messaging (`v`, `id`, `type`) — 4 frame host gửi, 4 frame extension trả |
| `src/steps.ts` | **định dạng recorded-step** = `RECORDED_STEP_SCHEMA` của server (một định nghĩa, không bản thứ hai) |
| `src/cdp.ts` | mối nối CDP (`chrome.debugger`) — attach một tab một lần, evaluate, chờ event |
| `src/record.ts` | ghi thao tác: listener tiêm qua CDP, điều hướng, tải file; **không lưu giá trị ô nhạy cảm** |
| `src/replay.ts` | chạy lại: bỏ qua phần đăng nhập, click/nhập/chọn thật, phát hiện `login_required`, chờ tải xong |
| `src/downloads.ts` | nơi duy nhất dùng `chrome.downloads` — chỉ lấy **tên** file |
| `src/sw.ts` | service worker: nhận frame host → làm → trả đúng một `*.done` |

## Lệnh

```bash
cd apps/cowork-extension
npm install
npm run typecheck && npm run lint && npx vitest run && npm run build
# → dist/  (Chrome: chrome://extensions → Developer mode → Load unpacked → chọn dist/)
```

## Cài để chạy E2E trên máy thật (macOS)

1. **Build extension** → `npm run build` (ra `dist/`).
2. **Nạp unpacked**: `chrome://extensions` → bật *Developer mode* → *Load unpacked* →
   chọn `apps/cowork-extension/dist`. Copy **ID extension** vừa hiện.
3. **Cài native host manifest** (Chrome chỉ nói chuyện với host nó tự khởi chạy):

   ```bash
   EXT_ID=<id vừa copy>
   HOST_BIN="$PWD/../cowork/src-tauri/target/debug/cowork"   # hoặc /Applications/RAI Cowork.app/Contents/MacOS/cowork
   DEST="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
   mkdir -p "$DEST"
   sed -e "s#REPLACE_WITH_EXTENSION_ID#$EXT_ID#" \
       -e "s#/Applications/RAI Cowork.app/Contents/MacOS/cowork#$HOST_BIN#" \
       native-messaging/vn.frt.raicowork.host.json > "$DEST/vn.frt.raicowork.host.json"
   ```

   Edge: đổi `Google/Chrome` → `Microsoft Edge`. Linux: `~/.config/google-chrome/NativeMessagingHosts/`.
   Windows: file ở đâu cũng được + registry key
   `HKCU\Software\Google\Chrome\NativeMessagingHosts\vn.frt.raicowork.host` trỏ tới file.
4. **Ghim extension cho host** (tuỳ chọn, chặt hơn): chạy app với
   `AGENTOS_COWORK_EXTENSION_ID=$EXT_ID` — host từ chối mọi origin khác.
5. **Mở RAI Cowork**, đăng nhập, bấm **Liên kết máy này**, rồi thẻ **Máy này** →
   *Bắt đầu ghi*. Thẻ sẽ hiện “đã nối tiện ích trình duyệt” khi bridge thông.

> Chrome hiện thanh **“… đang gỡ lỗi trình duyệt này”** khi replay/record — **có chủ đích**:
> người dùng phải thấy khi có thứ đang điều khiển trình duyệt của mình.

## Quyền — tối thiểu, và vì sao

| Quyền | Vì sao cần |
|---|---|
| `debugger` | CDP cho cả ghi và chạy lại (`Runtime.addBinding`, `Input.dispatchMouseEvent`, `Page.navigate`). Cũng là cách tiêm listener **không cần** `scripting` |
| `downloads` | Biết file tải xong + tên file; **host** mới là nơi đọc byte |
| `nativeMessaging` | Kênh duy nhất ra ngoài: stdio tới host (`chrome.runtime.connectNative`) |

- **`host_permissions` rỗng, không có `optional_host_permissions`** (test khoá cả hai,
  TD-0430: không quyền host wildcard nào, kể cả optional — `src/` không gọi
  `chrome.permissions.request`). CDP không cần host permission; origin được cấp theo
  từng job từ allowlist của policy pack đã ký.
- Extension **không** `fetch`, **không** giữ token, **không** nhận presigned URL,
  **không** lưu nội dung trang (SDD §4.4 “Giới hạn & luật”).
- Giá trị ô **mật khẩu / OTP / captcha** không bao giờ vào recording (`value: null`,
  `sensitive: true`) — có test đỏ-khi-gỡ.

## Hợp đồng ở biên (cả hai phía, một chỗ)

| Biên | Nguồn sự thật | Khoá bằng |
|---|---|---|
| Envelope + 8 loại frame | `apps/cowork/src-tauri/src/native.rs` | `tests/native.test.ts` (đọc file Rust) + `src-tauri/tests/native_bridge.rs` (đọc file TS) |
| Recorded step | `services/runtime/skill_types/_schemas.py::RECORDED_STEP_SCHEMA` | `tests/steps.test.ts` + `native_bridge.rs` (đọc file Python) |
| Thân `*.done` host đọc | `apps/cowork/src-tauri/src/jobs.rs::read_extension_outcome` | `native_bridge.rs` |

Ánh xạ frame (prompt điều phối gọi khác, dây thật là thế này):
`progress` = `replay.event` · `result` = `replay.done`/`record.done` ·
`awaiting_login` = `*.done` với `status:"login_required"` · không có `ping` ở tầng này
(heartbeat là việc của kênh WSS giữa host và Edge Gateway).

## Giới hạn đã biết (cố ý, báo rõ chứ không đoán)

- `new_page` / `close_page` / `wait_manual` ⇒ `status:"failed"` kèm
  `reason:"unsupported_action:…"`. Không tự ứng biến click chỗ khác.
- Một job một lúc: job thứ hai nhận `reason:"busy"`.
- Service worker bị Chrome tắt giữa job ⇒ port đóng ⇒ host nhận “extension mất kết nối”
  và job degrade (có thể chạy lại), không treo.

## Phiên bản đã verify (2026-10-15, `npm view`)

`typescript` 5.9.3 · `vitest` 5.0.4 · `esbuild` 0.28.2 · `@types/chrome` 0.3.5 ·
`@types/node` 26.6.5 · `eslint` 10.12.0 · `@eslint/js` 10.0.1 · `typescript-eslint` 8.71.2.
Pin exact, lock trong `package-lock.json`. `typescript` hạ từ 7.0.2 về 5.9.3 (2026-10-20,
TD-0422) giống `services/bff`: `typescript-eslint@8` peer `typescript >=4.8.4 <6.1.0`, và gói
TS 7 không còn JS API mà parser cần — không có lint nếu giữ TS 7.
`minimum_chrome_version: 136` — Chrome 136+ chặn CDP trên profile mặc định, nên
thiết kế dựa trên phiên user + extension, không clone profile (ADR-0059 A7).
