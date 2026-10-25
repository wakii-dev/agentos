"""Factory Stage 3 H5 "QHLĐ – Hợp đồng & đánh giá" pack (WF-HR-07; WF-HR-06 held).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (finished IN-PROCESS for
    this stem only), lints with 0 findings (signed RAI record), and differs from the draft
    ONLY in author data;
  * WF-HR-06 is held: its survey step stays 'cần skill mới' (chờ sub-system khảo sát của
    AgentOS) and the workflow is not in the finished pack;
  * HR is an HO shared service: one pack, both tenants, approvals on realm HR roles;
  * every L3 write (eContract create / submit, Inside attach) comes after an approval of
    the same run; the Inside attach is paired by the run's own employee_id;
  * PG: installs in both tenants as ``tested``; publish refuses until bound, then publishes.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "hr-h5-labor-contract-review"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
TENANTS = ("fptshop", "long_chau")
WF = "wf_hr_07"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)
L3_WRITES = {("econtract", "create_contract"), ("econtract", "submit_contract_signing"),
             ("inside", "attach_contract")}

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict, wf_id: str = WF) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, wf_id)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_this_stem_s_draft_plus_its_overlay():
    """In-process ``--finish`` of THIS stem only (other workers' overlays are not read)."""
    import pack_from_template as P
    from _pack_from_template_build import _level, build_all, dump, load_library
    from _pack_from_template_finish import check_markers, finish, widen_contracts
    from _pack_from_template_source import CATALOG, CONFIG, load_config, read_templates

    templates = {"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                 "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}
    library = load_library(P.PACK_DIR)
    packs, _ = build_all(read_templates(templates, load_config(CONFIG)), library,
                         load_config(CONFIG))
    assert dump(packs[PACK_ID]) == DRAFT.read_text(encoding="utf-8")
    overlay = json.loads((P.AUTHORING_DIR / PACK_FILE).read_text(encoding="utf-8"))
    done = {PACK_ID: finish(packs[PACK_ID], overlay, library,
                            lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)}
    widen_contracts(done)
    check_markers(done)
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [(f.check, f.message) for f in found] == []  # L3: signed RAI record clears rai


def test_only_author_data_differs_from_the_generator_draft():
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    src = _wf(draft, WF)["definition"]["steps"]
    got = _wf(_pack(), WF)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]
        assert set(a.get("params") or {}) == set(b.get("params") or {}), a["id"]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_the_360_review_is_held_on_the_agentos_survey_sub_system():
    """WF-HR-06 step 8 'Thu kết quả survey' has no tool (B 2026-10-25: survey = a future
    AgentOS sub-system). S3i-gen: the generator now makes it a PERSON step carrying that
    reason, so the structure installs; the workflow stays undeployed on authoring data gaps
    (evaluator mail addresses, the rule-file columns, the survey results feed the score)."""
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    survey = _steps(draft, "wf_hr_06")["s08_human_task"]
    assert survey["type"] == "approval" and "skill_ref" not in survey
    assert "chờ sub-system khảo sát của AgentOS" in survey["degrade_when_skipped"]["reason"]
    cfg = json.loads((ROOT / "scripts" / "_pack_from_template_config.json").read_text("utf-8"))
    assert "khảo sát của AgentOS" in cfg["platform_rows"]["pending_channels"]["survey-tool"]
    overlay = json.loads((PACKS / "authoring" / PACK_FILE).read_text(encoding="utf-8"))
    assert overlay["workflows"]["wf_hr_06"] == {"deploy": False}
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == [WF]
    assert pack["intent_labels"] == [f"workflow:{WF}"]
    assert {s["server_key"] for s in pack["mcp_servers"]} == {"econtract", "inside",
                                                               "long-chill"}


def test_hr_is_shared_by_both_tenants_and_approved_by_realm_hr_roles():
    pack = _pack()
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
    assert _wf(pack, WF)["status"] == "published"
    roles = set().union(*realm_roles().values())
    approvals = {sid: s["approver_role"] for sid, s in _steps(pack).items()
                 if s["type"] == "approval"}
    assert approvals == {"s03_approval": "hr.approver", "s05_approval": "hr.lead",
                         "s10_approval": "hr.approver"}
    assert set(approvals.values()) <= roles


def test_every_l3_write_runs_only_after_an_approval_of_the_same_run():
    compiled = compiled_definition(_pack(), WF)["steps"]
    seen_approval, writes = False, []
    for step in compiled:
        if step["type"] == "approval":
            seen_approval = True
        if step.get("activity") == "mcp_call" and \
                step["inputs"]["compiled_effects"] == "write":
            key = (step["inputs"]["server"], step["inputs"]["tool"])
            writes.append(key)
            if key in L3_WRITES:
                assert seen_approval, key
    assert L3_WRITES <= set(writes)
    levels = {s["server_key"]: s["delegation_level"] for s in _pack()["mcp_servers"]}
    assert levels == {"econtract": "L3", "inside": "L3", "long-chill": "L2"}


def test_the_inside_attach_is_paired_by_the_run_s_own_employee():
    steps = _steps(_pack())
    attach = steps["s11b_attach_contract"]
    assert attach["params"]["employee_id"] == "${employee_id}"
    assert attach["for_each"]["over"] == "${s11a_get_signed_file.items}"
    assert "item.employee_id == employee_id" in steps["s04_create_contract"]["guard"]
    inputs = {i["name"]: i for i in _wf(_pack(), WF)["definition"]["inputs"]}
    assert inputs["employee_id"]["required"] is True
    assert inputs["contract_template"]["values"] == ["hdtv", "hdld", "plhd"]


# ── PG: install → publish refused → bind → published (both tenants) ─────────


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


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_in_both_tenants_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-inside", "library-econtract", "library-long-chill",
                       "library-table", "library-rules", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, ["inside", "econtract", "long-chill"])
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        # MCP usages: inside ×2, econtract ×5, long-chill ×2
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 9
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"

