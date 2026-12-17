"""Spec access-request-chat-self-service R-6 / T-14 (OQ-13) — the library step that
suggests Jira groups from a project's roles, with no person ever stored.

``project_role_groups`` is three usages of the shared library, no SR-10.1 code:

1. ``mcp_jira_jira_list_project_roles`` (project_key) → ``items`` + ``found`` (an unknown
   project is aegis's 404 tool error = the contract's absent answer);
2. ``entry_link_ids`` (library-table) → every role except the excluded names, with its id
   (the LAST path segment of the role link);
3. ``mcp_jira_jira_get_project_role_groups`` once per role (step ``for_each``, ``max_items``
   = the cap) — its read op declares ``keep_items`` so the HUB keeps only group actors minus
   ``exclude_groups``, each as ``{group, role}``, before the ledger / audit / step output;
   ``for_each.gather`` flattens them into ``candidates`` and ``groups``.

Pinned (red when the property is broken): the TADS-like mock gives exactly the 4 groups;
the exclusion lists are data (changing them changes the result); a project with no group
actor gives none; an unknown project ``found = false``; over the cap the step fails loud and
reads no role; no person code/name in any step output, ledger row or audit event.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.runtime import step_for_each as fe
from services.runtime.ai.mcp_step import McpStepError, compile_mcp_step
from services.runtime.tools import mcp_keep_items as keep
from services.runtime.workforce_seed import load_pack
from services.tests import _golden_fake_engine as G

ROOT = Path(__file__).resolve().parents[2]
W6 = G.PACKS / "ams-w6-access-config-admin.json"
GROUPS_DEF = "mcp_jira_jira_get_project_role_groups"
TADS_GROUPS = ["bo-fptshop", "bo-ketoan-longchau", "bo-longchau", "DX all team"]
#: every synthetic person of the jira mock's role answers (codes + display names)
PERSON = re.compile(r"\b900\d\d\b|Nhân viên Mẫu|Quản trị Mẫu|atlassian-user-role-actor")


def _jira_tool(name: str) -> dict:
    doc = json.loads((ROOT / "tools" / "mcp_mock" / "fixtures" / "jira.json").read_text("utf-8"))
    return next(t for t in doc["tools"] if t["name"] == name)


def _role(role_id: str) -> dict:
    return copy.deepcopy(_jira_tool("jira_get_project_role")["fixture_overrides"][role_id])


def _groups_entry() -> dict:
    return next(e for e in load_pack("library-atlassian-aegis")["skills"]
                if e["skill_id"] == GROUPS_DEF)


def _declared_keep() -> dict:
    return _groups_entry()["spec"]["operations"][0]["params"]["keep_items"]


def _bound(exclude: list[str]) -> dict:
    return {**_declared_keep(), "drop": {"name": exclude}}


# ── the hub's minimisation rule (pure) ───────────────────────────────────────


def test_the_declared_projection_keeps_only_the_groups_of_a_role():
    out = keep.apply(_role("10200"), _bound([]))
    assert out["actors"] == [{"group": g, "role": "Project Developers"} for g in TADS_GROUPS]
    assert (out["id"], out["name"]) == (10200, "Project Developers")
    assert not PERSON.search(json.dumps(out, ensure_ascii=False))


def test_the_excluded_groups_are_data_and_compare_case_insensitively():
    admins = _role("10002")  # jira-administrators + a person
    assert keep.apply(admins, _bound([]))["actors"] == [
        {"group": "jira-administrators", "role": "Administrators"}]
    assert keep.apply(admins, _bound(["JIRA-Administrators"]))["actors"] == []
    some = keep.apply(_role("10200"), _bound(["bo-fptshop", "DX all team"]))
    assert [a["group"] for a in some["actors"]] == ["bo-ketoan-longchau", "bo-longchau"]


def test_an_actor_of_an_undeclared_kind_is_dropped_never_kept_by_default():
    role = _role("10200")
    role["actors"] += [{"type": "atlassian-robot-role-actor", "name": "bot"}, "not-an-object"]
    assert len(keep.apply(role, _bound([]))["actors"]) == 4


def test_an_empty_role_and_an_absent_field_keep_nothing_without_error():
    assert keep.apply(_role("10000"), _bound([]))["actors"] == []
    assert keep.apply({"id": 1, "name": "X"}, _bound([]))["actors"] == []
    assert keep.apply({"id": 1, "actors": None}, _bound([]))["actors"] == []


@pytest.mark.parametrize("bad, words", [
    ({"field": "actors"}, "where"),
    ({"field": "actors", "where": {"type": []}}, "keep nothing"),
    ({"field": "actors", "where": {"type": ["g"]}, "extra": 1}, "unknown"),
    ({"field": "actors", "where": {"type": ["g"]}, "select": {"g": "a b"}}, "select"),
    ({"field": "actors", "where": {"type": "${not_bound}"}}, "list of texts"),
])
def test_a_bad_declaration_fails_loud(bad, words):
    with pytest.raises(keep.KeepItemsError, match=words):
        keep.apply({"actors": []}, bad)


def test_an_answer_whose_field_is_not_a_list_fails_loud():
    with pytest.raises(keep.KeepItemsError, match="not a list"):
        keep.apply({"actors": {"name": "x"}}, _bound([]))


def test_a_value_list_may_stay_a_ref_only_while_it_is_a_definition():
    assert keep.problems(_declared_keep()) == []  # ${exclude_groups}: a usage fills it
    assert keep.problems(_declared_keep(), bound=True)


# ── the definitions: data, one job each, compiled by the one seam ────────────


def test_the_groups_definition_names_no_group_and_keeps_groups_only():
    entry = _groups_entry()
    declared = _declared_keep()
    assert declared["where"] == {"type": ["atlassian-group-role-actor"]}
    assert declared["drop"] == {"name": "${exclude_groups}"}
    assert declared["select"] == {"group": "name", "role": "/name"}  # no display_name kept
    text = json.dumps(entry, ensure_ascii=False)
    assert not any(g in text for g in [*TADS_GROUPS, "jira-administrators"])
    assert "follow_up" not in entry["spec"]["provenance"]  # nothing person-shaped to read
    assert load_pack("library-atlassian-aegis")["pack_version"] == "1.16.0"  # … 1.16.0 confluence add-to-group gone (aegis#546)
    assert load_pack("library-table")["pack_version"] == "1.34.0"  # see test_s2b_library_defs for the history


def test_production_code_names_no_group_or_role():
    names = [*TADS_GROUPS, "jira-administrators", "Project Developers", "Administrators"]
    for path in ("services/runtime/tools/mcp_keep_items.py", "services/runtime/step_for_each.py",
                 "services/runtime/ai/mcp_step.py", "services/runtime/tools/mcp_client_hub.py"):
        source = (ROOT / path).read_text("utf-8")
        assert not [n for n in names if n in source], path


def _spec(**params) -> dict:
    from services.runtime.skills.contract_trial import bind_usage

    return bind_usage(_groups_entry(), {"project_key": "${jira_project}",
                                        "role_id": "${role.id}", **params})


def test_the_build_carries_the_projection_into_the_call():
    step = compile_mcp_step({"id": "s03", "type": "ai_generated",
                             "config": {"skill_spec": _spec(exclude_groups=["x-admins"])}})
    assert step["activity"] == "mcp_call"
    assert step["inputs"]["keep_items"] == _bound(["x-admins"])


def test_the_build_refuses_a_projection_on_a_write_or_a_bad_one_or_an_authored_one():
    spec = _spec(exclude_groups=[])
    spec["operations"][0]["params"]["keep_items"] = {"field": "actors"}
    with pytest.raises(McpStepError, match="where"):
        compile_mcp_step({"id": "s", "type": "ai_generated", "config": {"skill_spec": spec}})
    write = copy.deepcopy(spec)
    write["skill_type"] = "action"
    write["operations"][0].update(kind="tool_call", params={
        "server": "jira-admin", "tool": "jira_add_user_to_group", "keep_items": _bound([])})
    with pytest.raises(McpStepError, match="READ"):
        compile_mcp_step({"id": "s", "type": "ai_generated", "config": {"skill_spec": write}})
    with pytest.raises(McpStepError, match="reserved"):  # a usage cannot widen what is kept
        compile_mcp_step({"id": "s", "type": "ai_generated", "inputs": {"keep_items": {}},
                          "config": {"skill_spec": _spec(exclude_groups=[])}})


# ── step for_each: the cap, the gather, a table step's rows ──────────────────


def test_gather_flattens_the_items_distinct_and_in_order():
    results = [("succeeded", {"actors": [{"group": "a", "role": "R1"}]}, None),
               ("failed", None, "boom"),
               ("succeeded", {"actors": [{"group": "a", "role": "R2"}, {"group": "b",
                                                                      "role": "R2"}]}, None),
               ("succeeded", {"actors": []}, None)]
    got = fe.collect(results, {"candidates": "actors", "groups": "actors.*.group"})
    assert got["groups"] == ["a", "b"]
    assert [c["role"] for c in got["candidates"]] == ["R1", "R2", "R2"]
    assert fe.collect([], {"groups": "actors.*.group"})["groups"] == []


@pytest.mark.parametrize("gather", [[], {"items": "x"}, {"Bad": "x"}, {"ok": "a..b"}, {"ok": 1}])
def test_a_bad_gather_is_refused(gather):
    step = {"id": "s", "type": "activity", "for_each": {"over": "${a.b}", "gather": gather}}
    assert fe.config_problems(step)


def test_for_each_reads_the_rows_of_a_table_step_envelope():
    envelope = {"__kind__": "agentos.frame_envelope/v1", "columns": ["id"],
                "records": [{"id": "1"}, {"id": "2"}]}
    step = {"id": "s", "type": "activity", "for_each": {"over": "${t.kept}"}}
    from services.runtime.executor import _resolve_value

    assert fe.resolve_items(step, {"t": {"kept": envelope}}, _resolve_value) == [
        {"id": "1"}, {"id": "2"}]


def test_a_list_read_from_a_skipped_step_is_nothing_due():
    """T-8: both engines resolve ``over`` before the guard; a list produced by a step the
    run SKIPPED is empty (count 0), a missing ref or a non-list still fails loud."""
    from services.runtime.executor import _resolve_value

    step = {"id": "s", "type": "activity", "for_each": {"over": "${t.kept}"}}
    assert fe.resolve_items(step, {"t": {"skipped": True, "guard": "x"}}, _resolve_value) == []
    for vars_ in ({}, {"t": {"kept": None}}, {"t": {"kept": "x"}}):
        with pytest.raises(fe.ForEachError, match="not a list"):
            fe.resolve_items(step, vars_, _resolve_value)


# ── the step run end to end on the golden engine (the mock = TADS live shapes) ─


def _pack(exclude_roles: list[str], exclude_groups: list[str], cap: int = 10) -> dict:
    pack = json.loads(W6.read_text("utf-8"))
    wf = copy.deepcopy(next(w for w in pack["workflows"] if w["id"] == "wf_ams_sr_10_1"))
    wf["definition"]["inputs"] = [{"name": "jira_project", "type": "string",
                                   "required": True, "label": "Project"}]
    wf["definition"]["steps"] = [
        {"id": "s01_roles", "type": "ai_generated", "title": "Vai trò của project",
         "skill_ref": {"skill_id": "mcp_jira_jira_list_project_roles", "version": "1.0.0"},
         "params": {"project_key": "${jira_project}"}},
        {"id": "s02_role_ids", "type": "ai_generated", "title": "Vai trò cần đọc",
         "depends_on": ["s01_roles"],
         "skill_ref": {"skill_id": "entry_link_ids", "version": "1.0.0"},
         "inputs": {"entries": "${s01_roles.items}"}, "params": {"exclude": exclude_roles}},
        {"id": "s03_role_groups", "type": "ai_generated", "title": "Group của từng vai",
         "depends_on": ["s02_role_ids"],
         "skill_ref": {"skill_id": GROUPS_DEF, "version": "1.0.0"},
         "params": {"project_key": "${jira_project}", "role_id": "${role.id}",
                    "exclude_groups": exclude_groups},
         "for_each": {"over": "${s02_role_ids.kept}", "as": "role", "max_items": cap,
                      "gather": {"candidates": "actors", "groups": "actors.*.group"}}},
    ]
    pack["workflows"] = [wf]
    pack["deployment"].pop("workflow_tenants", None)
    return pack


def _run(project: str, **kw) -> tuple[dict, G.GoldenMocks]:
    compiled = G.compile_workflows(_pack(**kw), tenant="fptshop")
    mocks = G.GoldenMocks({})
    engine = G.GoldenEngine(compiled, mocks, tenant="fptshop")
    (wid,) = compiled
    started = engine._start({"workflow_id": wid, "inputs": {"jira_project": project}},
                            "finance.lead")
    return engine.runs[started.json()["run_id"]], mocks


ADMIN = {"exclude_roles": ["Administrators"], "exclude_groups": ["jira-administrators"]}


def test_tads_suggests_exactly_the_four_groups_and_stores_no_person():
    run, _ = _run("TADS", **ADMIN)
    assert run["status"] == "succeeded", run["error"]
    out = run["outputs"]
    assert out["s01_roles"]["found"] is True
    assert out["s03_role_groups"]["groups"] == TADS_GROUPS
    assert out["s03_role_groups"]["candidates"] == [
        {"group": g, "role": "Project Developers"} for g in TADS_GROUPS]
    assert out["s03_role_groups"]["count"] == 3  # Administrators never read
    shown = json.dumps([run["outputs"], run["steps"]], ensure_ascii=False)
    assert not PERSON.search(shown), PERSON.findall(shown)
    assert "jira-administrators" not in shown


def test_the_exclusion_lists_are_data_changing_them_changes_the_result():
    run, _ = _run("TADS", exclude_roles=["Users"], exclude_groups=["jira-administrators"])
    assert run["outputs"]["s03_role_groups"]["groups"] == TADS_GROUPS  # admin group dropped
    run, _ = _run("TADS", exclude_roles=["Users"], exclude_groups=[])
    assert run["outputs"]["s03_role_groups"]["groups"] == ["jira-administrators", *TADS_GROUPS]
    assert not PERSON.search(json.dumps(run["outputs"], ensure_ascii=False))


def test_a_project_without_a_group_actor_suggests_none_and_one_group_suggests_it():
    run, _ = _run("MAUUSR", **ADMIN)
    assert run["status"] == "succeeded"
    assert run["outputs"]["s03_role_groups"]["candidates"] == []
    assert not PERSON.search(json.dumps(run["outputs"], ensure_ascii=False))
    run, _ = _run("MAUONE", **ADMIN)
    assert run["outputs"]["s03_role_groups"]["groups"] == ["mau-trien-khai"]


def test_an_unknown_project_is_not_found_and_reads_no_role():
    run, mocks = _run("NOPE", **ADMIN)
    assert run["status"] == "succeeded", run["error"]
    assert run["outputs"]["s01_roles"] == {"items": [], "found": False}
    assert run["outputs"]["s03_role_groups"]["count"] == 0
    assert run["outputs"]["s03_role_groups"]["candidates"] == []
    assert "jira_get_project_role" not in json.dumps(mocks.state("jira").stats())


def test_over_the_cap_the_step_fails_loud_and_reads_no_role():
    run, mocks = _run("TADS", **ADMIN, cap=2)  # 3 roles left after the exclusion
    assert run["status"] == "failed"
    assert "more than max_items 2" in run["error"] and "nothing was run" in run["error"]
    assert "jira_get_project_role" not in json.dumps(mocks.state("jira").stats())


# ── the activity tier: the ledger and the audit never see a dropped actor (PG) ─


@pytest.fixture
def seeded(pg_store):
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to

    tool = _jira_tool("jira_get_project_role")
    with pg_store._conn() as conn:
        apply_to(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, "
                " token_strategy, delegation_level, timeout_s) "
                "VALUES ('mcps_j', 'fptshop', 'jira', 'http://jira.svc.cluster.local:8000', "
                " 'user', 'L0', 30)")
            cur.execute(
                "INSERT INTO mcp_server_tools (id, tenant_id, server_key, tool_name, "
                " input_schema, output_schema, effects, delegation_level, idempotency) "
                "VALUES ('mcpt_j', 'fptshop', 'jira', 'jira_get_project_role', %s::jsonb, "
                " %s::jsonb, 'read', 'L0', 'none')",
                (json.dumps(tool["input_schema"]), json.dumps(tool["output_schema"])))
        conn.commit()
    mcp_policy.invalidate_policy_cache()
    return pg_store


@pytest.fixture
def gateway(monkeypatch):
    from services.runtime.tools import http_gateway
    from services.runtime.tools.http_gateway import HttpFetchResult

    async def _fake(client, method, url, **kwargs):
        return HttpFetchResult(status_code=200, body=json.dumps(_role("10200")).encode())

    monkeypatch.setattr(http_gateway, "fetch", _fake)


async def _activity(store, step_id: str, keep_items: dict | None) -> dict:
    from services.runtime.activities.mcp_call import mcp_call

    extra = {"keep_items": keep_items} if keep_items is not None else {}
    return await mcp_call(
        {"store": store, "run_id": "run_1", "initiator": "finance.lead",
         "vars": {"chain": "fptshop"}, "principal_token": "usertok"},
        run_id="run_1", step_id=step_id, server="jira", tool="jira_get_project_role",
        arguments={"project_key": "TADS", "role_id": "10200"}, idempotency="none",
        compiled_effects="read", **extra)


def _stored(store, step_id: str) -> str:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT response_redacted FROM tool_invocations "
                                     "WHERE step_id = %s", (step_id,))
        events = store._fetchall(conn, "SELECT payload_json FROM audit_events "
                                       "WHERE event_type = 'tool.call.succeeded'", ())
    mine = [e["payload_json"] for e in events
            if (e["payload_json"].get("response") or {}) == rows[0]["response_redacted"]]
    return json.dumps([rows, mine], ensure_ascii=False, default=str)


@pytest.mark.asyncio
async def test_the_hub_drops_the_people_before_the_ledger_and_the_audit(seeded, gateway):
    result = await _activity(seeded, "s03_role_groups[0]", _bound(["jira-administrators"]))
    assert [a["group"] for a in result["actors"]] == TADS_GROUPS
    stored = _stored(seeded, "s03_role_groups[0]")
    assert "bo-longchau" in stored and "atlassian-user-role-actor" not in stored
    assert not PERSON.search(json.dumps(result, ensure_ascii=False, default=str))


@pytest.mark.asyncio
async def test_without_the_projection_the_read_back_keeps_every_actor(seeded, gateway):
    """The read-back (``mcp_jira_jira_get_project_role``, R-21) declares nothing: every
    actor reaches the step — which is why the pre-grant read must declare it."""
    result = await _activity(seeded, "s04e_read_back", None)
    assert {a["type"] for a in result["actors"]} == {"atlassian-group-role-actor",
                                                     "atlassian-user-role-actor"}
    assert "atlassian-user-role-actor" in _stored(seeded, "s04e_read_back")
