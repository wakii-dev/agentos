"""The Atlassian servers of ``dwf_catalog.SERVERS`` (Jira, Confluence through aegis), split off
so the catalog keeps its size budget. Same tuple shape; the order is kept by ``*ATLASSIAN_SERVERS``.
"""
from __future__ import annotations

R, W = "read", "write"
ATLASSIAN_SERVERS: list[tuple[str, str, str, str, list[tuple]]] = [
    ("jira", "Jira (đọc)", "cả hai", "runner_pat (PAT Jira của người chạy — BYOT)", [
        ("jira_get_issue", R, "L0", "issue_key", "key, summary, issuetype, status, assignee, assignee_name, reporter, reporter_name, monitor, monitor_name, …, comments[{author, author_name, created, body}], attachments[], links[]"),
        ("jira_get_user_access", R, "L0", "username", "name, display_name, active, groups[] ({} = chưa có tài khoản)"),
        ("jira_list_project_roles", R, "L0", "project_key", "items[{key: tên vai trò, value: liên kết …/role/<id>}]"),
        ("jira_search", R, "L0", "jql, max_results?", "total, issues[{key, summary, status, priority, assignee, assignee_name, assignee_email, reporter, updated, duedate}]"),
        ("jira_get_project_role", R, "L0", "project_key, role_id", "id, name, actors[{type, name, display_name}] — chỉ đọc lại sau khi cấp (R-21)"),
        # spec ams-w1-02-aegis T-1 (WF-W1-02 Open → Confirm, id lấy theo tên bước)
        ("jira_get_transitions", R, "L0", "issue_key", "items[{id, name, to}]"),
        ("jira_get_edit_fields", R, "L0", "issue_key", "items[{id, name, schema_type, allowed_values[{id, value}]}]"),  # WF-W1-02 PL/Chuỗi/Monitor
    ]),
    ("jira-requester-read", "Jira — đọc ticket bằng PAT của người hỏi", "cả hai", "runner_pat (PAT Jira của người hỏi — BYOT)", [("jira_get_issue", R, "L0", "issue_key", "key, summary, issuetype, status, … (cùng hợp đồng jira.jira_get_issue)")]),  # access-request-chat-self-service R-21
    ("jira-files", "Jira — tệp đính kèm", "cả hai", "runner_pat (PAT Jira của người chạy — BYOT)", [  # WF-W1-01 đọc tệp văn bản, ≤1MB
        ("jira_get_attachment", R, "L0", "attachment_id", "attachment_id, filename, mime_type, size_bytes, encoding (text|base64), text|base64, truncated"),
    ]),
    ("jira-files-write", "Jira — đính kèm tệp", "cả hai", "approver_pat (PAT Jira của người duyệt — BYOT)", [  # spec ams-inc-08-1-aegis T-19
        ("jira_add_attachment", W, "L3", "issue_key, filename, mime?, content_base64 (trong nền tảng là ref, hub đổi sang base64, ≤5MB)", "attachments[{id, filename, size, mime}]"),
    ]),
    ("confluence", "Confluence (đọc)", "cả hai", "runner_pat (PAT Confluence của người chạy — BYOT)", [
        ("confluence_get_user_groups", R, "L0", "username", "items[] (rỗng = chưa có tài khoản)"),
        ("confluence_find_user", R, "L0", "cql (type=user and user=\"<username>\")", "size, users[] (0 = chưa đăng nhập Confluence lần nào — R-25)"),
        ("confluence_list_spaces", R, "L0", "space_key?, type?, limit?, start?", "start, size, spaces[{key, name, type, url}] (rỗng = không có space đó)"),
        # spec ams-sr10-access-split R-2/R-7/R-8 (aegis #307): quyền space theo userKey + hạn chế trang
        ("confluence_get_space_permissions", R, "L0", "space_key", "permissions[{operation{targetType, operationKey}, subject{type, userKey|name}}]"),
        # #3103: SR-10.1 đọc space của trang trong link rút gọn bằng PAT chủ quy trình (đọc mềm)
        ("confluence_get_page", R, "L0", "page_id", "id, title, space, version, body"),
        # #3114: SR-10.1 lấy space bằng CQL `id = <page_id>` (không có nội dung trang)
        ("confluence_search", R, "L0", "cql, limit?", "size, results[{id, title, type, space, url}]"),
        ("confluence_get_user_by_username", R, "L0", "username", "username, userKey (found=false = không có tài khoản)"),
        ("confluence_get_page_read_restrictions", R, "L0", "page_id, start?, limit?", "operation, restrictions{user{results[{username, userKey}], start, size, limit}, group{results[{name}], start, size, limit}} (aegis #307 fix3 select)"),
        ("confluence_get_page_relevant_view_restrictions", R, "L0", "page_id, start?, limit?", "viewContentRestrictions{results[{operation, restrictions{user{results[{username, userKey}], …}, group{results[{name}], …}}}], start, size, limit} (kể cả kế thừa; aegis #307 fix3 select)"),
    ]),
    ("jira-write", "Jira (ghi)", "cả hai", "runner_pat (PAT Jira của người chạy — BYOT)", [
        ("jira_add_comment", W, "L3", "issue_key, comment_body", "id, created"),
        ("jira_update_issue", W, "L3", "issue_key, fields{id trường: giá trị}", "(trống — 204)"),
        ("jira_transition", W, "L3", "issue_key, transition_id", "(trống — 204)"),
    ]),
    ("jira-admin", "Jira (quản trị quyền)", "cả hai", "approver_pat (PAT Jira của người duyệt — BYOT)", [
        ("jira_add_user_to_project_role", W, "L3", "project_key, role_id, username", "id, name, actors[]"),
        ("jira_add_user_to_group", W, "L3", "group, username", "name, users"),
    ]),
    ("confluence-admin", "Confluence (quản trị quyền)", "cả hai", "approver_pat (PAT Confluence của người duyệt — BYOT)", [
        ("confluence_add_user_to_group", W, "L3", "username, group", "(không nội dung — 204)"),
        ("confluence_grant_user_space_permissions", W, "L3", "space_key, user_key, operations[{targetType, operationKey}] (D-8: chỉ space.read, page/blogpost/comment/attachment.create)", "(không nội dung — 204; kiểm lại bằng confluence_get_space_permissions)"),
    ]),
]
