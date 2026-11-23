# Kiểm DB dev EKS (Claude, 2026-11-20)
- workflows.domain: mọi wf_ams% = 'ams' (77 dòng) → R-6 theo domain dùng được.
- run_steps của s01a_jira_get_issue: skill_id NULL và inputs_json NULL ở 4127/4127 dòng; outputs_json CÓ monitor_email, monitor_name.
- tool_invocations cùng run: step_id=s01a_jira_get_issue, server_key=jira, tool_name=jira_get_issue, skill_id=mcp_jira_jira_get_issue, request_redacted={"issue_key": "TADS-67321"}.
⇒ Nguồn Monitor: tìm step_id trong tool_invocations (skill_id='mcp_jira_jira_get_issue' AND request_redacted->>'issue_key'=item_key, status succeeded, run gốc) rồi đọc run_steps.outputs_json (run_id, step_id) → monitor_email/monitor_name. KHÔNG lọc run_steps.skill_id/inputs_json.
