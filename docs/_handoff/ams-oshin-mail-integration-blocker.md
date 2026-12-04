# AMS Oshin mail — đã thông (Graph Delegated, Auth Code + PKCE)

> Handoff cho người làm #2617 (mail gửi kèm file + đọc reply theo thread) và spec `ams-sr-data-export`
> (#2613: SR-06.1 / SR-07.1 / SR-08.1 / SR-20.1). Hộp thư bot: **frt.oshin@fpt.com**.
>
> Cập nhật 2026-12-04 (chiều): **đã gửi mail và đọc được reply bằng hộp thư thật**, kể cả từ pod EKS CI.
> Bản trước của file này (sáng 04/12, commit 344ef9d3e) ghi "Graph đóng"; kết luận đó đã hết hiệu lực.
> Mọi kết quả dưới đây là phản hồi **thật** của Microsoft. Không có secret, token hay mật khẩu trong file.

---

## 1. Kết luận

| Hạng mục | Trạng thái |
|---|---|
| Gửi mail từ frt.oshin@fpt.com kèm file, To nhiều người | ✅ Graph `POST /me/messages` + `/send` → 201/202 |
| Đọc reply đúng thread | ✅ `GET /me/messages?$filter=conversationId eq '<id>'`, `uniqueBody` lấy riêng câu trả lời |
| Tự gia hạn token, không phải MFA lại | ✅ `grant_type=refresh_token` → 200, có refresh token mới |
| Chạy từ pod EKS CI (`agentos-worker`) | ✅ refresh 200, đọc Inbox 200 — IP EKS không bị Conditional Access chặn |
| Cấu hình trên EKS CI | ✅ 5 key `m365_oshin_*` trong Secret `agentos-infra/agentos-dev-eks-bootstrap` |
| UC dùng mail thật | ❌ Chưa — pod chưa đọc các key này, flow AMS vẫn dùng mock `mcp_mail_send_mail` (#2617) |

Test E2E thủ công 04/12: bot gửi `[AI TEST] AgentOS – xin duyệt thử (16:59 04/12/2026)` tới 2 hộp thư nội bộ
@fpt.com kèm `template-mau.txt`; một người nhận reply lúc 17:00:17; bot đọc thread được 2 thư, reply = `approve`.

---

## 2. Cấu hình app Entra (đã chốt với IT)

| Mục | Giá trị |
|---|---|
| App | `Oshin_mail` — Client ID `528f9ee4-4c39-450c-9bf4-dd9ff1652a69`, Tenant `f01e930a-b52e-42b1-b70f-a8882b5d043b` (FPT Corporation) |
| Luồng đăng nhập | **Authorization Code + PKCE**, app confidential (gửi kèm client secret khi đổi code). IT yêu cầu **không** dùng device code / public client |
| Allow public client flows | **No** (giữ nguyên) |
| Quyền (Microsoft Graph, **Delegated**, admin đã duyệt) | `Mail.Send`, `Mail.ReadWrite`, `User.Read`, `offline_access` |
| Gán user | frt.oshin@fpt.com đã được assign vào Enterprise app `Oshin_mail` (app bật "assignment required") |
| Redirect URI (platform **Web**) | `http://localhost:8400/callback` (kết nối tay) · `https://ci-agentos.frt.vn/api/integrations/vendor-oauth/m365-mail/callback` (đường chuẩn, chưa nối — mục 6) |
| MFA của frt.oshin | Có (Authenticator, nhập số). Chỉ cần khi đăng nhập tương tác; refresh token không hỏi lại |

Quyền Delegated = app chỉ thao tác trên hộp thư của **chính tài khoản đã đăng nhập** (frt.oshin), không đọc
được hộp thư người khác. Đường app-only (`client_credentials`) **không** có quyền: token không có `roles`,
Graph trả 401/403 — đừng dùng.

---

## 3. Các lỗi đã gặp và cách gỡ (theo thứ tự)

| # | Lỗi (Microsoft) | Nguyên nhân | Cách gỡ |
|---|---|---|---|
| 1 | SMTP `535 5.7.139`, IMAP `Basic authentication is disabled` | Tenant tắt basic auth | Không dùng SMTP/IMAP bằng mật khẩu |
| 2 | Graph app-only `401`, token `roles` trống | Chưa có quyền Application; tập đoàn không cấp | Chuyển sang quyền **Delegated** |
| 3 | `AADSTS50126` invalid username or password (ROPC) | Đăng nhập bằng mật khẩu qua API không dùng được cho tài khoản này (mật khẩu đúng trên trình duyệt) | Không dùng ROPC |
| 4 | Màn hình "Approval required" / "Cần được chấp thuận" | Tập đoàn tắt user consent | Gửi **Request approval** từ màn hình consent; admin duyệt trong *Admin consent requests* |
| 5 | `AADSTS7000218` khi đổi device code | App không bật public client flows (IT không muốn bật) | Đổi sang **Auth Code + PKCE** |
| 6 | `AADSTS900971` No reply address provided | App chưa có Redirect URI (hoặc chưa Save) | IT thêm 2 URI platform Web (mục 2) |
| 7 | `AADSTS50105` user not assigned | App bật assignment required | IT assign frt.oshin vào Enterprise app |

Correlation ID của các lần lỗi nằm trong lịch sử trao đổi với IT ngày 04/12 (nếu cần tra log Entra).

---

## 4. Kết nối hộp thư (lấy refresh token) — cách đã làm

1. Tạo `code_verifier` ngẫu nhiên, `code_challenge = BASE64URL(SHA256(verifier))`, `state` ngẫu nhiên.
2. Mở `https://login.microsoftonline.com/<tenant>/oauth2/v2.0/authorize` với `client_id`, `response_type=code`,
   `redirect_uri=http://localhost:8400/callback`, `scope=Mail.Send Mail.ReadWrite User.Read offline_access`
   (đủ tiền tố `https://graph.microsoft.com/`), `code_challenge`, `code_challenge_method=S256`, `state`,
   `login_hint=frt.oshin@fpt.com`.
3. Đăng nhập frt.oshin → người giữ Authenticator nhập số → trình duyệt về `localhost:8400/callback?code=…&state=…`
   (đã chạy bằng Playwright headless trên VM, một HTTP listener ở cổng 8400 bắt `code`).
4. `POST /oauth2/v2.0/token` với `grant_type=authorization_code`, `code`, `redirect_uri` (khớp từng ký tự),
   `code_verifier`, `client_id`, `client_secret` → `access_token` + `refresh_token`.
5. Gia hạn: `grant_type=refresh_token` + `client_secret`; lưu refresh token mới mỗi lần.

Refresh token hết hiệu lực khi **không dùng ~90 ngày**, khi **đổi mật khẩu** frt.oshin, hoặc khi admin thu hồi.
Khi đó làm lại bước 1–4 (cần MFA) và cập nhật key `m365_oshin_refresh_token`.

---

## 5. Cấu hình trên EKS CI (đã làm 04/12)

Nơi lưu chuẩn của CI EKS: Secret **`agentos-infra/agentos-dev-eks-bootstrap`** (nguồn sự thật mà
`infra/helm/bootstrap/install-all.sh` đọc). Đã **thêm** 5 key, không sửa key cũ (Secret có 23 key):

| Key | Nội dung |
|---|---|
| `m365_oshin_mailbox` | `frt.oshin@fpt.com` |
| `m365_oshin_tenant_id` | Tenant ID |
| `m365_oshin_client_id` | Client ID |
| `m365_oshin_client_secret` | Client secret của `Oshin_mail` |
| `m365_oshin_refresh_token` | Refresh token Delegated của frt.oshin |

Audit: `config-audit/ams-sr-data-export.md` (#1, ngoài repo này). Đọc thử:
`kubectl --context <eks-agentos-dev> -n agentos-infra get secret agentos-dev-eks-bootstrap -o jsonpath='{.data.m365_oshin_mailbox}' | base64 -d`.

**Chưa có pod nào đọc các key này** — `EKS_SECRET_KEYS` trong `install-all.sh` và helm values chưa có chúng.

---

## 6. Việc còn lại (theo thứ tự)

| # | Việc | Ghi chú |
|---|---|---|
| 1 | **Rà thiết kế trên #2617** (≤10 dòng, ROOT) trước khi code | Chốt: gọi Graph trực tiếp qua `services/runtime/m365_connector/` hay qua aegis (#2617 đang ghi "Aegis · Mail"); một nguồn token duy nhất |
| 2 | Nối secret: thêm 5 key vào `EKS_SECRET_KEYS` + map sang biến `AGENTOS_M365_*` của worker | Đường chuẩn install-all, không tạo nơi lưu thứ hai |
| 3 | `TokenProvider` tự gia hạn bằng refresh token (hiện chỉ có `StaticTokenProvider`) và **lưu lại refresh token mới** | Bật Graph thật bằng cờ `m365_live` theo tenant |
| 4 | Thay mock `mail.send_mail` (kèm file) + thêm đọc reply theo `conversationId` (`uniqueBody`) | Comment Jira chép tiêu đề + nội dung mail + reply (spec §6) |
| 5 | Deploy + E2E bằng ticket [AI TEST]: gửi → reply → comment Jira, cả nhánh approve / không approve | |
| 6 | Đường chuẩn lâu dài: "Kết nối của tôi" (`routes_vendor_oauth.py`, vendor `m365-mail`) | Bị chặn: `set_caller_factory` chưa được gọi trong code chạy thật (external gateway T-10) và chưa có vendor profile `m365-mail`. Redirect URI đã đăng ký sẵn |
| 7 | UAT / Prod | Thêm Redirect URI prod vào `Oshin_mail` **hoặc** app riêng cho prod (khuyến nghị); kết nối lại 1 lần (MFA) trên môi trường đó |
| 8 | **Đổi client secret và mật khẩu frt.oshin** | Cả hai đã bị dán vào chat ngày 04/12; đổi xong phải cập nhật key và kết nối lại |

Quy tắc "approve" trong reply (từ khoá nào, ai được trả lời, chờ bao lâu) vẫn là câu hỏi mở số 2 của spec
`docs/requirements/ams-sr-data-export.md`.

---

## 7. Phương án đã cân nhắc (để không làm lại)

| Hướng | Kết quả |
|---|---|
| Graph Delegated, Auth Code + PKCE | ✅ **Đang dùng** |
| Graph app-only / RBAC for Applications | IT không cấp |
| SMTP/IMAP bằng mật khẩu | Tenant tắt basic auth |
| Device code flow | IT không bật public client flows |
| Power Automate | Không cần nữa (cần license Premium ~15 USD/tháng cho HTTP) |
| AWS SES / mail server tự dựng / Gmail @frt.vn | Không cần nữa; tự dựng bị chặn cổng 25 từ pod |
| Cào Outlook web, mượn app ID Microsoft | Loại — đi vòng chính sách |
| FPT Chat thay mail | Chủ dự án yêu cầu dùng mail |
