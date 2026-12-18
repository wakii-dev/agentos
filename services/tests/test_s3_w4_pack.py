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
        "wf_ams_inc_04_2", "wf_ams_inc_09_1")  # #2025: INC-06.1 moved to W2
SEED_PUBLISHED = ("wf_ams_inc_02_1", "wf_ams_inc_02_3", "wf_ams_inc_18_1")  # published by the seed itself (EKS 2026-11-29: INC-02.2 is not — it takes the bind path). #2307: since the POS read moved onto ict-order-read in library-ict-sales (installed above), every INC-18.1 skill resolves and the seed publishes it — at merge-base mcp_pos_get_order was missing so it stayed 'tested'.
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
#: #2307 (spec ams-inc-18-1-aegis AD-25 / AD-29): INC-18.1 1.2.0 pins the HARD snapshot read (1.0.0, keeps
#: awaiting_login) and retitles its reads (Monitor identity), like INC-12.1 in test_s1_w3_pack
AUTHOR_KEYS_BY_WF = {"wf_ams_inc_18_1": AUTHOR_KEYS | {"title", "skill_ref"}}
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
    # #3350: the shared bot-comment block (ams_agent_comments, include_blocks) adds two steps before
    # s00b_ticket_facts and its exit step to that step's depends_on — nothing else differs from the draft
    block = {"ib_agent_comments", "ib_comment_history"}
    got = [s for s in _wf(_pack(), WF)["definition"]["steps"] if s["id"] not in block]
    assert [s["id"] for s in got] == [s["id"] for s in src]
    keys = AUTHOR_KEYS_BY_WF.get(WF, AUTHOR_KEYS)
    for a, b in zip(got, src, strict=True):
        if "depends_on" in a:
            a = {**a, "depends_on": [d for d in a["depends_on"] if d not in block]}
        assert {k: v for k, v in a.items() if k not in keys} == \
            {k: v for k, v in b.items() if k not in keys}, a["id"]
        if WF in AUTHOR_KEYS_BY_WF:  # #2307: INC-18.1 may ADD params (evidence column_map / info), never drop
            assert set(a.get("params") or {}) >= set(b.get("params") or {}), a["id"]
        else:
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
        WF, "wf_ams_inc_09_1", "wf_ams_inc_02_3",  # 02.3: #2053, AD-22
        "wf_ams_inc_02_2",  # 02.2: #2389, AD-24 published, AD-29 paused 1.2.7, AD-30 republished 1.2.8
        "wf_ams_inc_02_1"}  # 02.1: #2321 T-9, spec ams-inc-02-1-aegis AD-5 (draft 6)
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))["workflows"]
    assert not [w for w, v in overlay.items() if v.get("deploy") is False]
    for wf_id in HELD:
        wf = _wf(pack, wf_id)
        compiled = compiled_definition(pack, wf_id)
        planned = {s["inputs"]["server"] for s in compiled["steps"]
                   if s.get("activity") == "mcp_call" and s["inputs"]["server"] in cat.PLANNED}
        device = [s for s in compiled["steps"] if s.get("activity") == "edge_dispatch"
                  and not s["inputs"].get("recording_id")]
        assert wf["status"] == ("published" if wf_id in (
            "wf_ams_inc_09_1", "wf_ams_inc_02_1", "wf_ams_inc_02_2", "wf_ams_inc_02_3") else "tested"), wf_id
        if wf_id in ("wf_ams_inc_02_1", "wf_ams_inc_02_2", "wf_ams_inc_02_3"):
            # spec ams-inc-02-3-aegis: it reads the aegis servers only (no planned server, no device
            # step). AD-12 kept it 'tested' so that publishing from the pack would not widen the inputs of
            # every published target; AD-22 (#2053, mentor approve) publishes it WITHOUT widening: the
            # dispatcher does not pass product_ref, 02.3 reads it from the ticket (on_handoff).
            # spec ams-inc-02-1-aegis AD-5 (draft 6, #2321 T-9): 02.1 reads the aegis servers only and is published.
            # spec ams-inc-02-2-aegis (#2389): 02.2 likewise (aegis + jira-files); AD-24 published it
            # (2026-11-25), AD-29 paused it at 1.2.7, and AD-30 (owner 2026-11-30, item 69) republishes
            # 1.2.8 after fixing Rules 1–5 and verifying on 6 real CI SKUs across 6 categories.
            assert not planned and not device
            continue
        assert bool(planned or device) == (wf["status"] == "tested"), wf_id


def test_every_tool_is_a_read_and_the_status_comparison_is_by_order():
    from tools.mcp_mock import load_fixture

    pack = _pack()
    assert {s["server_key"] for s in pack["mcp_servers"]} == {
        "facebook", "ict-order-read", "ict-payment-read", "ict-pim-portal-read",
        "ict-product-read", "ict-product-search", "ict-promotion-read", "jira-files",
        "jira-requester-read", "omni", "ict-warranty-read", "ict-return-read"}
    # #2389: − cms, fptshop-web; #2307: − pos; INC-09.1: − rsa-ict, − rsa-by-project, + ict-*-read
    for server in pack["mcp_servers"]:
        effects = {t["name"]: t["effects"] for t in load_fixture(server["server_key"])["tools"]}
        assert {effects[t] for t in server["allow_tools"]} == {"read"}, server["server_key"]
        assert server["delegation_level"] == "L0"
    compiled = compiled_definition(pack, WF)
    calls = [s for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    # #2307: ticket + mRSA + POS, all reads; the comparison is the pack's status map (test_ams_2307_inc181_rules)
    assert len(calls) == 3 and all(s["inputs"]["compiled_effects"] == "read" for s in calls)
    assert [s["inputs"]["server"] for s in calls] == [
        "jira-requester-read", "ict-order-read", "ict-order-read"]


def test_only_a_mismatch_hands_back_to_w1_02_with_the_ticket_envelope():
    """#2307: INC-18.1 — the lệch conclusions AND ``matched`` (nháp 14, AD-39: ca khớp đi
    W1-02 → W1-04 → 3. Testing) go to WF-W1-02 (the full §4.2 card is pinned in
    test_ams_2307_inc181_pack)."""
    step = _steps(_pack())["s03g_handoff"]
    assert step["guard"].startswith(
        "s03a_detect.decisions.0.check_id in ['matched', 'pos_not_received', 'pos_not_completed', 'status_mismatch']")
    assert step["params"]["target_workflow"] == "wf_ams_w1_02"
    assert {"issue_key", "project_key", "issue_type", "pl"} <= set(step["params"]["handoff_inputs"])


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


#: W1 tables a W4 workflow reads (one table, one owning pack): INC-09.1 1.6.0 s00v_requester_version.
W1_TABLES = ("ams_reopen_statuses",)


def _install_w1_tables(store, tenants) -> None:
    """Install the W1 tables W4 reads under W1's pack id, as installing W1 first does (cf. test_s1_w7_pack)."""
    from services.runtime.workforce_seed.pack_tables import install_tables

    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    tables = [t for t in w1["tables"] if t["name"] in W1_TABLES]
    assert {t["name"] for t in tables} == set(W1_TABLES)
    with store._conn() as conn:  # noqa: SLF001
        for tenant in tenants:
            install_tables(store, conn, {"pack_id": w1["pack_id"], "tables": tables}, tenant)
        conn.commit()


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_as_tested_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-rsa", "library-pos", "library-reconcile", "library-rules",
                       "library-workflow", "library-table", "library-cms", "library-omni",
                       "library-promotion", "library-fptshop-web", "library-facebook",
                       "library-atlassian-aegis", "library-ict-product", "library-ict-sales",
                       "library-ict-pim-portal", "library-text", "library-report",
                       "library-ams-intake"))  # INC-09.1 1.6.0: s00v_requester_version (ams_requester_version)
    # #2321: the seed refuses a published workflow whose skills are not in the tenant library
    # (INC-02.1 / 02.2 / 02.3: jira ticket read, product / PIM / promotion / order / payment reads, OCR, evidence)
    pack = _pack()
    owner = pack["worker"]["owner_sub"]
    _install_w1_tables(db, pack["deployment"]["tenants"])
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    for tenant in pack["deployment"]["tenants"]:
        set_header_names(pg_conn, tenant, [s["server_key"] for s in pack["mcp_servers"]])
    from services.runtime.workforce_seed import pack_v2

    for wf in pack["workflows"]:
        for tenant in pack_v2.workflow_scope(pack, wf["id"]):
            wf_id = pack_v2.instance_id(wf["id"], tenant, True)
            if wf["id"] in SEED_PUBLISHED:
                # aegis-only workflows: at seed time the test's servers carry no header names yet, so the
                # credential gate finds nothing missing and the seed publishes them (#2321, EKS 2026-11-27).
                assert workflow_row(pg_conn, wf_id)["status"] == "published", wf_id
                continue
            assert workflow_row(pg_conn, wf_id)["status"] == "tested", wf_id
            if wf["status"] != "published":
                continue
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) >= 1  # INC-09.1: chỉ jira-requester-read còn skill_owner_secret
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
