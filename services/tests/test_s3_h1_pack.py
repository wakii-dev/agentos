"""Factory Stage 3 H1 "Dữ liệu tuyển dụng (TA)" pack (WF-HR-01, WF-HR-03, WF-HR-15).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (in-process
    ``generate(finish_packs=True)`` reproduces it byte-for-byte), lints with 0 findings
    (signed RAI record) and differs from the draft ONLY in author data;
  * HR is an HO shared service: one pack, both tenants, SSC reads scoped per tenant;
  * WF-HR-01 / WF-HR-03 are HELD (``deploy: false``): candidate data (CV, contact data,
    blacklist) never ships until the pool, the blacklist basis and the generator gaps are
    resolved — their MCP tools (SharePoint, Bapp) are not in the pack either;
  * WF-HR-15 is read-only, calls no model, and is requested ``tested`` (not published):
    its classification / SLA / report rows are not built yet;
  * the synthetic golden passes on the shared fake engine in BOTH tenants, the broken set
    exits ≠ 0;
  * PG: installs in both tenants as ``tested``; publish refuses until bound, then the
    owner's gate publishes it (the gate works; CI seeding leaves it ``tested``).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compile_workflows, compiled_definition,
    install_libraries, publish, run_golden, seed_cli, set_header_names, workflow_row,
)

PACK_ID = "hr-h1-recruitment-data"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
WF = "wf_hr_15"
HELD = ("wf_hr_01", "wf_hr_03")
TENANTS = ("fptshop", "long_chau")
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack(), WF)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_reproducible_from_the_generator():
    """Draft + finished pack of THIS stem, regenerated in-process (other stems' overlays,
    possibly mid-authoring, are not part of this pack: H1 is no dispatcher target)."""
    import pack_from_template as gen
    from _pack_from_template_finish import check_markers, finish, load_overlays, widen_contracts
    from _pack_from_template_source import CATALOG

    cfg = gen.load_config(gen.CONFIG)
    library = gen.load_library(gen.PACK_DIR)
    data = gen.read_templates(
        {"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
         "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}, cfg)
    packs, _ = gen.build_all(data, library, cfg)
    assert gen.dump(packs[PACK_ID]) == DRAFT.read_text(encoding="utf-8")
    done = {PACK_ID: finish(packs[PACK_ID], load_overlays(gen.AUTHORING_DIR)[PACK_ID], library,
                            lambda srv, tool: gen._level(CATALOG.TOOL_LEVEL[(srv, tool)]),
                            PACK_ID)}
    widen_contracts(done)
    check_markers(done)
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [(f.check, f.message) for f in found] == []
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)
    rai = json.loads((ROOT / "docs" / "governance" / "rai" / PACK_FILE).read_text("utf-8"))
    assert rai["signed_by"]["sub"] == "khoipd" and rai["signed_at"] == "2026-10-25"
    assert set(rai["data_classes"]) == {WF}  # signed for the deployed workflow only


def test_only_author_data_differs_from_the_generator_draft():
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    src = _wf(draft, WF)["definition"]["steps"]
    got = _wf(_pack(), WF)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]


def test_candidate_data_workflows_are_held_and_their_tools_left_out():
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == [WF]
    assert pack["intent_labels"] == [f"workflow:{WF}"]
    assert {s["server_key"] for s in pack["mcp_servers"]} == {"ssc", "inside"}
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    assert {w["id"] for w in draft["workflows"]} >= set(HELD)  # the template still has them


def test_hr_is_shared_and_each_tenant_reads_only_its_own_ssc_tickets():
    pack = _pack()
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS),
                                  "tenant_params": {"fptshop": {"ssc_company": "FPTSHOP"},
                                                    "long_chau": {"ssc_company": "LONGCHAU"}}}
    steps = _steps()
    for sid in ("s01_search_tickets", "s03a_search_tickets"):
        assert steps[sid]["params"]["company_code"] == "${tenant.ssc_company}"
    assert steps["s01_search_tickets"]["params"]["category"] == "resignation"
    assert steps["s03a_search_tickets"]["params"]["category"] == "recruitment"
    for tenant, code in (("fptshop", "FPTSHOP"), ("long_chau", "LONGCHAU")):
        compiled = compile_workflows(pack, tenant)
        text = json.dumps(next(iter(compiled.values())).definition, ensure_ascii=False)
        assert f'"company_code": "{code}"' in text, tenant


def test_the_deployed_workflow_is_read_only_held_tested_and_calls_no_model():
    from tools.mcp_mock import load_fixture

    wf = _wf(_pack(), WF)
    # S3i-gen: the logic rows keep their reads AND gain their logic part — classification has
    # no definition (a TA person step with the reason), SLA is undefined (a data gap), so the
    # workflow stays 'tested'; the HITL "TA xác nhận" is the generated final approval
    assert wf["status"] == "tested"
    for server in _pack()["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        assert {effects[t] for t in server["allow_tools"]} == {"read"}
        assert server["delegation_level"] == "L0"
    compiled = compiled_definition(_pack(), WF)
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert len(calls) == 4 and all(s["inputs"]["compiled_effects"] == "read" for s in calls)
    steps = _steps()
    assert steps["s02b_human_task"]["type"] == "approval"
    assert "cần skill mới" in steps["s02b_human_task"]["degrade_when_skipped"]["reason"]
    assert steps["s03b_sentinel"]["skill_ref"]["skill_id"] == "row_rule_check"
    assert steps["s04b_report"]["skill_ref"]["skill_id"] == "table_report_file"
    assert steps["s05_approval"]["title"].startswith("Đề xuất TA xác nhận")
    kinds = {op.get("kind") for s in compiled["steps"]
             for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert not kinds & {"extract", "llm_generate"}  # no model


# ── golden on the shared fake engine ─────────────────────────────────────────


@pytest.mark.parametrize("tenant", TENANTS)
def test_the_golden_passes_in_both_tenants(tmp_path, tenant):
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(_pack(), tenant), tenant=tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


def test_the_deliberately_broken_case_exits_non_zero(tmp_path):
    code, scores, _ = run_golden(GOLDEN / f"{WF}_broken.jsonl", tmp_path,
                                 compile_workflows(_pack(), "fptshop"), tenant="fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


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

    install_libraries(("library-ssc", "library-inside", "library-rules", "library-report"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path (both tenants)
    for tenant in TENANTS:
        wf_id = f"{WF}.{tenant}"
        assert workflow_row(pg_conn, wf_id)["status"] == "tested"
        with pg_conn.cursor() as cur:
            cur.execute("SELECT id FROM workflows WHERE id = ANY(%s)",
                        ([f"{h}.{tenant}" for h in HELD],))
            assert cur.fetchall() == []  # held workflows are not installed
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, tenant, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential"
        set_header_names(pg_conn, tenant, ["ssc", "inside"])
        # ssc.search_tickets ×2 + ssc.get_ticket + inside.get_headcount
        assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                      owner=owner) == 4
        publish(pg_conn, wf_id, tenant, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
