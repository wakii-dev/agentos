# ADR-0111 — `approver_sso`: bước ghi sau phiếu duyệt gọi MCP bằng phiên SSO của người duyệt

**Status:** Proposed — chờ B ký (spec `ams-sr-05-1-go-live` R-2, T-4)
**Date:** 2026-11-23
**BMAD Delegation Level:** L3 (đổi danh tính gọi hệ thống ngoài cho bước ghi)
**Affected pillars / streams:** Security (danh tính MCP) · Governance (HITL, chờ đăng nhập) · Tool (`mcp_client_hub`, `mcp_person_session`, `mcp_user_token`)
**Related:** ADR-0103 (`item_actor_sso`, chỉ đọc L0) · ADR-0095 (MCP nội bộ qua aegis) · spec `approver-executor-split` · spec `item-actor-sso-token-refresh` (#2207) · issue #2421

---

## Context

SR-05.1 "Tạo kho và shop" ghi DSMS qua aegis (`dsms-shop-write`, auth `lc-sso-user`): aegis đổi JWT của người gọi sang token lc-sso đã lưu của **chính người đó**, và DSMS áp quyền của người đó (`DSMS_Template_Modify_Shop`, `…WareHouse`). Mọi bước DSMS nằm sau phiếu duyệt của AMS.

Các chiến lược hiện có không phục vụ được:

- `user` — bearer của **người chạy**, lưu một lần lúc bắt đầu lượt chạy. JWT AgentOS sống vài phút (`accessTokenLifespan`), nên duyệt chậm là lời gọi hỏng (lỗi cuối "đăng nhập lại rồi chạy lại quy trình"). Người chạy cũng không phải người chịu trách nhiệm ghi và có thể không có quyền DSMS.
- `approver_pat` — đúng người (người duyệt) nhưng đòi PAT của người đó. DSMS không có PAT.
- `item_actor_sso` (ADR-0103) — đúng cơ chế bearer SSO làm mới được, nhưng chỉ cho tool **đọc L0** và người đứng tên theo từng mục (Monitor), không phải người duyệt.
- `client_credentials` / `skill_owner_secret` — danh tính nền tảng; tool ghi bị chặn (`write_tool_requires_user_token`), và aegis có luật "chỉ ghi cho chính người hỏi".

Token lc-sso đã lưu của aegis sống khoảng 15 giờ và không có refresh token (spike aegis `docs/research/spike-kc-ci-ain-dev.md` §7, đo 21/10/2026), nên phiên của AMS đăng nhập đầu ca đủ cho ca làm việc.

## Decision

- Thêm `token_strategy = "approver_sso"`. Một lời gọi của usage dùng chiến lược này:
  - **Có phiếu duyệt người thật đã approved gác bước** (`mcp_person_pat.approver_of`): mang **bearer SSO của người đã bấm duyệt** (`approvals.decided_by`). Bearer lấy theo thứ tự: (1) `mcp_actor_token_refresh.actor_access_token(person)` — đổi refresh token SSO đã lưu theo (tenant, người), #2207; (2) slot người duyệt đã lưu lúc quyết (`mcp_user_token.load_approver_token`, nạp ở `routes_approvals` khi phiếu gác một bước `approver_sso`).
  - **Không có phiếu gác** (bước đọc chạy trước phiếu): như `user` — bearer người chạy, kiểm "đăng nhập SSO công ty" như `user`.
  - **Tool ghi mà không có phiếu gác người thật:** từ chối trước khi gọi mạng (`not_permitted`, lỗi cuối).
- Phiếu do luật tự duyệt (`system:auto`) gác bước: từ chối (`not_permitted`). Không dùng danh tính nền tảng thay người duyệt; không dùng phiên của người bật luật mà họ không xác nhận tại phiếu.
- Phiên của người duyệt thiếu hoặc hết hạn (kiểm `exp` trước khi gọi, có bù lệch giờ), cổng trả 401, hoặc 403 "token exchange failed" ⇒ `PersonSessionExpired(person, approval_id=...)`: lượt chạy chờ `awaiting_login` với nguồn `mcp-session:approver:<approval_id>`, việc trong hộp thư giao **đúng người duyệt**; người đó đăng nhập thì `refill_waits` nạp slot người duyệt (đã có, không đổi) rồi chạy tiếp. Không bao giờ dùng token người khác.
- Hệ thống từ chối (403 `upstream_forbidden`) ⇒ lỗi cuối `not_permitted` nêu người duyệt và hệ thống (không retry, không đổi danh tính).
- Khác ADR-0103 ở chỗ: cho phép tool ghi, nhưng **chỉ** khi có phiếu người thật đã approved gác bước; không gửi bearer rỗng cho cổng (một lời ghi không bao giờ được gọi ẩn danh).
- Chiến lược do dữ liệu pack chọn (per workflow × server), không do code theo use case. Không thêm vào `PAT_STRATEGIES` (không có PAT để đăng ký).
- **Ghép với `item_actor_sso` cho phần đọc (spec bản 2, playbook AMS):** một workflow khai `approver_sso` chỉ cho server **ghi**; server **đọc** của cùng hệ thống khai `item_actor_sso` (Monitor của ticket, ADR-0103), qua `definition.mcp_server_strategies`. Vì vậy nhánh "không có phiếu gác ⇒ người chạy" không phải đường đọc của SR-05.1 (trong chuỗi máy quét người chạy là chủ W1-01); nhánh đó chỉ còn cho workflow dùng chung một server cho cả đọc lẫn ghi.

## Đồng ý của người duyệt

- Bấm **Duyệt** trên phiếu là đồng ý cho các lệnh ghi phiếu đó gác chạy bằng phiên SSO của chính mình, trong **lượt chạy đó**. Phiếu hiện "Thực hiện bằng: người duyệt" (`approval_preview`).
- Đồng ý không mở rộng sang lượt chạy khác hay server không khai trong pack.

## Audit

- Mỗi lời gọi ghi `tool_invocations` và `CallIdentity(kind="user", sub=<người duyệt>)`; lời gọi lỗi ghi `acting_as` = người duyệt (`mcp_credential_gate.acting_identity`).
- Token không bao giờ vào log hay `runs.inputs_json`.

## Consequences

- **Rủi ro còn lại:** refresh token SSO của người duyệt (lưu theo người, #2207) làm các bước ghi của phiếu họ duyệt chạy được trong suốt phiên SSO, kể cả khi họ đã đóng Portal. Giảm thiểu: chỉ bước có phiếu do chính họ duyệt gác, chỉ server khai `approver_sso` trong pack, mọi bước ghi qua cổng duyệt L3.
- **Rủi ro còn lại:** token lc-sso đã lưu của aegis hết hạn (~15 giờ) không làm mới được (aegis#76) ⇒ người duyệt phải đăng nhập lại qua SSO; lượt chạy chờ có thể giải quyết, tối đa `MAX_LOGIN_WAITS` lần rồi báo lỗi.
- **Vận hành:** người duyệt phải có quyền ghi trên hệ thống đích (DSMS). Không có quyền ⇒ lỗi cuối nêu rõ.

## Phương án đã loại

- **Mở rộng `item_actor_sso` sang ghi:** trộn "người đứng tên theo mục" với "người duyệt", và bỏ rào L0 của ADR-0103 cho mọi pack đang dùng nó.
- **Khoá chiến lược theo từng bước (usage_id):** đổi khoá chính `mcp_usage_strategies` và định dạng pack — thay đổi lớn hơn mức cần; rẽ nhánh theo "có phiếu gác hay không" đủ cho nhu cầu.
- **Danh tính dịch vụ DSMS:** bị chặn ở cả AgentOS (`write_tool_requires_user_token`) và aegis.
