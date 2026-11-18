# ADR-0103 — `item_actor_sso`: gọi MCP bằng phiên SSO của người đứng tên từng mục

**Status:** Accepted — B ký 2026-11-14 (spec `ams-inc-15-1-monitor-sso` OQ-4, mở rộng sang INC-15.1)
**Date:** 2026-11-11
**BMAD Delegation Level:** L3 (đổi danh tính gọi hệ thống ngoài)
**Affected pillars / streams:** Security (danh tính MCP) · Governance (chờ đăng nhập, HITL) · Tool (`mcp_client_hub`, `mcp_person_session`, `mcp_user_token`)
**Related:** spec `ams-inc-03-1-aegis` (R-3, R-4, AD-2, T-2a, OQ-6) · issue #2000 · spec `mcp-aegis-jira-confluence` R-11 + review P1-1 (luồng `awaiting_login` của phiên) · spec `ams-w1-03-monitor-pat-auto` (`item_actor_pat`, `for_each.actor_from`)

---

## Context

INC-03.1 tra đơn trên RSA Long Châu qua aegis. Server aegis `lc-sso-user` xác thực **phiên SSO thật của nhân viên** (JWT realm công ty) và RSA áp quyền theo đúng nhân viên đó. Người phải đứng tên lời đọc là **Monitor của ticket** — người phụ trách mục đang xử lý, không phải người bấm chạy.

Các chiến lược đang có đều không đáp ứng được:

- `user` — bearer của **người chạy** lượt. Lượt tự động xử lý nhiều ticket, mỗi ticket một Monitor khác nhau ⇒ sai người.
- `item_actor_pat` — đúng người (lấy theo từng mục qua `_item_actor_sub`), nhưng gửi **bearer dịch vụ** và dùng PAT của người đó cho hệ thống. `lc-sso-user` không nhận bearer dịch vụ và RSA không có PAT.

Nền tảng đã có luồng hoàn chỉnh cho bearer người hết hạn (`mcp_person_session`): kiểm `exp` trước khi gọi, chờ `awaiting_login` giao đúng người, người đó đăng nhập thì `refill_waits` nạp lại slot rồi chạy tiếp. Luồng này mới phục vụ hai slot: người chạy và người duyệt.

## Decision

- Thêm `token_strategy = "item_actor_sso"`: lời gọi mang **bearer SSO của người đứng tên mục** (`usage.item_actor_sub`, chuẩn hoá qua `mcp_actor_subject.actor_subject`).
- Bearer nằm trong vault ở **slot thứ ba**, khoá theo (tenant, run, người): cùng `op_ref` theo run như hai slot hiện có, variant `actor:<người>` (`mcp_user_token.store_actor_token` / `load_actor_token`).
- Cổng trả 401, hoặc 403 `token exchange failed` ⇒ `PersonSessionExpired(person, item_actor=True)`. **Sửa đổi 2026-11-17 (#2244):** AgentOS không tự xét `exp` nữa: token Keycloak nào của người đó (kể cả trông đã hết hạn, hoặc không có token) đều được gửi đi, cổng aegis xác thực và tự đổi sang token SSO công ty; chỉ câu trả lời của cổng mới dẫn tới chờ đăng nhập. Lượt chạy chờ `awaiting_login` với nguồn `mcp-session:actor:<người>`, việc trong hộp thư giao **đúng người đó**.
- Khi người đó đăng nhập (`GET /auth/me`), `refill_waits` chỉ nạp slot `actor:<người>` nếu người đăng nhập **trùng** với người ghi trong nguồn của lượt chờ. Người khác đăng nhập không nạp gì.
- Không có người đứng tên ⇒ lỗi cuối, nêu rõ tool. Không bao giờ dùng token của người khác (người chạy, người duyệt, dịch vụ).
- Cổng trả 403 ⇒ lỗi cuối theo R-4: "Monitor `<account>` không có quyền xem đơn trên `<tên hệ thống>`. Nhờ cấp quyền hoặc đổi Monitor cho ticket." Tên hệ thống lấy từ `display_name` của server, không viết cứng. Không retry, không đổi danh tính.
- Không mở rộng `item_actor_pat`. Hai chiến lược khác nhau ở bearer và ở thứ hệ thống dùng để phân quyền (AD-2).

## Đồng ý của người đứng tên

- Người đứng tên đồng ý khi **tự đăng nhập** AgentOS sau khi nhận việc "đăng nhập để quy trình chạy tiếp" gắn với một lượt chạy cụ thể. Đồng ý chỉ có hiệu lực cho **lượt chạy đó** và cho các lời đọc nói ở mục Phạm vi.
- Lần đăng nhập này **không** đồng nghĩa với việc cho phép ghi, cho phép lượt chạy khác, hay cho phép server không khai trong pack.
- **Sửa đổi 2026-11-17 (#2207, spec `item-actor-sso-token-refresh`):** mỗi lần đăng nhập AgentOS bằng **SSO công ty**, nền tảng giữ refresh token của phiên đó theo (tenant, người). Nhờ vậy các bước L0 `item_actor_sso` đứng tên người đó chạy tiếp **khi phiên SSO còn sống**, ở mọi lượt chạy đứng tên họ, mà không phải đăng nhập lại từng lượt. Đồng ý vì thế gắn với **phiên SSO**, không còn gắn với một lượt chạy. Phạm vi không đổi: chỉ đọc L0, chỉ server khai trong pack. Đăng nhập bằng mật khẩu không được giữ.

## Phạm vi

- Chỉ tool **đọc** ở mức **L0** (`effects = read` và `delegation_level` hiệu lực = `L0`). Tool khác dùng `item_actor_sso` thì bị từ chối với lý do `policy` trước khi gọi mạng.
- Mức được kiểm là `McpToolPolicy.delegation_level`. Đây là mức **hiệu lực**: `mcp_policy.effective_level` → `mcp_catalog_levels.derived_level` tính từ `effects`, mức khai trên tool và `destructiveHint` (ghi phá huỷ ≥ L3, ghi không khai mức = L3, mức hỏng = L5). Không kiểm `tool_delegation_level`, vì trường này chỉ là mức khai trên dòng tool và chỉ dùng cho audit. Lý do: kiểm mức khai thì một mức hỏng hoặc một sàn nâng mức sẽ bị bỏ qua mà không báo lỗi (silent-wrong), và phiên của người đứng tên sẽ được dùng cho lời gọi đáng lẽ cần người duyệt. Cổng duyệt (`needs_approval`) và phạm vi ADR này đọc cùng một con số, nên không lệch nhau.
- Chỉ server khai trong pack của quy trình (`mcp_server_strategies`). Chiến lược do dữ liệu pack chọn, không do code theo use case.

## Thời hạn

- Slot: TTL của vault `DEFAULT_TTL_SECONDS` = 24 giờ, giống hai slot hiện có. Vault tự hết hạn, không cần job dọn.
- JWT: ~~kiểm `exp` trước mỗi lời gọi~~ — bỏ từ 2026-11-17 (#2244, spec `item-actor-sso-defer-to-aegis`). Cổng aegis là nơi xác thực (nhận token tới `exp + 15 s`); AgentOS chỉ đếm token gửi đi theo vẻ ngoài (`agentos_item_actor_bearer_sent_total{local=live|stale|none}`). Ngoại lệ giữ nguyên: Keycloak/vault lỗi mà token trong slot trông đã hết hạn ⇒ lỗi tạm có retry, không gửi.
- Chờ đăng nhập: hiện dùng `session_resume.LOGIN_WAIT_TIMEOUT` = 2 giờ cố định và tối đa `MAX_LOGIN_WAITS` = 3 lần chờ. Hạn đọc từ dữ liệu pack `login_wait_hours` (R-3, OQ-6) **chưa có**; ADR này không thêm cơ chế đó.
- **Sửa đổi 2026-11-17 (#2207).** Access token chỉ sống ~5 phút (`accessTokenLifespan`), nên bản chụp theo run hết hạn trước khi bước chạy. Từ bản sửa này:
  - **Refresh token theo người** (`mcp_actor_token_refresh.store_refresh_token`): BFF gửi refresh token của mỗi lần đăng nhập SSO tới core qua `POST /internal/bff/session/refresh-token`. Vault khoá theo (tenant, người), gắn service id `system-mcp-item-actor`, TTL = `exp` của refresh token (không có ⇒ 12 giờ).
  - **Access token lúc gọi** (`actor_access_token`): còn hạn trong cache thì dùng; hết thì đổi refresh token qua Keycloak (`grant_type=refresh_token`, client OIDC của BFF, đi qua `http_gateway`). Access token mới cache tới `exp − CLOCK_SKEW_S`; refresh token mới ghi đè cái cũ.
  - **Sống theo phiên SSO:** realm `ain-dev` tắt Revoke Refresh Token (kiểm 2026-11-17), nên BFF và worker dùng chung refresh token mà không làm hỏng nhau. Phiên SSO kết thúc (đăng xuất, hết idle/max, quản trị kết thúc) ⇒ Keycloak trả `invalid_grant` ⇒ xoá kho, quay về chờ đăng nhập như trên.
  - Slot theo run giữ làm đường dự phòng khi chưa có refresh token. Keycloak không trả lời ⇒ lỗi tạm có retry, không chuyển thành chờ đăng nhập.

## Audit

- Mỗi lời gọi ghi `tool_invocations` (khoá idempotency + audit) và `CallIdentity(kind="user", sub=<người đứng tên>)`, như mọi chiến lược người.
- Lượt chờ và lần nạp lại slot ghi trên `human_tasks` (người được giao, nguồn, lượt chạy). Token không bao giờ vào log hay `runs.inputs_json`.

## Consequences

- **Rủi ro còn lại:** trong 24 giờ TTL của slot, mọi bước L0 `item_actor_sso` của **cùng lượt** gọi bằng phiên của người đó mà họ không xác nhận lại từng lời gọi. Biện pháp giảm: chỉ L0 đọc, chỉ server trong pack, slot theo run, JWT còn hạn ngắn (`accessTokenLifespan`).
- **Rủi ro còn lại:** Monitor đi vắng thì lượt chờ tới khi hết hạn rồi thất bại có lý do. Không có đường nào tự chuyển sang danh tính khác.
- **Rủi ro còn lại (2026-11-17, #2207):** vault giữ refresh token của **mọi** người đăng nhập SSO, theo người, sống bằng phiên SSO (không còn giới hạn theo một lượt chạy). Trong thời gian đó mọi bước L0 `item_actor_sso` đứng tên người đó ở bất kỳ lượt nào đều gọi được bằng phiên của họ. Biện pháp giảm: chỉ đọc L0, chỉ server trong pack, mã hoá trong vault, chỉ service id `system-mcp-item-actor` đọc được, TTL theo `exp`, token không vào log. Thu hồi: đăng xuất làm Keycloak kết thúc phiên ⇒ lần đổi token kế tiếp bị `invalid_grant` và kho bị xoá; access token đã cache còn dùng được tối đa tới `exp` (~5 phút). Nếu realm bật lại Revoke Refresh Token thì cách dùng chung này hỏng (worker và BFF xoay vòng lẫn nhau) ⇒ phải xem lại (spec OQ-2).
- **Vận hành:** Monitor phải có quyền xem đơn trên RSA. Nếu không, câu R-4 chỉ ra cách xử lý (cấp quyền hoặc đổi Monitor).

## Phương án đã loại

- **Mở rộng `item_actor_pat`** (thêm cờ "gửi bearer của người"): trộn hai mô hình phân quyền (PAT so với phiên SSO) vào một chiến lược, kéo theo điều kiện về đồng ý PAT tự động (`AUTO_COMMENT_CONSENT_VERSION`) mà phiên SSO không cần. Cờ ẩn làm thay đổi danh tính là kiểu silent-wrong (G0).
- **Dùng `user`**: bearer người chạy không phải người đứng tên. Trong lượt tự động, việc này gọi RSA bằng danh tính sai, trái R-3.
