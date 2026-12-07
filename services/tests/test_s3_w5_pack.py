"""Factory Stage 3 — W5 "Hỗ trợ dữ liệu khách hàng & tiêm chủng" pack (11 workflows).

Pinned (red when the property is broken):
  * the finished pack is the generator draft + the authoring overlay (reproducible), lints
    with 0 findings (signed RAI record) and differs from the draft ONLY in author data;
  * Long Châu only (template: tenant long_chau for every W5 workflow);
  * personal + health data: every workflow declares its data classes; no LLM step; the
    SĐT never reaches a Jira comment; no delete / TCQG-push tool is installed;
  * the ONE L3 write (rsa-vaccine.update_customer) follows an AMS approval guarded on the
    SAME "2 mã KH cùng một KH" condition; deletions and the TCQG push are person steps
    that never auto-skip;
  * wf_ams_sr_01_1 stays ``tested`` (removing the code from the wrong customer has no step);
  * PG: installs as ``tested``; publish refuses until the owner's credentials are bound,
    then publishes; a re-seed keeps it published.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, compiled_definition, install_libraries, publish,
    realm_roles, seed_cli, set_header_names, workflow_row,
)
from services.tests._dwf_finish_support import without_notice_gates

PACK_ID = "ams-w5-customer-vaccination-data"
PACK_FILE = f"{PACK_ID}.json"
DRAFT = PACKS / "drafts" / PACK_FILE
TENANT = "long_chau"
AUTHOR_KEYS = {"params", "approver_role", "guard", "degrade_when_skipped", "inputs", "for_each"}
HELD = "wf_ams_sr_01_1"
PHONE_INPUT = "customer_phone"  # generated name of "SĐT KH" (config workflow_inputs.phrases)
TEMPLATES = ROOT.parents[1] / "tmp"

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _draft() -> dict:
    return json.loads(DRAFT.read_text(encoding="utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _ids() -> list[str]:
    return [w["id"] for w in _pack()["workflows"]]


# ── offline ──────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not (TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx").exists(),
                    reason="use-case workbooks are B's files outside the repo")
def test_the_finished_pack_is_the_draft_plus_the_overlay():
    """In-process ``--finish`` of THIS stem only (the CLI rewrites every pack)."""
    import pack_from_template as gen
    from _pack_from_template_build import _level, dump, load_library
    from _pack_from_template_finish import check_markers, finish, load_overlays
    from _pack_from_template_source import CATALOG

    files = gen.generate({"ams": TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx",
                          "hr": TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"})
    draft = json.loads(files[gen.DRAFT_DIR / PACK_FILE])
    assert draft == _draft()
    done = finish(draft, load_overlays(gen.AUTHORING_DIR)[PACK_ID], load_library(gen.PACK_DIR),
                  lambda srv, tool: _level(CATALOG.TOOL_LEVEL[(srv, tool)]), PACK_ID)
    check_markers({PACK_ID: done})
    # S3i-gen: the cross-pack finish (derived dispatcher targets + widened contracts)
    from services.tests._dwf_finish_support import finished_text

    assert finished_text(PACK_ID) == (PACKS / PACK_FILE).read_text(encoding="utf-8")


def test_the_pack_lints_with_zero_findings():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found] == []  # L3 cleared by docs/governance/rai/<pack_id>.json


def test_only_author_data_differs_from_the_generator_draft():
    draft = _draft()
    fragments = {"wf_ams_sr_04_2"}  # #2465: a hand-written fragment, not in the generator draft
    assert [i for i in _ids() if i not in fragments] == [w["id"] for w in draft["workflows"]]
    # #2655: SR-15.1 2.0.0 is a hand-written fragment that REPLACES the draft workflow of the same
    # id (overlay `deploy: false`), as SR-13.1 in W2 — pinned by test_ams_2655_sr151_pack.py
    # #2652: so is SR-18.1 2.0.0 (test_ams_2652_sr181_pack.py)
    # #2724: so is SR-01.1 2.0.0 (test_ams_2724_sr011_pack.py)
    # #2746: so is SR-01.2 2.0.0 (test_ams_2746_sr012_pack.py)
    # #2731: and SR-14.1 2.0.0 (2.0.1 #2773) (test_ams_2731_sr141_pack.py)
    replaced = {"wf_ams_sr_15_1", "wf_ams_sr_18_1", "wf_ams_sr_01_1", "wf_ams_sr_01_2", "wf_ams_sr_14_1"}
    for wf_id in (i for i in _ids() if i not in fragments | replaced):
        src = _wf(draft, wf_id)["definition"]["steps"]
        got = without_notice_gates(_wf(_pack(), wf_id)["definition"]["steps"])
        assert [s["id"] for s in got] == [s["id"] for s in src]
        for a, b in zip(got, src, strict=True):
            assert {k: v for k, v in a.items() if k not in AUTHOR_KEYS} == \
                {k: v for k, v in b.items() if k not in AUTHOR_KEYS}, (wf_id, a["id"])
            assert set(a.get("params") or {}) == set(b.get("params") or {}), (wf_id, a["id"])
    assert "TODO_" not in json.dumps(_pack(), ensure_ascii=False)


def test_long_chau_only_and_every_workflow_published():
    """S3i-gen: SR-01.1's second write (remove the code from the other customer) is now a
    generated step (split_writes) — no workflow is held any more."""
    pack = _pack()
    assert pack["deployment"] == {"kind": "tenant"} and pack["tenant_id"] == TENANT
    status = {w["id"]: w["status"] for w in pack["workflows"]}
    assert set(status.values()) == {"published"} and len(status) == 11 and HELD in status


def test_personal_and_health_data_is_declared_and_kept_minimal():
    for wf in _pack()["workflows"]:
        assert wf["data_classes"] and wf["data_purpose"], wf["id"]
        compiled = compiled_definition(_pack(), wf["id"])
        kinds = {op.get("kind") for s in compiled["steps"]
                 for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations")
                 or []}
        assert not kinds & {"extract", "llm_generate"}, wf["id"]  # no model sees the data
        for step in wf["definition"]["steps"]:
            body = (step.get("params") or {}).get("comment_body") or ""
            assert f"${{{PHONE_INPUT}}}" not in body, (wf["id"], step["id"])
    health = {w["id"] for w in _pack()["workflows"] if "health_data" in w["data_classes"]}
    assert {"wf_ams_sr_01_1", "wf_ams_sr_11_1", "wf_ams_sr_14_1", "wf_ams_sr_15_1",
            "wf_ams_sr_18_1", "wf_ams_sr_18_2", "wf_ams_sr_19_1"} <= health


def test_the_only_write_tools_are_the_approved_update_and_ticket_comments():
    from tools.mcp_mock import load_fixture

    tools = {(s["server_key"], t) for s in _pack()["mcp_servers"] for t in s["allow_tools"]}
    for server, tool in tools:
        effects = {t["name"]: t["effects"] for t in load_fixture(server)["tools"]}[tool]
        if effects != "read":
            assert (server, tool) in {("rsa-vaccine", "update_customer"),
                                      ("jira-confluence", "jira_add_comment"),
                                      ("lc-family-write", "inactivateFamily")}, (server, tool)
    assert ("rsa-vaccine", "push_tcqg_dose") not in tools
    # #2465 / #2491: lc-family-* go through aegis as a person (strategies per workflow);
    # jira-requester-read reads with the runner's PAT
    assert {s["server_key"]: s["token_strategy"] for s in _pack()["mcp_servers"]
            if s["token_strategy"] != "skill_owner_secret"} == {
        "jira-requester-read": "runner_pat", "lc-family-read": "user", "lc-family-write": "user",
        "vac-person-lookup": "user", "vac-person-lookup-by-phone": "user",  # #2652 SR-18.1 / #2746 SR-01.2: Monitor SSO (item_actor_sso)
        "vac-injection-history-read": "user"}  # #2731 SR-14.1: same, open appointments + doses


def test_the_rsa_update_follows_an_ams_approval():
    # #2746: SR-01.2 2.0.0 is hand-written and writes nothing (test_ams_2746_sr012_pack.py); SR-01.1 is the one with the update
    steps = {s["id"]: s for s in _wf(_pack(), "wf_ams_sr_01_1")["definition"]["steps"]}
    updates = [s for s in steps.values()
               if s.get("skill_ref", {}).get("skill_id") == "mcp_rsa_update_customer"]
    assert updates
    assert updates[0]["depends_on"] == ["s03_approval"]
    assert steps["s03_approval"]["approver_role"] in set().union(*realm_roles().values())
    # #2724: its own guard (ready_to_write) and the two writes are pinned in test_ams_2724_sr011_pack.py;
    # here only that every write waits for the same approval guard
    for update in updates:
        assert update["guard"].startswith(steps["s03_approval"]["guard"])
def test_the_hand_written_sr_01_2_has_no_update_and_no_approval():
    skills = {s["skill_ref"]["skill_id"] for s in _wf(_pack(), "wf_ams_sr_01_2")["definition"]["steps"]}
    assert "mcp_rsa_update_customer" not in skills and "s03_approval" not in {
        s["id"] for s in _wf(_pack(), "wf_ams_sr_01_2")["definition"]["steps"]}
def test_deletions_and_the_tcqg_push_are_person_steps_that_never_auto_skip():
    held = set().union(*realm_roles().values())
    # #2465: SR-04.2 is no longer a person step — it inactivates through aegis after an AMS card
    # (test_ams_2465_sr042.py); SR-04.1 stays a person step. #2731: SR-14.1 2.0.0 reads RSA VAC itself
    # (the log request goes to the project through WF-W1-02, test_ams_2731_sr141_pack.py).
    for wf_id, sid in (("wf_ams_sr_04_1", "s03_human_task"), ("wf_ams_sr_19_1", "s02_human_task")):
        step = {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}[sid]
        assert step["type"] == "approval" and step["guard"] == "True", (wf_id, sid)
        assert step["approver_role"] in held
    for wf_id in ("wf_ams_sr_04_1",):
        steps = {s["id"]: s for s in _wf(_pack(), wf_id)["definition"]["steps"]}
        assert steps["s02_approval"]["guard"] == "True"
        assert steps["s03_human_task"]["depends_on"] == ["s02_approval"]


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


@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    install_libraries(("library-rsa", "library-jira-confluence", "library-ptt-notify",
                       "library-reconcile", "library-workflow",
                       # #2465 SR-04.2: jira read, family reads/write (aegis), evidence image
                       "library-atlassian-aegis", "library-lc", "library-table", "library-report",
                       # #2655 SR-15.1: ticket intake check, rule decision
                       "library-ams-intake", "library-rules"))
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", "ams-w1-ticket-coordination"]) == 0
    assert seed_cli(["--pack", PACK_ID]) == 0
    set_header_names(pg_conn, TENANT, [s["server_key"] for s in _pack()["mcp_servers"]])
    # #2465: SR-04.2 needs no owner credential (aegis family servers on the Monitor's own SSO
    # token, the Jira read optional) ⇒ the seed publishes it, like W2's USER_TOKEN_ONLY.
    user_token_only = {"wf_ams_sr_04_2"}
    published = [w for w in _ids() if w != HELD and w not in user_token_only]
    for wf_id in _ids():
        assert workflow_row(pg_conn, wf_id)["status"] == (
            "published" if wf_id in user_token_only else "tested"), wf_id
        assert workflow_row(pg_conn, wf_id)["tenant_id"] == TENANT
    for wf_id in published:
        with pytest.raises(PublishRefused) as exc:
            publish(pg_conn, wf_id, TENANT, owner)
        pg_conn.rollback()
        assert exc.value.reason == "mcp_credential", wf_id
        assert bind_owner_credentials(pg_conn, vault, tenant=TENANT, workflow_id=wf_id,
                                      owner=owner) >= 2
        publish(pg_conn, wf_id, TENANT, owner)
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
    assert seed_cli(["--pack", PACK_ID]) == 0  # idempotent re-seed
    assert {workflow_row(pg_conn, w)["status"] for w in published} == {"published"}
    assert workflow_row(pg_conn, HELD)["status"] == "tested"
