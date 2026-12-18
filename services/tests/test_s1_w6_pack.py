"""Factory Stage 1 — W6 "Quản trị truy cập & cấu hình" pack (pilot SR-09.1, IAM grant).

Pinned (red when the property is broken):
  * the finished pack lints clean (pack_lint, the RAI item supplied as in CI) and differs
    from the generator draft ONLY in author data — step ids/order/types/skill refs/
    dependencies are the generator's;
  * the pilot still ships (pack 1.1.0 adds the 6 other W6 workflows — test_s3_w6_pack);
  * the IAM write runs only after the owner approval AND the human documentation step,
    neither of which can auto-skip; no evidence attachment (no step produces an evidence
    file — generator G-a); the result is handed back to WF-W1-04 (G-f);
  * the synthetic golden passes the B-golden scorer through the real runner against the
    pack-driven fakes; the deliberately broken set exits ≠ 0;
  * PG: installs into its template tenant (long_chau, G-c), publish refuses until the
    owner's credentials are bound, then publishes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    load_pack_file, realm_roles, run_and_score, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "ams-w6-access-config-admin"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
WF = "wf_ams_sr_09_1"
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
RAI_FIXTURE = ROOT / "services" / "tests" / "fixtures" / "pack_lint" / "rai-checklist.json"
#: SR-09.1 is a Long Châu request (template Use case sheet: TADS, VADS) — the only tenant.
TENANTS = ("long_chau",)
RUN_TENANT = "long_chau"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _draft() -> dict:
    return json.loads(DRAFT.read_text(encoding="utf-8"))


def _steps(pack: dict, wf_id: str = WF) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_pack_lints_clean_and_needs_only_the_rai_item_from_ci():
    import pack_lint

    rc = pack_lint.main([str(PACKS / PACK_FILE), "--rai-checklist", str(RAI_FIXTURE)])
    assert rc == 0
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []  # A signed docs/governance/rai/ (T-14)


def test_the_pilot_is_now_the_hand_written_fragment_and_the_draft_is_held_back():
    # #2757 (spec ams-sr-09-1): SR-09.1 2.0.0 is a hand-written fragment that REPLACES the
    # generator draft (overlay ``deploy: false``), so the draft-vs-pack author-data pin no
    # longer applies to it; the fragment == shipped pin lives in test_ams_2757_sr091_pack.
    overlay = json.loads((PACKS / "authoring" / PACK_FILE).read_text("utf-8"))
    assert overlay["workflows"][WF] == {"deploy": False} and WF in overlay["include_workflows"]
    # #2954: the fragment + its block (ams_confirm_evidence) == shipped — pinned in test_ams_2757_sr091_pack
    fragment = json.loads((PACKS / "authoring" / "fragments" / f"{WF}.json").read_text("utf-8"))
    assert fragment["workflow"]["version"] == next(w for w in _pack()["workflows"] if w["id"] == WF)["version"]
    assert [b["block"] for b in fragment["include_blocks"]] == ["ams_confirm_evidence"]
    assert [s["id"] for s in _steps(_draft())] != [s["id"] for s in _steps(_pack())]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_the_pilot_still_ships_and_the_others_are_stage_3():
    # Stage 3 (pack 1.1.0) authored the 6 other W6 workflows — test_s3_w6_pack pins them;
    # #2167 (pack 1.2.0) adds the SR-10.1 grant child wf_ams_access_grant (8 in all);
    # #2757 added SR-09.1's 24 h reminder wf_ams_sr_09_1_remind; #2954 retires it (khuôn SR-06.1): 8 in all.
    shipped = [w["id"] for w in _pack()["workflows"]]
    assert WF in shipped and len(shipped) == 8 and "wf_ams_access_grant" in shipped
    assert f"{WF}_remind" not in shipped
    assert f"workflow:{WF}" in set(_pack()["intent_labels"])
    assert f"workflow:{WF}_remind" not in set(_pack()["intent_labels"])


def test_servers_are_cut_to_the_tools_the_pilot_calls():
    allowed = {s["server_key"]: set(s["allow_tools"]) for s in _pack()["mcp_servers"]}
    definition = compiled_definition(_pack(), WF)
    called = {(s["inputs"]["server"], s["inputs"]["tool"]) for s in definition["steps"]
              if s.get("activity") == "mcp_call"}
    assert called <= {(srv, t) for srv, tools in allowed.items() for t in tools}
    # skill owner's secret, plus each person's own PAT on the aegis Jira/Confluence servers
    # SR-10.1 uses (spec mcp-aegis-jira-confluence R-11: runner_pat / approver_pat)
    # + "user": the aegis DSMS servers (spec ams-dsms-aegis R-7) run on the caller's own lc-sso token
    assert {s["token_strategy"] for s in _pack()["mcp_servers"]} == {
        "skill_owner_secret", "runner_pat", "approver_pat", "user"}


def test_no_iam_write_and_the_reread_follows_the_grant_card():
    # #2757 R-6: aegis has no IAM write tool — AMS grants by hand on the 6.1 card, AgentOS
    # only reads IAM back; every card names a realm role that exists.
    steps = {s["id"]: s for s in _steps(_pack())}
    definition = compiled_definition(_pack(), WF)
    called = {(s["inputs"]["server"], s["inputs"]["tool"]) for s in definition["steps"]
              if s.get("activity") == "mcp_call"}
    iam = {c for c in called if c[0].startswith("iam")}
    assert iam == {("iam-catalog", "listIamApplications"), ("iam-catalog", "listIamRoles"),
                   ("iam-user-access", "findIamUser"), ("iam-user-access", "listIamUserRoles")}
    assert "s04_grant_approval" in steps["s04b_user_after"]["depends_on"] or any(
        "s04_grant_approval" in steps[d].get("depends_on", []) for d in steps["s04b_user_after"]["depends_on"])
    held = set().union(*realm_roles().values())
    assert {s["approver_role"] for s in steps.values() if s["type"] == "approval"} <= held


def test_conclusions_go_to_w1_02_with_evidence_and_no_monitor_note():
    # #2757 R-4…R-7: one hand-off per run — W1-02 for a conclusion (evidence image attached
    # by W1-02); system errors end degraded with a reason (no W1-04 note, 2026-12-07); both chains (TADS/VADS, FADS) install it.
    # #2954: the 2.4 question to the requester is W1-04's (keep_status), as SR-06.1
    steps = {s["id"]: s for s in _steps(_pack())}
    assert steps["s06_handoff"]["params"]["allowed_targets"] == ["wf_ams_w1_02"]
    assert "evidence_files" in steps["s06_handoff"]["params"]["handoff_inputs"]
    assert "s07_monitor_note" not in steps and "s06r_handoff" not in steps
    assert steps["s07_w104"]["params"]["allowed_targets"] == ["wf_ams_w1_04"]
    assert _pack()["deployment"]["workflow_tenants"][WF] == ["fptshop", "long_chau"]


def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers():
    from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden

    golden = load_golden(GOLDEN / f"{WF}.jsonl")
    assert golden.config["synthetic"] is True and golden.config["workflow_id"] == WF
    assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
    roles = realm_roles()
    step_role = {s["id"]: s.get("approver_role") for s in _steps(_pack())}
    for case in golden.cases:
        for appr in case["approvals"]:
            user = golden.config["users"][appr["as_user"]]
            assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(golden.cases) >= 5


def test_golden_passes_and_the_broken_set_exits_non_zero(tmp_path):
    # #2954: confirm pictures are read by the self-hosted OCR — offline through the golden's OCR double
    from services.tests.test_ams_2757_sr091_pack import run_golden_with_ocr

    assert RUN_TENANT == "long_chau"
    code, scores = run_golden_with_ocr(f"{WF}.jsonl", tmp_path / "ok")
    assert code == 0, scores["cases"]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    code, scores = run_golden_with_ocr(f"{WF}_broken.jsonl", tmp_path / "bad")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── PG: install → publish refused → bind → published ────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    # Operator config: v2 servers get the ONE MCP gateway URL (writers._server_base_url).
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def install_tables_installed_before(store, conn) -> None:
    """#2954 (spec ams-sr-09-1 AD-20): SR-09.1 binds ``ams_data_export_words`` / ``ams_title_policy_*`` of W7 BY NAME at
    install, and the sync manifest installs W7 before W6 — W7's tables (only them) stand for that earlier install."""
    from services.runtime.workforce_seed.pack_tables import install_tables

    w7 = load_pack_file("ams-w7-data-export.json")
    for tenant in ("fptshop", "long_chau"):
        install_tables(store, conn, w7, tenant)
    conn.commit()


def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-iam", "library-jira-confluence", "library-workflow",
                       "library-epayment", "library-uservices", "library-dsms",
                       "library-doc-library", "library-outside", "library-mrp",
                       "library-atlassian-aegis", "library-table", "library-ams-intake", "library-report",
                       "library-inside", "library-text"))  # #2954: Inside titles + OCR of the confirm block
    owner = _pack()["worker"]["owner_sub"]
    install_tables_installed_before(db, pg_conn)
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        set_header_names(pg_conn, tenant, ["iam", "jira-confluence"])
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 3
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
    assert seed_cli(["--pack", PACK_ID]) == 0  # idempotent re-seed keeps it published
    assert {workflow_row(pg_conn, f"{WF}.{t}")["status"] for t in TENANTS} == {"published"}


# #2167 F7: policies must survive every integration caller, before pack opt-in.
def _policy_definition():
    return {
        "option_exclusions": {"system_groups": ["^account operators$"]},
        "inputs": [{"name": "group", "type": "string", "required": False,
                    "x-agentos-options-from": {
                        "server": "s", "tool": "groups", "items": "/groups",
                        "value": ".", "label": ".", "exclude_policy": "system_groups"}}],
        "steps": [{"id": "approve", "type": "approval", "editable_inputs": ["group"],
                   "config": {"input_constraints": {
                       "group": {"exclude_policy": "system_groups"}}}}],
    }


def test_policy_source_is_resolved_by_pack_precheck():
    from services.runtime.workforce_seed.pack_checks import check_option_sources

    definition = _policy_definition()
    tools = {("s", "groups"): {"effects": "read", "delegation_level": "L0"}}
    check_option_sources(definition, tools)
    definition["option_exclusions"] = {}
    with pytest.raises(ValueError, match="Unknown option exclusion policy"):
        check_option_sources(definition, tools)


def test_policy_source_is_resolved_in_chat_before_options_load(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from services.runtime.intent import slot_options
    from services.runtime.intent.slots import spec_from_input
    from services.runtime.tools import mcp_options

    definition = _policy_definition()
    queries = []
    cursor = SimpleNamespace(
        execute=lambda sql, args: queries.append((sql, args)),
        fetchone=lambda: {"definition_json": definition},
    )
    connection = SimpleNamespace(cursor=lambda: nullcontext(cursor))
    monkeypatch.setattr(slot_options, "workflow_worker", lambda *a, **kw: "worker")

    async def load_options(*a, source, **kw):
        return mcp_options.pick({"groups": ["account operators", "business"]}, source)

    monkeypatch.setattr(mcp_options, "load_options", load_options)
    spec = spec_from_input(definition["inputs"][0])
    specs, given, refs = slot_options.prepare(
        connection, [spec, spec], label="workflow:wf", tenant_id="long_chau",
        given={"group": "business"}, principal_token=None)
    assert given == {"group": "business"}
    assert refs[slot_options.CHOICES_KEY]["group"] == [["business", "business"]]
    assert len(queries) == 1 and queries[0][1] == ("wf", "long_chau")
    assert all(s.choices == ("business",) for s in specs)


def test_finisher_preserves_authored_exclusion_policy():
    from _pack_from_template_build import _level, load_library
    from _pack_from_template_finish import finish
    from _pack_from_template_source import CATALOG

    draft = _draft()
    overlay = json.loads((PACKS / "authoring" / PACK_FILE).read_text("utf-8"))
    policy = _policy_definition()["option_exclusions"]
    # #2757: SR-09.1's draft is held back (a fragment replaces it) — the finisher property is
    # pinned on another draft workflow of the pack
    wf_id = "wf_ams_sr_10_1"
    overlay["workflows"].setdefault(wf_id, {})["option_exclusions"] = policy
    done = finish(draft, overlay, load_library(PACKS),
                  lambda s, t: _level(CATALOG.TOOL_LEVEL[s, t]), PACK_ID)
    got = next(w for w in done["workflows"] if w["id"] == wf_id)
    assert got["definition"]["option_exclusions"] == policy
    assert "option_exclusions" not in got


# #2167 F7 (A-2): the workflow precheck = the decide route's ``required_missing``. A
# carried, un-amended system group on a write AFTER the approval is refused before
# consent is recorded; values that are not certain before the write stay with the hub.
def _precheck_definition(param: str = "${group}") -> dict:
    definition = _policy_definition()
    definition["steps"] = [
        {"id": "approve", "type": "approval"},
        {"id": "write", "type": "mcp", "depends_on": ["approve"],
         "params": {"group": param},
         "config": {"input_constraints": {"group": {"exclude_policy": "system_groups"}}}},
    ]
    return definition


@pytest.mark.parametrize("group", ["account operators", " ACCOUNT   Operators "])
def test_policy_is_enforced_by_workflow_precheck_on_downstream_writes(group):
    from services.runtime.approval_amendments import required_missing

    found = required_missing(_precheck_definition(), "approve", {"group": group})
    assert set(found) == {"group"} and "Excluded system group" in found["group"]
    assert required_missing(_precheck_definition(), "approve", {"group": "business"}) == {}
    assert required_missing(_precheck_definition(), "approve", {"group": ""}) == {}


def test_workflow_precheck_leaves_uncertain_values_to_the_write_guard():
    from services.runtime.approval_amendments import required_missing

    expr = "${group || role_groups.groups.0}"
    assert required_missing(_precheck_definition(expr), "approve",
                            {"group": "account operators"}) == {}


# #2167 F8 (A-3): the run form is the third parse_source caller; it resolves the policy
# from the served workflow definition (red when it is called without the definition).
def test_policy_source_is_resolved_in_run_form_options(monkeypatch):
    import asyncio
    from contextlib import nullcontext
    from types import SimpleNamespace

    from services.api._run_form_options import input_options
    from services.runtime.intent import slot_options
    from services.runtime.tools import mcp_options

    definition = _policy_definition()
    monkeypatch.setattr(slot_options, "workflow_worker", lambda *a, **kw: "worker")

    async def load_options(*a, source, **kw):
        return mcp_options.pick({"groups": ["account operators", "business"]}, source)

    monkeypatch.setattr(mcp_options, "load_options", load_options)
    store = SimpleNamespace(_conn=lambda: nullcontext(None))
    served = {"inputs": definition["inputs"], "definition": definition}
    got = asyncio.run(input_options(store, served, wf_id="wf", tenant_id="long_chau",
                                    token=None, sub="u"))
    assert got["options"]["group"]["error"] is None
    assert [c["value"] for c in got["options"]["group"]["choices"]] == ["business"]
