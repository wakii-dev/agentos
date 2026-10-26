"""jira-confluence passes the AgentOS MCP conformance checker in --strict mode, as a mock
and against a faked Jira/Confluence (shared contract test of the template, adapted only
in SAMPLES and in adding the owner PAT headers the platform client hub inserts)."""
from __future__ import annotations

import mcp_conformance as checker
import server as jc
from fake_atlassian import ART, FakeAtlassian, with_owner_headers

SAMPLES = {
    "jira_search": {"jql": "project = AMS AND status = Open", "top_k": 5},
    "jira_get_issue": {"issue_key": "AMS-101"},
    "jira_get_attachment": {"issue_key": "AMS-101", "attachment_id": "9001"},
    "jira_add_comment": {"issue_key": "AMS-101", "comment_body": "Đã kiểm tra (mẫu)."},
    "jira_update_issue": {"issue_key": "AMS-101", "fields": {"labels": ["payment"]}},
    "jira_transition": {"issue_key": "AMS-101", "transition_name": "start progress"},
    "jira_list_project_fields": {"project_key": "AMS", "issue_type": "Incident"},
    "jira_create_issue": {"project_key": "AMS", "issue_type": "Incident", "summary": "Mẫu"},
    "get_confluence_page": {"page_id": "700001"},
    "add_attachment": {"issue_key": "AMS-101", "artifact_ref": f"https://{ART}/b/k.png?sig=x",
                       "filename": "bang-chung.png", "mime_type": "image/png"},
    "get_user_access": {"username": "nv.mau01", "project_key": "AMS"},
    "grant_user_access": {"username": "nv.mau01", "group": "jira-users", "project_key": "AMS"},
    "update_page": {"page_id": "700001", "body_ref": f"https://{ART}/b/page.html?sig=x"},
}


def _run(url: str) -> checker.Report:
    return checker.run(f"{url}/mcp", server_key="jira-confluence", token="conformance-token",
                       strict=True, probe_writes=True, samples=SAMPLES,
                       descriptor_schema=checker.find_descriptor_schema(None))


def _assert_clean(report: checker.Report) -> None:
    failed = [f"{c.id} {c.tool}: {c.message}" for c in report.checks if c.level != checker.PASS]
    assert not failed, failed


def test_samples_cover_every_tool():
    assert set(SAMPLES) == set(jc.load_catalog(jc.CATALOG_PATH).tools)


def test_mock_mode_is_conformant(serve):
    _assert_clean(_run(serve(jc.create_app(mock=True))))


def test_real_mode_is_conformant(serve):
    _assert_clean(_run(serve(with_owner_headers(FakeAtlassian().app()))))
