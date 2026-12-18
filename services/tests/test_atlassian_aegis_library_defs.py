"""Spec mcp-aegis-jira-confluence T-2 / R-3 / R-4 — the aegis Jira/Confluence skill library.

Pinned (red when the property is broken):
  * ``library-atlassian-aegis``: one definition = one tool = one job on the five aegis
    servers, ``mcp_<server>_<tool>``, the platform contract's labels (read L0 / write L3),
    every tool argument a declared input; ``jira_get_project_role`` (it lists every member
    of a role — data minimisation) has two jobs: ``mcp_jira_jira_get_project_role`` (every
    actor) ONLY reads a grant back after the workflow made it (R-21), and — since 1.5.0
    (spec access-request-chat-self-service R-6, OQ-13) —
    ``mcp_jira_jira_get_project_role_groups`` reads before a grant with the hub keeping only
    group actors (``keep_items``; pinned in test_project_role_groups.py); each passes the
    contract trial
    on the mock (the answer read AS THE HUB reads it: a bare array → items, a declared
    name → value map → entries, a 204 write promising no field);
  * ``entry_link_id`` (library-table): the role id is taken by NAME, deterministically; an
    unknown name gives an empty table, never a guess; ``entry_by_name`` (R-21): the actor
    whose name is the employee code just granted, the same way;
  * the follow-ups: every usage of ``jira_list_project_roles`` is followed by
    ``entry_link_id`` reading its ``items``, every usage of ``jira_get_project_role`` by
    ``entry_by_name`` reading its ``actors`` (generator, from library DATA); lint accepts a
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
SERVERS = ("jira", "confluence", "jira-write", "jira-files", "jira-files-write", "jira-admin",
           "confluence-admin", "jira-requester-read")
W6 = PACK_DIR / "ams-w6-access-config-admin.json"
ROLES = {"Administrators": "https://jira.mock.test/rest/api/2/project/TADS/role/10002",
         "Developers": "https://jira.mock.test/rest/api/2/project/TADS/role/10001"}


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _entries() -> list[dict]:
    return load_pack(PACK_ID)["skills"]


def test_no_definition_binds_a_tool_aegis_no_longer_serves():
    """aegis#546: aegis dropped confluence_add_user_to_group (groups sync from AD; the API
    answered 204 and changed nothing), so the library holds no definition that calls it:
    a workflow built from one would fail on every environment."""
    gone = {("confluence-admin", "confluence_add_user_to_group")}
    assert not [e["skill_id"] for e in _entries()
                if {(e["mcp_server"], t) for t in e["tools"]} & gone]


def _tool(server: str, tool: str) -> dict:
    doc = json.loads((ROOT / "tools" / "mcp_mock" / "fixtures" / f"{server}.json").read_text(
        encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == tool)


#: Definitions republished under a new version (a published one is immutable): get_issue
#: 1.0.1 declares the username outputs aegis already answers (GitLab #1824); 1.0.2 adds
#: ``monitor_email`` (aegis#83, GitLab #1938); get_user_access 1.0.1 adds ``email`` (aegis!108, #1942).
BUMPED = {"mcp_jira_jira_get_issue": "1.0.3", "mcp_jira_jira_get_user_access": "1.0.2",
          "mcp_jira_requester_read_jira_get_issue": "1.0.1"}  # pl (#1966)

#: Definitions APPENDED beside the published one (same skill_id, newer version, the old one
#: untouched): get_issue 1.1.0 = 1.0.3 + ``on_tool_error = degrade`` — a ticket that cannot be
#: read must not fail the whole run of SR-22.3 / SR-23.2 / SR-23.3 (#2085 review F-2).
SOFT = {("mcp_jira_jira_get_issue", "1.1.0"), ("mcp_jira_jira_get_issue", "1.2.0"),  # #2830
        ("mcp_jira_requester_read_jira_get_issue", "1.1.0"),  # ams-inc-12-1-aegis AD-12
        ("mcp_jira_files_jira_get_attachment", "1.1.0"),  # #2420: + max_px / max_bytes
        ("mcp_jira_files_jira_get_attachment", "1.2.0"),  # #3204: 1.1.0 + degrade (INC-02.1 publishes)
        ("mcp_jira_write_jira_transition", "1.1.0")}  # #3343: 1.0.0 + follow-up Start Date

#: Published definitions an APPENDED version superseded after the tool gained OPTIONAL
#: arguments (#2420, aegis#311: jira_get_attachment max_px / max_bytes): they keep binding the
#: arguments they had — a subset of the tool's, every required one — and stay untouched.
SUPERSEDED = {("mcp_jira_files_jira_get_attachment", "1.0.0")}

#: Definitions renamed because their input/output contract changed: R-20 makes a breaking
#: change a NEW skill_id (the old id stays installed for its pins), so the suffix here is
#: not a second job on the tool and the library_key stays the tool's own (GitLab #2020).
RENAMED = {"mcp_confluence_confluence_find_user_by_cql": "_by_cql"}


def test_every_definition_is_one_aegis_tool_with_the_platform_labels():
    entries = _entries()
    assert {e["mcp_server"] for e in entries} == set(SERVERS)
    for e in entries:
        server, (tool,) = e["mcp_server"], e["tools"]
        t = _tool(server, tool)
        # one tool = one job: a second job on the same tool is suffixed in both names
        job = e["skill_id"].removeprefix(f"mcp_{server.replace('-', '_')}_{tool}")
        renamed = RENAMED.get(e["skill_id"])
        assert job in ("", "_groups") or job == renamed, e["skill_id"]
        assert e["spec"]["provenance"]["library_key"] == f"mcp:{server}.{tool}" + \
            ("" if renamed else job.replace("_", "."))
        version = BUMPED.get(e["skill_id"], "1.0.0")
        if (e["skill_id"], e["version"]) in SOFT:
            version = e["version"]
        assert (e["status"], e["version"], e["credential"]) == ("published", version, "required")
        assert e["delegation_level"] == t["delegation_level"]
        (op,) = e["spec"]["operations"]
        if t["effects"] == "write":
            assert (op["kind"], e["spec"]["skill_type"], e["delegation_level"]) == \
                ("tool_call", "action", "L3")
        else:
            assert (op["kind"], op["params"]["source"], e["delegation_level"]) == \
                ("fetch", "mcp", "L0")
        props = set(t["input_schema"]["properties"])
        # a const input never reaches the tool: it fills what the hub keeps (keep_items)
        args = {i["name"] for i in e["spec"]["inputs"] if i.get("source") != "const"}
        # an argument binds the input of its own name; only a declared platform-file field
        # may be fed by a ref-named input (AD-34: the hub swaps the ref for the bytes)
        bound = {a: str(v).removeprefix("${").removesuffix("}")
                 for a, v in op["params"]["arguments"].items()}
        if (e["skill_id"], e["version"]) in SUPERSEDED:
            assert set(bound) < props and set(bound.values()) == args, e["skill_id"]
        else:
            assert set(bound) == props and set(bound.values()) == args, e["skill_id"]
        assert all(a == i or t["input_schema"]["properties"][a].get("format")
                   == "agentos-object-content" for a, i in bound.items()), e["skill_id"]
        assert (op["params"].get("keep_items") is None) == (args == {
            i["name"] for i in e["spec"]["inputs"]}), e["skill_id"]
        must = {bound[a] for a in t["input_schema"].get("required") or []}
        assert {i["name"] for i in e["spec"]["inputs"]
                if i["required"] and i["name"] in args} == must, e["skill_id"]


def test_the_role_members_read_exists_only_to_read_a_grant_back():
    """R-21: ``mcp_jira_jira_get_project_role`` answers every member of a role, so SR-10.1
    binds it ONLY after its own grant (the bindings row #4, never the look-up row #2), and
    the definition declares the follow-up that keeps just the employee code granted. The
    read BEFORE a grant is the other definition of the tool, the groups only (1.5.0)."""
    entry = next(e for e in _entries() if e["skill_id"] == "mcp_jira_jira_get_project_role")
    assert "keep_items" not in entry["spec"]["operations"][0]["params"]  # every actor
    follow = entry["spec"]["provenance"]["follow_up"]["steps"]
    assert [(s["definition"], s["suffix"], s["inputs"], s["author_inputs"]) for s in follow] == [
        ("entry_by_name", "role_actor", {"entries": "${@self.actors}"}, ["name"])]
    bindings = ROOT / "docs" / "specs" / "_tools" / "dwf-tool-bindings.json"
    rows = json.loads(bindings.read_text(encoding="utf-8"))["rows"]
    bound = {k: v for k, v in rows.items() if "jira_get_project_role" in json.dumps(v.get("tools"))}
    assert list(bound) == ["SR-10.1#4"]  # the grant row, after every write
    assert bound["SR-10.1#4"]["tools"]["jira"] == ["jira_get_project_role", "jira_get_user_access"]
    # 1.1.0 W1-01 search/update, 1.2.0 R-21, 1.3.0 W1-02 transitions (ams-w1-02-aegis),
    # 1.4.0 W1-02 edit fields + W1-01 attachment text (jira-files), 1.5.0 the groups read
    # (R-6 of the child spec) + the space existence read (R-20/G3 of the child spec),
    # 1.6.0 the attachment write (spec ams-inc-08-1-aegis T-19), 1.7.x get_issue
    # monitor_email + its skill republished as 1.0.2 (GitLab #1938), 1.8.0 the same get_issue
    # on jira-requester-read (the runner's PAT; spec ams-inc-08-1-aegis R-14), … 1.14.0 the
    # Jira image download with max_bytes/max_px from tenant_params (#2420)
    # … 1.15.0 get_issue 1.2.0 + the optional output self (#2830)
    # … 1.16.0 confluence_add_user_to_group left the pack (aegis#546)
    # … 1.17.0 + mcp_confluence_confluence_get_page@1.0.0, a soft read (#3103)
    # … 1.18.0 + mcp_confluence_confluence_search@1.0.0, a soft read without the page body (#3114)
    # … 1.19.0 mcp_jira_files_jira_get_attachment@1.2.0 = 1.1.0 + degrade (#3204, INC-02.1 publishes)
    # … 1.20.0 mcp_jira_write_jira_transition@1.1.0 = 1.0.0 + follow-up start_date_on_transition (#3343)
    assert load_pack(PACK_ID)["pack_version"] == "1.20.0"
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
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_access_grant")  # #2167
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


# ── R-21: entry_by_name — the actor named by the employee code, after the grant ───────


def _entry_by_name() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if e["skill_id"] == "entry_by_name")


def _actors(name: str) -> list[dict]:
    import pandas as pd

    from services.runtime.specs.interpreter import Interpreter

    # a role holding people AND groups (TADS "Project Developers", T-13 mock data)
    actors = _tool("jira", "jira_get_project_role")["fixture_overrides"]["10200"]["actors"]
    spec = bind_usage(_entry_by_name(), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"entries": pd.DataFrame(actors), "name": name},
        extra={"run_id": "r1", "step_id": "s1"}))
    return result.outputs["matched"].to_dict(orient="records")


def test_the_granted_actor_is_found_by_name_never_guessed(mock):
    assert trial(mock, _entry_by_name())
    assert [a["name"] for a in _actors("90011")] == ["90011"]
    assert [a["type"] for a in _actors("bo-longchau")] == ["atlassian-group-role-actor"]
    assert _actors("9001") == [] and _actors("") == []  # a prefix is not a match


def test_an_empty_role_read_back_yields_no_actor_never_an_error():
    """R-21 (review Pass 4): ``actors: []`` reaches the follow-up as a 0-column table; the
    lookup answers "nobody" (so the workflow says the grant is not seen) — no failed run."""
    import pandas as pd

    from services.runtime.specs.interpreter import Interpreter

    result = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(_entry_by_name(), {}), {"entries": pd.DataFrame([]), "name": "90001"},
        extra={"run_id": "r1", "step_id": "s1"}))
    assert len(result.outputs["matched"]) == 0


def test_the_generated_draft_follows_the_role_read_back_with_the_actor_lookup():
    """R-21: the generator inserts the follow-up after the read-back (library DATA), its
    ``entries`` bound to the read's ``actors``; the author binds ``name``."""
    steps = _sr10(json.loads((PACK_DIR / "drafts" / W6.name).read_text("utf-8")))
    follow = steps["s04f_role_actor"]
    assert follow["skill_ref"] == {"skill_id": "entry_by_name", "version": "1.0.0"}
    assert follow["depends_on"] == ["s04e_jira_get_project_role"]
    assert follow["inputs"] == {"entries": "${s04e_jira_get_project_role.actors}",
                                "name": "TODO_AUTHOR"}
    assert list(steps).index("s04e_jira_get_project_role") > list(steps).index(
        "s04c_confluence_grant_space")  # only AFTER every write (#2551: no Tailieu write)


def test_the_read_back_follow_up_is_guarded_like_the_read_it_follows():
    pack = json.loads(W6.read_text(encoding="utf-8"))
    steps = _sr10(pack)
    assert steps["s04f_role_actor"]["guard"] == steps["s04e_jira_get_project_role"]["guard"]
    # the read-back names the normalised Jira login (s00_jira_username, #1724), not the raw input
    assert steps["s04f_role_actor"]["inputs"]["name"] == (
        "${s00_jira_username.rows_derived.0.jira_username}")
    assert _lint(pack) == []
    steps["s04f_role_actor"]["guard"] = "jira_role"
    assert "guarded" in _lint(pack)[0].message


def test_the_soft_get_issue_differs_from_1_0_3_only_by_the_degrade_declaration():
    """#2085 F-2: ONE shared definition for the three ticket readers. Same inputs / outputs /
    tool / arguments as the published 1.0.3 (a contract change would be a new skill_id, R-20 —
    except one ADDED OPTIONAL output, which is a version bump: see 1.2.0 below, #2830);
    only ``on_tool_error`` (+ the sentence saying so) differs, and every other usage keeps 1.0.3."""
    by = {e["version"]: e for e in _entries() if e["skill_id"] == "mcp_jira_jira_get_issue"}
    assert sorted(by) == ["1.0.3", "1.1.0", "1.2.0"]
    hard, soft = by["1.0.3"], by["1.1.0"]
    h_op, s_op = hard["spec"]["operations"][0], soft["spec"]["operations"][0]
    assert "on_tool_error" not in h_op["params"] and s_op["params"]["on_tool_error"] == "degrade"
    assert {k: v for k, v in s_op["params"].items() if k != "on_tool_error"} == h_op["params"]
    for key in ("inputs", "outputs"):
        assert soft["spec"][key] == hard["spec"][key]
    assert (soft["mcp_server"], soft["tools"], soft["credential"], soft["delegation_level"]) == (
        hard["mcp_server"], hard["tools"], hard["credential"], hard["delegation_level"])


def test_the_soft_get_attachment_differs_from_1_1_0_only_by_the_degrade_declaration():
    """#3204 hotfix: INC-02.1 reads pictures with 1.2.0 so the usage is optional (publishes before
    the owner binds jira-files); 1.1.0 stays hard for INC-02.2 / W1-01."""
    by = {e["version"]: e for e in _entries() if e["skill_id"] == "mcp_jira_files_jira_get_attachment"}
    assert sorted(by) == ["1.0.0", "1.1.0", "1.2.0"]
    hard, soft = by["1.1.0"], by["1.2.0"]
    h_op, s_op = hard["spec"]["operations"][0], soft["spec"]["operations"][0]
    assert "on_tool_error" not in h_op["params"] and s_op["params"]["on_tool_error"] == "degrade"
    assert {k: v for k, v in s_op["params"].items() if k != "on_tool_error"} == h_op["params"]
    for key in ("inputs", "outputs"):
        assert soft["spec"][key] == hard["spec"][key]


def test_the_soft_requester_get_issue_differs_from_1_0_1_only_by_the_degrade_declaration():
    """ams-inc-12-1-aegis AD-12: the runner-PAT ticket read gets the same soft twin as
    ``mcp_jira_jira_get_issue`` 1.1.0 — same contract as the published 1.0.1, only
    ``on_tool_error`` (+ the sentence saying so) differs; 1.0.1 stays for every other usage."""
    by = {e["version"]: e for e in _entries()
          if e["skill_id"] == "mcp_jira_requester_read_jira_get_issue"}
    assert sorted(by) == ["1.0.1", "1.1.0"]
    hard, soft = by["1.0.1"], by["1.1.0"]
    h_op, s_op = hard["spec"]["operations"][0], soft["spec"]["operations"][0]
    assert "on_tool_error" not in h_op["params"] and s_op["params"]["on_tool_error"] == "degrade"
    assert {k: v for k, v in s_op["params"].items() if k != "on_tool_error"} == h_op["params"]
    for key in ("inputs", "outputs"):
        assert soft["spec"][key] == hard["spec"][key]
    assert (soft["mcp_server"], soft["tools"], soft["credential"], soft["delegation_level"],
            soft["parameters"]) == (hard["mcp_server"], hard["tools"], hard["credential"],
                                    hard["delegation_level"], hard["parameters"])
    assert soft["spec"]["mission"].startswith(hard["spec"]["mission"])


def test_get_issue_1_2_0_is_1_1_0_plus_only_the_optional_output_self():
    """#2830 (spec ams-w7-mail-send, B 2026-12-08): an ADDED OPTIONAL output is a version bump
    (R-20 still asks a new skill_id for any other contract change). 1.2.0 = 1.1.0 + ``self``
    (the issue's REST URL, aegis !514), nothing else; 1.0.3 / 1.1.0 stay for their users."""
    by = {e["version"]: e for e in _entries() if e["skill_id"] == "mcp_jira_jira_get_issue"}
    old, new = by["1.1.0"], by["1.2.0"]
    assert new["spec"]["inputs"] == old["spec"]["inputs"]
    assert [o["params"] for o in new["spec"]["operations"]] == [
        o["params"] for o in old["spec"]["operations"]]
    for key in ("mcp_server", "tools", "credential", "delegation_level", "parameters"):
        assert new[key] == old[key], key
    assert new["spec"]["outputs"] == old["spec"]["outputs"] + [{"name": "self", "type": "string"}]
    schema = _tool("jira", "jira_get_issue")["output_schema"]
    assert "self" in schema["properties"] and "self" not in (schema.get("required") or [])


def test_the_transition_1_1_0_differs_from_1_0_0_only_by_the_start_date_follow_up():
    """#3343 (spec jira-transition-start-date T-4): a published definition is immutable, so the
    follow-up rides on an APPENDED 1.1.0 — same tool, inputs, outputs, op and labels; only
    ``provenance.follow_up`` is new (lint holds every version of the skill to it, D-5)."""
    by = {e["version"]: e for e in _entries() if e["skill_id"] == "mcp_jira_write_jira_transition"}
    assert sorted(by) == ["1.0.0", "1.1.0"]
    old, new = copy.deepcopy(by["1.0.0"]), copy.deepcopy(by["1.1.0"])
    assert "follow_up" not in old["spec"]["provenance"]
    follow = new["spec"]["provenance"].pop("follow_up")
    assert follow["id"] == "start_date_on_transition"
    assert [s["definition"] for s in follow["steps"]] == [
        "clock_now", "start_date_stamp", "mcp_jira_write_jira_update_issue"]
    new["version"] = old["version"]
    assert new == old
