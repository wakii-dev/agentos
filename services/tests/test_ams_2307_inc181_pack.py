"""#2307 — wf_ams_inc_18_1 1.4.1 (spec ams-inc-18-1-aegis bản nháp 14, AD-39..AD-43;
docs/ams-e2e-flow-standard.md).

* Golden: ``wf_ams_inc_18_1.jsonl`` meets strict 1.0 on the fake engine; ``_broken`` fails.
* §3 quy ước 1 (R-10, AD-25): the RSA ICT and POS reads act as the ticket's Monitor
  (``for_each.actor_from`` + ``mcp_server_strategies`` item_actor_sso for THIS workflow only); the
  ticket stays on the owner's Jira credential (OQ-21); a Monitor without a session parks the run.
  nháp 13: the POS read is ``ict-order-read.getPosOrderStatus`` (API be-rsa-v2), chỉ orderCode;
  mã sai dạng chặn trước khi gọi (``code_pos_valid`` gate ⇒ ``order_code_rejected``).
* nháp 14 (AD-39/OQ-37): ca khớp ``matched`` (mọi cặp canonical, gồm 2↔C/3↔T/5↔W/6↔D) đi s03g
  → WF-W1-02 với pl_classify_only / reply_only / reply_to_testing = true, PL ICT1 chỉ phân loại,
  assignee = Monitor của ticket; s03f → WF-W1-04 chỉ còn các ca không-lệch khác + ca lỗi.
  AD-43/OQ-41: ``rsa_not_completed`` chỉ còn ``orderStatus = 1``; AD-41: 403 của chính hệ thống
  nhận theo trường code/reason/upstream_code (không regex thuần trên chữ).
* §4.2 (AD-27): the W1-02 card carries item_key / item_version / single_card / business_keys and
  only inputs W1-02 declares; §5.2 (AD-28): every W1-04 card keeps the status, greeting only for
  the requester turns.
* Exactly one hand-off per run; the POS mock / pack read only (writes 0; no rsa-by-project / pos mock).
Red when reverted: each test (mutations listed in docs/_handoff/ams-inc-18-1-aegis-stage-3-done.md).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.runtime import step_for_each as fe
from services.runtime.executor import _resolve_value
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_resume import is_awaiting_login_failure
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_18_1"
GOLDEN_DIR = Path(__file__).parent / "fixtures" / "workflow_golden"
READS = ("s01_get_order_check_snapshot", "s02a_get_pos_order_status")
G = "s00b_ticket_facts"
W1_04_RUNS = ("need_code", "rsa_not_completed", "order_code_rejected", "lookup_error",
              "status_unmapped", "pos_status_conflict")
W1_02_RUNS = ("matched", "pos_not_received", "pos_not_completed", "status_mismatch")
REQUESTER_RUNS = ("need_code", "matched", "rsa_not_completed")


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or load_pack(PACK_ID))["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _derivation(step: dict, name: str) -> str:
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == name)


def _records(value):
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


def _run(tmp_path, golden: str = f"{WF}.jsonl"):
    workflows = compile_workflows(load_pack(PACK_ID), "fptshop")
    return run_golden(GOLDEN_DIR / golden, tmp_path, workflows, tenant="fptshop")


def test_golden_strict_and_broken_fails(tmp_path):
    code, scores, _ = _run(tmp_path / "ok")
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0 and scores["metrics"]["pii_hits"] == 0
    assert scores["metrics"]["unapproved_writes"] == 0
    code, _, _ = _run(tmp_path / "broken", f"{WF}_broken.jsonl")
    assert code == 1


def test_version_tables_and_servers():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["version"] == "1.6.1"  # #3350 bình luận của người (1.6.0, sửa 1.6.1); 1.5.0 trước đó
    tables = {t["name"]: t for t in pack["tables"]}
    assert {"ams_w4_inc_18_1_conclusions", "ams_w4_status_map", "ams_w4_pos_status"} <= set(tables)
    # owner 2026-11-23: INC-18.1 has its own table; the shared one stays as on ci (no INC-18.1 row)
    assert not [r for r in tables["ams_w4_conclusions"]["rows"] if r["use_case"] == "INC-18.1"]
    rows = {r["conclusion"]: r for r in tables["ams_w4_inc_18_1_conclusions"]["rows"]}
    assert {c: (rows[c]["pl"], rows[c]["team"]) for c in W1_02_RUNS} == {
        **{c: ("ICT1", "ict") for c in W1_02_RUNS if c != "matched"},
        # AD-39/OQ-37: matched carries pl=ICT1 for the W1-02 card's classify-only label but an
        # empty team — the assignee is the Monitor (INC-02.2 sends assignee_team='' the same way)
        "matched": ("ICT1", "")}
    assert all(rows[c]["requester_action"] for c in ("matched", "rsa_not_completed"))
    assert [r["code"] for r in tables["ams_w4_pos_status"]["rows"]] == list("NOFDSTWCA")
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert "ict-pos-order-read" not in servers and "pos" not in servers
    assert "getPosOrderStatus" in servers["ict-order-read"]["allow_tools"]
    called = {s["skill_ref"]["skill_id"] for s in _wf(pack)["definition"]["steps"]}
    assert not {"mcp_rsa_get_order", "mcp_pos_get_order"} & called


def test_every_system_read_acts_as_the_tickets_monitor():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["definition"]["mcp_server_strategies"] == {
        "ict-order-read": "item_actor_sso", "jira-requester-read": "skill_owner_secret"}
    steps = _steps(pack)
    facts = steps[G]
    assert facts["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    lookup_items = _derivation(facts, "lookup_items")
    assert "'monitor_email': col['monitor']" in lookup_items and "'shop'" not in lookup_items
    assert "col['has_monitor'] == 1" in _derivation(facts, "lookup")
    assert "regex_match" in _derivation(facts, "code_pos_valid")
    assert "code_pos_valid == 1" in steps["s02a_get_pos_order_status"]["guard"]
    for sid in READS:
        each = steps[sid]["for_each"]
        assert each["over"] == "${s00b_ticket_facts.rows_derived.0.lookup_items}", sid
        assert each.get("actor_from") == "${%s.monitor_email}" % each["as"], sid
        assert each["on_item_error"] == "continue", sid
    # hard reads: a soft (degrade) read would turn the gateway's 401 into tool_error (no wait)
    assert steps["s01_get_order_check_snapshot"]["skill_ref"]["version"] == "1.0.0"
    assert steps["s02a_get_pos_order_status"]["skill_ref"]["version"] == "1.0.0"


def test_each_read_item_names_the_tickets_monitor(tmp_path):
    code, _, engine = _run(tmp_path)
    assert code == 0
    cases = {json.loads(line)["trigger"]["inputs"]["issue_key"]: json.loads(line)
             for line in (GOLDEN_DIR / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]}
    seen = 0
    for state in engine._state.values():
        if state["compiled"].canonical.split(".")[0] != WF:
            continue
        vars_ = state["vars"]
        steps = {s["id"]: s for s in state["compiled"].definition["steps"]}
        issue = cases[vars_["issue_key"]]["mock"]["records"]["jira-requester-read"][0]["outputs"]["jira_get_issue"]
        facts = _records(vars_[G]["rows_derived"])[0]
        if facts["lookup"] == 0:
            assert facts["lookup_items"] == []
            continue
        for sid in READS:
            items = fe.resolve_items(steps[sid], vars_, _resolve_value)
            assert items, sid
            for i, item in enumerate(items):
                sub = fe.child_step(steps[sid], i, item)["inputs"].get("_item_actor_sub")
                assert sub == issue["monitor_email"], sid
                seen += 1
    assert seen >= 30


@pytest.mark.parametrize("sid", READS)
def test_a_monitor_without_a_session_parks_the_run_not_the_item(sid):
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(WF))
    step = next(s for s in definition["steps"] if s["id"] == sid)
    item = {"code": "ICTMOCKPOSORDER180001", "shop": "11201", "monitor_email": "monitor.mau01@mock.example"}
    vars_ = {G: {"rows_derived": [{"lookup_items": [item], "lookup": 1}]}}
    dialled: list[str] = []

    async def child(c: dict, scope: dict):
        dialled.append(c["inputs"].get("_item_actor_sub"))
        raise AwaitingLoginError("Monitor cần đăng nhập lại")

    with pytest.raises(AwaitingLoginError) as exc:
        asyncio.run(fe.run_items(step, vars_, _resolve_value, child,
                                 propagate=is_awaiting_login_failure))
    assert is_awaiting_login_failure(exc.value)
    assert dialled == ["monitor.mau01@mock.example"]
    assert sid not in vars_


def test_the_w1_02_card_follows_the_standard():
    params = _steps()["s03g_handoff"]["params"]
    assert params["target_workflow"] == "wf_ams_w1_02"
    # AD-39/nháp 14: the standard 8 business keys of the no-error chain (INC-02.2 1.3.0 shape)
    assert params["business_keys"] == ["assignee_team", "pl", "pl_classify_only", "monitor",
                                       "ticket_note", "reply_only", "reply_to_testing", "reply_text",
                                       "epic"]
    assert params.get("item_key") == "${issue_key}:conclusion"
    assert params.get("item_version") == "${s00a_jira_get_issue.updated?}"
    assert params.get("single_card") is True
    sent = params["handoff_inputs"]
    assert sent.get("monitor") == "${s00a_jira_get_issue.monitor_name?}"
    assert sent.get("assignee") == "${s03e_ticket_text.rows_derived.0.handoff_assignee}"
    # P0 (E2E 1.4.1 Ca 3): handoff_assignee must read the Jira USERNAME — .monitor is the
    # displayName, .monitor_name the username (s03e.monitor_user was wired to .monitor? first,
    # W1-02's jira_update_issue then answered HTTP 400 «User does not exist»).
    ins = _steps()["s03e_ticket_text"]["inputs"]["rows"][0]
    assert ins["monitor_user"] == "${s00a_jira_get_issue.monitor_name?}"
    assert "col['monitor_user']" in _derivation(_steps()["s03e_ticket_text"], "handoff_assignee")
    assert {"evidence_ref", "evidence_filename", "ticket_note", "assignee_team", "pl",
            "pl_classify_only", "reply_only", "reply_to_testing", "reply_text"} <= set(sent)
    assert "evidence_files" not in sent  # §4.2: one image ⇒ evidence_ref / evidence_filename
    w1 = load_pack("ams-w1-ticket-coordination")
    w102 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    names = {i["name"] for i in w102["definition"]["inputs"]}
    assert set(sent) <= names and set(params["business_keys"]) <= names


def test_the_w1_04_runs_keep_the_status_and_greet_only_the_requester(tmp_path):
    params = _steps()["s03f_reply_handoff"]["params"]
    sent = params["handoff_inputs"]
    # #3060: through WF-W1-02's «không lỗi» lane (Epic), which hands on to WF-W1-04 keeping the status
    assert params["target_workflow"] == "wf_ams_w1_02"
    assert sent["pl_classify_only"] is True and sent["reply_only"] is True
    assert "reply_to_testing" not in sent
    w1 = load_pack("ams-w1-ticket-coordination")
    w102 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    assert set(sent) <= {i["name"] for i in w102["definition"]["inputs"]}
    greeting = _derivation(_steps()["s03e_ticket_text"], "reply_greeting")
    assert greeting.endswith(f"if col['cid'] in {list(REQUESTER_RUNS)} else ''")
    code, _, engine = _run(tmp_path)
    assert code == 0
    by_conclusion: dict[str, set] = {}
    for state in engine._state.values():
        if state["compiled"].canonical.split(".")[0] != WF:
            continue
        vars_ = state["vars"]
        cid = _records(vars_["s03a_detect"]["decisions"])[0]["check_id"]
        text = _records(vars_["s03e_ticket_text"]["rows_derived"])[0]
        cards = [k for k in ("s03f_reply_handoff", "s03g_handoff")
                 if k in vars_ and not vars_[k].get("skipped") and vars_[k].get("target_workflow")]
        assert len(cards) <= 1, cid
        if cid in REQUESTER_RUNS:
            assert text["reply_greeting"].startswith("Dear anh/chị"), cid
        else:
            assert text["reply_greeting"] == "", cid
        by_conclusion.setdefault(cid, set()).update(cards)
    assert by_conclusion["pos_not_received"] == {"s03g_handoff"}
    assert by_conclusion["matched"] == {"s03g_handoff"}  # AD-39: khớp → W1-02 → W1-04 → 3. Testing
    assert by_conclusion["pos_status_conflict"] == {"s03f_reply_handoff"}  # OQ-35: Monitor kiểm tay
    assert by_conclusion["ticket_unreadable"] == set() and by_conclusion["no_monitor"] == set()


def test_w1_01_can_hand_every_ticket_to_inc_18_1():
    """G8 P0: W1-01 ``s07c_action`` passes the same handoff keys to every target
    (``triggers.targets.check_declared_inputs`` refuses an undeclared key), so each key it sends
    must be an input of wf_ams_inc_18_1, and every required input must be among them."""
    w1 = load_pack("ams-w1-ticket-coordination")
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    action = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")["params"]
    assert WF in action["allowed_targets"]
    declared = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert set(action["handoff_inputs"]) - set(declared) == set()
    assert {n for n, i in declared.items() if i.get("required")} <= set(action["handoff_inputs"])
