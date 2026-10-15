# RAI Cowork — extension trình duyệt (MV3)

Phần điều khiển Chrome/Edge của RAI Cowork: chạy lại bước đã dạy **trong chính
phiên đăng nhập của user**, không sao chép profile, không chạm cookie store.
**Đây là khung (T-35)** — chỉ có envelope native messaging + service worker nối
tới host. Replay/record/CDP/download/upload/banner là **T-9**.

Nền: [ADR-0059](../../docs/roadmap/decisions/0059-rai-cowork-client-shell-runtime-reuse.md) §4
(hai chế độ, một engine) · [ADR-0067](../../docs/roadmap/decisions/0067-polyglot-language-placement.md)
(TS là ngôn ngữ bắt buộc của tầng này) · `docs/design/v3-digital-workforce-sdd.html` §4.4, §4.8.

## Lệnh

```bash
cd apps/cowork-extension
npm install && npx tsc --noEmit && npx vitest run && npm run build
# → dist/  (Chrome: chrome://extensions → Developer mode → Load unpacked)
```

## Quyền — tối thiểu, và vì sao

| Quyền | Vì sao cần |
|---|---|
| `debugger` | CDP để replay (`Input.dispatchMouseEvent`, `Page.navigate`, `DOM.setFileInputFiles`). Chrome luôn hiện thanh "đang bị gỡ lỗi" — đó là **tính năng**, không phải thiếu sót |
| `downloads` | Biết file tải xong + **đường dẫn**; host mới là nơi đọc byte |
| `nativeMessaging` | Kênh duy nhất ra ngoài: stdio tới host (`chrome.runtime.connectNative`) |

- **`host_permissions` rỗng.** Origin được cấp **theo từng job** từ allowlist của
  policy pack đã ký; `optional_host_permissions` để xin lúc chạy. Không có
  `<all_urls>` (test khoá điều này).
- `storage`, `scripting`, `tabs` (SDD §4.4 có nêu) **chưa khai** — thêm cùng T-9
  khi thật sự có code dùng, kèm lý do.
- Extension **không** `fetch`, **không** giữ token dài hạn, **không** nhận
  presigned URL, **không** lưu nội dung trang (SDD §4.4 "Giới hạn & luật").

## Native messaging host

Tên host `vn.frt.raicowork.host` (khớp identifier Tauri `vn.frt.raicowork`;
Chrome chỉ cho chữ thường + `_` + `.`). Mẫu manifest:
`native-messaging/vn.frt.raicowork.host.json` — sửa `path` thành binary host đã
cài và `allowed_origins` thành id extension thật, rồi đặt vào:

| HĐH | Vị trí |
|---|---|
| macOS | `~/Library/Application Support/Google/Chrome/NativeMessagingHosts/vn.frt.raicowork.host.json` |
| Linux | `~/.config/google-chrome/NativeMessagingHosts/vn.frt.raicowork.host.json` |
| Windows | file ở đâu cũng được + registry key `HKCU\Software\Google\Chrome\NativeMessagingHosts\vn.frt.raicowork.host` trỏ tới file |

Edge dùng cùng khuôn, đổi `Google/Chrome` → `Microsoft/Edge`. Việc cài do
installer T-8 làm; file ở đây là **mẫu** để dev chạy tay.

## Hợp đồng ở biên

`src/native.ts` chỉ validate **envelope** (`v`, `id`, `type`) và truyền body
nguyên vẹn. Thân frame do `native-msg.schema.json` phía server sở hữu (T-7/T-12,
contract-first ADR-0067); khi schema có, type sinh từ nó và envelope viết tay ở
đây bị xoá — **không** chép tay shape job thành bản thứ hai.

Luật đã có test: **frame không hiểu được thì từ chối, không bỏ qua** —
`unknown_type` / `version_mismatch` / `bad_envelope` ném lỗi, vì một frame bị
drop im lặng sẽ để host chờ ack mãi.

## Phiên bản đã verify (2026-10-15, `npm view`)

`typescript` 7.0.2 · `vitest` 5.0.4 · `esbuild` 0.28.2 · `@types/chrome` 0.3.5 ·
`@types/node` 26.6.5. Pin exact, lock trong `package-lock.json`.
`minimum_chrome_version: 136` — Chrome 136+ chặn CDP trên profile mặc định, nên
thiết kế dựa trên phiên user + extension, không clone profile (ADR-0059 A7).
