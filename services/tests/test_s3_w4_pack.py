"""Factory Stage 3 W4 "Kênh & tích hợp" pack (T-31).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (this stem only),
    lints with 0 findings and differs from the draft ONLY in author data;
  * only INC-18.1 is deployed; the workflows whose core check runs on an external site
    (Web/App FPTShop, Facebook, NVC portal) or has no stated conclusion stay held;
  * every MCP tool is a READ; a matching order is never handed to WF-W1-02;
  * PG: installs in fptshop as ``tested``; publish refuses until bound, then publishes.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    seed_cli, set_header_names, workflow_row,
)

PACK_ID = "ams-w4-channel-integration-check"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
OVERLAY = PACKS / "authoring" / PACK_FILE
WF = "wf_ams_inc_18_1"
HELD = ("wf_ams_inc_02_1", "wf_ams_inc_02_2", "wf_ams_inc_02_3", "wf_ams_inc_04_1",
        "wf_ams_inc_04_2", "wf_ams_inc_06_1", "wf_ams_inc_09_1")
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
TEMPLATES = ROOT.parents[1] / "tmp"  # the use-case workbooks live outside the repo (B's files)

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _draft() -> dict:
    return json.loads(DRAFT.read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(pack: dict) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack, WF)["definition"]["steps"]}


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_reproducible_from_the_generator():
    """Draft = the generator's output; finished pack = finish(draft, overlay) — this stem."""
    import pack_from_template as gen
    from _pack_from_template_build import _level, build_all, dump, load_library
    from _pack_from_template_finish import check_markers, finish
    from _pack_from_template_source import CATALOG, CONFIG, load_config, read_templates

    cfg = load_config(CONFIG)
    data = read_templates({"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                           "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"}, cfg)
    library = load_library(gen.PACK_DIR)
    packs, _ = build_all(data, library, cfg)
    assert dump(packs[PACK_ID]) == DRAFT.read_text(encoding="utf-8")
    done = finish(packs[PACK_ID], json.loads(OVERLAY.read_text(encoding="utf-8")), library,
                  lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)
    check_markers({PACK_ID: done})
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_no_finding():
    import pack_lint

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0


def test_only_author_data_differs_from_the_generator_draft():
    src = _wf(_draft(), WF)["definition"]["steps"]
    got = _wf(_pack(), WF)["definition"]["steps"]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    for a, b in zip(got, src, strict=True):
        assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
            {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, a["id"]
        assert set(a.get("params") or {}) == set(b.get("params") or {}), a["id"]
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_every_workflow_installs_and_the_tested_ones_say_why():
    """S3i-gen (B 2026-10-25): every W4 workflow is generated without a placeholder. The
    real-system ones (INC-18.1, INC-09.1) publish; Web/App FPTShop (planned MCP of the
    FPTShop team), Facebook (planned, external MCP gateway) and the NVC portal (no API — a
    machine step waiting for a recording from a real session) stay 'tested'."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "dwf_catalog", ROOT / "docs" / "specs" / "_tools" / "dwf_catalog.py")
    cat = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cat)
    pack = _pack()
    assert [w["id"] for w in pack["workflows"]] == [w["id"] for w in _draft()["workflows"]]
    assert {w["id"] for w in pack["workflows"] if w["status"] == "published"} == {
        WF, "wf_ams_inc_09_1"}
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))["workflows"]
    assert not [w for w, v in overlay.items() if v.get("deploy") is False]
    for wf_id in HELD:
        wf = _wf(pack, wf_id)
        compiled = compiled_definition(pack, wf_id)
        planned = {s["inputs"]["server"] for s in compiled["steps"]
                   if s.get("activity") == "mcp_call" and s["inputs"]["server"] in cat.PLANNED}
        device = [s for s in compiled["steps"] if s.get("activity") == "edge_dispatch"
                  and not s["inputs"].get("recording_id")]
        assert wf["status"] == ("published" if wf_id == "wf_ams_inc_09_1" else "tested"), wf_id
        if wf_id == "wf_ams_inc_02_3":
            # spec ams-inc-02-3-aegis AD-12: it reads the aegis servers only (no planned server, no
            # device step) and the pack still keeps it 'tested' on purpose: publishing it from the pack
            # would add it to the W1 dispatcher routes and widen the inputs of every published target
            assert not planned and not device
            continue
        assert bool(planned or device) == (wf["status"] == "tested"), wf_id


def test_every_tool_is_a_read_and_the_status_comparison_is_by_order():
    from tools.mcp_mock import load_fixture

    pack = _pack()
    assert {s["server_key"] for s in pack["mcp_servers"]} == {
        "cms", "facebook", "fptshop-web", "ict-product-read", "ict-product-search",
        "jira-requester-read", "omni", "pos", "promotion", "rsa-by-project", "rsa-ict"}
    for server in pack["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        assert {effects[t] for t in server["allow_tools"]} == {"read"}, server["server_key"]
        assert server["delegation_level"] == "L0"
    compiled = compiled_definition(pack, WF)
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert len(calls) == 2 and all(s["inputs"]["compiled_effects"] == "read" for s in calls)
    compare = _steps(pack)["s02b_compare"]["params"]
    assert compare == {"keys": ["order_code"], "tolerance": 0,
                       "compare_fields": ["status", "created_at", "completed_at"]}


def test_only_a_mismatch_hands_back_to_w1_02_with_the_ticket_envelope():
    step = _steps(_pack())["s03b_handoff"]
    assert step["guard"] == "s02b_compare.reconciled.0._match != 'match'"
    assert step["params"]["target_workflow"] == "wf_ams_w1_02"
    assert set(step["params"]["handoff_inputs"]) == {"issue_key", "project_key",
                                                      "issue_type", "pl"}


def test_b_owns_the_worker_like_the_other_ams_pilots():
    """Spec decision 2026-10-24: B is the owner of every pilot worker (as W1/W6/W7)."""
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    assert _pack()["worker"]["owner_sub"] == w1["worker"]["owner_sub"] == "khoipd"


# ── PG: install → publish refused → bind → published ─────────────────────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    # facebook is an external-zone server (dwf_catalog.ZONE + its contract): a new row
    # gets the EXTERNAL gateway endpoint, never the internal one (mcp-external-gateway R-8).
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL",
                       "http://ext-gw.agentos-external.svc.cluster.local/mcp")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_as_tested_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-rsa", "library-pos", "library-reconcile", "library-rules",
                       "library-workflow", "library-table", "library-cms", "library-omni",
                       "library-promotion", "library-fptshop-web", "library-facebook"))
    pack = _pack()
    owner = pack["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    for tenant in pack["deployment"]["tenants"]:
        set_header_names(pg_conn, tenant, [s["server_key"] for s in pack["mcp_servers"]])
    from services.runtime.workforce_seed import pack_v2

    for wf in pack["workflows"]:
        for tenant in pack_v2.workflow_scope(pack, wf["id"]):
            wf_id = pack_v2.instance_id(wf["id"], tenant, True)
            assert workflow_row(pg_conn, wf_id)["status"] == "tested", wf_id
            if wf["id"] == "wf_ams_inc_06_1":
                # the NVC machine step has no recording: refused at the door (S3i-gen)
                with pytest.raises(PublishRefused) as exc:
                    publish(pg_conn, wf_id, tenant, owner)
                pg_conn.rollback()
                assert exc.value.reason in ("mcp_credential", "device_recording"), wf_id
                bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                       owner=owner)
                with pytest.raises(PublishRefused) as exc:
                    publish(pg_conn, wf_id, tenant, owner)
                pg_conn.rollback()
                assert exc.value.reason == "device_recording" and "NVC" in str(exc.value)
            if wf["status"] != "published":
                continue
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) >= 2
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
