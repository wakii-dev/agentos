"""Handler behaviour against the local fake Jira/Confluence (no network): owner-PAT
handling (R-6/R-9), egress refusals (R-12), and the ported tool semantics."""
from __future__ import annotations

import base64
import json

import mcp_conformance as checker
import pytest
from fake_atlassian import (
    ART,
    GATEWAY_JWT,
    JIRA,
    JIRA_PAT,
    PNG,
    WIKI,
    WIKI_PAT,
    FakeAtlassian,
    with_owner_headers,
)


@pytest.fixture
def fake() -> FakeAtlassian:
    return FakeAtlassian()


def _client(serve, fake, **headers) -> checker.Client:
    return checker.Client(f"{serve(with_owner_headers(fake.app(), **headers))}/mcp",
                          GATEWAY_JWT, 10)


def _call(client, name, args):
    _, resp = client.rpc("tools/call", {"name": name, "arguments": args})
    return resp["result"]


def _ok(result):
    assert result["isError"] is False, result
    return result["structuredContent"]


def _code(result):
    assert result["isError"] is True, result
    return result["_meta"]["io.agentos/error"]["code"]


# ── owner PAT (skill_owner_secret) ───────────────────────────────────────────


def test_owner_pat_not_gateway_bearer_is_sent_to_jira(serve, fake):
    _ok(_call(_client(serve, fake), "jira_get_issue", {"issue_key": "AMS-101"}))
    assert [r.headers["authorization"] for r in fake.hits(JIRA)] == [f"Bearer {JIRA_PAT}"]


def test_missing_jira_header_fails_closed_before_any_upstream_call(serve, fake):
    client = _client(serve, fake, jira=None)
    for name, args in [("jira_get_issue", {"issue_key": "AMS-101"}),
                       ("jira_add_comment", {"issue_key": "AMS-101", "comment_body": "x"}),
                       ("add_attachment", {"issue_key": "AMS-101", "filename": "a.png",
                                           "artifact_ref": f"https://{ART}/a?s=1",
                                           "mime_type": "image/png"})]:
        result = _call(client, name, args)
        assert _code(result) == "upstream_unauthorized"
        assert "X-Jira-Token" in result["content"][0]["text"]
    assert fake.calls == []  # no Jira call, and the artifact was not even fetched


def test_jira_pat_does_not_open_confluence(serve, fake):
    client = _client(serve, fake, confluence=None)
    assert _code(_call(client, "get_confluence_page", {"page_id": "700001"})) == \
        "upstream_unauthorized"
    assert _code(_call(client, "get_user_access", {"username": "u1", "space_key": "AMS"})) == \
        "upstream_unauthorized"
    assert fake.hits(WIKI) == []


def test_rejected_pat_maps_to_upstream_unauthorized_without_echoing_it(serve, fake):
    result = _call(_client(serve, fake, jira="pat-wrong-0002"), "jira_get_issue",
                   {"issue_key": "AMS-101"})
    assert _code(result) == "upstream_unauthorized"
    assert "pat-wrong-0002" not in json.dumps(result)


# ── egress (R-12) ────────────────────────────────────────────────────────────


def test_attachment_link_off_the_jira_origin_is_never_fetched(serve, fake):
    result = _call(_client(serve, fake), "jira_get_attachment",
                   {"issue_key": "AMS-101", "attachment_id": "9003"})
    assert _code(result) == "upstream_bad_response"
    assert all(r.url.host == JIRA for r in fake.calls)
    assert not any(r.url.path.startswith("/latest") for r in fake.calls)


def test_artifact_ref_off_the_artifact_origin_is_refused(serve, fake):
    result = _call(_client(serve, fake), "add_attachment", {
        "issue_key": "AMS-101", "artifact_ref": "https://evil.test/x.png",
        "filename": "x.png", "mime_type": "image/png"})
    assert _code(result) == "invalid_arguments"
    assert fake.calls == []


def test_artifact_fetch_carries_no_credential_and_upload_uses_pat(serve, fake):
    out = _ok(_call(_client(serve, fake), "add_attachment", {
        "issue_key": "AMS-101", "artifact_ref": f"https://{ART}/bucket/k.png?X-Sig=abc",
        "filename": "bang-chung.png", "mime_type": "image/png"}))
    assert out == {"attachment_id": "9100"}
    art, = fake.hits(ART)
    assert "authorization" not in art.headers and art.url.params["X-Sig"] == "abc"
    up, = fake.hits(JIRA)
    assert up.headers["x-atlassian-token"] == "no-check"
    assert up.headers["authorization"] == f"Bearer {JIRA_PAT}"
    assert b'filename="bang-chung.png"' in up.content


# ── ported Jira semantics ────────────────────────────────────────────────────


def test_search_keyword_becomes_escaped_text_jql(serve, fake):
    out = _ok(_call(_client(serve, fake), "jira_search", {"query": 'lỗi "thanh toán"'}))
    assert out["total"] == 1 and out["issues"][0]["key"] == "AMS-101"
    assert fake.calls[0].url.params["jql"] == 'text ~ "lỗi \\"thanh toán\\"" ORDER BY updated DESC'


def test_get_issue_maps_fields_comments_attachments_links(serve, fake):
    out = _ok(_call(_client(serve, fake), "jira_get_issue", {"issue_key": "AMS-101"}))
    assert out["fields"]["custom"] == {"customfield_10100": {"name": "Chuỗi", "value": "Mẫu"}}
    assert out["fields"]["assignee"] == "nv.mau01"
    assert out["comments"][0]["id"] == "5001"
    assert [a["id"] for a in out["attachments"]] == ["9001", "9002", "9003"]
    assert out["links"] == [{"type": "Blocks", "direction": "outward", "issue_key": "AMS-7"}]


def test_attachment_text_and_base64(serve, fake):
    client = _client(serve, fake)
    png = _ok(_call(client, "jira_get_attachment", {"issue_key": "AMS-101",
                                                    "attachment_id": "9001"}))
    assert png["encoding"] == "base64" and base64.b64decode(png["base64"]) == PNG
    txt = _ok(_call(client, "jira_get_attachment", {"issue_key": "AMS-101",
                                                    "attachment_id": "9002"}))
    assert txt["encoding"] == "text" and txt["text"] == "dòng log 1\n"
    assert _code(_call(client, "jira_get_attachment", {"issue_key": "AMS-101",
                                                       "attachment_id": "1"})) == "not_found"


def test_update_issue_builds_rest_payload(serve, fake):
    out = _ok(_call(_client(serve, fake), "jira_update_issue", {"issue_key": "AMS-101", "fields": {
        "assignee": "nv.mau03", "duedate": "2026-11-01",
        "custom_fields": {"customfield_10100": {"value": "Mẫu"}}}}))
    assert out["updated"] == ["assignee", "customfield_10100", "duedate"]
    body = json.loads(fake.calls[-1].content)
    assert body == {"fields": {"assignee": {"name": "nv.mau03"}, "duedate": "2026-11-01",
                               "customfield_10100": {"value": "Mẫu"}}}


def test_transition_by_name_and_unknown_name_is_conflict(serve, fake):
    client = _client(serve, fake)
    out = _ok(_call(client, "jira_transition", {"issue_key": "AMS-101",
                                                "transition_name": "START progress"}))
    assert out == {"issue_key": "AMS-101", "status": "In Progress"}
    assert json.loads(fake.calls[-1].content) == {"transition": {"id": "21"}}
    before = len(fake.calls)
    result = _call(client, "jira_transition", {"issue_key": "AMS-101", "transition_name": "Done"})
    assert _code(result) == "conflict" and "Start Progress" in result["content"][0]["text"]
    assert [r.method for r in fake.calls[before:]] == ["GET"]  # nothing was posted


@pytest.mark.parametrize("newer", [True, False])
def test_list_project_fields_newer_and_legacy_createmeta(serve, newer):
    fake = FakeAtlassian(newer_createmeta=newer)
    out = _ok(_call(_client(serve, fake), "jira_list_project_fields",
                    {"project_key": "AMS", "issue_type": "Incident"}))
    assert out["fields"][0] == {"id": "summary", "name": "Summary", "required": True,
                                "schema_type": "string", "allowed_values": []}
    assert (len(out["fields"]) == 2) is newer


def test_create_issue_payload(serve, fake):
    out = _ok(_call(_client(serve, fake), "jira_create_issue", {
        "project_key": "AMS", "issue_type": "Incident", "summary": "Lệch quỹ mẫu",
        "fields": {"labels": ["payment"]}}))
    assert out == {"issue_key": "AMS-102", "issue_id": "20002"}
    assert json.loads(fake.calls[-1].content)["fields"] == {
        "labels": ["payment"], "project": {"key": "AMS"}, "issuetype": {"name": "Incident"},
        "summary": "Lệch quỹ mẫu"}


def test_create_issue_top_level_labels_merge_with_fields_labels(serve, fake):
    """``labels`` is a first-class argument (a library usage can fill it): it lands in the
    Jira ``fields.labels``, united with ``fields.labels`` in order, never repeated."""
    client = _client(serve, fake)
    _ok(_call(client, "jira_create_issue", {
        "project_key": "TADS", "issue_type": "Incident", "summary": "Lệch quỹ mẫu",
        "labels": ["Payment"]}))
    assert json.loads(fake.calls[-1].content)["fields"]["labels"] == ["Payment"]
    _ok(_call(client, "jira_create_issue", {
        "project_key": "TADS", "issue_type": "Incident", "summary": "Lệch quỹ mẫu",
        "labels": ["Payment", "BCQ"], "fields": {"labels": ["BCQ", "monitor"]}}))
    assert json.loads(fake.calls[-1].content)["fields"]["labels"] == ["BCQ", "monitor",
                                                                      "Payment"]
    bad = _call(client, "jira_create_issue", {
        "project_key": "TADS", "issue_type": "Incident", "summary": "x",
        "labels": ["has space"]})
    assert _code(bad) == "invalid_arguments"


def test_write_is_not_retried_on_503(serve, fake):
    fake.status[("POST", "/rest/api/2/issue/AMS-101/comment")] = 503
    result = _call(_client(serve, fake), "jira_add_comment",
                   {"issue_key": "AMS-101", "comment_body": "x"})
    assert _code(result) == "upstream_unavailable"
    assert len(fake.calls) == 1


# ── Confluence + access tools ────────────────────────────────────────────────


def test_confluence_page_by_id_and_by_title(serve, fake):
    client = _client(serve, fake)
    by_id = _ok(_call(client, "get_confluence_page", {"page_id": "700001"}))
    assert by_id["text"] == "Quy trình\nBước 1: tạo ticket" and by_id["version"] == 3
    by_title = _ok(_call(client, "get_confluence_page", {"title": "Hướng dẫn mẫu",
                                                         "space": "AMS"}))
    assert by_title["page_id"] == "700001"
    assert {r.headers["authorization"] for r in fake.hits(WIKI)} == {f"Bearer {WIKI_PAT}"}


def test_update_page_bumps_version_with_artifact_body(serve, fake):
    out = _ok(_call(_client(serve, fake), "update_page", {
        "page_id": "700001", "body_ref": f"https://{ART}/b/p.html?sig=1"}))
    assert out == {"page_id": "700001", "version": 4}
    put = fake.calls[-1]
    assert put.method == "PUT" and json.loads(put.content)["body"]["storage"]["value"] == \
        "<p>Trang mẫu</p>"
    assert "authorization" not in fake.hits(ART)[0].headers


def test_user_access_on_both_systems(serve, fake):
    client = _client(serve, fake)
    assert _ok(_call(client, "get_user_access", {"username": "nv.mau01",
                                                 "project_key": "AMS"})) == {
        "system": "jira", "account_status": "active", "first_login_at": None,
        "groups": ["jira-users"]}
    cf = _ok(_call(client, "get_user_access", {"username": "nv.mau01", "space_key": "AMS"}))
    assert cf["system"] == "confluence" and cf["groups"] == ["confluence-users"]


def test_grant_on_jira_and_refused_on_confluence(serve, fake):
    client = _client(serve, fake)
    out = _ok(_call(client, "grant_user_access", {"username": "nv.mau01", "group": "jira-users",
                                                  "project_key": "AMS"}))
    assert out["granted"] is True
    assert json.loads(fake.calls[-1].content) == {"name": "nv.mau01"}
    before = len(fake.calls)
    assert _code(_call(client, "grant_user_access", {
        "username": "nv.mau01", "group": "g", "space_key": "AMS"})) == "upstream_forbidden"
    assert len(fake.calls) == before


def test_access_tools_need_exactly_one_scope(serve, fake):
    client = _client(serve, fake)
    assert _code(_call(client, "get_user_access", {"username": "u", "project_key": "AMS",
                                                   "space_key": "AMS"})) == "invalid_arguments"
    assert _code(_call(client, "get_user_access", {"username": "u"})) == "invalid_arguments"
    assert fake.calls == []
