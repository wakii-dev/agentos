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
import re
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)
from services.runtime.tools.mcp_gate import enforced_approval_upstream
from services.tests._dwf_finish_support import omitted_steps, without_notice_gates
from services.runtime.workforce_seed.loader import _tool_index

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
           "wf_ams_sr_05_1": ("long_chau",), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("long_chau",)}
#: SR-05.1 / SR-17.1 install in Long Châu only since spec ams-dsms-aegis (AD-8): the aegis DSMS tools
#: fix the Shop / Warehouse template ids of tenant FLC, so a FPT Shop ticket must not reach them.
AUTHOR_KEYS = {"params", "approver_role", "approver_from", "guard", "degrade_when_skipped",
               "inputs", "for_each",
               "payload", "editable_inputs", "config"}
L3_WRITES = {("uservices", "create_fim_ticket"), ("dsms-shop-write", "createDsmsShop"),
             ("dsms-shop-write", "updateDsmsShop"), ("dsms-shop-write", "createDsmsWarehouse"),
             ("jira-confluence", "grant_user_access"),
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
    so the changed definition carries a NEW version (the 1.0.0 one is SR09_PIN); 1.1.1 =
    the hand-off inputs flagged ``handoff_only`` (spec access-request-chat-self-service R-3);
    1.1.2 = SR-10.1's required ``request_reason`` (R-20) joins the widened contract;
    1.1.3 = the ticket envelope's ``issue_key`` carries its pattern (#1825);
    1.1.4 = the envelope derives issue_key / project_key / issue_type (#1832 R-21);
    1.1.5 = the AMS approval names ams.approver (approver-executor-split R-9);
    1.1.6 = jira_project / jira_role / monitor join the widened contract (#1845, #1939)."""
    wf = _wf(_pack(), "wf_ams_sr_09_1")
    digest = hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode())
    assert digest.hexdigest() != SR09_PIN and wf["version"] == "1.1.6"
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
        # an activity step's config is merged by key: the generated keys are kept as-is
        src_config, config = src[sid].get("config") or {}, step.get("config") or {}
        assert {k: config.get(k) for k in src_config} == src_config, sid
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


#: The 19 required Shop-template fields besides ``code`` (DSMS template Shop; spec ams-dsms-aegis AD-14),
#: written out here independently of the generator: ``shopType`` is an array, ``status`` a boolean.
_SHOP_STRING_FIELDS = ("name", "nameOnBill", "shopScope", "legalEntity", "address", "province", "district",
                       "ward", "region", "area", "regionInsurance", "provinceInside", "regulatedProvince",
                       "regulatedWard", "regulatedAddress", "wareHouseHO", "wareHouseHOMRP")
_SHOP_VALUE_TERMS = (
    ["shop_value.name != None and shop_value.name != ''", "shop_value.status != None",
     "shop_value.shopType.0 != None"]
    + [f"shop_value.{k} != None and shop_value.{k} != ''" for k in _SHOP_STRING_FIELDS[1:]])


def test_declared_degrade_branches():
    s171, s172 = _steps(_pack(), "wf_ams_inc_17_1"), _steps(_pack(), "wf_ams_inc_17_2")
    assert s171["s03_create_fim_ticket"]["guard"] == "s01_get_approver.manager_username"
    assert "KTHO" in s171["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    assert s172["s03_create_fim_ticket"]["guard"] == (
        "approval_group_mail in s01_list_user_groups.group_mails")
    assert "HR" in s172["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    s05 = _steps(_pack(), "wf_ams_sr_05_1")
    exact = ("s04a_find_dsms_shop.total == 1 and s04a_find_dsms_shop.items.0.code == shop_code")
    # update XOR create (spec ams-dsms-aegis AD-2/AD-3/AD-14): the row's code EQUALS the shop code, shop_value
    # is for THIS shop and carries all 20 required Shop-template fields; a partial match (total 1, another
    # code) or two rows writes nothing; the warehouse needs the same complete, matching shop_value
    value_ok = " and ".join(["shop_value.code == shop_code", *_SHOP_VALUE_TERMS])
    assert s05["s04c_update_dsms_shop"]["guard"] == f"{exact} and {value_ok}"
    assert s05["s05_create_dsms_shop"]["guard"] == f"s04a_find_dsms_shop.total == 0 and {value_ok}"
    assert s05["s06a_find_dsms_warehouse"]["guard"] == (
        f"({exact}) or s05_create_dsms_shop.id")
    assert s05["s06b_create_dsms_warehouse"]["guard"] == (
        f"s06a_find_dsms_warehouse.total == 0 and (({exact}) or s05_create_dsms_shop.id) and {value_ok}")
    assert s05["s06b_create_dsms_warehouse"]["params"]["value"]["warehouseSubtype"] == [
        "010", "020", "030", "040", "050", "060", "073", "077", "090"]  # template 4.2.3


def test_guards_evaluate_on_the_shared_evaluator():
    from services.runtime.specs.guard import eval_guard_strict

    def ev(expr, vars_):
        return eval_guard_strict(expr, vars_, raise_with=lambda m, **_: RuntimeError(m))

    assert ev("s01_get_approver.manager_username", {"s01_get_approver": {"manager_username": ""}}) \
        is False
    assert ev("approval_group_mail in s01_list_user_groups.group_mails",
              {"approval_group_mail": "a@x", "s01_list_user_groups": {"group_mails": ["a@x"]}})


# ── SR-10.1 1.9.0: chat self-service (spec access-request-chat-self-service T-8) ──

S10 = "wf_ams_sr_10_1"
#: Hosts the tests allow (tenant data in production: intent.derive_hosts.<name>).
HOSTS = {"jira": frozenset({"reqs.frt.vn"}), "confluence": frozenset({"confluence.frt.vn"}),
         "atlassian": frozenset({"reqs.frt.vn", "confluence.frt.vn"})}
TADS_LINK = "https://reqs.frt.vn/browse/TADS-65703"


def _s10_inputs() -> dict[str, dict]:
    return {i["name"]: i for i in _wf(_pack(), S10)["definition"]["inputs"]}


def test_sr10_ships_1_9_0_above_every_published_number_with_the_chat_recipe():
    """R-16: CI has 1.7.0 published and the dropped table branch was 1.8.0 ⇒ ≥ 1.9.0. The
    #2 binding's reviewed ``after`` adds the suggestion steps after the role list (library
    data, no SR-10.1 code); the #5 binding's ``notify`` adds the platform notify step."""
    wf = _wf(_pack(), S10)
    assert tuple(int(x) for x in wf["version"].split(".")) > (1, 8, 0)
    s10 = _steps(_pack(), S10)
    assert list(s10) == [
        "s01_jira_get_issue", "s02a_jira_get_user_access", "s02b_jira_list_project_roles",
        "s02c_role_id", "s02d_role_ids", "s02e_role_groups", "s02f_confluence_get_user_groups",
        "s02g_confluence_list_spaces", "s02h_confluence_find_user", "s02i_get_user_access",
        "s03_approval", "s04a_jira_add_user_to_project_role",
        "s04b_jira_add_user_to_group", "s04c_confluence_add_user_to_group",
        "s04d_grant_user_access", "s04e_jira_get_project_role", "s04f_role_actor",
        "s04g_jira_get_user_access", "s04h_confluence_get_user_groups", "s05a_jira_add_comment",
        "s05b_notify"]
    assert s10["s02d_role_ids"]["skill_ref"]["skill_id"] == "entry_link_ids"
    assert s10["s02d_role_ids"]["inputs"] == {"entries": "${s02b_jira_list_project_roles.items}"}
    groups = s10["s02e_role_groups"]
    assert groups["skill_ref"] == {"skill_id": "mcp_jira_jira_get_project_role_groups",
                                   "version": "1.0.0"}
    assert groups["for_each"] == {"over": "${s02d_role_ids.kept}", "as": "project_role",
                                  "max_items": 50, "gather": {"candidates": "actors",
                                                              "groups": "actors.*.group"}}
    # R-6: the exclusions are step DATA (params), never code
    assert "Administrators" in s10["s02d_role_ids"]["params"]["exclude"]
    assert groups["params"]["exclude_groups"] == ["jira-administrators"]
    assert s10["s05b_notify"]["activity"] == "notify_send"
    # R-13 / T-19: a definite FPT Chat failure is reported, never fails the granted run
    # #2048: the person who pressed run, or the ticket's Monitor — never the workflow owner
    assert s10["s05b_notify"]["config"] == {
        "channel": "fptchat", "recipients": ["initiator", "input:monitor"],
        "on_failure": "report"}
    assert "guard" not in s10["s05b_notify"]  # R-13: told whatever the outcome
    # R-17 + T-20 (ADR-0099): the requester needs no PAT to start, so no "Kết nối của tôi"
    # chip after a confirm; the guide card comes only with a run waiting for a PAT
    assert "next_steps" not in wf["definition"]


def test_sr10_the_one_suggestion_is_granted_and_writes_follow_the_one_approval():
    from services.runtime.specs.guard_algebra import implied_by

    s10 = _steps(_pack(), S10)
    approval = s10["s03_approval"]["guard"]
    for sid in ("s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
                "s04c_confluence_add_user_to_group", "s04d_grant_user_access",
                "s05a_jira_add_comment"):
        assert implied_by(approval, s10[sid]["guard"]), sid  # mcp_gate: implied
    assert s10["s04b_jira_add_user_to_group"]["params"] == {
        "group": "${jira_group || s02e_role_groups.groups.0}", "username": "${username}"}
    for read, write in (("s04e_jira_get_project_role", "s04a_jira_add_user_to_project_role"),
                        ("s04f_role_actor", "s04a_jira_add_user_to_project_role"),
                        ("s04g_jira_get_user_access", "s04b_jira_add_user_to_group"),
                        ("s04h_confluence_get_user_groups",
                         "s04c_confluence_add_user_to_group")):
        assert s10[read]["guard"] == s10[write]["guard"], read  # R-21 read-back unchanged


#: T-20 / ADR-0099 (owner option A) + approver-executor-split R-1/R-6: who each SR-10.1 MCP
#: step acts as — the grants run on the OWNER's connection (Executor), the AMS approver only
#: decides; the ticket comment is written with the approver's PAT (#1745).
S10_STRATEGIES = {
    "s01_jira_get_issue": "skill_owner_secret",
    "s02a_jira_get_user_access": "skill_owner_secret",
    "s02b_jira_list_project_roles": "skill_owner_secret",
    "s02e_role_groups": "skill_owner_secret",
    "s02f_confluence_get_user_groups": "skill_owner_secret",
    "s02g_confluence_list_spaces": "skill_owner_secret",     # R-20/G3: the space exists
    "s02h_confluence_find_user": "skill_owner_secret",       # R-25: first login
    "s02i_get_user_access": "skill_owner_secret",            # Tailieu (unchanged)
    "s04a_jira_add_user_to_project_role": "skill_owner_secret",
    "s04b_jira_add_user_to_group": "skill_owner_secret",
    "s04c_confluence_add_user_to_group": "skill_owner_secret",
    "s04d_grant_user_access": "skill_owner_secret",          # Tailieu (unchanged)
    "s04e_jira_get_project_role": "skill_owner_secret",
    "s04g_jira_get_user_access": "skill_owner_secret",
    "s04h_confluence_get_user_groups": "skill_owner_secret",
    "s05a_jira_add_comment": "approver_pat",                 # the AMS-ticket comment
    "s05d_jira_comment_not_granted": "approver_pat",         # the "why not granted" comment
}


def test_sr10_reads_use_the_owners_connection_and_writes_the_approvers_pat():
    """T-20 (ADR-0099): every READ runs on the owner's bound connection — the requester
    needs no PAT; approver-executor-split R-1: every grant runs on the owner's connection
    too (the approver needs no admin PAT); R-6: the ticket comment keeps the approver's PAT.
    The strategy is pack DATA per server (``_seed_usage_strategies``), so a read and a
    write never share a server."""
    pack = _pack()
    strategy = {s["server_key"]: s["token_strategy"] for s in pack["mcp_servers"]}
    usages = _mcp_steps(S10)
    assert {sid: strategy[server] for sid, (server, _tool) in usages.items()} == S10_STRATEGIES
    tools = _tool_index(pack)
    for sid, ref in usages.items():
        effects = tools[ref].get("effects")
        if S10_STRATEGIES[sid] == "approver_pat":
            assert effects == "write", sid
        if effects == "read":
            assert S10_STRATEGIES[sid] == "skill_owner_secret", sid
    # the suggestion steps test a key every contract has (T-20: never the presence key a
    # catalog row older than its contract lacks — s02d was skipped silently on kind)
    s10 = _steps(pack, S10)
    for sid in ("s02d_role_ids", "s02e_role_groups"):
        assert "s02b_jira_list_project_roles.items" in s10[sid]["guard"], sid
    assert "s02b_jira_list_project_roles.found" not in json.dumps(_wf(pack, S10))


def test_sr10_installs_on_a_catalog_row_older_than_its_contract():
    """T-20 (2): the tenant's ``jira_list_project_roles`` row predates the presence key
    ``found`` (pack_tools: a catalog row is used as is). SR-10.1 must still install, and
    the generic check (``pack_checks.check_result_refs``) refuses a guard that reads it."""
    from services.runtime.workforce_seed import pack_checks

    pack = _pack()
    contract = _tool_index(pack)
    old = dict(contract[("jira", "jira_list_project_roles")])
    schema = old["output_schema"]
    old["output_schema"] = {k: v for k, v in schema.items() if k != "x-agentos-presence"}
    old["output_schema"]["properties"] = {k: v for k, v in schema["properties"].items()
                                          if k != "found"}
    row = {("jira", "jira_list_project_roles"): {**old, "_source": "catalog"}}
    tools = {**contract, **row}
    definition = compiled_definition(pack, S10)
    pack_checks.check_result_refs(definition, tools)  # 1.9.3 reads .items only
    stale = json.loads(json.dumps(definition).replace(
        "s02b_jira_list_project_roles.items", "s02b_jira_list_project_roles.found"))
    with pytest.raises(ValueError, match="s02b_jira_list_project_roles.found"):
        pack_checks.check_result_refs(stale, tools)


def test_sr10_each_system_declares_why_its_part_is_left_out():
    """R-7/R-8: the per-system writes declare ``degrade_when_skipped`` (T-7 says the reason
    in chat before the AMS decides); R-9: Jira already granted is EXPECTED (``unless``)."""
    s10 = _steps(_pack(), S10)
    jira = s10["s04a_jira_add_user_to_project_role"]["degrade_when_skipped"]
    conf = s10["s04c_confluence_add_user_to_group"]["degrade_when_skipped"]
    assert [c["reason"].split(".")[0] for c in jira["cases"]] == [
        "Không tìm thấy tài khoản ${username} trên Jira",
        "Project ${jira_project} không có vai trò '${jira_role}'",
        "Không đọc được vai trò của project ${jira_project} trên Jira (không có project này, "
        "hoặc kết nối tra cứu của AMS chưa xem được nó) nên chưa tra được vai trò '${jira_role}' "
        "— phần Jira chưa gửi đi duyệt",
        "Vai trò Jira '${jira_role}' cần đi cùng project Jira"]
    assert [c["reason"] for c in conf["cases"]] == [
        "Không thấy space Confluence «${space_key}» (không có space này, hoặc kết nối tra cứu "
        "của AMS chưa xem được nó) — phần Confluence chưa gửi đi duyệt.",
        "Không tìm thấy tài khoản ${username} trên Confluence. Người này cần đăng nhập "
        "Confluence (https://confluence.frt.vn) một lần rồi bấm «Em đăng nhập rồi, kiểm lại»."]
    # G2: the never-logged-in sentences say where to log in and how to re-check
    assert jira["cases"][0]["reason"] == (
        "Không tìm thấy tài khoản ${username} trên Jira. Người này cần đăng nhập Jira "
        "(https://reqs.frt.vn) một lần rồi bấm «Em đăng nhập rồi, kiểm lại».")
    assert conf["unless"] == ("not space_key or (space_key and s02g_confluence_list_spaces."
                              "spaces.0 and s02f_confluence_get_user_groups.found)")
    comment = [c["reason"].split(" — ")[0]
               for c in s10["s05a_jira_add_comment"]["degrade_when_skipped"]["cases"]]
    assert comment[:3] == [
        "AMS đã duyệt nhưng chưa chọn hệ thống nào (project/group Jira, space Confluence hay "
        "group Tailieu)",
        "AMS đã duyệt nhưng chưa chọn group hay vai trò Jira cho project ${jira_project}",
        "AMS đã duyệt nhưng chưa chọn group Confluence cho space ${space_key}"]


def _s10_vars(**over) -> dict:
    found = {"name": "90001", "found": True, "groups": ["jira-software-users", "tads-members"]}
    base = {"username": "90001", "jira_project": "TADS", "jira_group": None, "jira_role": None,
            "space_key": None, "group": None, "doc_group": None, "issue_key": None,
            "s02a_jira_get_user_access": found,
            "s02b_jira_list_project_roles": {"items": [{"key": "Users", "value": "x/10000"}],
                                             "found": True},
            "s02c_role_id": {"matched": []},
            "s02e_role_groups": {"groups": ["bo-fptshop", "bo-longchau"]},
            "s02f_confluence_get_user_groups": {"skipped": True}}
    return {**base, **over}


@pytest.mark.parametrize(("label", "over", "approval", "group_write", "granted"), [
    ("4 suggestions, none chosen", {}, True, False, None),
    ("one suggestion ⇒ granted", {"s02e_role_groups": {"groups": ["mau-trien-khai"]}},
     True, True, "mau-trien-khai"),
    ("AMS chose a group", {"jira_group": "bo-longchau"}, True, True, "bo-longchau"),
    ("AMS cleared the one suggestion", {"jira_group": "",
                                        "s02e_role_groups": {"groups": ["mau-trien-khai"]}},
     True, False, None),
    ("already in the one suggestion (R-9)",
     {"s02e_role_groups": {"groups": ["tads-members"]}}, False, False, None),
    ("project the runner cannot read", {"s02b_jira_list_project_roles": {"items": [],
                                                                         "found": False},
                                        "s02e_role_groups": {"groups": []}},
     True, False, None),
    ("never logged in to Jira", {"s02a_jira_get_user_access": {"found": False},
                                 "jira_group": "dx-members"}, False, False, None),
])
def test_sr10_guards_on_the_shared_evaluator(label, over, approval, group_write, granted):
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.guard import eval_guard_strict, eval_guard_tristate

    s10 = _steps(_pack(), S10)
    vars_ = _s10_vars(**over)
    assert eval_guard_tristate(s10["s03_approval"]["guard"], vars_) is approval, label
    write = s10["s04b_jira_add_user_to_group"]
    assert eval_guard_strict(write["guard"], vars_,
                             raise_with=lambda m, **_: RuntimeError(m)) is group_write
    if granted:
        assert _resolve_value(write["params"]["group"], vars_) == granted


_SKIPPED = {"skipped": True}
_NOTHING = {"jira_project": None, "s02a_jira_get_user_access": _SKIPPED,
            "s02b_jira_list_project_roles": _SKIPPED, "s02e_role_groups": _SKIPPED}
_SPACE = {**_NOTHING, "space_key": "MAUSPACE", "access_request": "MAUSPACE",
          "s02f_confluence_get_user_groups": {"found": True, "items": []},
          "s02h_confluence_find_user": {"size": 1, "users": ["90001"]}}


@pytest.mark.parametrize(("label", "over", "approval", "writes"), [
    # G6 (owner 2026-10-28): a description alone reaches the AMS, who picks on the card
    ("description only ⇒ phiếu", {**_NOTHING, "access_request": "xin quyền xem dự án mẫu"},
     True, set()),
    ("nothing at all ⇒ stop", {**_NOTHING, "access_request": None}, False, set()),
    ("description + the AMS picked a group",
     {**_NOTHING, "access_request": "xin quyền", "jira_group": "dx-members",
      "s02a_jira_get_user_access": {"name": "90001", "found": True, "groups": []}},
     True, {"s04b_jira_add_user_to_group"}),
    # G3: the space is checked in the run (owner's connection) before the approval
    ("space found", {**_SPACE, "group": "nhom-mau-xem",
                     "s02g_confluence_list_spaces": {"spaces": [{"key": "MAUSPACE"}]}},
     True, {"s04c_confluence_add_user_to_group"}),
    ("space not found ⇒ no phiếu", {**_SPACE, "group": "nhom-mau-xem",
                                    "s02g_confluence_list_spaces": {"spaces": []}},
     False, set()),
    # R-25: the account exists (LDAP sync) but never logged in ⇒ Confluence search finds
    # nobody ⇒ AMS cannot grant it ⇒ no phiếu for Confluence
    ("account never logged in ⇒ no phiếu", {
        **_SPACE, "group": "nhom-mau-xem",
        "s02g_confluence_list_spaces": {"spaces": [{"key": "MAUSPACE"}]},
        "s02h_confluence_find_user": {"size": 0, "users": []}},
     False, set()),
])
def test_sr10_a_description_alone_reaches_the_ams_and_writes_still_need_a_value(
        label, over, approval, writes):
    """G6 + G3: the approval's guard sends a description-only request to the AMS; a known
    system still needs its account (and its space) found; no write runs without the
    approval's guard AND a chosen value; nothing chosen ⇒ no "đã phân quyền" comment."""
    from services.runtime.specs.guard import eval_guard_tristate

    s10 = _steps(_pack(), S10)
    vars_ = _s10_vars(**over)
    assert eval_guard_tristate(s10["s03_approval"]["guard"], vars_) is approval, label
    grants = ("s04a_jira_add_user_to_project_role", "s04b_jira_add_user_to_group",
              "s04c_confluence_add_user_to_group", "s04d_grant_user_access")
    vars_ = {**vars_, "s04g_jira_get_user_access": _SKIPPED,
             "s04h_confluence_get_user_groups": _SKIPPED, "s04f_role_actor": _SKIPPED}
    ran = {sid for sid in grants if eval_guard_tristate(s10[sid]["guard"], vars_) is True}
    assert ran == writes, label
    comment = eval_guard_tristate(s10["s05a_jira_add_comment"]["guard"],
                                  {**vars_, "issue_key": "AMS-1"})
    assert comment is not True or writes, label  # never a comment for nothing granted


def _derive(name: str, link: str):
    """The input's OWN declaration read on the mock (the hub's view), as the requester."""
    from services.runtime.intent import slot_derive as sd
    from services.tests._golden_fake_engine import GoldenMocks

    mocks = GoldenMocks({})
    derive = sd.parse(_s10_inputs()[name][sd.DERIVE_KEY])
    return sd.derive_from_link(link, derive, HOSTS[derive.hosts_config],
                               lambda step, args: mocks.run(step.server, step.tool, args,
                                                            key=None))


@pytest.mark.parametrize(("name", "link", "value"), [
    ("jira_project", TADS_LINK, "TADS"),
    ("jira_project", "https://reqs.frt.vn/projects/MAUONE/issues", "MAUONE"),
    ("access_request", TADS_LINK, "TADS-65703"),
    ("space_key", "https://confluence.frt.vn/display/MAUSPACE/Trang+mau", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/spaces/MAUSPACE/overview", "MAUSPACE"),
    # the owner's real shape (spaceKey on the query) — the page read wins when both exist
    ("space_key", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102"
                  "&spaceKey=MAUSPACE&title=Huong+dan", "MAUSPACE"),
    ("space_key", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102", "MAUSPACE"),
    ("access_request", "https://confluence.frt.vn/pages/viewpage.action?pageId=900102",
     "Hướng dẫn không gian mẫu"),
    ("jira_project", "https://confluence.frt.vn/display/MAUSPACE/x", None),  # other host
])
def test_sr10_a_pasted_link_gives_the_inputs_it_declares(name, link, value):
    assert _derive(name, link) == (value, None)


def test_sr10_a_space_from_a_link_is_not_read_in_the_chat_but_checked_in_the_run():
    """R-20/G3 (owner 2026-10-28): the chat takes the space from the link as is — no
    chat-time read as the requester (who may have no PAT); the workflow checks it exists
    with the owner's read connection (s02g, confluence_list_spaces) before the approval."""
    assert _derive("space_key", "https://confluence.frt.vn/display/NOSPACE/Trang") == (
        "NOSPACE", None)
    derive = _s10_inputs()["space_key"]["x-agentos-derive"]
    assert [s["tool"] for s in derive["from_tool"]] == ["confluence_get_page"]
    assert not any(s.get("verify") for s in derive["from_tool"])
    s10 = _steps(_pack(), S10)
    check = s10["s02g_confluence_list_spaces"]
    assert (check["guard"], check["params"]) == ("space_key", {"space_key": "${space_key}"})
    assert "s02g_confluence_list_spaces.spaces.0" in s10["s03_approval"]["guard"]


def test_sr10_a_pasted_ticket_never_fills_the_request_ticket_and_the_form_asks_two_fields():
    """OQ-7 + R-2 + R-20: a pasted business ticket is the TARGET (jira_project), never
    issue_key; with the link's inputs given the chat form holds exactly the TWO required
    fields still empty: the account and the reason. The optional reference is never asked
    in the chat nor read from it (a second link would only make the target ambiguous —
    slot_derive asks again), so it is given on the full form only."""
    from datetime import date

    from services.runtime.ai.chat_card_form import form_from_definition
    from services.runtime.intent.slots import fill_deterministic, spec_from_input

    definition = _wf(_pack(), S10)["definition"]
    specs = [s for s in map(spec_from_input, definition["inputs"]) if s is not None]
    given = {"jira_project": _derive("jira_project", TADS_LINK)[0],
             "access_request": _derive("access_request", TADS_LINK)[0]}
    text = (f"em cần quyền xem {TADS_LINK}, anh A đã đồng ý miệng, tham chiếu "
            "https://reqs.frt.vn/browse/MAUREF-7")
    filled = fill_deterministic(specs, text, today=date(2026, 10, 28), given=given)
    assert "issue_key" not in filled.params and "project_key" not in filled.params
    assert not {"request_reason", "reference"} & set(filled.params)  # typed, never guessed
    missing = [s.name for s in specs if s.required and s.name not in filled.params]
    assert missing == ["username", "request_reason"]
    card = form_from_definition(definition, form_id=f"workflow:{S10}", turn_id="t1",
                                plan_hash="h", title="x", params=filled.params,
                                today=date(2026, 10, 28), only=missing)
    assert [f["name"] for f in card["fields"]] == ["username", "request_reason"]
    space = {**filled.params, "space_key": "MAUSPACE"}  # the AMS picks the Confluence group
    card = form_from_definition(definition, form_id=f"workflow:{S10}", turn_id="t1",
                                plan_hash="h", title="x", params=space,
                                today=date(2026, 10, 28), only=missing)
    assert [f["name"] for f in card["fields"]] == ["username", "request_reason"]
    assert "x-agentos-derive" not in _s10_inputs()["username"]  # QĐ-1: typed, never derived


def test_sr10_the_reason_is_required_and_the_reference_is_optional_display_only():
    """R-20: a required free-text reason + an optional free-format reference. Neither is
    editable on the card; the reference is read by no step (OQ-7 — the system never reads
    or comments on it; issue_key stays the request ticket the s05a comment goes to)."""
    inputs = _s10_inputs()
    required = {n for n, i in inputs.items() if i.get("required")}
    assert required == {"username", "access_request", "request_reason"}
    reason, ref = inputs["request_reason"], inputs["reference"]
    assert (reason["type"], reason["required"], ref["type"], ref["required"]) == (
        "string", True, "string", False)
    assert reason["label"].startswith("Lý do / căn cứ")
    assert ref["label"] == "Ticket hoặc link tham chiếu (tuỳ chọn)"
    assert "x-agentos-derive" not in reason and "x-agentos-derive" not in ref
    steps = _steps(_pack(), S10)
    editable = steps["s03_approval"]["editable_inputs"]
    names = {e if isinstance(e, str) else e["name"] for e in editable}
    assert not {"request_reason", "reference"} & names
    summary = steps["s03_approval"]["payload"]["summary"]
    assert "Lý do / căn cứ: ${request_reason}" in summary
    assert "${reference || 'không có'}" in summary
    readers = [sid for sid, s in steps.items() if sid != "s03_approval"
               and re.search(r"\breference\b", json.dumps(
                   {k: s.get(k) for k in ("guard", "params", "inputs", "for_each")}))]
    assert readers == []  # no tool step ever gets the reference
    assert steps["s05a_jira_add_comment"]["params"]["issue_key"] == "${issue_key}"


@pytest.mark.parametrize(("typed", "refused"), [
    ("31184", False), ("DatNM11", False), ("nv.mau-01_x", False),
    ("datnm11@fpt.com", True), ("Nguyễn Văn A", True), ("", False)])
def test_sr10_the_account_field_refuses_an_email_with_the_inputs_own_reason(typed, refused):
    """G1: FRT = employee code (digits), FSO = username (e.g. DatNM11); an email is refused
    on the form with the input's own sentence (generic x-agentos-pattern-reason)."""
    from services.runtime.ai.chat_card_form import value_problems

    problems = value_problems(_wf(_pack(), S10)["definition"], {"username": typed})
    assert ("username" in problems) is refused
    if refused:
        assert problems["username"].endswith(
            "Nhập mã số (FRT) hoặc username (FSO), không phải email.")


def test_sr10_the_w1_hand_off_carries_the_new_required_reason():
    """R-20 × WF-W1-01: a new REQUIRED input of SR-10.1 joins the dispatcher contract
    (``derive_dispatch`` would otherwise map it to an extraction field W1 never fills ⇒
    the hand-off refused at run time, ``HandoffInputInvalid``). On the ticket path the
    basis IS the ticket: W1 maps it deterministically (key + summary), never an LLM guess."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    wf = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    step = next(s for s in wf["definition"]["steps"]
                if S10 in ((s.get("params") or {}).get("allowed_targets") or []))
    passed = step["params"]["handoff_inputs"]
    required = {n for n, i in _s10_inputs().items() if i.get("required")}
    assert required <= set(passed)
    # the ticket basis first; an access ticket appends the confirmation evidence (Part B)
    assert passed["request_reason"].startswith(
        "Theo ticket ${ticket.key}: ${s01a_jira_get_issue.summary}")
    assert "reference" not in passed  # optional, never carried


def test_sr10_the_approver_edits_the_oq8_inputs_with_choices_from_the_system():
    """R-10 / OQ-8: jira_group, jira_project, jira_role, space_key, group, doc_group (never
    the account). Each choices source picks on the mock as the hub answers it (lists of
    TEXTS use value/label "." — mcp_options.ITSELF)."""
    from services.runtime.approval_amendments import editable_entries, suggested_values
    from services.runtime.tools.mcp_options import (OPTIONS_FROM_KEY, bound_arguments, excluded,
                                                    parse_source, pick)
    from services.tests._golden_fake_engine import GoldenMocks

    entries = editable_entries(_steps(_pack(), S10)["s03_approval"])
    assert list(entries) == ["jira_group", "jira_project", "jira_role", "space_key", "group",
                             "doc_group"]
    mocks = GoldenMocks({})
    picked = {}
    for name, entry in entries.items():
        raw = entry.get(OPTIONS_FROM_KEY)
        if raw is None:
            continue
        args = {raw["search"]: q for q in ["bo"] if raw.get("search") == "query"}
        if raw.get("search") == "space_key":
            args = {"space_key": "MAUSPACE"}
        bound, missing = bound_arguments(raw, {"jira_project": "TADS"})  # #1831: depends on
        assert missing == []                                             # the chosen project
        out = mocks.run(raw["server"], raw["tool"], {**bound, **args}, key=None)
        picked[name] = [c.value for c in pick(out, parse_source(raw, default_server=None))]
    assert "bo-longchau" in picked["jira_group"] and all("bo" in g for g in picked["jira_group"])
    assert picked["space_key"] == ["MAUSPACE"]
    assert "nhom-mau-xem" in picked["group"]
    assert "Developers" in picked["jira_role"]  # #1831: the project's real roles, picked
    board = {"s02e_role_groups": {"groups": ["bo-fptshop", "bo-longchau", "bo-fptshop"]}}
    assert suggested_values(entries["jira_group"], board) == ["bo-fptshop", "bo-longchau"]
    assert suggested_values(entries["jira_group"], {"s02e_role_groups": {"skipped": True}}) == []
    assert suggested_values(entries["group"], board) is None  # declares none
    for n in ("jira_group", "group"):  # #2052: the admin / AD-system group rule is pack DATA
        src = parse_source(entries[n][OPTIONS_FROM_KEY], default_server=None)
        assert "admin" in src.exclude and not excluded(src, "dx all team")
        assert all(excluded(src, g) for g in (
            "administrators", "confluence-administrators", "domain admins"))


def test_sr10_the_confluence_group_still_rides_the_w1_hand_off():
    """The group is no longer required_with the space (the AMS chooses it — R-6), yet a
    W1 ticket naming it still hands it over (handoff_carried: the cross-pack contract
    is unchanged)."""
    group = _s10_inputs()["group"]
    assert group["required_with"] == [] and group["handoff_carried"] is True
    w2 = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    assert any(i["name"] == "group" and i.get("handoff_only")
               for w in w2["workflows"] for i in w["definition"]["inputs"])


# ── the generator keys T-8 needed (generic, fail loud) ──────────────────────


def test_generator_binding_after_and_notify_fail_loud_on_bad_data():
    import _pack_from_template_parts as parts
    import _pack_from_template_rows as rows
    from _pack_from_template_build import BuildError, load_library, mcp_key

    library = load_library(PACKS)
    roles = next(d for d in library if d.skill_id == "mcp_jira_jira_list_project_roles")
    base = [("mapped", roles, [mcp_key("jira", "jira_list_project_roles")], None)]
    good = {"after": {"jira.jira_list_project_roles": [
        {"definition": "entry_link_ids", "suffix": "role_ids", "title": "t"}]}}
    out = parts.after_parts(base, good, library, "mapped", mcp_key, BuildError)
    assert [p[1].skill_id for p in out] == ["mcp_jira_jira_list_project_roles", "entry_link_ids"]
    assert parts.suffix(out[1][3], None) == "role_ids"
    for bad in ({"after": {"jira.jira_get_issue": good["after"]["jira.jira_list_project_roles"]}},
                {"after": {"jira.jira_list_project_roles": [{"definition": "entry_link_ids"}]}},
                {"after": {"jira.jira_list_project_roles": [
                    {"definition": "no_such_def", "suffix": "x", "title": "t"}]}},
                {"after": []}):
        with pytest.raises(BuildError):
            parts.after_parts(base, bad, library, "mapped", mcp_key, BuildError)
    channels = {"notify:fpt-chat": "fptchat"}
    assert rows.with_reviewed_notify(["k"], {"notify": "notify:fpt-chat"}, channels,
                                     BuildError) == ["k", "notify:fpt-chat"]
    with pytest.raises(BuildError):
        rows.with_reviewed_notify(["k"], {"notify": "notify:mail"}, channels, BuildError)


def test_finish_refuses_a_non_bool_handoff_carried():
    from _pack_from_template_finish import FinishError, _merge_inputs

    with pytest.raises(FinishError, match="handoff_carried"):
        _merge_inputs([{"name": "g", "type": "string"}],
                      [{"name": "g", "handoff_carried": "yes"}], "w")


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


SERVERS = ["iam", "jira-confluence", "epayment", "uservices", "doc-library",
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
