# kb-chat-mobile-embed — trang chat nhúng cho app di động

**Trạng thái:** bản nháp để đội AgentOS duyệt. Phần `ui-v2` đã code + test trên nhánh `feat/kb-chat-mobile-embed`;
phần app Flutter và relay chưa làm.

## 1. Mục tiêu

Đưa chatbot "Hỏi đáp quy định" (`/kb-chat`) vào hai app di động của Long Châu (mRSA và một app Long Châu thứ hai)
bằng WebView, dùng lại nguyên React của `ui-v2` (`useKbChat`, `ChatBubble`, `ChatComposer`…) thay vì viết lại bằng Dart.

Trang riêng cho di động: `/embed-kb-chat.html` (entry `src/embed/main.tsx`). Portal (`index.html`) không đổi hành vi.

## 2. Kiến trúc

```
App Flutter (WebView)  ──mở──►  https://<portal>/embed-kb-chat.html        (ui-v2, tĩnh)
        ▲   │ window.__kbChat.setToken(token, exp)            ▲
        │   └─────────────── KbChatHost.postMessage({...}) ───┘
Trang chat (JS)  ──Authorization: Bearer <token app>──►  Relay của app  ──►  AgentOS API (/kb/*)
```

- Trang chỉ được phục vụ từ ui-v2 (cùng nơi với portal). API KHÔNG đi qua BFF của portal: BFF dựa cookie + CSRF và
  không nhận bearer. Mọi lời gọi dữ liệu đi tới **relay** do backend của app sở hữu (AgentOS không ra mạng ngoài).
- Chế độ xác thực của FE nằm ở một chỗ: `src/lib/authTransport.ts`. Mặc định `cookie` (portal, không đổi). Trang nhúng cài
  `bearer`: `Authorization: Bearer`, `credentials: "omit"`, không CSRF, 401 ⇒ xin host token mới đúng một lần.

## 3. Hợp đồng host (app Flutter) ↔ trang

Header `Authorization` đặt lúc `loadRequest` chỉ đi cùng request HTML đầu tiên, KHÔNG đi cùng `fetch` của JavaScript, và
WebView không cho gắn header cho request con. Nên token được đưa vào bằng lời gọi hàm.

| Hướng | Thông điệp | Ý nghĩa |
|---|---|---|
| Trang → host (kênh JS tên `KbChatHost`, `postMessage(<JSON string>)`) | `{"type":"ready"}` | Trang đã sẵn sàng, xin token đầu tiên |
| | `{"type":"token_expired"}` | Token hết hạn hoặc bị server từ chối, xin token mới |
| | `{"type":"auth_failed"}` | Không còn token dùng được; host quyết định (đăng nhập lại / đóng) |
| | `{"type":"close"}` | Người dùng bấm Đóng |
| Host → trang | `window.__kbChat.setToken(token, expiresAtEpochSec?)` | Cấp / làm mới token |
| | `window.__kbChat.setLocale("vi" \| "en")` | Ngôn ngữ |

Quy tắc cho host:
- Chỉ gọi `setToken` khi URL hiện tại của WebView có origin đúng bằng origin trang nhúng đã cấu hình.
- Chặn điều hướng ra ngoài origin đó (`NavigationDelegate`); link ngoài mở bằng trình duyệt hệ thống.
- Escape chuỗi token khi ghép vào `runJavaScript` (hoặc `jsonEncode`), không nối chuỗi thô.
- Khi đăng xuất: xoá cache và dữ liệu WebView.
- Trang kiểm mọi giá trị nhận vào: token 8–16384 ký tự, chỉ `[A-Za-z0-9-._~+/]` và `=` cuối; `expiresAt` là số dương,
  token còn dưới 30 giây hoặc đã hết hạn bị từ chối. Host không trả lời trong 10 giây ⇒ trang báo lỗi có nút "Thử lại".

## 4. Cấu hình triển khai

| Biến | Chart Helm | Ý nghĩa |
|---|---|---|
| `AGENTOS_EMBED_API_BASE` | `endpoints.embedApiBase` | Gốc API của relay, ví dụ `https://relay.example/kb-chat-api`. Path `/kb/...` được nối sau. **Không có mặc định.** |

- Giá trị vào `window.__APP_CONFIG__.embedApiBase` (`/config.js`) và vào `connect-src` của CSP (chỉ khi là `https://host[:port]/…` đúng dạng).
- FE kiểm lại (`src/embed/embedApiBase.ts::resolveEmbedApiBase`): https (http chỉ loopback), không userinfo/query/hash, không protocol-relative, không backslash.
  - **Đã đặt nhưng sai** ⇒ trang báo "chưa cấu hình", không gửi gì đi, và KHÔNG lùi về mặc định.
  - **Không đặt** ⇒ dùng API cùng origin của portal: `apiBase` của `/config.js` nếu là đường dẫn tương đối, mặc định `/api`
    (route `/api` của edge tới core, nhận Bearer Keycloak như Cowork). Token không rời origin của trang. `apiBase` tuyệt đối
    (tách domain) không được dùng làm mặc định.
- **Vì sao có mặc định cùng origin:** job CI `deploy-eks` chạy `deploy-fast.sh` KHÔNG có `--helm` (CI không có file secret), nên mọi thay đổi
  chart/values không bao giờ tới cluster qua pipeline. Cấu hình có mặc định đi theo image thì chạy được sau một lần rollout image.
  Prod vẫn phải đặt `embedApiBase` tường minh trỏ tới relay.
- Địa chỉ KHÔNG bao giờ đọc từ URL/query của trang, vì token được gửi tới đúng địa chỉ này.

## 5. Hợp đồng relay (đội backend app)

Relay phơi bày `<embedApiBase>/kb/...` ánh xạ 1-1 sang `/kb/...` của AgentOS, chỉ các path sau (allowlist):

| Method | Path | Ghi chú |
|---|---|---|
| POST | `/kb/chat` | SSE (`text/event-stream`): chuyển tiếp từng khung, **không đệm, không nén**, timeout đọc dài |
| GET | `/kb/conversations`, `/kb/conversations/{id}` | cursor |
| POST | `/kb/messages/{id}/feedback` | |
| GET | `/kb/scopes/mine` | |
| GET | `/kb/chat-switch/notice` | |

Relay phải: kiểm token của app (chữ ký, `iss`, `aud`, `exp`), lấy danh tính người dùng từ token (không từ body), xử lý sang
danh tính AgentOS, chuyển tiếp nguyên `429` + `Retry-After`, **không log** nội dung hội thoại hay token. Nếu trang và relay khác
origin thì relay phải cho CORS với header `Authorization` (preflight `OPTIONS`).

## 6. Phạm vi lần đầu

Chỉ hỏi đáp. Thẻ của Cổng ý định (xác nhận chạy, form, phê duyệt) gọi endpoint ngoài `/kb/*` mà relay không mở ⇒ trang không
truyền callback cho thẻ và hiện một dòng "dùng cổng web". Nguồn trích dẫn không mở được (`citationsOpenable={false}`): link S3 ký sẵn
nằm ngoài tầm WebView.

## 7. Bảo mật — cần đội AgentOS duyệt

- **Ngoại lệ ADR-0068.** ADR-0068 đưa token ra khỏi trình duyệt (lỗ B-P0-5: XSS đọc được token). Trang nhúng giữ token của app trong
  **biến bộ nhớ** của module `hostBridge.ts` — không `localStorage`/`sessionStorage`/cookie/URL/log. Rủi ro còn lại: XSS trong trang nhúng.
- **Bề mặt XSS nhỏ:** bong bóng chat hiển thị bằng text React + `Linkify` (chỉ `http(s)`, `rel="noopener noreferrer"`); không
  `dangerouslySetInnerHTML` trong `components/kb` (đã kiểm bằng grep).
- **CSP bằng header nginx** (`/embed-kb-chat.html`): `default-src 'self'; script-src 'self'; connect-src 'self' <origin relay>; object-src 'none';
  base-uri 'none'; form-action 'none'; frame-ancestors 'none'`, kèm `Cache-Control: no-store`, `Referrer-Policy: no-referrer`.
- **Thời hạn token:** token của app (Inside) sống khoảng 13,6 giờ, không do AgentOS kiểm soát; relay vẫn phải kiểm `exp`.
- **Bridge:** host chỉ trả token đúng origin; trang bỏ qua mọi giá trị sai định dạng.

## 8. Kiểm thử

`npm run check:fe` + `npx vitest run src/lib/authTransport.test.ts src/lib/http.bearer.test.ts src/embed`:
transport (cookie không đổi, bearer, 401 thử lại một lần, token trùng không lặp), `call`/`streamSse` ở chế độ bearer,
`safeEmbedApiBase`, `hostBridge` (xác thực đầu vào, gom lượt xin, hết giờ, không có kênh), `EmbedApp` (các trạng thái), `EmbedKbChatPage`.

Chưa kiểm: chạy thật trong WebView iOS (WKWebView) và Android (SSE bằng `fetch` stream), CSP bằng nginx thật, relay thật.

### Chạy thử cục bộ (chưa kiểm với API thật)

```
cd services/ui-v2
# /api đã được vite proxy sang API (port-forward svc/agentos-api 8080:8000, bỏ tiền tố /api)
$env:VITE_EMBED_API_BASE = "/api"
$env:VITE_EMBED_DEV_TOKEN = "<một access token hợp lệ cho API đó>"   # CHỈ dùng khi `vite dev`, không vào bản build
npm run dev   # mở http://localhost:5273/embed-kb-chat.html
```

`VITE_EMBED_DEV_TOKEN` chỉ được đọc khi `import.meta.env.DEV`; bản `vite build` bỏ đoạn đó.
