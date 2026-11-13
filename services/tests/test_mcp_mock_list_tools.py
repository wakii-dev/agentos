"""The aegis list tools + TADS-like role data in the shared MCP mock (spec
access-request-chat-self-service R-6 / T-13, live probe 2026-10-28).

Four read tools aegis serves (``jira_list_groups``, ``jira_list_projects``,
``confluence_list_groups``, ``confluence_list_spaces``) answer in the shape seen live, and the
generic ``fixture_filter`` (``answers.apply_filter``, declaration checked by
``contract.check_fixture_filter``) narrows a list by an argument the way the real system does,
so "an unknown space" reads as empty, never as the whole list. Role data follows TADS:
"Project Developers" holds 4 group actors + people, "Administrators" holds
``jira-administrators``. Split from ``test_mcp_mock_contract.py`` (test size budget); reuses its
``mock_pkg`` fixture and ``_hub_view``.
"""
from __future__ import annotations

import copy

import jsonschema
import pytest

from services.tests.test_mcp_mock_contract import _hub_view, mock_pkg  # noqa: F401 - fixture

TADS_GROUPS = ["bo-fptshop", "bo-ketoan-longchau", "bo-longchau", "DX all team"]
GROUP_ACTOR, USER_ACTOR = "atlassian-group-role-actor", "atlassian-user-role-actor"


def _tool(mock_pkg, server: str, name: str) -> dict:
    return next(t for t in mock_pkg.load_fixture(server)["tools"] if t["name"] == name)


def _call(mock_pkg, server: str, name: str, args: dict):
    out = mock_pkg.run_call(mock_pkg.MockState(server), server, name, args,
                            idempotency_key=None).output
    schema = _tool(mock_pkg, server, name)["output_schema"]
    jsonschema.validate(_hub_view(out, schema), schema)  # what the hub validates
    return out


# ── the generic list filter ──────────────────────────────────────────────────────────


def test_jira_group_search_matches_part_of_the_name_ignoring_case(mock_pkg):
    """Live: 194 groups, ``query="bo"`` ⇒ 9 groups incl. the three BO groups. Red when
    ``apply_filter`` is removed (the full list would come back)."""
    every = _call(mock_pkg, "jira", "jira_list_groups", {})
    assert every["total"] == len(every["groups"]) > 9
    bo = _call(mock_pkg, "jira", "jira_list_groups", {"query": "bo"})
    assert bo["total"] == len(bo["groups"]) == 9
    assert {"bo-fptshop", "bo-longchau", "bo-ketoan-longchau"} <= set(bo["groups"])
    assert _call(mock_pkg, "jira", "jira_list_groups", {"query": "BO"}) == bo
    assert _call(mock_pkg, "jira", "jira_list_groups", {"query": "ketoan"})["groups"] == [
        "bo-ketoan-longchau", "bo-ketoan-fptshop"]
    assert _call(mock_pkg, "jira", "jira_list_groups", {"query": ""}) == every
    assert _call(mock_pkg, "jira", "jira_list_groups", {"query": "khong-co"}) == {
        "total": 0, "groups": []}


def test_an_unknown_confluence_space_is_empty_never_the_whole_list(mock_pkg):
    """``confluence_list_spaces(space_key=…)`` is how a derived space is checked to exist
    (R-5/R-6): a known key ⇒ that one space; an unknown key ⇒ ``spaces: []``, ``size: 0``;
    no key ⇒ every space. ``equals`` is exact (no case folding)."""
    one = _call(mock_pkg, "confluence", "confluence_list_spaces", {"space_key": "MAUSPACE"})
    assert one == {"start": 0, "size": 1, "spaces": [
        {"key": "MAUSPACE", "name": "Không gian mẫu", "type": "global",
         "url": "/spaces/MAUSPACE/overview"}]}
    for unknown in ("KHONGCO", "mauspace"):
        none = _call(mock_pkg, "confluence", "confluence_list_spaces", {"space_key": unknown})
        assert none == {"start": 0, "size": 0, "spaces": []}, unknown
    every = _call(mock_pkg, "confluence", "confluence_list_spaces", {})
    assert every["size"] == len(every["spaces"]) > 1
    assert all(s["url"] == f"/spaces/{s['key']}/overview" for s in every["spaces"])


def test_a_filter_never_rewrites_a_tool_error_or_an_unfiltered_answer(mock_pkg):
    from tools.mcp_mock.answers import apply_filter

    entry = {"fixture_filter": {"argument": "q", "list": "groups", "match": "substring"}}
    error = {"$tool_error": "call failed, status: 500"}
    assert apply_filter(entry, {"q": "x"}, error) is error
    answer = {"total": 2, "groups": ["a", "b"]}
    assert apply_filter(entry, {}, answer) is answer
    assert apply_filter({}, {"q": "a"}, answer) is answer
    bare = {"fixture_filter": {"argument": "q", "list": "items", "match": "equals"}}
    assert apply_filter(bare, {"q": "b"}, ["a", "b"]) == ["b"]  # a bare-array answer


def _filtered_tool() -> dict:
    return {"name": "list_x", "description": "Danh sách mẫu để kiểm bộ lọc.", "effects": "read",
            "delegation_level": "L0", "idempotency": "none",
            "input_schema": {"type": "object", "additionalProperties": False,
                             "properties": {"q": {"type": "string"}}},
            "output_schema": {"type": "object"},
            "fixtures": {"default": {"size": 1, "rows": [{"key": "A"}], "names": ["a"]}},
            "fixture_filter": {"argument": "q", "list": "rows", "field": "key",
                               "match": "equals"}}


@pytest.mark.parametrize(("change", "says"), [
    ({"argument": "nope"}, "is not an input"),
    ({"match": "regex"}, "match must be one of"),
    ({"list": "missing"}, "no non-empty list"),
    ({"field": "nope"}, "a list of objects needs a field"),
    ({"list": "names"}, "a list of strings takes no field"),
    ({"extra": 1}, "keys must be"),
])
def test_a_malformed_filter_declaration_fails_loud(mock_pkg, change, says):
    from tools.mcp_mock.contract import FixtureContractError, validate_fixture

    good = {"server_key": "mau", "wire": {"annotations": False, "output_schema": False,
                                          "structured_content": False},
            "tools": [_filtered_tool()]}
    validate_fixture(good)
    bad = copy.deepcopy(good)
    bad["tools"][0]["fixture_filter"].update(change)
    with pytest.raises(FixtureContractError, match=says):
        validate_fixture(bad)


# ── the shapes seen live (2026-10-28) ─────────────────────────────────────────────


def test_jira_projects_is_a_json_array_the_hub_reads_as_items(mock_pkg):
    out = _call(mock_pkg, "jira", "jira_list_projects", {})
    assert isinstance(out, list)
    assert set(out[0]) == {"id", "key", "name", "type", "archived"}
    assert "TADS" in [p["key"] for p in _hub_view(out)["items"]]


def test_confluence_groups_page_includes_the_system_groups(mock_pkg):
    out = _call(mock_pkg, "confluence", "confluence_list_groups", {"limit": 50, "start": 0})
    assert out["start"] == 0 and out["size"] == len(out["groups"])
    assert {"account operators", "administrators"} <= set(out["groups"])


# ── TADS-like role data ──────────────────────────────────────────────────────────


def _roles(mock_pkg, project: str) -> dict[str, dict]:
    """role name → that role's answer, as a reader of project ``project`` sees it."""
    listed = _call(mock_pkg, "jira", "jira_list_project_roles", {"project_key": project})
    return {name: _call(mock_pkg, "jira", "jira_get_project_role",
                        {"project_key": project, "role_id": url.rsplit("/", 1)[-1]})
            for name, url in listed.items()}


def test_tads_groups_stand_in_project_developers_and_admin_in_administrators(mock_pkg):
    roles = _roles(mock_pkg, "TADS")
    assert list(roles) == ["Administrators", "Developers", "Project Developers", "Users"]
    groups = {name: [a["name"] for a in r["actors"] if a["type"] == GROUP_ACTOR]
              for name, r in roles.items()}
    assert groups == {"Administrators": ["jira-administrators"], "Developers": [],
                      "Project Developers": TADS_GROUPS, "Users": []}
    dev = roles["Project Developers"]
    assert dev["id"] == 10200 and any(a["type"] == USER_ACTOR for a in dev["actors"])
    assert {a["type"] for r in roles.values() for a in r["actors"]} == {GROUP_ACTOR, USER_ACTOR}
    # the 1.6.0 read-back role is unchanged: Developers 10001 lists the person 90002
    assert [a["name"] for a in roles["Developers"]["actors"]] == ["90002"]


@pytest.mark.parametrize(("project", "groups"), [("MAUUSR", []), ("MAUONE", ["mau-trien-khai"])])
def test_a_project_without_or_with_one_group_actor(mock_pkg, project, groups):
    roles = _roles(mock_pkg, project)
    assert roles and "Developers" not in roles
    assert [a["name"] for r in roles.values() for a in r["actors"]
            if a["type"] == GROUP_ACTOR] == groups
