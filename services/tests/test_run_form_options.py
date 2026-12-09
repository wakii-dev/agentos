"""``GET /v2/workflows/{id}/input-options`` (spec run-form-options-datepicker R-1 / R-3).

Red when: an input that declares ``x-agentos-options-from`` gets no choices (with its
hint) read AS THE CALLER through the hub; an input without a source appears; one failing
source hides another input's choices (each input carries its own Vietnamese reason); a
tool that is not a no-approval read is called; an unknown workflow is not a 404; or the
same source is called once per input instead of once per request.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token

WF_ID = "wf_run_form_options_test"
TENANT = "fptshop"
_KINDS = {"server": "hr", "tool": "hr_list_leave_kinds", "items": "/kinds",
          "value": "code", "label": "name",
          "hint": {"field": "days", "format": "tối đa {value} ngày"}}
_GROUPS = {"server": "jira", "tool": "jira_list_groups", "items": "/groups",
           "value": ".", "label": "."}
_OUTPUTS = {
    "hr_list_leave_kinds": {"kinds": [{"code": "AL", "name": "Phép năm", "days": 12},
                                      {"code": "SL", "name": "Nghỉ ốm"}]},
    "jira_list_groups": {"groups": ["bo-longchau", "bo-fptshop"]},
}


def _definition(inputs: list[dict]) -> dict:
    return {"id": WF_ID, "name": "options", "version": "1.0.0", "inputs": inputs,
            "steps": [{"id": "s1", "type": "transform", "activity": "noop",
                       "inputs": {}, "depends_on": []}]}


_INPUTS = [
    {"name": "username", "type": "string", "required": True},
    {"name": "kind", "type": "string", "label": "Loại nghỉ", "x-agentos-options-from": _KINDS},
    {"name": "group", "type": "string", "x-agentos-options-from": _GROUPS},
]


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    monkeypatch.setattr(app_module, "_store", pg_store)
    return pg_store


def _seed(store, inputs: list[dict] = _INPUTS, *, wf_id: str = WF_ID,
          tenant_id: str = TENANT) -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, tenant_id, definition_json) "
                       "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (wf_id, "options", "published", tenant_id,
                     json.dumps(_definition(inputs))))


@pytest.fixture
def tools(monkeypatch):
    from services.runtime.tools import mcp_client_hub, mcp_policy

    seen: list[dict] = []
    level = {"effects": "read"}
    failing: set[str] = set()

    def _policy(conn, *, tenant_id, server_key, tool_name):
        return SimpleNamespace(effects=level["effects"], delegation_level="L1")

    async def _call(conn, **kw):
        seen.append(kw)
        if kw["tool_name"] in failing:
            raise mcp_client_hub.McpCallError("Jira không trả lời.", reason="http")
        return SimpleNamespace(output=_OUTPUTS[kw["tool_name"]])

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", _policy)
    monkeypatch.setattr(mcp_client_hub, "call_tool", _call)
    return SimpleNamespace(seen=seen, level=level, failing=failing)


def _get(client, wf_id: str = WF_ID, user: str = "finance.lead"):
    return client.get(f"/v2/workflows/{wf_id}/input-options", headers=_bearer(user))


def test_choices_with_hints_are_read_as_the_caller_for_the_sourced_inputs_only(
        client, store, tools):
    _seed(store)
    headers = _bearer("finance.lead")
    r = client.get(f"/v2/workflows/{WF_ID}/input-options", headers=headers)
    assert r.status_code == 200, r.text
    options = r.json()["options"]
    assert set(options) == {"kind", "group"}  # username declares no source ⇒ absent
    assert options["kind"] == {"error": None, "reason": None, "choices": [
        {"value": "AL", "label": "Phép năm", "hint": "tối đa 12 ngày"},
        {"value": "SL", "label": "Nghỉ ốm", "hint": None}]}
    assert options["group"] == {"error": None, "reason": None, "choices": [
        {"value": "bo-longchau", "label": "bo-longchau", "hint": None},
        {"value": "bo-fptshop", "label": "bo-fptshop", "hint": None}]}
    by_tool = {c["tool_name"]: c for c in tools.seen}
    assert set(by_tool) == {"hr_list_leave_kinds", "jira_list_groups"}
    call = by_tool["hr_list_leave_kinds"]
    assert call["principal_sub"] == "finance.lead"
    assert call["principal_token"] == headers["Authorization"].removeprefix("Bearer ")
    assert call["tenant_id"] == TENANT and call["compiled_effects"] == "read"
    assert call["arguments"] == {}


def test_a_workflow_without_any_source_gives_an_empty_map(client, store, tools):
    _seed(store, [{"name": "username", "type": "string", "required": True}])
    r = _get(client)
    assert r.status_code == 200, r.text
    assert r.json() == {"options": {}}
    assert tools.seen == []


def test_one_failing_source_keeps_the_other_input_its_choices(client, store, tools):
    _seed(store)
    tools.failing.add("jira_list_groups")
    r = _get(client)
    assert r.status_code == 200, r.text
    options = r.json()["options"]
    assert [c["value"] for c in options["kind"]["choices"]] == ["AL", "SL"]
    assert options["kind"]["error"] is None
    assert options["group"]["choices"] == []
    assert options["group"]["error"] == (
        "Em chưa lấy được danh sách «group». Hệ thống chưa trả được dữ liệu, anh chị thử lại sau giúp em.")
    assert options["group"]["reason"] == "http"  # the hub's own CALL_REASONS code


def test_a_tool_that_is_not_a_read_is_refused_before_any_call(client, store, tools):
    _seed(store)
    tools.level["effects"] = "write"
    r = _get(client)
    assert r.status_code == 200, r.text
    options = r.json()["options"]
    for name, label in (("kind", "Loại nghỉ"), ("group", "group")):
        assert options[name]["choices"] == []
        assert options[name]["error"] == (
            f"Em chưa lấy được danh sách «{label}». "
            "Anh chị nhờ quản trị viên kiểm tra nguồn danh sách giúp em.")
        assert options[name]["reason"] == "source_invalid"
    assert tools.seen == []


def test_an_sso_sign_in_reason_is_kept_whole(client, store, tools, monkeypatch):
    from services.runtime.tools import mcp_client_hub

    _seed(store)

    async def _needs_sso(conn, **kw):
        raise mcp_client_hub.McpCallError("Anh chị đăng nhập Jira bằng SSO trước.",
                                          reason="sso_required")

    monkeypatch.setattr(mcp_client_hub, "call_tool", _needs_sso)
    options = _get(client).json()["options"]
    assert options["kind"]["error"] == "Anh chị đăng nhập Jira bằng SSO trước."
    assert options["kind"]["reason"] == "sso_required"  # #1711: the form acts on the code


def test_an_unknown_or_foreign_workflow_is_a_404(client, store, tools):
    _seed(store, wf_id="wf_other_tenant", tenant_id="longchau")
    assert _get(client, "wf_nope").status_code == 404
    assert _get(client, "wf_other_tenant").status_code == 404
    assert tools.seen == []


def test_the_same_source_on_two_inputs_is_read_once(client, store, tools):
    _seed(store, [
        {"name": "primary_group", "type": "string", "x-agentos-options-from": _GROUPS},
        {"name": "backup_group", "type": "string", "x-agentos-options-from": dict(_GROUPS)},
    ])
    r = _get(client)
    assert r.status_code == 200, r.text
    options = r.json()["options"]
    assert options["primary_group"] == options["backup_group"]
    assert [c["value"] for c in options["primary_group"]["choices"]] == [
        "bo-longchau", "bo-fptshop"]
    assert [c["tool_name"] for c in tools.seen] == ["jira_list_groups"]


def test_a_malformed_source_is_a_reason_on_that_input_only(client, store, tools):
    _seed(store, [
        {"name": "kind", "type": "string", "x-agentos-options-from": _KINDS},
        {"name": "broken", "type": "string", "x-agentos-options-from": {"tool": "x"}},
    ])
    options = _get(client).json()["options"]
    assert options["kind"]["error"] is None and len(options["kind"]["choices"]) == 2
    assert options["broken"]["choices"] == []
    assert options["broken"]["error"] == (
        "Em chưa lấy được danh sách «broken». Anh chị nhờ quản trị viên kiểm tra nguồn danh sách giúp em.")
    assert [c["tool_name"] for c in tools.seen] == ["hr_list_leave_kinds"]
