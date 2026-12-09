# Tích hợp chat "Hỏi đáp quy định" vào app di động và web nội bộ

Dành cho đội mobile (mRSA, app Long Châu thứ hai), đội backend của app, và đội web nội bộ muốn nhúng cùng trang chat bằng iframe.
Mục 1 đến 13 là cách nhúng vào app bằng WebView. Mục 14 là cách nhúng vào web bằng iframe.
Spec thiết kế: [`docs/specs/kb-chat-mobile-embed.html`](../specs/kb-chat-mobile-embed.html).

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
| Nhúng vào web nội bộ bằng iframe (kênh `postMessage`, web đưa token Keycloak cùng realm AgentOS, nới header khung cho riêng trang nhúng) | **Đang làm, #2849** (mục 14) |

Phần mobile chỉ phụ thuộc vào hợp đồng ở mục 5 và 6. Phần web chỉ phụ thuộc vào hợp đồng ở mục 14.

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

- Spec thiết kế: [`docs/specs/kb-chat-mobile-embed.html`](../specs/kb-chat-mobile-embed.html) (iframe: §3b, §3c, §3d)
- Mã trang chat: `services/ui-v2/src/embed/` (`hostBridge.ts` là nơi định nghĩa thông điệp; kênh iframe ở `iframeHost.ts`), `services/ui-v2/embed-kb-chat.html`
- Nhúng vào web bằng iframe: mục 14
- Chạy thử trang trên máy tính (không cần app): xem mục "Chạy thử cục bộ" trong spec

## 14. Nhúng vào web bằng iframe

> **Đang làm, #2849.** Hợp đồng dưới đây là spec §3b, §3c, §3d (R-13, R-14); code đang được hiện thực. Kiểm lại mục 0 trước khi tích hợp.

### 14.1 Khi nào dùng

Web nội bộ (chạy trên trình duyệt, không phải app) muốn có màn chat hỏi đáp quy định ngay trong trang của mình. Web đặt một
`<iframe>` tới cùng trang `/embed-kb-chat.html` mà app di động dùng, rồi nói chuyện với trang bằng `window.postMessage` thay cho
kênh `KbChatHost`. Ý nghĩa thông điệp, quyền và giao diện giống bản WebView.

**Khác bản WebView ở token.** Web đăng nhập bằng **Keycloak của chính AgentOS** (cùng realm: CI `ain-dev`, PROD `ain-prod`) qua client
riêng của web, và đưa thẳng **access token Keycloak** của nó vào trang. Trang dùng token đó làm `Authorization: Bearer` cho mọi lời gọi API.
Không đổi token: kênh iframe **không** qua bước đổi token của mục 9 và không dùng cấu hình của bước đó (spec R-13).

Trang không dùng cookie (token đi vào bằng thông điệp, API gọi bằng header `Authorization`), nên việc trình duyệt chặn cookie bên thứ ba
không ảnh hưởng.

### 14.2 Điều kiện

| Điều kiện | Ai làm | Nếu thiếu |
|---|---|---|
| Web đăng nhập người dùng bằng `keycloak-js` (hoặc thư viện OIDC bất kỳ) trên **realm Keycloak của AgentOS**, bằng client riêng của web (public client, standard flow + PKCE, redirect URI và web origins của web) | Đội web tạo client trên realm | Không có token để đưa: trang báo "Không nhận được phiên đăng nhập" |
| Client của web **đã được AgentOS cấu hình** bằng `infra/keycloak/provision-iframe-host-client.py` (spec §3d): thêm audience `agentos-api` và bộ mapper người của `agentos-bff` (group tenant, …). Đây là danh sách web được phép (R-14) | Đội AgentOS, sau review: gửi đội AgentOS `client_id` của web trên từng realm (CI, PROD) | API trả 401 (token không có `aud` `agentos-api`): trang báo lỗi phiên |
| Người dùng thuộc đúng một group tenant trên realm | Quản trị Keycloak / AgentOS | API trả 403 `NO_TENANT` |
| Web chạy trên `https://`. Ngoại lệ duy nhất: `http://localhost` / `http://127.0.0.1` khi web chạy trên máy dev, **chỉ** ở môi trường liệt kê nó trong `frame-ancestors` (CI: `http://localhost:*`; PROD không bao giờ) | Đội web | Trình duyệt từ chối hiện trang trong khung; với localhost ở môi trường không liệt kê, trang còn bỏ qua `set_token` |
| Môi trường cho phép khung trang nhúng (`frame-ancestors`) | Đội AgentOS, DevOps | Trình duyệt từ chối hiện trang trong khung |

Về môi trường: CI (`https://ci-agentos.frt.vn`, realm `ain-dev`) cho **mọi** web dùng `https` nhúng trang, và cho thêm
web chạy trên máy dev ở `http://localhost` (mọi cổng) để đội web thử khi phát triển. `http://127.0.0.1` chưa được liệt kê trên CI:
mở web bằng `http://localhost:<cổng>`. Trang nhận trang cha `http://localhost` chỉ khi đúng danh sách `frame-ancestors` của môi
trường đó có mục khớp (spec AD-30): cùng một giá trị nginx trả trong header khung và trang đọc ở `/config.js`, nên trình duyệt và
trang luôn cùng một quyết định. Mọi origin `http://` khác (IP nội bộ, tên máy) không bao giờ được nhận. PROD hiện chưa cho nhúng bằng
iframe; việc bật và danh sách domain được phép đang chờ quyết định (spec OQ-9). Không cần đăng ký origin của web với trang; ranh giới tin cậy
là `aud` `agentos-api` mà chỉ client đã qua §3d mới có, do API kiểm.

Script §3d chỉ **thêm mapper** vào client có sẵn: không tạo client, không đổi redirect URI, web origins hay cài đặt khác của client (spec AD-28).

Trong mục này `<portal>` là origin của trang chat, ví dụ `https://ci-agentos.frt.vn` trên CI.

### 14.3 Thẻ iframe

```html
<iframe id="kb-chat"
        src="https://<portal>/embed-kb-chat.html"
        title="Hỏi đáp quy định"
        allow="clipboard-write"
        style="width: 100%; height: 100%; border: 0"></iframe>
```

- `allow="clipboard-write"` để nút sao chép trong câu trả lời hoạt động.
- Không cần `sandbox`. Nếu chính sách của web bắt buộc đặt `sandbox`, phải có đủ `allow-scripts allow-same-origin allow-forms`
  (trang gọi API cùng origin với portal). Thiếu một trong ba thì trang không chạy.
- Không truyền token qua `src` (query, hash). Token chỉ đi vào bằng `postMessage`.

### 14.4 Hợp đồng thông điệp

Mỗi thông điệp là một **đối tượng JS thường** (không phải chuỗi JSON) và luôn có `channel: "kb-chat"`, để không lẫn với `postMessage`
khác của web.

**Trang → web.**

| Thông điệp | Khi nào | Trang gửi tới | Web làm gì |
|---|---|---|---|
| `{channel: "kb-chat", type: "ready"}` | Trang đã sẵn sàng. Cũng gửi lại khi người dùng bấm "Thử lại" | `"*"` khi chưa buộc origin (sau khi buộc: chỉ origin đã buộc). Đây là thông điệp duy nhất gửi với `"*"`, không mang dữ liệu | Gửi `set_token`, rồi `set_locale` |
| `{channel: "kb-chat", type: "token_expired"}` | Token Keycloak sắp hết hạn, đã hết hạn hoặc bị API từ chối (401) | Chỉ origin đã buộc (dưới đây) | Ép làm mới token (`keycloak.updateToken(-1)`), gửi `set_token` với access token **mới, khác token cũ** trong 10 giây |
| `{channel: "kb-chat", type: "auth_failed"}` | Trang không còn token dùng được | Chỉ origin đã buộc | Đăng nhập lại (`keycloak.login()`) hoặc ẩn khung chat. Trang hiện nút "Thử lại" |
| `{channel: "kb-chat", type: "close"}` | Người dùng bấm nút Đóng trên trang | Chỉ origin đã buộc | Ẩn hoặc gỡ khung chat |
| `{channel: "kb-chat", type: "open_url", url}` | Người dùng mở nguồn trích dẫn, tải file mẫu hoặc file kết quả, bấm link `https` trong câu trả lời | Chỉ origin đã buộc | Kiểm `url` là `https`, rồi mở tab mới. Trang không tự mở tab hay điều hướng |
| `{channel: "kb-chat", type: "open_portal", path}` | Người dùng bấm "Mở lượt chạy" hoặc link trong Portal (ví dụ `/runs/run_42`) | Chỉ origin đã buộc | Kiểm `path`, rồi mở `<portal>` + `path`, hoặc bỏ qua |

**Web → trang.** Gửi bằng `iframe.contentWindow.postMessage(msg, "<portal>")`.

| Thông điệp | Ý nghĩa |
|---|---|
| `{channel: "kb-chat", type: "set_token", token, expiresAt?}` | Cấp hoặc làm mới **access token Keycloak** (realm AgentOS). `expiresAt` là số giây epoch (claim `exp` của token, `keycloak.tokenParsed.exp`), bỏ trống nếu không biết. Không bao giờ gửi refresh token hay ID token. Kiểm định dạng và hạn như quy tắc 3 ở mục 5 |
| `{channel: "kb-chat", type: "set_locale", locale}` | Ngôn ngữ giao diện, `"vi"` hoặc `"en"`. Giá trị khác bị bỏ qua |

**Buộc origin.** Trang chỉ nhận thông điệp từ chính trang cha (`event.source === window.parent`) và có origin `https://`.
Lần `set_token` hợp lệ **đầu tiên** buộc trang vào origin của web gửi nó. Từ đó trang chỉ nhận thông điệp từ origin đó và chỉ gửi
thông điệp tới origin đó; `set_token` từ origin khác bị bỏ qua. Trước khi buộc, trang không gửi gì ngoài `ready`, và `set_locale`
bị bỏ qua. Vì vậy **gửi `set_token` trước, `set_locale` sau**. Origin đã buộc chỉ sống trong bộ nhớ của một lần tải trang.

Mọi thông điệp sai hình (thiếu `channel`, `type` lạ, trường sai kiểu, không đến từ trang cha) bị trang bỏ qua im lặng.
Các quy tắc ở mục 5 về định dạng token, chờ 10 giây, `auth_failed` và không ghi token áp dụng y nguyên; quy tắc đổi token sang Keycloak
**không** áp dụng (token web đưa vào đã là token Keycloak).

### 14.5 Mã mẫu (JS thuần, `keycloak-js`)

Mã dưới đây là bản phác thảo, **chưa chạy trên web thật**. `keycloak` là đối tượng `Keycloak` của web, đã `init` và đăng nhập trên realm
AgentOS bằng client đã qua spec §3d (mục 14.2). Dùng thư viện OIDC khác thì thay `updateToken` / `token` / `tokenParsed.exp` bằng hàm tương ứng
của thư viện đó.

```js
const PORTAL_ORIGIN = "https://<portal>";          // cấu hình sẵn trong web, không lấy từ URL hay dữ liệu server
const LOCALE = "vi";                                 // "vi" | "en"
const iframe = document.getElementById("kb-chat");

// Đường dẫn Portal hợp lệ: /seg/seg..., mỗi đoạn chữ-số-gạch, không query, không "..". Giống mẫu Flutter ở mục 4.
const PORTAL_PATH = /^(\/[A-Za-z0-9_-]{1,128}(\.[A-Za-z0-9_-]{1,128})*){1,8}$/;

function send(msg) {
  // Luôn gửi tới đúng origin portal, KHÔNG BAO GIỜ "*": nếu iframe bị điều hướng đi nơi khác, trình duyệt không giao token.
  iframe.contentWindow?.postMessage({ channel: "kb-chat", ...msg }, PORTAL_ORIGIN);
}

// Trang coi token còn ≤ 30 giây là hết hạn và từ chối nó, nên:
//  - lần đầu (ready): làm mới nếu token còn dưới 60 giây — token đưa vào luôn còn hạn rõ hơn ngưỡng 30 giây của trang;
//  - token_expired: LUÔN làm mới (updateToken(-1) = ép làm mới). Token cũ đã bị trang/API từ chối; gửi lại đúng token đó
//    (updateToken(30) không làm mới khi token còn trên 30 giây theo đồng hồ của web) thì trang báo auth_failed.
async function sendToken(force) {
  try {
    await keycloak.updateToken(force ? -1 : 60);
  } catch {
    return;                                          // làm mới hỏng: không gửi gì, trang tự báo lỗi; web đăng nhập lại khi nhận auth_failed
  }
  // CHỈ access token. Không bao giờ gửi keycloak.refreshToken hay keycloak.idToken.
  send({ type: "set_token", token: keycloak.token, expiresAt: keycloak.tokenParsed?.exp });
}

function openUrl(raw) {
  if (typeof raw !== "string" || raw.length > 4096) return;
  let u;
  try { u = new URL(raw); } catch { return; }
  if (u.protocol !== "https:" || !u.hostname || u.username || u.password) return;
  window.open(u.href, "_blank", "noopener");
}

function openPortal(path) {
  // Bắt đầu bằng một dấu "/", không phải "//"; ghép với origin portal cấu hình sẵn, không ghép vào URL tuỳ ý.
  if (typeof path !== "string" || path.startsWith("//") || !PORTAL_PATH.test(path)) return;
  window.open(PORTAL_ORIGIN + path, "_blank", "noopener");
}

window.addEventListener("message", async (event) => {
  // Chỉ tin thông điệp từ đúng origin portal VÀ đúng khung chat này.
  if (event.origin !== PORTAL_ORIGIN || event.source !== iframe.contentWindow) return;
  const msg = event.data;
  if (!msg || typeof msg !== "object" || msg.channel !== "kb-chat") return;
  switch (msg.type) {
    case "ready":
      await sendToken(false);
      send({ type: "set_locale", locale: LOCALE }); // sau set_token: trang chỉ nhận set_locale từ origin đã buộc
      break;
    case "token_expired":
      await sendToken(true);
      break;
    case "auth_failed":
      keycloak.login();                              // hoặc ẩn khung chat, tuỳ web
      break;
    case "close":
      iframe.hidden = true;                          // hoặc gỡ khung, tuỳ web
      break;
    case "open_url":
      openUrl(msg.url);
      break;
    case "open_portal":
      openPortal(msg.path);
      break;
  }
});
```

Nếu web là SPA, `open_portal` có thể chuyển trong SPA của web thay cho mở tab mới; vẫn phải kiểm `path` như trên.

### 14.6 Bảo mật cho phía web

- Gửi `set_token` với `targetOrigin` là origin portal, **không bao giờ `"*"`**.
- Chỉ xử lý thông điệp có `event.origin === PORTAL_ORIGIN` **và** `event.source === iframe.contentWindow`. Không tin `ready` từ nơi khác.
- **Kiểm lại mọi thứ trang gửi, không tin trang.** `open_url`: chỉ `https`, có host, không userinfo. `open_portal`: chỉ đường dẫn bắt đầu
  bằng một dấu `/` (không phải `//`), không ký tự điều khiển hay khoảng trắng; ghép với origin portal đã cấu hình. Mở tab mới với `noopener`.
- Chỉ đưa **access token**; refresh token và ID token không bao giờ rời web.
- Token Keycloak chỉ giữ trong bộ nhớ của web như `keycloak-js` vẫn làm; không đặt vào `src` của iframe, URL, `localStorage`, log, analytics.
- Lấy `PORTAL_ORIGIN` và URL trang từ cấu hình của web, không từ query, deep link hay dữ liệu server.
- Web bị XSS thì kẻ tấn công lấy được token Keycloak của web và gọi được API như người dùng; trang nhúng không làm rủi ro này rộng thêm,
  nhưng cũng không che được nó.

### 14.7 Xử lý sự cố (iframe)

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Khung trống, console báo trình duyệt từ chối hiện trang trong khung (`frame-ancestors`, `X-Frame-Options`) | Web không chạy trên `https://`, hoặc môi trường chưa cho nhúng (PROD hiện chưa bật, mục 14.2) | Chạy web trên `https`; với PROD báo đội AgentOS |
| Trang hiện, nhưng sau 10 giây báo "Không nhận được phiên đăng nhập" | Web không nhận `ready` (lọc sai `event.origin`, thiếu kiểm `channel`), gửi `set_token` sai `targetOrigin`, thiếu `channel: "kb-chat"`, gửi chuỗi JSON thay cho đối tượng, hoặc `updateToken` hỏng nên không gửi gì | Kiểm `PORTAL_ORIGIN` đúng từng ký tự (scheme, host, cổng); gửi đối tượng có `channel`; kiểm web còn đăng nhập Keycloak |
| Trang báo lỗi phiên ngay sau khi nhận token; tab Network thấy `/api/kb/*` trả 401 | Client của web **chưa được AgentOS cấu hình** (token không có `aud` `agentos-api`), hoặc token lấy từ realm khác (realm khác, hoặc token không phải của Keycloak AgentOS) | Giải mã token (không gửi đi đâu) xem `iss` là realm AgentOS của môi trường và `aud` có `agentos-api`; thiếu `aud` thì gửi đội AgentOS `client_id` của web (mục 14.2) |
| Chat báo lỗi quyền; tab Network thấy 403 `NO_TENANT` | Người dùng không thuộc group tenant nào (hoặc thuộc hơn một) trên realm | Báo quản trị Keycloak / đội AgentOS gán đúng một group tenant |
| Ngôn ngữ không đổi | `set_locale` gửi trước `set_token` nên bị bỏ qua | Gửi `set_token` trước (mục 14.5) |
| Bấm nguồn trích dẫn, tải file, "Mở lượt chạy" không có phản ứng | Web chưa xử lý `open_url` / `open_portal`, hoặc trình duyệt chặn pop-up | Thêm xử lý ở mục 14.5; mở tab trong cùng lượt xử lý thông điệp |
| Web chạy ở `http://localhost:<cổng>`: khung trống (trình duyệt từ chối khung), hoặc trang hiện nhưng sau 10 giây báo "Không nhận được phiên đăng nhập" | Môi trường không liệt kê `http://localhost` trong `frame-ancestors` (PROD không bao giờ liệt kê; CI có `http://localhost:*`), hoặc web mở bằng `http://127.0.0.1` trong khi môi trường chỉ liệt kê `localhost` | Trên CI mở web bằng `http://localhost:<cổng>`; trên môi trường khác chạy web trên `https`. Kiểm giá trị `embedFrameAncestors` trong `<portal>/config.js` |
| Hai khung chat trên cùng trang lẫn thông điệp | Thiếu kiểm `event.source` | Kiểm `event.source === iframe.contentWindow` cho từng khung |

Chữ không hiện dần và lỗi giao diện khác giống bản WebView, xem mục 12. Các lỗi của bước đổi token ở mục 12 (`account_conflict`,
`embed_misconfigured`, `invalid_sso_token`) không xảy ra ở kênh iframe.
