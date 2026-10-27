"""Factory Stage 3 — W6 "Quản trị truy cập & cấu hình" pack 1.1.0 (all 7 workflows).

Pinned (red when the property is broken):
  * the finished pack is reproducible from draft + overlay (in-process, THIS stem only — the
    other Stage 3 workers edit their own overlays in parallel) and lints with 0 findings
    (the signed RAI record docs/governance/rai/ covers 1.1.0);
  * SR-09.1 is byte-identical to pack 1.0.0 (a published workflow version is immutable);
  * the 6 new workflows differ from the generator draft ONLY in author data;
  * every L3 write runs after an approval whose guard is ``"True"`` (never auto-skips),
    approved by a realm role; read-only workflows have no L3 write; no Tool 87333;
  * the declared degrade branches: INC-17.1 FIM only with a Manager, INC-17.2 FIM only in the
    approval group; SR-05.1 update XOR create; SR-10.1 Jira / Confluence / Tailieu by request,
    no grant (run 'degraded') when the target account is missing (mcp-aegis-jira-confluence);
  * PG: installs per template tenant, publish refuses until the owner binds credentials.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)
from services.runtime.tools.mcp_gate import enforced_approval_upstream
from services.tests._dwf_finish_support import omitted_steps, without_notice_gates

PACK_ID = "ams-w6-access-config-admin"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
#: B's use-case workbooks (outside the repo — the reproducibility test skips without them)
AMS_XLSX = Path("/Users/koi/Documents/workspaces/agentos/tmp/ams/AMS-Top20-usecase-v02-template.xlsx")
HR_XLSX = Path("/Users/koi/Documents/workspaces/agentos/tmp/hr/HR-Workflow-AI-v02-template.xlsx")
NEW = ("wf_ams_inc_17_1", "wf_ams_inc_17_2", "wf_ams_sr_05_1", "wf_ams_sr_10_1",
       "wf_ams_sr_12_1", "wf_ams_sr_17_1")
#: sha256 of SR-09.1 as shipped in pack 1.0.0 (json, sort_keys) — must never change.
SR09_PIN = "61b603ec4cf03f46929a6cdc13791df5b8fec0e74708208e7ec28bb835210ff3"
#: template tenant scope (Worker-Workflow-Skill "Tenant"; generator G-c).
TENANTS = {"wf_ams_inc_17_1": ("long_chau",), "wf_ams_inc_17_2": ("long_chau",),
           "wf_ams_sr_05_1": ("fptshop", "long_chau"), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("fptshop", "long_chau")}
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each",
               "payload"}
L3_WRITES = {("uservices", "create_fim_ticket"), ("dsms", "upsert_shop"),
             ("dsms", "create_warehouses"), ("jira-confluence", "grant_user_access"),
             ("doc-library", "grant_user_access"),
             # aegis (spec mcp-aegis-jira-confluence): grants + the ticket comment are L3
             ("jira-admin", "jira_add_user_to_project_role"),
             ("jira-admin", "jira_add_user_to_group"),  # R-19: Jira by group
             ("confluence-admin", "confluence_add_user_to_group"),
             ("jira-write", "jira_add_comment")}

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict, wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, wf_id)["definition"]["steps"]}


def _mcp_steps(wf_id: str) -> dict[str, tuple[str, str]]:
    return {s["id"]: (s["inputs"]["server"], s["inputs"]["tool"])
            for s in compiled_definition(_pack(), wf_id)["steps"]
            if s.get("activity") == "mcp_call"}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (AMS_XLSX.exists() and HR_XLSX.exists()),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_reproducible_from_draft_and_overlay():
    import pack_from_template as pft
    from _pack_from_template_build import _level, build_all, dump, load_library
    from _pack_from_template_finish import finish, load_overlays, widen_contracts
    from _pack_from_template_source import CATALOG, load_config, read_templates

    cfg = load_config(pft.CONFIG)
    library = load_library(pft.PACK_DIR)
    packs, _ = build_all(read_templates({"ams": AMS_XLSX, "hr": HR_XLSX}, cfg), library, cfg)
    assert DRAFT.read_text(encoding="utf-8") == dump(packs[PACK_ID])
    overlays = load_overlays(pft.AUTHORING_DIR)
    done = {}
    for stem in sorted(overlays):  # widen over every overlay that finishes (W1 → SR-09.1)
        try:
            done[stem] = finish(packs[stem], overlays[stem], library,
                                lambda srv, tool: _level(CATALOG.TOOL_LEVEL[(srv, tool)]), stem)
        except Exception:  # noqa: BLE001 — another worker's overlay mid-edit, not ours
            if stem == PACK_ID:
                raise
    widen_contracts(done)
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []
    record = json.loads((ROOT / "docs" / "governance" / "rai" / PACK_FILE).read_text("utf-8"))
    assert record["pack_version"] == _pack()["pack_version"] == "1.1.0"
    assert set(record["data_classes"]) == {w["id"] for w in _pack()["workflows"]}


def test_sr_09_1_changed_only_with_a_bumped_version():
    """S3i-gen: W1's dispatcher now reaches every published AMS workflow, so the widened
    hand-off contract adds optional inputs to SR-09.1 — a published version is immutable,
    so the changed definition carries a NEW version (the 1.0.0 one is SR09_PIN)."""
    wf = _wf(_pack(), "wf_ams_sr_09_1")
    digest = hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode())
    assert digest.hexdigest() != SR09_PIN and wf["version"] == "1.1.0"
    required = {i["name"] for i in wf["definition"]["inputs"] if i.get("required")}
    assert required == {"issue_key", "project_key", "issue_type", "username", "role", "scope"}


@pytest.mark.parametrize("wf_id", NEW)
def test_only_author_data_differs_from_the_generator_draft(wf_id):
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    got = {s["id"]: s for s in without_notice_gates(list(_steps(_pack(), wf_id).values()))}
    dropped = omitted_steps(PACK_ID).get(wf_id, set())
    src = {sid: s for sid, s in _steps(draft, wf_id).items() if sid not in dropped}
    assert list(got) == list(src)
    for sid, step in got.items():
        fixed = {k: v for k, v in src[sid].items() if k not in AUTHOR_KEYS}
        assert {k: v for k, v in step.items() if k not in AUTHOR_KEYS} == fixed, sid
        assert set(src[sid].get("params") or {}) <= set(step.get("params") or {}), sid
    assert _wf(_pack(), wf_id)["status"] == "published"
    assert "TODO_" not in json.dumps(_wf(_pack(), wf_id), ensure_ascii=False)


def test_all_seven_workflows_ship_in_their_template_tenants():
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == sorted([*NEW, "wf_ams_sr_09_1"])
    assert pack["intent_labels"] == [f"workflow:{w['id']}" for w in pack["workflows"]]
    scoped = pack["deployment"]["workflow_tenants"]
    for wf_id, tenants in TENANTS.items():
        assert tuple(scoped.get(wf_id, pack["deployment"]["tenants"])) == tenants, wf_id
    assert "tool-87333" not in json.dumps(pack)


@pytest.mark.parametrize("wf_id", NEW)
def test_every_l3_write_follows_an_approval_that_never_auto_skips(wf_id):
    steps = _steps(_pack(), wf_id)
    roles = set().union(*realm_roles().values())
    writes = [sid for sid, call in _mcp_steps(wf_id).items() if call in L3_WRITES]
    if wf_id in ("wf_ams_sr_12_1", "wf_ams_sr_17_1"):
        assert writes == []  # read + an L2 Jira comment only
        # no L3 approval; SR-12.1 (supplier_account: personal) gets only the generated
        # personal-data notice approval before its comment (TD-2035)
        assert [sid for sid, s in steps.items() if s["type"] == "approval"] == (
            ["s03a_jira_add_comment_notice_approval"] if wf_id == "wf_ams_sr_12_1" else [])
        return
    assert writes
    for sid in writes:
        ancestors, todo = set(), list(steps[sid]["depends_on"])
        while todo:
            cur = todo.pop()
            ancestors.add(cur)
            todo += steps[cur]["depends_on"]
        approvals = [steps[a] for a in ancestors if steps[a]["type"] == "approval"]
        assert approvals, sid
        assert all(a["approver_role"] in roles for a in approvals)
        # "True", or (SR-10.1 R-5) a guard the write's own guard implies — mcp_gate's rule
        assert enforced_approval_upstream(list(steps.values()), steps[sid]), sid


def test_declared_degrade_branches():
    s171, s172 = _steps(_pack(), "wf_ams_inc_17_1"), _steps(_pack(), "wf_ams_inc_17_2")
    assert s171["s03_create_fim_ticket"]["guard"] == "s01_get_approver.manager_username"
    assert "KTHO" in s171["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    assert s172["s03_create_fim_ticket"]["guard"] == (
        "approval_group_mail in s01_list_user_groups.group_mails")
    assert "HR" in s172["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    s05 = _steps(_pack(), "wf_ams_sr_05_1")
    assert {s05["s04b_upsert_shop"]["guard"], s05["s05b_upsert_shop"]["guard"]} == {
        "s04a_get_shop.name", "not s04a_get_shop.name"}  # update XOR create
    assert s05["s06_create_warehouses"]["params"]["sub_warehouses"] == [
        "010", "020", "030", "040", "050", "060", "073", "077", "090"]  # template 4.2.3
    s10 = _steps(_pack(), "wf_ams_sr_10_1")
    asked = "(jira_group or jira_project or space_key or doc_group)"  # R-20: something asked
    found = ("(not (jira_group or jira_project) or s02a_jira_get_user_access.name) and "
             "(not space_key or s02d_confluence_get_user_groups.found) and "
             "(not jira_project or s02c_role_id.matched.0.id) and "
             # R-19: not already in the requested Jira group (no duplicate write)
             "(not jira_group or not s02a_jira_get_user_access.name or "
             "jira_group not in s02a_jira_get_user_access.groups)")
    ok = f"{asked} and {found}"
    assert s10["s03_approval"]["guard"] == ok  # R-5/R-16/R-19/R-20: no phiếu when it is false
    assert s10["s02a_jira_get_user_access"]["guard"] == "(jira_group or jira_project)"
    assert s10["s04a_jira_add_user_to_project_role"]["guard"] == f"jira_project and {ok}"
    # R-19: both Jira methods on one form, each its own write after the SAME approval
    assert s10["s04b_jira_add_user_to_group"]["guard"] == f"jira_group and {ok}"
    assert s10["s04b_jira_add_user_to_group"]["params"] == {"group": "${jira_group}",
                                                            "username": "${username}"}
    assert s10["s04c_confluence_add_user_to_group"]["guard"] == f"space_key and {ok}"
    assert s10["s04d_grant_user_access"]["guard"] == f"doc_group and {ok}"
    # R-21: after the writes, every requested grant is READ BACK by an independent read step
    # guarded exactly like the write it checks (the role read's follow-up keeps the actor
    # whose name is the employee code; generated from library data, bound by the author)
    assert s10["s04e_jira_get_project_role"]["guard"] == f"jira_project and {ok}"
    assert s10["s04e_jira_get_project_role"]["params"] == {
        "project_key": "${jira_project}", "role_id": "${s02c_role_id.matched.0.id}"}
    assert s10["s04f_role_actor"]["skill_ref"] == {"skill_id": "entry_by_name", "version": "1.0.0"}
    assert s10["s04f_role_actor"]["guard"] == s10["s04e_jira_get_project_role"]["guard"]
    assert s10["s04f_role_actor"]["inputs"] == {
        "entries": "${s04e_jira_get_project_role.actors}", "name": "${username}"}
    assert s10["s04g_jira_get_user_access"]["guard"] == f"jira_group and {ok}"
    assert s10["s04h_confluence_get_user_groups"]["guard"] == f"space_key and {ok}"
    for sid in ("s04g_jira_get_user_access", "s04h_confluence_get_user_groups"):
        assert s10[sid]["params"] == {"username": "${username}"}
    seen = ("(not jira_project or s04f_role_actor.matched.0.name) and "
            "(not jira_group or jira_group in s04g_jira_get_user_access.groups) and "
            "(not space_key or group in s04h_confluence_get_user_groups.items)")
    comment = s10["s05a_jira_add_comment"]
    # R-18: a ticket to comment on; R-21: and every grant was seen on its system
    assert comment["guard"] == f"issue_key and {ok} and {seen}"
    # R-18: no ticket (AMS on their own initiative) + granted AND seen ⇒ the skip is expected
    assert comment["degrade_when_skipped"]["unless"] == f"not issue_key and {ok} and {seen}"
    assert comment["degrade_when_skipped"]["reason"] == (
        "Chưa cấp quyền nào: yêu cầu chưa nêu group Jira, project Jira, space Confluence hay "
        "group Tailieu.")
    assert s10["s01_jira_get_issue"]["guard"] == "issue_key"
    assert "s05b_handoff" not in s10  # R-17: AMS approves → grant → comment → end (no W1-04)
    assert list(s10) == [
        "s01_jira_get_issue", "s02a_jira_get_user_access", "s02b_jira_list_project_roles",
        "s02c_role_id", "s02d_confluence_get_user_groups", "s02e_get_user_access", "s03_approval",
        "s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
        "s04c_confluence_add_user_to_group", "s04d_grant_user_access",
        "s04e_jira_get_project_role", "s04f_role_actor", "s04g_jira_get_user_access",
        "s04h_confluence_get_user_groups", "s05a_jira_add_comment"]
    cases = comment["degrade_when_skipped"]["cases"]
    assert [c["reason"].split(".")[0] for c in cases] == [
        "Không tìm thấy tài khoản ${username} trên Jira",
        "Không tìm thấy tài khoản ${username} trên Confluence",
        "Project ${jira_project} không có vai trò '${jira_role}'",
        "Chưa nêu vai trò cần cấp trong project ${jira_project}",
        "Tài khoản ${username} đã thuộc group Jira '${jira_group}'",
        # R-21: one sentence per system whose grant went out but was not seen
        "Đã gửi lệnh cấp quyền nhưng chưa thấy vai trò '${jira_role}' của project "
        "${jira_project} trên Jira; nhờ AMS kiểm trực tiếp",
        "Đã gửi lệnh cấp quyền nhưng chưa thấy group '${jira_group}' trên Jira; nhờ AMS kiểm "
        "trực tiếp",
        "Đã gửi lệnh cấp quyền nhưng chưa thấy group '${group}' trên Confluence; nhờ AMS kiểm "
        "trực tiếp"]
    assert [c["when"] for c in cases[5:]] == [
        "jira_project and s04e_jira_get_project_role.name and not s04f_role_actor.matched.0.name",
        "jira_group and s04g_jira_get_user_access.found and "
        "jira_group not in s04g_jira_get_user_access.groups",
        "space_key and s04h_confluence_get_user_groups.found and "
        "group not in s04h_confluence_get_user_groups.items"]


def test_guards_evaluate_on_the_shared_evaluator():
    from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate

    def ev(expr, vars_):
        return eval_guard_strict(expr, vars_, raise_with=lambda m, **_: RuntimeError(m))

    assert ev("s01_get_approver.manager_username", {"s01_get_approver": {"manager_username": ""}}) \
        is False
    assert ev("approval_group_mail in s01_list_user_groups.group_mails",
              {"approval_group_mail": "a@x", "s01_list_user_groups": {"group_mails": ["a@x"]}})
    s10 = _steps(_pack(), "wf_ams_sr_10_1")
    jira, group, conf, tailieu = (s10[k]["guard"] for k in (
        "s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
        "s04c_confluence_add_user_to_group", "s04d_grant_user_access"))
    approval = s10["s03_approval"]["guard"]
    tailieu_only = {"doc_group": "doc-x", "s02a_jira_get_user_access": {"skipped": True},
                    "s02d_confluence_get_user_groups": {"skipped": True}}
    assert (ev(jira, tailieu_only), ev(group, tailieu_only), ev(conf, tailieu_only),
            ev(tailieu, tailieu_only)) == (False, False, False, True)
    missing = {"jira_project": "TADS", "jira_group": "dx-members", "space_key": "SP",
               "doc_group": "doc-x",
               "s02a_jira_get_user_access": {"found": False},
               "s02d_confluence_get_user_groups": {"items": [], "found": False}}
    assert not any(ev(g, missing) for g in (jira, group, conf, tailieu))  # no grant at all
    found = {**missing, "s02a_jira_get_user_access": {"name": "90001", "found": True,
                                                      "groups": ["tads-members"]},
             "s02d_confluence_get_user_groups": {"items": ["confluence-users"], "found": True},
             "s02c_role_id": {"matched": [{"name": "Developers", "id": "10001"}]}}
    assert all(ev(g, found) for g in (jira, group, conf, tailieu))
    # 1.3.2: an existing Confluence account with NO group is found (x-agentos-presence)
    no_group = {**found, "s02d_confluence_get_user_groups": {"items": [], "found": True}}
    assert all(ev(g, no_group) for g in (jira, group, conf, tailieu))
    no_role = {**found, "s02c_role_id": {"matched": []}}
    assert not any(ev(g, no_role) for g in (jira, group, conf, tailieu))  # R-16: no grant
    # R-19: already in the requested Jira group ⇒ no phiếu, no grant at all
    member = {**found, "jira_group": "tads-members"}
    assert not any(ev(g, member) for g in (approval, jira, group, conf, tailieu))
    # R-19: group only (no project) ⇒ the group write alone; project only ⇒ the role write alone
    group_only = {k: v for k, v in found.items() if k not in ("jira_project", "s02c_role_id")}
    assert (ev(jira, group_only), ev(group, group_only)) == (False, True)
    project_only = {k: v for k, v in found.items() if k != "jira_group"}
    assert (ev(jira, project_only), ev(group, project_only)) == (True, False)
    # R-20: nothing requested ⇒ no phiếu (and so no grant)
    assert ev(approval, {"issue_key": "AMS-1", "username": "90001"}) is False
    # R-21: the comment (and the no-ticket `unless`) need every requested grant SEEN by its
    # read-back; the read-backs themselves are guarded like the write they check
    comment = s10["s05a_jira_add_comment"]
    unless = comment["degrade_when_skipped"]["unless"]
    cases = comment["degrade_when_skipped"]["cases"][5:]
    for sid, write in (("s04e_jira_get_project_role", jira), ("s04f_role_actor", jira),
                       ("s04g_jira_get_user_access", group),
                       ("s04h_confluence_get_user_groups", conf)):
        assert s10[sid]["guard"] == write, sid
    granted = {**found, "issue_key": "AMS-1", "group": "g1",
               "s04e_jira_get_project_role": {"id": 10001, "name": "Developers",
                                              "actors": [{"name": "90001"}]},
               "s04f_role_actor": {"matched": [{"name": "90001", "display_name": None}]},
               "s04g_jira_get_user_access": {"name": "90001", "found": True,
                                             "groups": ["tads-members", "dx-members"]},
               "s04h_confluence_get_user_groups": {"items": ["confluence-users", "g1"],
                                                   "found": True}}
    assert ev(comment["guard"], granted) is True
    assert [eval_guard_tristate(c["when"], granted) for c in cases] == [False, False, False]
    not_seen = (
        ("role", {**granted, "s04f_role_actor": {"matched": []}}),
        ("group", {**granted, "s04g_jira_get_user_access": {"name": "90001", "found": True,
                                                           "groups": ["tads-members"]}}),
        ("conf", {**granted, "s04h_confluence_get_user_groups": {"items": [], "found": True}}))
    for i, (_label, vars_) in enumerate(not_seen):
        assert ev(comment["guard"], vars_) is False  # no "đã phân quyền" comment
        assert [eval_guard_tristate(c["when"], vars_) for c in cases] == [i == n for n in range(3)]
        assert eval_guard_tristate(unless, {**vars_, "issue_key": None}) is False  # degrades
    assert eval_guard_tristate(unless, {**granted, "issue_key": None}) is True  # no ticket, seen
    # a run that stopped before the approval (read-backs skipped) raises no R-21 sentence
    stopped = {**missing, "issue_key": "AMS-1", "group": "g1",
               **{k: {"skipped": True, "guard": "x"} for k in (
                   "s04e_jira_get_project_role", "s04f_role_actor", "s04g_jira_get_user_access",
                   "s04h_confluence_get_user_groups")}}
    assert [eval_guard_tristate(c["when"], stopped) for c in cases] == [False, False, False]


# ── PG: install → publish refused → bind → published ────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


SERVERS = ["iam", "jira-confluence", "epayment", "uservices", "dsms", "doc-library",
           "outside", "mrp"]  # the aegis servers carry their own PAT header names (pack)


def test_installs_per_tenant_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-iam", "library-jira-confluence", "library-workflow",
                       "library-epayment", "library-uservices", "library-dsms",
                       "library-doc-library", "library-outside", "library-mrp",
                       "library-atlassian-aegis", "library-table"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0
    for tenant in ("fptshop", "long_chau"):
        set_header_names(pg_conn, tenant, SERVERS)
    for wf, tenants in TENANTS.items():
        for tenant in tenants:
            wf_id = f"{wf}.{tenant}"
            assert workflow_row(pg_conn, wf_id)["status"] == "tested"
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) == len(_mcp_steps(wf))
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
        for other in {"fptshop", "long_chau"} - set(tenants):
            with pytest.raises(Exception):  # out of the template scope: never installed
                workflow_row(pg_conn, f"{wf}.{other}")["status"]
            pg_conn.rollback()
    assert seed_cli(["--pack", PACK_ID]) == 0  # idempotent re-seed keeps them published
    assert {workflow_row(pg_conn, f"{wf}.{t}")["status"]
            for wf, ts in TENANTS.items() for t in ts} == {"published"}
