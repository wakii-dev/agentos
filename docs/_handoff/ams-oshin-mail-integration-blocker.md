# AMS Oshin mail — đã thông (Graph Delegated, Auth Code + PKCE)

> Handoff cho người làm #2617 (mail gửi kèm file + đọc reply theo thread) và spec `ams-sr-data-export`
> (#2613: SR-06.1 / SR-07.1 / SR-08.1 / SR-20.1). Hộp thư bot: **frt.oshin@fpt.com**.
>
> Cập nhật 2026-12-04 (chiều): **đã gửi mail và đọc được reply bằng hộp thư thật**, kể cả từ pod EKS CI.
> Cập nhật 2026-12-05: thêm thiết kế đã chốt (nhân viên số mail dùng chung, spec `docs/specs/mail-worker.html`,
> bản nháp chờ duyệt) và runbook triển khai EKS (mục 6–7). Mục 9 là bảng "đã làm / chưa làm".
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
| Thiết kế tích hợp (nhân viên số mail dùng chung) | 🟡 Spec `docs/specs/mail-worker.html` đã viết, 3 câu hỏi kiến trúc đã chốt, **chờ `approve spec mail-worker`** |
| UC dùng mail thật | ❌ Chưa — chưa có code; pod chưa đọc các key này, flow AMS vẫn dừng ở `s09_mail_send_slot` (mock, #2617) |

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

## 6. Thiết kế đã chốt: nhân viên số mail dùng chung

Chủ dự án yêu cầu (04/12): mail là **một nhân viên số riêng**, kỹ năng dùng lại được cho nhiều quy trình, không
nhét vào từng UC. Spec đầy đủ: `docs/specs/mail-worker.html` (R-1…R-15, T-0…T-9, OQ-1…OQ-10).

| Quyết định | Đã chốt |
|---|---|
| Kiến trúc | **A: MCP server mail thật, đi qua aegis** (cấp quyền theo use case trên Console, audit, danh tính). Server đặt cạnh các server trong `connectors/agentos-mcps-template/servers/mail/` |
| Kỹ năng | `send_mail@1.1.0` (kèm tệp, To nhiều người, CC theo `cc_profile` của tenant — không nhận địa chỉ thô) và `list_replies@1.0.0` (theo `conversationId`, `uniqueBody`) |
| Nhân viên số | Pack `mail-worker` (ho_shared): quy trình gửi + ghi mục chờ; quy trình quét lịch `*/15`; hết hạn 3 ngày; kết quả trả về quy trình gọi bằng hand-off (`item_key` = message_id) |
| Mục chờ | **Bảng nền tảng mới `mail_pending`** (migration, theo tenant). Bỏ phương án gắn nhãn trong hộp thư |
| Token xoay vòng | **Secret riêng trong cụm**; chỉ server mail ghi, bằng Role giới hạn `resourceNames` đúng Secret đó. Secret bootstrap chỉ là nguồn khởi tạo |
| Ai nhận mail (UC AMS) | Người confirm trên ticket |
| Cách đọc duyệt | Quét 15 phút + từ khoá; không khớp ⇒ `mail_reply_unclear` (Cần xử lý); người khác trả lời ⇒ bỏ qua; quá 3 ngày ⇒ `mail_reply_timeout` |
| Mock / live | Mặc định mock; live bật bằng cờ `m365_live` (`services/api/config_integrations.py:341`, env `AGENTOS_M365_LIVE`) theo tenant |
| W7 (SR-06.1/07.1/08.1) | Thay `s09_mail_send_slot` + `mail_deferred` bằng hand-off sang nhân viên số mail; approve ⇒ W1-02, reject ⇒ W1-04 |

Câu hỏi còn mở (trong spec): OQ-3 cách khai `allowed_targets` (đề xuất liệt kê thẳng), OQ-5 nơi lưu CC theo tenant,
OQ-6 danh sách từ khoá, OQ-7 chỗ đặt manifest (tạm `infra/eks/`), **OQ-8 aegis có nhận upstream do AgentOS chạy
không** (phải hỏi chủ aegis trước T-6; phương án lùi là `agentos-mcp-gateway`), **OQ-9 email người confirm lấy từ
đâu lúc chạy** (chưa xác minh Jira trả email), OQ-10 trả lời từ alias.

---

## 7. Runbook triển khai lên EKS dev (theo thứ tự)

Điều kiện: spec được duyệt, code T-1…T-5 đã merge vào `ci`. Mỗi bước có cách kiểm.

| # | Bước | Cách kiểm |
|---|---|---|
| 1 | Kiểm 5 key bootstrap còn đó: `kubectl --context <eks-agentos-dev> -n agentos-infra get secret agentos-dev-eks-bootstrap -o json \| jq '.data\|keys[]' \| grep m365_oshin` | Ra đủ 5 dòng |
| 2 | Nối key trong `install-all.sh` bằng **danh sách riêng chỉ-đọc, thiếu thì dừng**. **Không** thêm `m365_oshin_*` vào `EKS_SECRET_KEYS` (`install-all.sh:137`): vòng lặp dòng 188–204 tự sinh `openssl rand` cho key thiếu ⇒ cụm khác sẽ nhận token rác mà không báo lỗi | Chạy trên cụm thiếu key ⇒ dừng với lỗi rõ |
| 3 | Tạo Secret token riêng (vd `agentos/mcp-mail-token`) khởi tạo từ `m365_oshin_refresh_token`, cùng ServiceAccount + Role `get/patch` chỉ cho Secret đó | `kubectl auth can-i patch secret/<khác> --as=system:serviceaccount:agentos:mcp-mail` ⇒ `no` |
| 4 | Build image server mail, áp manifest (1 replica; nhiều replica sẽ tranh nhau xoay token) | `tools/list` trả đúng 2 tool; log không có địa chỉ, nội dung thư, token |
| 5 | Migration `mail_pending` chạy cùng đợt deploy | Bảng có, có cột tenant |
| 6 | Đăng ký server mail trên aegis + cấp cho use case `[AI TEST]` (skill `aegis-console`, ghi `config-audit/`) | Use case đã cấp ⇒ 200; chưa cấp ⇒ 403 |
| 7 | Cấu hình CC theo tenant (ngoài repo, OQ-5) | Thiếu ⇒ `cc_profile_missing`, không gửi |
| 8 | Bật `m365_live` cho tenant dev | Tắt ⇒ mock; bật mà thiếu token ⇒ lỗi rõ |
| 9 | E2E bằng ticket `[AI TEST]`: W7 → phiếu AMS → duyệt → mail thật có tệp → trả lời «đồng ý» / «không đồng ý» / lẫn / người khác → kết quả đúng trong ≤15 phút; timeout giả lập bằng `run_date` | Comment Jira đúng; đóng ticket thử, xoá mục chờ thử |
| 10 | Để pod chạy qua ≥2 lần làm mới token, restart pod | Vẫn gửi được (token xoay được lưu) |

Thử nhanh đường mạng (đã làm 04/12, làm lại được): `kubectl exec` vào `agentos-worker`, gọi
`grant_type=refresh_token` rồi `GET /me/mailFolders/Inbox/messages?$top=1` ⇒ 200/200. **Lưu ý:** mỗi lần refresh
thủ công là token đổi, phải ghi token mới lại vào Secret (nếu không, server sẽ cầm token cũ đã bị thay).

Khi token chết (90 ngày không dùng, đổi mật khẩu, admin thu hồi): làm lại mục 4 (cần người giữ Authenticator), cập
nhật `m365_oshin_refresh_token` **và** Secret token riêng, restart server.

UAT / Prod: thêm Redirect URI prod vào `Oshin_mail` **hoặc** app riêng (khuyến nghị); kết nối lại 1 lần trên môi
trường đó. Đường chuẩn lâu dài "Kết nối của tôi" (`routes_vendor_oauth.py`, vendor `m365-mail`) vẫn bị chặn:
`set_caller_factory` chưa được gọi (external gateway T-10) và chưa có vendor profile `m365-mail`.

---

## 8. Phương án đã cân nhắc (để không làm lại)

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

---

## 9. Đã làm / chưa làm (05/12)

| Việc | Trạng thái |
|---|---|
| App Entra `Oshin_mail`, quyền Delegated, admin consent, assign user, 2 Redirect URI | ✅ IT làm 04/12 |
| Lấy refresh token (Auth Code + PKCE, MFA) | ✅ |
| Gửi mail kèm tệp + đọc reply theo thread bằng hộp thư thật | ✅ 04/12 |
| Refresh + đọc Inbox từ pod EKS CI | ✅ 04/12 |
| 5 key `m365_oshin_*` trong Secret bootstrap EKS CI | ✅ |
| Handoff này (MR !1080 vào `ci`) | 🟡 Mở, pipeline xanh, chưa merge |
| Spec `mail-worker` + chốt kiến trúc / mục chờ / token | 🟡 Bản nháp, chờ `approve spec mail-worker` |
| OQ-3, OQ-5…OQ-10 | ⬜ Mở (OQ-8 hỏi chủ aegis, OQ-9 xác minh trên Jira) |
| T-1 hợp đồng kỹ năng + mock · T-2 `RefreshTokenProvider` + Graph gửi kèm tệp / đọc thread | ⬜ |
| T-3 server mail · T-4 deploy EKS (mục 7) · T-5 pack nhân viên số mail + `mail_pending` | ⬜ |
| T-6 cấp aegis · T-7 nối W7 · T-8 đồng bộ spec AMS · T-9 E2E | ⬜ |
| **Đổi client secret và mật khẩu frt.oshin** (đã lộ trong chat 04/12) | ⬜ Làm trước khi lên UAT; đổi xong phải kết nối lại + cập nhật 2 Secret |
