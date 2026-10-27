"""Spec mcp-aegis-jira-confluence T-2 / R-3 / R-4 — the aegis Jira/Confluence skill library.

Pinned (red when the property is broken):
  * ``library-atlassian-aegis``: one definition = one tool = one job on the five aegis
    servers, ``mcp_<server>_<tool>``, the platform contract's labels (read L0 / write L3),
    every tool argument a declared input; no definition for ``jira_get_project_role``
    (it lists every member of a role — data minimisation); each passes the contract trial
    on the mock (the answer read AS THE HUB reads it: a bare array → items, a declared
    name → value map → entries, a 204 write promising no field);
  * ``entry_link_id`` (library-table): the role id is taken by NAME, deterministically; an
    unknown name gives an empty table, never a guess;
  * the role-id follow-up: every usage of ``jira_list_project_roles`` is followed by
    ``entry_link_id`` reading its ``items`` (generator, from library DATA); lint accepts the
    follow-up guarded exactly like the read it follows and refuses any other guard.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path

import pytest

from services.runtime.skills.contract_trial import bind_usage, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
sys.path[:0] = [str(ROOT / "scripts")]

PACK_ID = "library-atlassian-aegis"
SERVERS = ("jira", "confluence", "jira-write", "jira-admin", "confluence-admin")
W6 = PACK_DIR / "ams-w6-access-config-admin.json"
ROLES = {"Administrators": "https://jira.mock.test/rest/api/2/project/TADS/role/10002",
         "Developers": "https://jira.mock.test/rest/api/2/project/TADS/role/10001"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entries() -> list[dict]:
    return load_pack(PACK_ID)["skills"]


def _tool(server: str, tool: str) -> dict:
    doc = json.loads((ROOT / "tools" / "mcp_mock" / "fixtures" / f"{server}.json").read_text(
        encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == tool)


def test_every_definition_is_one_aegis_tool_with_the_platform_labels():
    entries = _entries()
    assert {e["mcp_server"] for e in entries} == set(SERVERS)
    for e in entries:
        server, (tool,) = e["mcp_server"], e["tools"]
        t = _tool(server, tool)
        assert e["skill_id"] == f"mcp_{server.replace('-', '_')}_{tool}"
        assert e["spec"]["provenance"]["library_key"] == f"mcp:{server}.{tool}"
        assert (e["status"], e["version"], e["credential"]) == ("published", "1.0.0", "required")
        assert e["delegation_level"] == t["delegation_level"]
        (op,) = e["spec"]["operations"]
        if t["effects"] == "write":
            assert (op["kind"], e["spec"]["skill_type"], e["delegation_level"]) == \
                ("tool_call", "action", "L3")
        else:
            assert (op["kind"], op["params"]["source"], e["delegation_level"]) == \
                ("fetch", "mcp", "L0")
        props = set(t["input_schema"]["properties"])
        assert set(op["params"]["arguments"]) == props == {i["name"] for i in e["spec"]["inputs"]}
        must = set(t["input_schema"].get("required") or [])
        assert {i["name"] for i in e["spec"]["inputs"] if i["required"]} == must, e["skill_id"]


def test_no_definition_lists_the_members_of_a_role():
    assert "jira_get_project_role" not in {t for e in _entries() for t in e["tools"]}
    assert load_pack(PACK_ID)["deployment"] == {"kind": "ho_shared",
                                                "tenants": ["fptshop", "long_chau"]}


@pytest.mark.parametrize("skill_id", [e["skill_id"] for e in _entries()])
def test_definition_contract_on_the_mock(mock, skill_id):
    entry = next(e for e in _entries() if e["skill_id"] == skill_id)
    assert trial(mock, entry)


def test_a_list_and_a_name_map_are_trialled_as_the_hub_reads_them(mock):
    """confluence_get_user_groups answers a bare array, jira_list_project_roles a name →
    link map: both reach output_schema as the hub's view, so their outputs exist."""
    by_id = {e["skill_id"]: e for e in _entries()}
    for sid in ("mcp_confluence_confluence_get_user_groups", "mcp_jira_jira_list_project_roles"):
        assert [o["name"] for o in by_id[sid]["spec"]["outputs"]] == ["items"]
        assert trial(mock, by_id[sid])
    broken = copy.deepcopy(by_id["mcp_jira_jira_get_user_access"])
    broken["spec"]["outputs"].append({"name": "first_login_at", "type": "string"})
    with pytest.raises(Exception, match="first_login_at"):  # not in the aegis contract
        trial(mock, broken)


# ── entry_link_id: the role id by name ───────────────────────────────────────


def _entry_link_id() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if e["skill_id"] == "entry_link_id")


def _pick(name: str) -> list[dict]:
    import pandas as pd

    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.tools.mcp_wire import contract_view

    entries = contract_view(ROLES, _tool("jira", "jira_list_project_roles")["output_schema"])
    spec = bind_usage(_entry_link_id(), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"entries": pd.DataFrame(entries["items"]), "key": name},
        extra={"run_id": "r1", "step_id": "s1"}))
    return result.outputs["matched"].to_dict(orient="records")


def test_the_role_id_is_taken_by_name(mock):
    assert trial(mock, _entry_link_id())
    assert [r["id"] for r in _pick("Developers")] == ["10001"]
    assert [r["id"] for r in _pick("Administrators")] == ["10002"]


def test_an_unknown_role_name_gives_nothing_never_a_guess():
    assert _pick("Developer") == [] and _pick("") == []


# ── the follow-up: generated from library data, guarded like the read ────────


def _sr10(pack: dict) -> dict[str, dict]:
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_10_1")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_the_generated_draft_follows_the_roles_read_with_the_id_lookup():
    steps = _sr10(json.loads((PACK_DIR / "drafts" / W6.name).read_text("utf-8")))
    follow = steps["s02c_role_id"]
    assert follow["skill_ref"] == {"skill_id": "entry_link_id", "version": "1.0.0"}
    assert follow["depends_on"] == ["s02b_jira_list_project_roles"]
    assert follow["inputs"] == {"entries": "${s02b_jira_list_project_roles.items}",
                                "key": "TODO_AUTHOR"}  # the author binds the role name


def _lint(pack: dict) -> list:
    import pack_lint
    from _pack_lint_context import build_context

    return [f for f in pack_lint.lint_pack(pack, build_context()) if f.check == "follow_up"]


def test_a_follow_up_guarded_like_its_read_lints_and_any_other_guard_is_refused():
    pack = json.loads(W6.read_text(encoding="utf-8"))
    steps = _sr10(pack)
    assert steps["s02c_role_id"]["guard"] == steps["s02b_jira_list_project_roles"]["guard"]
    assert _lint(pack) == []
    steps["s02c_role_id"]["guard"] = "jira_role"  # could skip on its own
    assert "guarded" in _lint(pack)[0].message
    steps["s02c_role_id"].pop("guard")  # never skipped: still fine
    assert _lint(pack) == []
