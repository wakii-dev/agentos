# AMS Oshin mail — tình trạng & điểm nghẽn tích hợp

> Handoff cho IT / người phụ trách. Liên quan spec `ams-sr-data-export` (#2613): luồng SR-06.1 /
> SR-07.1 / SR-08.1 / SR-20.1 cần hộp thư bot **frt.oshin@fpt.com** để **gửi** mail xin duyệt và **đọc** phản
> hồi của người duyệt trong cùng thread.
>
> Ngày kiểm: 2026-12-04. Mọi kết quả dưới đây là lỗi/thông báo **server trả về thật khi thử kết
> nối** (credential đọc từ `.env`, không in giá trị, không commit).

---

## 1. Kết luận ngắn

Hộp thư frt.oshin nằm trên **Microsoft 365** của tập đoàn. **Tập đoàn CHẶN, KHÔNG cấp admin
consent** (xác nhận từ IT, 2026-12-04) → **đường Graph coi như đóng**. App Entra ID đã tạo và kết
nối được (lấy token OK) nhưng token **không có quyền nào** vì consent bị từ chối. Đây là chính sách
tenant, không phải IT cấp thiếu thông tin. **Quyết định còn lại nằm giữa B và C (mục 5) — không còn
đường lập trình sạch cho frt.oshin.**

---

## 2. Đã thử gì — kết quả thật

| # | Cách | Server · cơ chế | Kết quả | Nguyên nhân |
|---|------|------------------|---------|-------------|
| 1 | Password trực tiếp (gửi) | `smtp.office365.com:587`, SMTP AUTH | `535 5.7.139 Authentication unsuccessful` | Tenant tắt basic auth cho SMTP |
| 2 | Password trực tiếp (đọc) | `outlook.office365.com:993`, IMAP | `Basic authentication is disabled.` | Tenant tắt basic auth cho IMAP |
| 3 | Graph — Application | client_credentials (Tenant/Client/Secret Value) | **Token 200 OK**, nhưng `roles` **trống** → gọi Graph đọc inbox **401** | App chưa được **grant admin consent** quyền Application |
| 4 | Graph — Delegated (đăng nhập 1 lần) | Device Code Flow, scope `Mail.Send` + `Mail.ReadWrite` + `offline_access` | Màn hình **"Approval required"**, không có nút Accept, chỉ có "Request approval" | Tenant **chặn user tự đồng ý** (user consent off) → cũng cần admin |

---

## 3. Vì sao password rồi lại Graph vẫn tắc — cùng một gốc

Mọi chương trình muốn đụng vào mail của tenant đều phải qua **admin tập đoàn duyệt**, và **tập đoàn
không duyệt**:
- Cửa **password (SMTP/IMAP)**: tập đoàn **khóa hẳn**, không ai duyệt được (kém an toàn).
- Cửa **Graph**: là cửa **chính thống**, IT đã làm xong phần của họ (tạo app, cấp Tenant/Client/
  Secret). Nhưng bước cuối **"Grant admin consent"** thì **tập đoàn CHẶN, không cấp** → token không
  có quyền, gọi Graph đọc/gửi đều 401.

⇒ Cả hai cửa chính thống đều **đã đóng** cho frt.oshin.

---

## 4. Graph đã đóng — không còn việc để xin thêm

Hướng Graph (phương án đầy đủ gửi + nhận) cần **admin cấp tập đoàn** bật `Mail.Send` /
`Mail.ReadWrite` rồi bấm **Grant admin consent**. **Tập đoàn đã chặn bước này, không cấp**
(2026-12-04). Nên **không còn yêu cầu nào gửi IT** cho hướng Graph — nếu sau này tập đoàn đổi chính
sách và cấp consent, mọi thứ đã sẵn, chỉ cần test lại.

Để tham chiếu, nếu một ngày được mở, phần admin cần làm là: thêm Application permissions `Mail.Send`
+ `Mail.ReadWrite`, Grant admin consent, giới hạn app chỉ truy cập frt.oshin (Application Access
Policy), và mở mạng EKS ra `login.microsoftonline.com` + `graph.microsoft.com`.

---

## 5. Các phương án & đánh giá

| Hướng | Gửi | Nhận reply | Cần gì | Đánh giá |
|-------|-----|-----------|--------|----------|
| ~~A. Graph + admin consent~~ | ✅ | ✅ | Admin duyệt | ❌ **ĐÃ LOẠI** — tập đoàn chặn, không cấp consent |
| B. Cowork / Playwright cào Outlook web | ✅ | ✅ | Không cần admin | Giòn (UI đổi, MFA, phiên hết hạn); **đi vòng chính sách** — rủi ro compliance (CASAN/ISO 42001) |
| C. Không đọc mail, duyệt trên phiếu | ✅ (khi có đường gửi) | — (bỏ) | Đường gửi hợp lệ | Bền, đúng tinh thần harness (HITL). Mất khả năng đọc reply tự động |

> frtautomail / `mail.fsoft.com.vn` **đã loại** — là hộp thư của bên khác, không dùng.
> Hướng A đã loại vì tập đoàn chặn admin consent. **Chỉ còn B và C.**

**Vì sao KHÔNG nên dùng Cowork (hướng B):**

1. **Cowork chạy trên máy người dùng, cần máy đó bật + đăng nhập sẵn.** Luồng duyệt xuất data là
   dịch vụ nền chạy 24/7 theo lịch/sự kiện; không thể phụ thuộc "laptop của một người có đang mở
   không". Máy tắt / ngủ / mất mạng ⇒ cả luồng gửi–nhận mail đứng.
2. **Sai mục đích thiết kế.** Cowork + Edge Gateway sinh ra cho **bước có người ngồi cạnh** (BYOT,
   thao tác trên máy người dùng), không phải một mail-service backend không người trực.
3. **Trộn hộp thư bot dùng chung vào phiên cá nhân của một người.** frt.oshin là tài khoản hệ thống;
   buộc nó sống trong phiên trình duyệt của một nhân viên làm mờ ranh giới trách nhiệm, khó bàn giao
   khi người đó nghỉ/đổi máy.
4. **Giòn như Playwright:** vẫn là cào giao diện Outlook web — Microsoft đổi UI là gãy, vướng MFA,
   phiên hết hạn phải đăng nhập tay lại.
5. **Vẫn đi vòng chính sách tập đoàn.** Cowork không làm cho việc này "hợp lệ" hơn — bản chất vẫn là
   tự động thao tác mail mà tenant cố ý chặn. Audit yếu, khó qua review CASAN/ISO 42001.

⇒ Cowork không phải lối thoát cho bài toán này. Nếu buộc chọn hướng cào UI thì cũng không ưu việt
hơn Playwright, mà còn thêm ràng buộc "máy người dùng phải online".

---

## 6. Đề xuất

Graph đã loại (tập đoàn chặn consent). Cần người phụ trách **chọn giữa B và C**:

- **C (đề xuất):** bỏ đọc mail tự động. Bot gửi mail (khi có đường gửi hợp lệ), người duyệt trả lời
  rồi **bấm duyệt/không duyệt trên phiếu AgentOS** (`ib_card` đã có sẵn), hoặc comment trên ticket
  Jira (bot đọc được qua aegis). Bền, qua được compliance.
- **B:** cho Cowork/Playwright đăng nhập Outlook web rồi thao tác như người thật. Gửi + đọc đều
  được, không cần admin, **nhưng** giòn và đi vòng chính sách tập đoàn — cân nhắc kỹ với hệ
  compliance-heavy.

> Ghi chú: cả B và C đều còn vướng **đường GỬI** cho frt.oshin (SMTP/Graph đều đóng). B tự gửi được
> qua phiên web; C cần một đường gửi hợp lệ (chưa chốt). Đây là điểm mở cần người phụ trách quyết.

---

## 8. Cảnh báo: với frt.oshin, đường GỬI cũng đang tắc

Dễ ngộ nhận "chỉ gửi thì làm được". **Không đúng với frt.oshin** — thứ bị chặn là chính **cơ chế
gửi**, không phải việc nhận:

| Cách gửi của frt.oshin | Tình trạng |
|---|---|
| SMTP `smtp.office365.com` bằng password | ❌ đã thử, tenant khóa basic auth |
| Graph `Mail.Send` | ❌ consent bị tập đoàn chặn |
| Cào Outlook web (Playwright/Cowork) | ⚠️ chạy được nhưng giòn + lấn chính sách (mục 5) |

⇒ Nếu loại hướng cào UI thì **frt.oshin hiện KHÔNG có đường gửi hợp lệ**. "Chỉ gửi" không dễ hơn
"gửi + nhận" ở điểm này.

**Đường gửi-thôi thực sự sạch = SMTP relay nội bộ do tập đoàn cấp riêng cho bot** (đúng loại như
frtautomail nhưng là tài khoản của mình, không phải mail người khác). Relay nội bộ **không dính
chính sách M365**, không cần admin consent, chỉ cần **mở mạng từ EKS tới relay đó**. Các hệ thống
FRT khác gửi mail thông báo đều đi kiểu này ⇒ khả năng xin được cao.

**Việc nên làm nếu chốt "chỉ gửi":** không cố gửi qua frt.oshin, mà **xin một SMTP relay nội bộ cho
bot Oshin**. Có relay + mở mạng là gửi (kèm file, CC) được ngay.

## 7. Trạng thái kỹ thuật hiện có

- `.env` (local, không commit): `OSHIN_MAIL`, `OSHIN_MAIL_TENANT_ID`, `OSHIN_MAIL_CLIENT_ID`,
  `OSHIN_MAIL_SECRET_VALUE` — đã xác nhận lấy token Graph thành công.
- Connector Graph có sẵn trong repo: `services/runtime/m365_connector/` (gửi/đọc mail, đường dẫn
  Graph ở `graph_paths.py`; hiện mới nhận token có sẵn — phần tự lấy token từ Client Secret là việc
  cần thêm khi hướng A được mở).
- Server mail trong các flow AMS hiện vẫn là **mock** (`mcp_mail_send_mail`) — issue #2617.
