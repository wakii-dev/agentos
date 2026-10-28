# ADR-0099 — Tự phục vụ xin quyền Jira/Confluence: bước ĐỌC dùng kết nối chủ quy trình, bước GHI vẫn dùng PAT người duyệt

**Status:** Proposed — chờ B (Builder) ký
**Date:** 2026-10-28
**Proposer:** kỹ sư tích hợp MCP (owner chọn phương án A trong phiên test kind, 2026-10-28)
**BMAD Delegation Level:** L3 (đổi danh tính gọi hệ thống ngoài; mọi bước ghi vẫn sau phiếu duyệt L3)
**Affected pillars / streams:** Security (danh tính MCP) · Governance (HITL) · Tool (`mcp_credentials_resolve`, `mcp_credential_gate`)
**Related:** spec `access-request-chat-self-service` (OQ-4, R-7, R-17) · spec `mcp-aegis-jira-confluence` R-11 (BYOT) · ADR-0095 (MCP nội bộ qua aegis)

---

## Context

Spec cha `mcp-aegis-jira-confluence` R-11 (BYOT): mỗi bước Jira/Confluence dùng PAT của chính người đang hành động — bước **đọc** + bình luận: người chạy quy trình (`runner_pat`); bước **cấp quyền** sau duyệt: người duyệt (`approver_pat`).

Khi test kind 2026-10-28 (`run_1b4f64cd055f4a35`), lượt chạy tự phục vụ qua chat dừng ngay bước đọc đầu tiên (`s02a_jira_get_user_access`): *"Anh/chị … chưa đăng ký PAT Jira"*. Người dùng non-tech — nhất là nhân viên mới chưa từng vào Jira, hoặc người xin hộ — không có PAT, nên mục tiêu "chỉ chat là xin được quyền" không đạt. OQ-4 giai đoạn 2 (danh tính dịch vụ chỉ-đọc do aegis cấp) phụ thuộc team aegis.

## Decision

- Trong quy trình SR-10.1 (và mọi quy trình tự phục vụ khai giống vậy — đây là DỮ LIỆU của pack, không phải code), các bước **chỉ đọc** trước và sau phiếu duyệt — tra tài khoản/group (`jira_get_user_access`, `confluence_get_user_groups`), vai trò project (`jira_list_project_roles`, `jira_get_project_role[_groups]`), đọc lại xác nhận sau khi cấp — dùng chiến lược có sẵn của nền tảng **`skill_owner_secret`**: kết nối do **chủ quy trình** (team AMS) đăng ký một lần và gắn vào từng bước, như kết nối Tailieu hiện nay (`mcp_credential_gate` chặn phát hành khi chưa gắn).
- **Các bước ghi Jira/Confluence** (`jira_add_user_to_group`, `jira_add_user_to_project_role`, `confluence_add_user_to_group`) **giữ** `approver_pat`: chạy sau phiếu duyệt L3, bằng PAT của chính AMS duyệt. Server `jira`/`confluence` dùng kết nối chủ quy trình chỉ cho tool đọc. Bình luận lên ticket xin quyền của AMS (khi có) giữ nguyên chiến lược hiện tại (`runner_pat`).
- **Ngoại lệ có sẵn, không do ADR này:** bước ghi Tailieu (`doc-library.grant_user_access`) đã chạy bằng kết nối chủ quy trình (`skill_owner_secret`) từ spec cha `mcp-aegis-jira-confluence` R-4; vẫn sau phiếu duyệt L3.
- Không thêm cơ chế mới; không đổi mặc định cho quy trình khác.

## Consequences

- Người xin **không cần PAT**; chỉ cần tài khoản Jira/Confluence đã tồn tại (đăng nhập lần đầu — điều kiện nghiệp vụ sẵn có).
- **Rủi ro còn lại (thêm):** bước ghi Tailieu dùng kết nối chủ quy trình (spec cha R-4) nên lần cấp Tailieu đứng tên chủ quy trình, không phải AMS duyệt — audit vẫn ghi người duyệt của phiếu.
- **Rủi ro còn lại:** các lần đọc mang PAT của tài khoản AMS (chủ quy trình), không phải của người xin — người xin gián tiếp "nhìn" được group/vai trò của tài khoản họ nhập (đúng thứ họ cần để xin quyền). Giảm thiểu: chỉ đọc đúng tài khoản được nhập; tên người trong vai trò project bị bỏ ở tầng hub trước khi lưu (OQ-13); mỗi lần gọi có audit + `tool_invocations`; tool đọc chỉ ở mức không cần duyệt.
- Vận hành: chủ quy trình W6 trên CI (team AMS) đăng ký PAT Jira + Confluence **chỉ-đọc nếu Jira/Confluence cho phép phạm vi đó**, rồi gắn vào các bước đọc; hết hạn PAT ⇒ cổng phát hành / chạy báo rõ (fail loud), không âm thầm.
- Lối thoát: khi aegis cấp danh tính dịch vụ chỉ-đọc (OQ-4 giai đoạn 2), đổi chiến lược của các bước đọc trong pack — không đổi code.
- Lệch spec cha R-11 ⇒ spec cha ghi chú trỏ về ADR này.
