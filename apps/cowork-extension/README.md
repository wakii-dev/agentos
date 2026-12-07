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
| `src/cdp.ts` | mối nối CDP (`chrome.debugger`) — attach một tab một lần, evaluate, chờ event. Job có `tab: "dedicated"` chạy trong **cửa sổ Chrome riêng** (`attachJobWindow`, `focused: false`, đóng khi job kết thúc); không có trường này ⇒ tab đang mở như trước |
| `src/record.ts` | ghi thao tác: listener tiêm qua CDP, điều hướng, tải file; **không lưu giá trị ô nhạy cảm** |
| `src/replay.ts` | chạy lại: bỏ qua phần đăng nhập, click/nhập/chọn thật, phát hiện `login_required`, chờ tải xong |
| `src/capture.ts` | bước `capture_page`: lưu HTML của trang thành file tải về (trần 12 MiB tính cả dòng đầu); dòng đầu `<!--cowork:captured-url <URL> -->` ghi địa chỉ cuối cùng sau chuyển hướng (`location.href`, `-` mở đầu `--` viết `%2D`; trang không phải http(s) thì không có dòng này — TD-1912) để server đọc bằng hồ sơ đọc trang (spec `cowork-sheet-row-enrich`); bản ghi chỉ gồm `navigate`/`wait`/`capture_page` không dừng vì phát hiện trang đăng nhập |
| `src/downloads.ts` | nơi duy nhất dùng `chrome.downloads` — chỉ lấy **tên** file |
| `src/sw.ts` | service worker: nhận frame host → làm → trả đúng một `*.done` |
| `src/popup-host.ts` | phía service worker của ô popup: trả lời `popup.status` / `popup.stop`, chỉ từ `popup.html` của chính tiện ích |
| `src/popup-status.ts` | ô popup trên thanh công cụ (#2658): đã nối app chưa (`host-port.ts` `isConnected`), việc đang chạy, bước n/tổng — thuần, có test; **Dừng** đi đúng đường của nút Cancel của Chrome (`onSessionLost(…, "canceled_by_user")`), không thêm quyền, không thêm loại frame |
| `src/popup.html` + `src/popup.ts` | trang popup: hỏi service worker mỗi giây, hiện bằng `textContent`, nút **Dừng** |
| `scripts/package.mjs` | đóng gói `dev.zip` (có `key`) + `store.zip` (bỏ `key`) — mục *ID cố định* |

## Lệnh

```bash
cd apps/cowork-extension
npm install
npm run typecheck && npm run lint && npx vitest run && npm run build
# → dist/  (Chrome: chrome://extensions → Developer mode → Load unpacked → chọn dist/)
# dist/build-id.txt = git short sha của nguồn (hoặc `npm run build -- --build-id <id>`); lane Windows kiểm nó = HEAD (TD-1161)
npm run package   # → build/package/{dev,store}.zip (build/ bị .gitignore toàn repo)
```

## ID cố định (R-3, spec `cowork-windows` §Design 4)

- `manifest.json` có `key` = public key RSA (DER, base64 một dòng) ⇒ mọi lần
  *Load unpacked*, trên mọi máy, ra **cùng một ID**: `ljgmklfooocbibfinifilbonbheiopkh`.
- Cách Chrome/Edge tính ID: SHA-256(DER của `key`) → lấy 32 ký tự hex đầu → đổi
  `0-f` thành `a-p`. Tự kiểm:
  `node -e 'const m=require("./manifest.json");console.log([...require("crypto").createHash("sha256").update(Buffer.from(m.key,"base64")).digest("hex").slice(0,32)].map(c=>String.fromCharCode(97+parseInt(c,16))).join(""))'`
- `tests/extension-id.test.ts` ghim ID này (đỏ khi gỡ/đổi `key`). Host ghim cùng ID
  trong `release_channel::EXTENSION_IDS` + `allowed_origins`; đối chiếu ID ↔ kênh ở
  `build.rs` của host (T-8).
- **Key hiện tại là khoá DEV** (AD-2). Private key không bao giờ vào repo (`*.pem` bị
  `.gitignore`). Khoá chính thức do B sinh, giữ ở Vault (D-3, đề xuất
  `kv/agentos/cowork/extension-key`). Khi khoá chính thức về — **một commit**: thay
  `key`, sửa `EXPECTED_ID` trong `tests/extension-id.test.ts`, sửa `extension_ids` của
  mọi kênh `apps/cowork/release-channels/*.json`. Đổi lệch một chỗ ⇒ test/build đỏ.
- **Key là public ⇒ ID là định danh, không phải xác thực.** Máy bật Developer mode
  nạp được bản unpacked cùng ID. Tầng chặn thật: host chỉ relay frame đã validate,
  không cấp token/URL cho tiện ích, job do server ký + policy pack kiểm (ADR-0083).

### Đóng gói cho store — `npm run package`

| File | `key` | Dùng cho |
|---|---|---|
| `build/package/dev.zip` | có | phát nội bộ / lane, cùng ID với Load unpacked |
| `build/package/store.zip` | **không** | lần upload Chrome Web Store / Edge Add-ons |

Hai điểm **unverified** (§Design 4): store có nhận `key` trong manifest không; và giữ
ID của mình ở lần upload đầu bằng cách đặt `key.pem` ở gốc zip. Chỉ pipeline mới đặt
`COWORK_EXTENSION_STORE_KEY_PEM_FILE=<file tạm lấy từ Vault>` ⇒ `store.zip` có thêm
`key.pem` (file 0600, upload xong xoá). Không đặt biến ⇒ `store.zip` không có khoá nào.
Nếu store không giữ ID: dùng ID store cấp, cập nhật `extension_ids` của kênh
(`browser:"chrome"|"edge"`, `source:"store"`); ID unpacked (dev) vẫn khác ID store.
Edge Add-ons tự cấp ID riêng (unverified là có điều khiển được hay không).

## Triển khai cho IT (Windows, R-11)

**Đường chính — force-install theo ID store** (GPO/Intune; người dùng không làm gì):

| Trình duyệt | Policy `ExtensionInstallForcelist` (một dòng) |
|---|---|
| Chrome | `<id_chrome>;https://clients2.google.com/service/update2/crx` |
| Edge | `<id_edge>;https://edge.microsoft.com/extensionwebstorebase/v1/crx` |

> ⚠️ `<id_chrome>` / `<id_edge>` **CHƯA CÓ** — chờ item store (unlisted) được duyệt.
> Lấy từ `extension_ids` (`source:"store"`) của kênh tương ứng khi đã có; đừng điền ID dev.

**Tắt Developer mode** (một phần mô hình đe doạ — key là public, xem *ID cố định*):
policy `ExtensionDeveloperModeSettings = 1` (Disallow; Chrome — đã kiểm tài liệu policy
Chrome Enterprise). Edge: cùng tên policy — unverified, kiểm trong tài liệu Edge trước
khi áp.

**Pilot (chưa có ID store) — cài từ app:** bản release Cowork nhúng `dist/` (`apps/cowork/src-tauri/build_extension.rs`; release thiếu dist ⇒ build fail). Tab **Máy này** → **Cài tiện ích** đặt tiện ích vào `~/RAI/Extension` (Windows `%USERPROFILE%\RAI\Extension`), mở `chrome://extensions`; người dùng bật Developer mode + Load unpacked thư mục đó. Mỗi lần mở app, thư mục được kiểm và chép lại nếu lệch (spec `cowork-extension-assist`).

**Dự phòng khi không có IT:** bộ cài Cowork (`--register-native-host`, T-8) ghi khoá
external-extension `HKCU\Software\Google\Chrome\Extensions\<id_chrome>` và
`HKCU\Software\Microsoft\Edge\Extensions\<id_edge>` với `update_url` = URL store ở bảng
trên ⇒ mở trình duyệt, người dùng bấm **"Bật"** một lần. Kênh chưa có ID store ⇒ không
ghi khoá. Nhánh HKCU unverified (tài liệu chỉ nêu HKLM); không đọc được thì bộ cài dùng
HKLM qua đường leo quyền. Gỡ Cowork ⇒ khoá bị xoá.

**Dev / lane:** *Load unpacked* `dist/` (Developer mode bật) — ID vẫn là ID cố định ở trên.

## Cài để chạy E2E trên máy thật (macOS)

1. **Build extension** → `npm run build` (ra `dist/`).
2. **Nạp unpacked**: `chrome://extensions` → bật *Developer mode* → *Load unpacked* →
   chọn `apps/cowork-extension/dist`. ID hiện ra phải là `ljgmklfooocbibfinifilbonbheiopkh`
   (ID cố định — khác ⇒ `dist/manifest.json` thiếu `key`, build lại).
3. **Đăng ký native host** (Chrome/Edge chỉ nói chuyện với host chúng tự khởi chạy). Chính binary ghi
   manifest (UTF-8 không BOM) cho cả Chrome lẫn Edge — không sửa tay template:

   ```bash
   ../cowork/src-tauri/target/debug/cowork --register-native-host   # hoặc scripts/cowork/install-native-host.sh
   ```

   macOS: `~/Library/Application Support/{Google/Chrome,Microsoft Edge}/NativeMessagingHosts/`.
   Windows: bộ cài NSIS tự gọi lệnh này (HKCU `…\Google\Chrome\…` + `…\Microsoft\Edge\NativeMessagingHosts\vn.frt.raicowork.host`);
   policy `NativeMessagingUserLevelHosts=0` ⇒ exit 3 `needs_machine_registration`, IT chạy lại
   `cowork.exe --register-native-host --machine` với quyền admin. `native-messaging/vn.frt.raicowork.host.json` chỉ là mẫu.
4. **Ghim extension cho host**: host đã ghim ID theo kênh (`release_channel::EXTENSION_IDS`);
   env `AGENTOS_COWORK_EXTENSION_ID` chỉ còn tác dụng ở bản build sandbox (`cowork_sandbox`).
5. **Mở RAI Cowork**, đăng nhập, bấm **Liên kết máy này**, rồi thẻ **Máy này** →
   *Bắt đầu ghi*. Thẻ sẽ hiện “đã nối tiện ích trình duyệt” khi bridge thông.

**Gỡ native host:** `cowork --unregister-native-host` xoá manifest host (macOS: khỏi
`~/Library/Application Support/{Google/Chrome,Microsoft Edge}/NativeMessagingHosts/`; Windows: bộ gỡ cài tự gọi).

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

- `screenshot` ⇒ `status:"failed"` kèm `reason:"unsupported_action:screenshot"` trước khi chạy
  bước nào. Không tự ứng biến click chỗ khác.
- **Việc chỉ người làm được** (mã OTP trang hỏi giữa luồng, ô nhạy cảm ghi không có giá trị,
  bước `wait_manual`): extension dừng, đưa tab lên trước, gửi `replay.event {state:"manual_input",
  job_id}` và chờ host gửi `replay.continue {job_id}` — tối đa 14 phút, rồi trả
  `status:"manual_input_required"`. Mã gõ thẳng vào trang, không đi qua extension. Ô nhạy cảm
  đã không còn trên trang (bước đăng nhập đã qua) thì bỏ qua, không chờ.
- **Tab con (popup)**: `new_page` chờ tab mà trang vừa mở (theo dõi từ lúc gắn phiên, vì tab sinh ra
  do cú click đứng trước bước), kiểm origin của nó nằm trong origin của các bước `navigate` /
  `new_page` đã ghi (`steps.ts::allowedPageOrigins`; host kiểm cùng URL đó với allowlist của
  pack trước khi job chạy). Origin lạ ⇒ `new_page_origin_denied`, không điều khiển. Bước mang
  `page_index` N chạy trên tab thứ N; `close_page` nhả tab đó.
- Ghi popup: tab con mở từ tab đang ghi (`openerTabId`) được gắn debugger, ghi `new_page` (kèm địa
  chỉ) rồi các bước kèm `page_index`, và `close_page` khi tab đóng.
- Một job một lúc **ở extension**: job thứ hai nhận `reason:"busy"`. Host không để việc đó xảy ra:
  nó xếp hàng job theo profile (`apps/cowork/src-tauri/src/job_queue.rs`) trước khi gọi extension.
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
