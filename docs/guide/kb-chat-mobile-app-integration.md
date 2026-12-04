# Tích hợp chat "Hỏi đáp quy định" vào app di động

Dành cho đội mobile (mRSA, app Long Châu thứ hai) và đội backend của app.
Spec thiết kế: [`docs/specs/kb-chat-mobile-embed.md`](../specs/kb-chat-mobile-embed.md).

## 0. Tình trạng

| Phần | Trạng thái |
|---|---|
| Trang chat cho WebView (`/embed-kb-chat.html`), cầu nối token, đổi token SSO sang Keycloak (`/embed/session`), CSP | Đã có trên nhánh `ci` |
| Hỏi đáp + thẻ thao tác như web (xác nhận chạy, form, phê duyệt, trạng thái và kết quả lượt chạy, nguồn trích dẫn) | **Đã code**, chưa vào `ci` (nhánh `feat/kb-chat-mobile-embed-cards`) |
| Lớp mở link qua app (`open_url`, `open_portal`) | Đã code và có test; **app host phải xử lý** hai thông điệp mới (mục 5) |
| Kiểm thử đơn vị trang nhúng (vitest) | 79 ca đạt |
| Kiểm thử trên WKWebView (iOS) và Android WebView thật, kể cả upload file | **Chưa** |
| Widget Flutter ở mục 4 | **Minh hoạ, chưa biên dịch** |
| Đổi token SSO (Inside) lấy token Keycloak để API chấp nhận | Do AgentOS làm (`POST /embed/session`, spec §5). App chỉ đưa token SSO vào trang, xem mục 9 |

Phần mobile chỉ phụ thuộc vào hợp đồng ở mục 5 và 6.

## 1. Chức năng

Màn hình chat hỏi đáp quy định công ty, chạy trong WebView, dùng lại giao diện của portal AgentOS:
trả lời theo luồng (SSE), lịch sử hội thoại riêng của từng người, chọn phạm vi áp dụng, 👍/👎 cho câu trả lời,
mở nguồn trích dẫn.

**Thẻ thao tác như web.** Khi người dùng yêu cầu một việc (ví dụ "Tạo đơn nghỉ phép"), Tím trả thẻ của Cổng ý định
và trang vẽ đủ các loại thẻ như portal: hỏi lại việc cần làm, form điền thiếu thông tin, xác nhận chạy,
phiếu phê duyệt, trạng thái và bảng kết quả lượt chạy. Người dùng thao tác ngay trong chat.

Quyền thực hiện do máy chủ quyết định theo vai trò của tài khoản, giống hệt web. App không cấp thêm hay bớt quyền nào.
Người chưa có quyền chạy một quy trình sẽ nhận lỗi từ máy chủ như trên web.

Những thứ trang không tự mở được trong WebView (xem nguồn trích dẫn, tải file mẫu, tải file kết quả, trang chi tiết
lượt chạy) được chuyển cho app qua hai thông điệp `open_url` và `open_portal` (mục 5).

## 2. Kiến trúc

```
┌────────────── App Flutter ──────────────┐
│  WebView ──tải──► https://<AgentOS UI>/embed-kb-chat.html
│     ▲ │
│     │ └─ KbChatHost.postMessage({type})   (trang → app)
│     └─── window.__kbChat.setToken(...)     (app → trang)
└──────────────────────────────────────────┘
        trang chat (JS) ── POST /api/embed/session {subject_token: <token SSO>} ──► AgentOS ──► Keycloak
                        ◄── token Keycloak (ngắn hạn, chỉ giữ trong bộ nhớ trang)
        trang chat (JS) ── Authorization: Bearer <token Keycloak> ──► API (/api, cùng origin với trang)
```

- Trang HTML/JS là tĩnh, do AgentOS UI phục vụ. App chỉ mở URL và trả lời các thông điệp ở mục 5.
- **App đưa token SSO (Inside) mà nó đã có vào trang.** Trang tự đổi token đó lấy token Keycloak qua AgentOS rồi dùng
  token Keycloak để gọi API. App không gọi Keycloak và không cần dựng backend trung gian.
- **Token không đi theo URL hay header lúc mở trang.** Header đặt lúc `loadRequest` chỉ gắn vào request HTML đầu tiên,
  không gắn vào các `fetch` của JS. Vì vậy app đưa token vào bằng lời gọi hàm `setToken`.
- Mọi lời gọi của trang đi tới `/api` cùng origin với trang, không tới địa chỉ nào khác.

## 3. Thông tin cần có

| Mục | Giá trị |
|---|---|
| URL trang, CI | `https://ci-agentos.frt.vn/embed-kb-chat.html` |
| URL trang, UAT / PROD | Chưa có. Đội AgentOS và DevOps cấp khi triển khai |
| Origin của trang | Phần `scheme://host[:port]` của URL trên. App dùng để lọc điều hướng và kiểm trước khi gọi `setToken` |
| API mà trang gọi | `/api` cùng origin với trang. App không cấu hình gì |
| Ứng dụng được phép | `client_id` của app trong token SSO phải nằm trong allowlist của AgentOS (mục 9). App mới phải đăng ký trước |
| Gói Flutter | `webview_flutter` 4.x (minh hoạ ở mục 4) |

## 4. Cách tích hợp trong Flutter (minh hoạ)

Mã dưới đây chưa được biên dịch. Hãy coi là bản phác thảo và kiểm trên máy thật.

Quy ước: app có một hàm trả token cho trang, `ChatTokenProvider`. Hàm này trả **token SSO (Inside) hiện hành của người dùng**,
lấy từ nơi app đang giữ nó (mục 9).

```dart
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';

class ChatToken {
  const ChatToken(this.value, {this.expiresAtEpochSec});
  final String value;
  final int? expiresAtEpochSec; // nên truyền nếu biết; xem quy tắc 3 ở mục 5
}

/// forceRefresh = true khi trang báo token_expired: PHẢI trả token mới, không trả lại token cũ.
typedef ChatTokenProvider = Future<ChatToken?> Function({required bool forceRefresh});

class KbChatScreen extends StatefulWidget {
  const KbChatScreen({
    super.key,
    required this.pageUrl,
    required this.tokenProvider,
    this.locale = 'vi',
    this.onAuthFailed,
    this.onOpenPortal,
  });

  final Uri pageUrl;                 // https://.../embed-kb-chat.html
  final ChatTokenProvider tokenProvider;
  final String locale;               // 'vi' | 'en'
  final VoidCallback? onAuthFailed;  // app quyết định: đăng nhập lại hoặc đóng
  /// Trang muốn mở một đường dẫn trong Portal (ví dụ `/runs/<id>`). App quyết định: mở màn hình
  /// riêng, mở cổng web tại đường dẫn đó, hoặc bỏ qua.
  final void Function(String path)? onOpenPortal;

  @override
  State<KbChatScreen> createState() => _KbChatScreenState();
}

class _KbChatScreenState extends State<KbChatScreen> {
  late final WebViewController _controller;
  late final String _origin = widget.pageUrl.origin;

  @override
  void initState() {
    super.initState();
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..addJavaScriptChannel('KbChatHost', onMessageReceived: _onMessage)
      ..setNavigationDelegate(NavigationDelegate(
        onNavigationRequest: (request) {
          // Chỉ ở lại trong origin của trang chat. Link ngoài: mở bằng trình duyệt hệ thống
          // (url_launcher) nếu app cần, không mở trong WebView này.
          return _sameOrigin(request.url)
              ? NavigationDecision.navigate
              : NavigationDecision.prevent;
        },
      ))
      ..loadRequest(widget.pageUrl);
  }

  Future<void> _onMessage(JavaScriptMessage m) async {
    // Kênh JS tồn tại với mọi trang nạp vào WebView. Chỉ tin thông điệp khi trang hiện tại đúng origin.
    if (!await _onTrustedPage()) return;
    final Map<String, dynamic> msg;
    try {
      msg = jsonDecode(m.message) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    switch (msg['type']) {
      case 'ready':
        await _sendLocale();
        await _sendToken(forceRefresh: false);
      case 'token_expired':
        await _sendToken(forceRefresh: true);
      case 'auth_failed':
        widget.onAuthFailed?.call();
      case 'close':
        if (mounted) Navigator.of(context).maybePop();
      case 'open_url':
        await _openExternal(msg['url']);
      case 'open_portal':
        final path = msg['path'];
        if (path is String && _portalPath.hasMatch(path)) widget.onOpenPortal?.call(path);
    }
  }

  /// Đường dẫn Portal hợp lệ: `/seg/seg...`, mỗi đoạn chữ-số-gạch, không query, không `..`.
  static final RegExp _portalPath =
      RegExp(r'^(/[A-Za-z0-9_-]{1,128}(\.[A-Za-z0-9_-]{1,128})*){1,8}$');

  /// Mở một link https bằng trình duyệt hệ thống (gói `url_launcher`). Trang đã lọc, nhưng app KHÔNG tin
  /// mà kiểm lại: chỉ https, không userinfo.
  Future<void> _openExternal(Object? raw) async {
    if (raw is! String || raw.length > 4096) return;
    final uri = Uri.tryParse(raw);
    if (uri == null || uri.scheme != 'https' || uri.host.isEmpty || uri.userInfo.isNotEmpty) return;
    await launchUrl(uri, mode: LaunchMode.externalApplication);
  }

  /// `Uri.origin` ném lỗi với URL không phải http(s) (ví dụ `about:blank`), nên bọc lại.
  bool _sameOrigin(String url) {
    try {
      return Uri.parse(url).origin == _origin;
    } catch (_) {
      return false;
    }
  }

  Future<bool> _onTrustedPage() async {
    final current = await _controller.currentUrl();
    return current != null && _sameOrigin(current);
  }

  Future<void> _sendToken({required bool forceRefresh}) async {
    final token = await widget.tokenProvider(forceRefresh: forceRefresh);
    if (token == null || !await _onTrustedPage()) return; // không có token: im lặng, trang sẽ báo lỗi sau 10 giây
    final exp = token.expiresAtEpochSec?.toString() ?? 'null';
    // jsonEncode tạo literal chuỗi JS đã escape; không nối chuỗi thô.
    await _controller.runJavaScript(
      'window.__kbChat && window.__kbChat.setToken(${jsonEncode(token.value)}, $exp)',
    );
  }

  Future<void> _sendLocale() => _controller.runJavaScript(
        'window.__kbChat && window.__kbChat.setLocale(${jsonEncode(widget.locale)})',
      );

  @override
  Widget build(BuildContext context) => Scaffold(
        // Trang tự có thanh tiêu đề (lịch sử, câu hỏi mới, đóng) nên không thêm AppBar.
        body: SafeArea(child: WebViewWidget(controller: _controller)),
      );
}
```

Khi đăng xuất khỏi app, xoá dữ liệu WebView:

```dart
await controller.clearCache();
await controller.clearLocalStorage();
await WebViewCookieManager().clearCookies();
```

## 5. Hợp đồng thông điệp

**Trang → app.** Kênh JS tên `KbChatHost`, mỗi thông điệp là một chuỗi JSON `{"type": ...}`.

| `type` | Khi nào | App làm gì |
|---|---|---|
| `ready` | Trang đã sẵn sàng. Cũng gửi lại khi người dùng bấm "Thử lại" | Gọi `setLocale`, rồi `setToken` |
| `token_expired` | Trang cần gửi request nhưng token đã hết hạn hoặc còn dưới 30 giây, hoặc API vừa trả 401 | Lấy token **mới** và gọi `setToken` trong 10 giây |
| `auth_failed` | Trang không còn token dùng được | Đăng nhập lại hoặc đóng màn hình. Trang hiện nút "Thử lại" |
| `close` | Người dùng bấm nút Đóng trên trang | Đóng màn hình |
| `open_url` + `url` | Người dùng mở nguồn trích dẫn, tải file mẫu hoặc file kết quả, hoặc bấm link `https` trong câu trả lời | Mở `url` bằng trình duyệt hệ thống. **Chỉ chấp nhận `https`** |
| `open_portal` + `path` | Người dùng bấm "Mở lượt chạy" hoặc link trong Portal (ví dụ `/runs/run_42`) | Tuỳ app: mở màn hình riêng, mở cổng web tại đường dẫn đó, hoặc bỏ qua. Trang đã chặn WebView tự điều hướng |

Ví dụ: `{"type":"open_url","url":"https://files.example.com/a.pdf?sig=..."}` và `{"type":"open_portal","path":"/runs/run_42"}`.

App phiên bản cũ chưa xử lý hai thông điệp này sẽ bỏ qua chúng: bấm nguồn trích dẫn hay tải file sẽ không có phản hồi.
Vì vậy hãy phát hành phần xử lý `open_url` cùng lúc với trang chat bản đầy đủ.

**App → trang.** Gọi bằng `runJavaScript`.

| Lời gọi | Ý nghĩa |
|---|---|
| `window.__kbChat.setToken(token, expiresAtEpochSec?)` | Cấp hoặc làm mới token. `expiresAtEpochSec` là số giây epoch, bỏ trống nếu không biết |
| `window.__kbChat.setLocale("vi" \| "en")` | Ngôn ngữ giao diện. Giá trị khác bị bỏ qua |

**Quy tắc.**

1. Gọi `setToken` chỉ sau khi nhận `ready`. Trước đó `window.__kbChat` có thể chưa tồn tại (mã mẫu dùng `window.__kbChat &&`).
2. Chỉ gọi khi URL hiện tại của WebView có origin đúng bằng origin của trang chat.
3. Trang **bỏ qua im lặng** token sai định dạng: dưới 8 hoặc trên 16384 ký tự, hoặc có ký tự ngoài `A-Z a-z 0-9 - . _ ~ + /` và `=` cuối.
   Nếu truyền `expiresAtEpochSec`, token còn dưới 30 giây hoặc đã hết hạn cũng bị bỏ qua. Vì vậy hãy làm mới token **trước khi** đưa vào, và
   truyền hạn đúng (lấy từ claim `exp` hoặc từ phản hồi lúc cấp token).
4. Token mà app đưa vào là **token SSO**. Trang tự đổi lại token Keycloak (sống 5 phút trên CI) bằng token SSO đang giữ, nên không hỏi app mỗi 5 phút.
   Trang chỉ gửi `token_expired` khi token SSO sắp hết hạn, đã hết hạn, hoặc AgentOS từ chối nó (`invalid_sso_token`). Khi đó phải trả token SSO **khác** token cũ.
   Nếu app trả đúng token vừa bị từ chối, trang báo `auth_failed` ngay và không thử lại.
5. Không trả lời trong 10 giây thì trang coi như không có phiên và hiện lỗi "Không nhận được phiên đăng nhập" kèm "Thử lại".
6. Sau khi trang báo `auth_failed`, trang không hỏi `token_expired` nữa cho tới khi người dùng bấm "Thử lại" (gửi `ready` mới).
7. Không ghi token vào log, analytics, crash report hay URL.

## 6. Luồng

```
App           WebView/Trang                    API
 │ loadRequest ─►│
 │               │ (dựng trang, cài window.__kbChat)
 │◄── ready ─────│
 │── setLocale ─►│
 │── setToken ──►│   (token SSO của người dùng)
 │               │ POST /api/embed/session {subject_token} ─────────►  (AgentOS đổi với Keycloak)
 │               │◄────────── 200 {access_token (Keycloak), expires_in}
 │               │ GET /kb/scopes/mine, /kb/conversations ... Bearer ──►
 │               │◄──────────────────────────────────────────── 200
 │               │ POST /kb/chat (SSE) ─────────────────────────────►
 │               │◄──────────── delta ... delta, done
 │               │ ... token Keycloak hết hạn (5 phút) ...
 │               │ POST /api/embed/session (cùng token SSO) ────────►
 │               │◄────────────────────────────────── 200 token mới   (app không bị hỏi)
 │               │ ... token SSO bị AgentOS từ chối (401 invalid_sso_token) ...
 │◄ token_expired│
 │── setToken ──►│   (token SSO mới, khác token cũ)
 │               │ đổi lại đúng một lần, rồi gửi lại request ───────►
```

Token Keycloak sống ngắn nên trang đổi lại bằng token SSO đang giữ mà không hỏi app. Trang chỉ hỏi app (`token_expired`) khi token SSO
sắp hết hạn, đã hết hạn hoặc bị từ chối, và đổi lại đúng một lần bằng token mới. Nếu vẫn bị từ chối, hoặc app không cấp được token mới,
trang báo `auth_failed`.

## 7. Giao diện và thiết bị

Chưa kiểm trên máy thật. Những điểm cần thử:

- **Toàn màn hình.** Trang dùng `100dvh` và chừa vùng an toàn phía dưới. Đừng bọc trong `AppBar` thừa.
- **Bàn phím.** Ô nhập ở cuối trang. Kiểm `resizeToAvoidBottomInset` và việc ô nhập không bị bàn phím che, trên cả iOS và Android.
- **Nút Back của Android.** Nút Back mặc định đóng màn hình. Nếu muốn Back đóng lớp "Lịch sử hội thoại" trước, app cần xử lý thêm (trang chưa có thông điệp riêng cho việc này).
- **SSE.** Câu trả lời trả về theo luồng bằng `fetch`. Kiểm trên Android WebView và WKWebView xem chữ hiện dần hay hiện một lần cuối. Nếu hiện một lần cuối, báo đội AgentOS.
- **Mạng yếu hoặc ngắt giữa chừng.** Bật chế độ máy bay giữa lúc đang trả lời và kiểm trang có hiện lỗi rõ ràng, gửi lại được.
- **Xoay màn hình, chạy nền.** Khi app quay lại từ nền với token hết hạn, trang sẽ gửi `token_expired` ở request kế tiếp.
- **Form trên màn hình nhỏ.** Trang nhúng dùng bố cục riêng cho cảm ứng, web không đổi: ô nhập cao tối thiểu 44px và chữ 16px
  (dưới 16px thì iOS tự phóng to khi chạm vào ô), nút "Tiếp tục" rộng hết hàng, khung hỏi gọn còn hai hàng (chọn phạm vi, ô hỏi một dòng tự giãn
  kèm nút gửi bằng biểu tượng). Ô ngày dùng `<input type="date">` của hệ điều hành (bánh xe trên iOS, lịch trên Android) thay cho lịch tự vẽ.
  Ô "Loại phép" là `<select>` gốc nên hệ điều hành mở bộ chọn của chính nó. Đo trên Chromium giả lập iPhone 390×844: vùng hội thoại tăng từ 469px lên 615px;
  chưa thử trên WKWebView và Android WebView thật.
- **Upload file trong form.** Một số form của Cổng ý định có ô chọn file (`<input type="file">`). iOS WKWebView tự mở bộ chọn file.
  Android WebView thì **không**, trừ khi app xử lý: với `webview_flutter_android` đặt `AndroidWebViewController.setOnShowFileSelector`
  (trả về danh sách URI do `file_picker` hoặc `image_picker` chọn) và khai báo quyền đọc ảnh/file cần thiết. Nếu thiếu, bấm "Chọn file" không có phản ứng.
- **Tải file mẫu, tải file kết quả, mở nguồn trích dẫn.** Trang không tải trong WebView mà gửi `open_url` (mục 5). App mở bằng trình duyệt hệ thống
  (`url_launcher`, `LaunchMode.externalApplication`). Link tải là URL ký sẵn có hạn ngắn, nên mở ngay khi nhận, đừng lưu lại.
- **Xem trước file ngay trong trang.** Hộp thoại xem trước một số loại file đọc trực tiếp từ kho lưu trữ, không đi qua API, và bị CSP của
  trang nhúng chặn (CSP chỉ cho `connect-src 'self'`). Hiện chưa mở rộng; người dùng vẫn tải được file qua `open_url`.
- **Thẻ trong hội thoại cũ.** Khi mở lại một hội thoại đã lưu, thẻ được dựng lại từ dữ liệu đã lưu bằng cùng hàm với web.
  Thẻ bị khoá trong lúc Tím đang trả lời (giống web).

## 8. Bảo mật cho phía app

- Chỉ nạp URL của trang chat đã cấu hình. Không lấy URL từ deep link, push hay dữ liệu từ server.
- Chặn điều hướng ra ngoài origin (mục 4). Không bật `JavaScriptMode.unrestricted` cho WebView khác trong cùng màn hình.
- Không đăng ký thêm kênh JS có quyền gì ngoài `KbChatHost`.
- Không gắn token vào URL, không lưu token trong `SharedPreferences` hay log. Lấy token qua `ChatTokenProvider` mỗi lần cần.
- Đăng xuất thì xoá dữ liệu WebView (mục 4).
- **Kiểm lại `open_url` và `open_portal` ở phía app, không tin trang.** `open_url`: chỉ mở khi `Uri.parse` ra scheme `https`, có host, không có userinfo.
  `open_portal`: chỉ nhận đường dẫn bắt đầu bằng một dấu `/` (không phải `//`), không chứa ký tự điều khiển hoặc khoảng trắng.
  Không ghép `path` thẳng vào URL tuỳ ý; nếu mở cổng web thì ghép với origin cổng đã cấu hình sẵn trong app.
- Trên Android release, không bật `setWebContentsDebuggingEnabled`. Trên iOS release, không bật `isInspectable`.
- Token SSO (Inside) chứa thông tin cá nhân (email, số điện thoại) và sống khoảng 13,9 giờ. Chỉ đưa nó vào trang đúng origin (quy tắc 2 ở mục 5),
  không ghi log, không gửi đi nơi nào khác. Trang chỉ giữ nó trong bộ nhớ và chuyển cho AgentOS để đổi lấy token Keycloak sống ngắn (5 phút trên CI).

## 9. Token và quyền truy cập

**Cách hoạt động.** API AgentOS chỉ chấp nhận token Keycloak. App không phải đổi token. App đưa **token SSO (Inside)** mà nó đang giữ vào trang
(`setToken`). Trang gọi `POST /api/embed/session` với `{"subject_token": <token SSO>}`; AgentOS kiểm token, đổi với Keycloak và trả token Keycloak
ngắn hạn. Trang dùng token Keycloak đó cho mọi lời gọi `/kb/*`. Chi tiết ở spec `docs/specs/kb-chat-mobile-embed.html` §5.

**Điều kiện để một app dùng được.**

| Điều kiện | Ai làm | Nếu thiếu |
|---|---|---|
| `client_id` của app trong token SSO nằm trong allowlist `AGENTOS_EMBED_SSO_CLIENT_IDS` | Đội AgentOS, qua cấu hình có review | Trang hiện "app chưa được phép" (`client_not_allowed`) |
| `tenantid` của token nằm trong `AGENTOS_EMBED_SSO_TENANTS` | Đội AgentOS | `tenant_not_allowed` |
| Token SSO còn hạn, có `sub` và `account_name`, ký bởi issuer đã cấu hình | App (đưa token hiện hành, còn hạn) | `invalid_sso_token` |

Để đăng ký app mới, gửi đội AgentOS `client_id` thật của app (đọc từ claim `client_id` trong token SSO của chính app, đừng đoán) và `tenantid`
của tenant. Hai app Long Châu có thể có `client_id` khác nhau; mỗi app cần được thêm. `client_id` cũng có thể khác nhau giữa CI và PROD.

**Việc app phải làm.**

- `ChatTokenProvider` trả token SSO còn hạn, kèm `exp` (mục 4). Không đưa token Keycloak, không tự đổi token.
- Làm mới token SSO trước khi đưa vào nếu còn ít hơn vài phút. Khi trang gửi `token_expired`, trả token SSO mới khác token cũ (mục 5).
- Xử lý `auth_failed`: đăng nhập lại hoặc đóng màn hình.

**Việc app không phải làm.** Không dựng relay, không gọi Keycloak, không cấu hình địa chỉ API trong app.

**Lỗi người dùng có thể gặp** (trang tự hiện, app không cần vẽ):

| Hiện trên trang | Mã | Ý nghĩa |
|---|---|---|
| "Ứng dụng này chưa được phép dùng chat hỏi đáp" | `client_not_allowed`, `tenant_not_allowed` | App hoặc tenant chưa có trong allowlist |
| "Tài khoản đăng nhập đang xung đột với một tài khoản có sẵn" | `account_conflict` | Đã có user Keycloak cùng tên nhưng không đủ điều kiện tự liên kết (khác email, đã liên kết với `sub` khác, hoặc bị tắt) |
| "Phiên đăng nhập đã hết hạn" | token SSO bị từ chối khi đang dùng | App không cấp được token SSO mới |
| "Không nhận được phiên đăng nhập từ ứng dụng" | mọi lý do khác khi chưa có phiên (`no_sso_token`, lỗi tạm) | App không đưa token, hoặc chưa đổi được token |

Các lỗi tạm (`429`, `503`, mạng) không làm trang gửi `auth_failed` cho app, nên app không được đăng xuất người dùng vì chúng.

**Việc còn mở (phía AgentOS và DevOps, không chặn mobile).**

- Đổi token kiểu V1 của Keycloak là tính năng preview, lệch với ADR-0052. Spec §5.6 ghi điều kiện gỡ (Keycloak 26.x với JWT Authorization Grant).
- Chưa có URL và cấu hình cho UAT, PROD.
- Chưa kiểm trên WebView thật.

## 10. Về relay

Thiết kế hiện tại không dùng relay của app: trang gọi thẳng `/api` cùng origin và AgentOS tự đổi token (mục 9). Mục này giữ lại để
số mục không đổi.

## 11. Kiểm tra nghiệm thu

| # | Tình huống | Kết quả mong đợi |
|---|---|---|
| 1 | Mở màn chat lần đầu | Hiện "Đang kết nối…", app nhận `ready`, trang chào và hiện ô nhập |
| 2 | Hỏi một câu quy định | Câu trả lời hiện dần, có nguồn trích dẫn, có 👍/👎 |
| 3 | Mở "Lịch sử hội thoại", chọn một hội thoại cũ | Hiện đúng nội dung; "Xem tin cũ hơn" hoạt động |
| 4 | Người A đăng nhập, người B đăng nhập trên cùng máy | B không thấy lịch sử của A (cần xoá dữ liệu WebView khi đăng xuất) |
| 5 | Token hết hạn giữa phiên | App nhận `token_expired`, cấp token mới, hội thoại tiếp tục và câu hỏi đang gửi vẫn được trả lời |
| 6 | App không cấp token | Sau 10 giây trang hiện "Không nhận được phiên đăng nhập" và nút "Thử lại" |
| 7 | Cấp token mới sau `auth_failed` rồi bấm "Thử lại" | Trang quay về chat bình thường |
| 8 | Bấm nút Đóng trên trang | App nhận `close` và đóng màn hình |
| 9 | Gửi quá nhanh (API trả 429) | Trang hiện lỗi, không treo; gửi lại được sau khoảng `Retry-After` |
| 10 | Mất mạng giữa lúc trả lời | Trang hiện lỗi rõ ràng và gửi lại được |
| 11 | Điều hướng trang tới origin khác (thử bằng link trong câu trả lời) | WebView không rời origin chat; link mở bằng trình duyệt nếu app cho phép |
| 12 | Đăng xuất rồi mở lại chat | Không còn dữ liệu cũ trong WebView |
| 13 | Gõ "Tạo đơn nghỉ phép" (hoặc một việc có quy trình) | Hiện thẻ chọn việc hoặc form, không còn ghi chú "chưa hỗ trợ thẻ" |
| 14 | Điền form rồi gửi | Hiện thẻ xác nhận chạy; bấm xác nhận thì hiện trạng thái lượt chạy |
| 15 | Form có ô chọn file, trên Android | Mở được bộ chọn file (cần `setOnShowFileSelector`, mục 7) |
| 16 | Thẻ phê duyệt | Quyết định được ghi nhận; người không đủ quyền nhận lỗi từ máy chủ |
| 17 | Lượt chạy xong có file kết quả | Bấm tải thì app nhận `open_url` và mở bằng trình duyệt hệ thống |
| 18 | Bấm nguồn trích dẫn | App nhận `open_url` (`https`), WebView vẫn ở trang chat |
| 19 | Bấm "Mở lượt chạy" hoặc link `/runs/...` | App nhận `open_portal`, WebView không điều hướng |
| 20 | Tài khoản không có quyền chạy một quy trình | Thẻ hoặc thông báo lỗi do máy chủ, app không cấp thêm quyền |
| 21 | Chạy trên iOS thật và Android thật | Các ca 1 đến 20 đều đạt |

## 12. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| "Trang chat chưa được cấu hình địa chỉ máy chủ" | `embedApiBase` được đặt nhưng sai dạng (khi không đặt, trang dùng `/api`) | Báo đội AgentOS. Sau khi sửa cấu hình, `/config.js` có thể bị cache tới 4 giờ ở edge |
| "Không nhận được phiên đăng nhập từ ứng dụng" ngay lập tức | Không có kênh `KbChatHost` (kiểm tên kênh) hoặc app không phản hồi `ready` | Kiểm `addJavaScriptChannel('KbChatHost', ...)` và origin check có chặn nhầm không |
| Cùng lỗi trên nhưng sau 10 giây | App nhận `ready` nhưng không gọi `setToken`, hoặc token bị trang bỏ qua (sai định dạng, sắp hết hạn) | Ghi log (không có token) xem `setToken` có được gọi; làm mới token trước khi đưa vào |
| Chat báo "Phiên đăng nhập đã hết hạn" liên tục | Token SSO app đưa vào bị AgentOS từ chối: hết hạn, sai issuer (môi trường khác), thiếu `account_name` hoặc `sub` | Kiểm app đang đưa token SSO còn hạn đúng môi trường (mục 9); đội AgentOS xem log `invalid_sso_token` |
| "Ứng dụng này chưa được phép dùng chat hỏi đáp" | `client_id` hoặc `tenantid` của token chưa có trong allowlist | Gửi đội AgentOS `client_id` và `tenantid` đọc từ chính token của app (mục 9) |
| "Tài khoản đăng nhập đang xung đột với một tài khoản có sẵn" | `account_conflict`: có user Keycloak cùng tên nhưng khác email, đã liên kết với `sub` khác, hoặc bị tắt | Báo đội AgentOS kèm username, không gửi token |
| Bấm nguồn trích dẫn, tải file hoặc "Mở lượt chạy" không có phản ứng | App chưa xử lý `open_url` hoặc `open_portal`, hoặc app bản cũ | Thêm xử lý ở mục 4 và 5 |
| Bấm "Chọn file" trong form trên Android không có phản ứng | Chưa cài `setOnShowFileSelector` | Xem mục 7 |
| Trang hiện lỗi tạm, thử lại không hết | `embed_misconfigured` (503): AgentOS thiếu cấu hình hoặc Keycloak từ chối client hay grant | Báo đội AgentOS và DevOps kèm thời điểm. Lỗi phía Keycloak (link IdP, quyền exchange, nhóm tenant) do họ xử lý, spec §4.3 và §5.3 |
| "Bạn chưa được cấp quyền hỏi đáp quy định" (khi mở một hội thoại) | API trả 403: tài khoản không có quyền đọc KB hoặc không thuộc tenant | Báo đội AgentOS kèm thời điểm, không gửi token |
| Chữ không hiện dần | WebView đệm luồng phản hồi, hoặc proxy ở giữa đệm | Thử trên máy khác và mạng khác; báo đội AgentOS nếu chỉ xảy ra trên một nền tảng WebView |
| Trang trắng | CSP chặn kết nối (chỉ cho `connect-src 'self'`) hoặc URL trang sai | Mở trang bằng trình duyệt máy tính trước; báo đội AgentOS |

## 13. Liên hệ và tài liệu liên quan

- Spec thiết kế: [`docs/specs/kb-chat-mobile-embed.md`](../specs/kb-chat-mobile-embed.md)
- Mã trang chat: `services/ui-v2/src/embed/` (`hostBridge.ts` là nơi định nghĩa thông điệp), `services/ui-v2/embed-kb-chat.html`
- Chạy thử trang trên máy tính (không cần app): xem mục "Chạy thử cục bộ" trong spec
