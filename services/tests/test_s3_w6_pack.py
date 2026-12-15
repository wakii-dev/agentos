"""W6 pack: scoped authored/finished parity, immutable published workflows,
approval-gated writes, degrade branches and tenant installation/publication.
Workbook regeneration is checked when the owner's external workbooks are available.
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
from services.tests._dwf_finish_support import (
    omitted_steps, without_block_steps, without_notice_gates)
from services.runtime.workforce_seed.loader import _tool_index

PACK_ID = "ams-w6-access-config-admin"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
#: B's use-case workbooks (outside the repo — the reproducibility test skips without them)
AMS_XLSX = Path("/Users/koi/Documents/workspaces/agentos/tmp/ams/AMS-Top20-usecase-v02-template.xlsx")
HR_XLSX = Path("/Users/koi/Documents/workspaces/agentos/tmp/hr/HR-Workflow-AI-v02-template.xlsx")
NEW = ("wf_ams_inc_17_1", "wf_ams_inc_17_2", "wf_ams_sr_05_1", "wf_ams_sr_10_1",
       "wf_ams_sr_12_1", "wf_ams_sr_17_1", "wf_ams_access_grant")
#: sha256 of SR-09.1 as shipped in pack 1.0.0 (json, sort_keys) — must never change.
SR09_PIN = "61b603ec4cf03f46929a6cdc13791df5b8fec0e74708208e7ec28bb835210ff3"
#: template tenant scope (Worker-Workflow-Skill "Tenant"; generator G-c).
TENANTS = {"wf_ams_inc_17_1": ("long_chau",), "wf_ams_inc_17_2": ("long_chau",),
           "wf_ams_sr_05_1": ("long_chau",), "wf_ams_sr_10_1": ("fptshop", "long_chau"),
           "wf_ams_sr_12_1": ("fptshop",), "wf_ams_sr_17_1": ("long_chau",),
           "wf_ams_access_grant": ("fptshop", "long_chau")}
#: SR-05.1 / SR-17.1 install in Long Châu only since spec ams-dsms-aegis (AD-8): the aegis DSMS tools
#: fix the Shop / Warehouse template ids of tenant FLC, so a FPT Shop ticket must not reach them.
AUTHOR_KEYS = {"params", "approver_role", "approver_from", "guard", "degrade_when_skipped",
               "inputs", "for_each",
               "payload", "editable_inputs", "amend_recheck_guard", "config"}  # #2611
L3_WRITES = {("uservices", "create_fim_ticket"), ("dsms-shop-write", "createDsmsShop"),
             ("dsms-shop-write", "updateDsmsShop"), ("dsms-shop-write", "createDsmsWarehouse"),
             ("jira-confluence", "grant_user_access"),
             # aegis (spec mcp-aegis-jira-confluence): grants + the ticket comment are L3
             ("jira-admin", "jira_add_user_to_project_role"),
             ("jira-admin", "jira_add_user_to_group"),  # R-19: Jira by group
             ("confluence-admin", "confluence_add_user_to_group"),
             # #2167 R-2: the one Confluence writer = a user space permission
             ("confluence-admin", "confluence_grant_user_space_permissions"),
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
    from _pack_from_template_build import build_all, dump, load_library
    from _pack_from_template_source import load_config, read_templates

    cfg = load_config(pft.CONFIG)
    library = load_library(pft.PACK_DIR)
    packs, _ = build_all(read_templates({"ams": AMS_XLSX, "hr": HR_XLSX}, cfg), library, cfg)
    assert DRAFT.read_text(encoding="utf-8") == dump(packs[PACK_ID])
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_sr10_scoped_finish_reproduces_shipped_workflow_bytes():
    """#2167 T-0b: keep W1/#1937 cross-pack widening outside this baseline."""
    from _pack_from_template_build import _level, dump, load_library
    from _pack_from_template_finish import check_markers, finish
    from _pack_from_template_source import CATALOG

    overlay = json.loads((PACKS / "authoring" / PACK_FILE).read_text("utf-8"))
    done = finish(json.loads(DRAFT.read_text("utf-8")), overlay, load_library(PACKS),
                  lambda s, t: _level(CATALOG.TOOL_LEVEL[s, t]), PACK_ID)
    check_markers({PACK_ID: done})
    shipped = _pack()
    # #2167 A-9: SR-10.1 + the grant child equal the ONE cross-pack finish (`--finish`,
    # widen_contracts adds the W1-01 hand-off input shop_value); per-pack finish differs
    # from it only by that widened input.
    from services.tests._dwf_finish_support import finished_text

    cross = json.loads(finished_text(PACK_ID))
    for wid in ("wf_ams_sr_10_1", "wf_ams_access_grant"):
        assert dump(_wf(cross, wid)) == dump(_wf(shipped, wid))
    widened = {i["name"] for i in _wf(cross, "wf_ams_sr_10_1")["definition"]["inputs"]} - {
        i["name"] for i in _wf(done, "wf_ams_sr_10_1")["definition"]["inputs"]}
    assert widened == {"shop_value"}
    assert dump(_wf(done, "wf_ams_access_grant")) == dump(_wf(shipped, "wf_ams_access_grant"))
    assert done["_comment"] == shipped["_comment"]
    assert next(s for s in done["mcp_servers"] if s["server_key"] == "jira") == next(
        s for s in shipped["mcp_servers"] if s["server_key"] == "jira")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []
    record = json.loads((ROOT / "docs" / "governance" / "rai" / PACK_FILE).read_text("utf-8"))
    # #2167 MR-A: W6 1.2.0 needs A's NEW signature (human gate; draft in
    # docs/_handoff/ams-sr10-access-split-rai-draft.json) — red until A signs this version
    assert record["pack_version"] == _pack()["pack_version"] == "1.4.1"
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
    1.1.6 = jira_project / jira_role / monitor join the widened contract (#1845, #1939);
    2.0.0 = the hand-written fragment of spec ams-sr-09-1 (#2757): the ticket trigger hands over
    only ``ticket``, so no input is required (the target derives issue_key / project_key / issue_type);
    3.0.0 = khuôn SR-06.1 (#2954): no ticket trigger any more — W1-01 / chat hand over ``issue_key``;
    3.1.0 = the IAM application of the ticket tenant only (#3076); 3.2.0 = reporter title + jira-files owner (#3076)."""
    wf = _wf(_pack(), "wf_ams_sr_09_1")
    digest = hashlib.sha256(json.dumps(wf, sort_keys=True, ensure_ascii=False).encode())
    assert digest.hexdigest() != SR09_PIN and wf["version"] == "3.8.0"  # #2920: 2.0.1; #2926: 2.2.0; #2984: 2.2.1; #2954: 3.0.0; #3076: 3.1.0, 3.2.0
    required = {i["name"] for i in wf["definition"]["inputs"] if i.get("required")}
    assert required == {"issue_key"}
    names = {i["name"] for i in wf["definition"]["inputs"]}
    assert {"issue_key", "project_key", "issue_type"} <= names and "ticket" not in names


@pytest.mark.parametrize(
    "wf_id",
    [w for w in NEW if w not in
     set(json.loads((PACKS / "authoring" / PACK_FILE).read_text())["include_workflows"])])
def test_only_author_data_differs_from_the_generator_draft(wf_id):
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    got = {s["id"]: s for s in without_block_steps(  # #3103: ib_conf_page is the block's
        without_notice_gates(list(_steps(_pack(), wf_id).values())))}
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


def test_all_eight_workflows_ship_in_their_template_tenants():
    pack = _pack()
    # #2167 D-9 (b): the grant child is appended by the scoped splice (byte-preserving order);
    # #2757: SR-09.1 2.0.0 brought its 24 h reminder wf_ams_sr_09_1_remind; #2954 retires it (8 in all)
    assert sorted(w["id"] for w in pack["workflows"]) == sorted([*NEW, "wf_ams_sr_09_1"])
    sr09 = {k: v for k, v in pack["deployment"]["workflow_tenants"].items() if k.startswith("wf_ams_sr_09_1")}
    assert sr09 == {"wf_ams_sr_09_1": ["fptshop", "long_chau"]}
    # the child runs ONLY by hand-off from SR-10.1: it has no intent label (top-level keys
    # change only in allow_tools/pack_version), every other workflow keeps its own
    assert pack["intent_labels"] == [f"workflow:{w['id']}" for w in pack["workflows"]
                                     if w["id"] != "wf_ams_access_grant"]
    scoped = pack["deployment"]["workflow_tenants"]
    for wf_id, tenants in TENANTS.items():
        assert tuple(scoped.get(wf_id, pack["deployment"]["tenants"])) == tenants, wf_id
    assert "tool-87333" not in json.dumps(pack)


@pytest.mark.parametrize("wf_id", NEW)
def test_every_l3_write_follows_an_approval_that_never_auto_skips(wf_id):
    steps = _steps(_pack(), wf_id)
    roles = set().union(*realm_roles().values())
    writes = [sid for sid, call in _mcp_steps(wf_id).items() if call in L3_WRITES]
    if wf_id == "wf_ams_sr_10_1":  # #2167: the dispatcher writes nothing, only hands off
        assert writes == []
        assert [sid for sid, s in steps.items() if s["type"] == "approval"] == [
            "s01_select_systems"]
        return
    if wf_id in ("wf_ams_sr_12_1", "wf_ams_sr_17_1"):
        assert writes == []  # read only (SR-12.1 2.0.0 drops its last comment: handoffs carry text)
        # no L3 approval; SR-12.1 2.0.0 (spec ams-sr-12-1-aegis) has no L2 write either, so
        # the personal-data notice gate inserts nothing (TD-2035)
        assert [sid for sid, s in steps.items() if s["type"] == "approval"] == []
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


#: SR-05.1 1.7.0 (spec ams-sr-05-1-go-live R-17..R-19, #2610): the DSMS writes run once per shop (a for_each
#: over the plan s04b / s04d / s06b build); an item is written only when its ``go`` is 1, and the plan sets
#: it only for a complete value (``ready``: all 20 required Shop fields, checked by s01i —
#: test_dsms_aegis_w6_guards) that is for THIS shop.


def test_declared_degrade_branches():
    s171, s172 = _steps(_pack(), "wf_ams_inc_17_1"), _steps(_pack(), "wf_ams_inc_17_2")
    assert s171["s03_create_fim_ticket"]["guard"] == "s01_get_approver.manager_username"
    assert "KTHO" in s171["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    assert s172["s03_create_fim_ticket"]["guard"] == (
        "approval_group_mail in s01_list_user_groups.group_mails")
    assert "HR" in s172["s03_create_fim_ticket"]["degrade_when_skipped"]["reason"]
    s05 = _steps(_pack(), "wf_ams_sr_05_1")
    # 1.7.0: every DSMS read is a for_each (one item per shop, as the Monitor), every write a for_each
    # of the approver; the plan steps decide, per shop, update XOR create (the code EQUALS the shop code,
    # a partial match or two rows writes nothing)
    for sid in ("s04a_find_dsms_shop", "s04c_get_dsms_shop", "s06a_find_dsms_warehouse"):  # 1.8.0: no ref read
        assert s05[sid]["for_each"]["max_items"] == 200, sid
    assert s05["s04a_find_dsms_shop"]["guard"] == "item.monitorEmail"
    assert s05["s04c_get_dsms_shop"]["guard"] == "item.update == 1"
    for sid in ("s04e_update_dsms_shop", "s05_create_dsms_shop", "s06a_find_dsms_warehouse",
                "s06c_create_dsms_warehouse"):
        assert s05[sid]["guard"] == "item.go == 1", sid
    create = s05["s05_create_dsms_shop"]["params"]
    # 1.5.7 (#2597, aegis !452): one argument per template field, no ``value`` object; an optional
    # field is a ``${…?}`` that the MCP gate leaves out of the call when empty
    assert "value" not in create and len(create) == 33  # #2672: + wareHouseHOVaccine, shopFeatures, cashAccount(Name)
    assert create["code"] == "${item.value.code}"
    assert create["shortName"] == "${item.value.shortName?}"
    # owner 2026-11-25: the connector code is derived from the shop code (sheet 4.2.3) unless typed
    assert s05["s06c_create_dsms_warehouse"]["params"] == {"code": "${item.code}", "name": "${item.connector}"}
    # AD-14 of ams-dsms-aegis: the update sends the current record + the approved value
    update = s05["s04e_update_dsms_shop"]["params"]
    assert "value" not in update and update["shop_id"] == "${item.shop_id}"
    assert update["code"] == "${item.value.code}"
    assert update["closingDate"] == "${item.value.closingDate?}"
    # the status and the 9 sub-warehouses (template 4.2.3) are fixed by aegis, not arguments any more


def test_guards_evaluate_on_the_shared_evaluator():
    from services.runtime.specs.guard import eval_guard_strict

    def ev(expr, vars_):
        return eval_guard_strict(expr, vars_, raise_with=lambda m, **_: RuntimeError(m))

    assert ev("s01_get_approver.manager_username", {"s01_get_approver": {"manager_username": ""}}) \
        is False
    assert ev("approval_group_mail in s01_list_user_groups.group_mails",
              {"approval_group_mail": "a@x", "s01_list_user_groups": {"group_mails": ["a@x"]}})


# ── SR-10.1 / wf_ams_access_grant: services/tests/test_s3_w6_sr10_pack.py (#2167 split) ──

#: Hosts the tests allow (tenant data in production: intent.derive_hosts.<name>).
HOSTS = {"jira": frozenset({"reqs.frt.vn"}), "confluence": frozenset({"confluence.frt.vn"}),
         "atlassian": frozenset({"reqs.frt.vn", "confluence.frt.vn"})}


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


SERVERS = ["iam", "jira-confluence", "epayment", "uservices",
           "outside", "mrp"]  # the aegis servers carry their own PAT header names (pack)


def test_installs_per_tenant_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-iam", "library-jira-confluence", "library-workflow",
                       "library-epayment", "library-uservices", "library-dsms",
                       "library-outside", "library-mrp",
                       "library-atlassian-aegis", "library-table",
                       "library-ams-intake", "library-report", "library-inside", "library-text"))  # SR-09.1 (#2954)
    owner = _pack()["worker"]["owner_sub"]
    from services.tests.test_s1_w6_pack import install_tables_installed_before

    install_tables_installed_before(db, pg_conn)  # #2954 AD-20: W7's tables come first (manifest order)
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
