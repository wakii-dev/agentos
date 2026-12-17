"""#2646 (AMS test sheet, FADS-52184) — SR-23.2 follows the AMS «Happy Case».

* FB-0022: the requester is not asked for «mã user thao tác»; SR-23.2 reads the people of each OMS step
  from RSA ICT itself. The W1 table ams_required_fields carries no SR-23.2 `user` row (as SR-22.2, #2488).
* FB-0025.3: neither the order sentence nor the evidence image shows «giờ chốt đơn» (commitTime).
* FB-0023: a missing-info verdict hands W1-02 no PL and no assignee, so W1-02 takes the «use case without a
  conclusion» lane: Assignee = the ticket's AMS Monitor, status unchanged (CI FADS-52681, W1-02 1.47.1+).

Offline (no DB). Red when reverted: FB-0022 and FB-0025.3 tests; the FB-0023 test pins today's contract.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.workforce_seed import load_pack

W1, W2 = "ams-w1-ticket-coordination", "ams-w2-order-payment-investigation"
WF = "wf_ams_sr_23_2"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
FRAGMENT = (Path(__file__).parents[1] / "runtime" / "workforce_seed" / "packs" / "authoring" / "fragments"
            / f"{WF}.json")
USER = "mã user thao tác"
MISSING_INFO = {"missing_info", "order_not_found", "info_incomplete"}


def _wf(pack_id: str, wf_id: str) -> dict:
    return next(w for w in load_pack(pack_id)["workflows"] if w["id"] == wf_id)


def _steps(wf: dict) -> dict:
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derivation(step: dict, name: str) -> str:
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == name)


def test_fb_0022_sr232_asks_no_user_code():
    table = next(t for t in load_pack(W1)["tables"] if t["name"] == "ams_required_fields")
    mine = [r for r in table["rows"] if r["use_case"] == "SR-23.2"]
    assert [r["field"] for r in mine] == ["order_code", "promo_code", "goal"]  # #3025: «thời gian áp dụng» optional
    assert "#2646" in table["description"]  # the W1 table version moves with every W1 MR
    for line in GOLDEN.read_text("utf-8").splitlines()[1:]:
        if line.strip():
            missing = json.loads(line)["expect"]["decisions"].get("outputs.s00b_ticket_facts.rows_derived.0.missing", [])
            assert USER not in missing


def test_fb_0025_3_no_commit_time_in_the_note_or_the_image():
    for wf in (_wf(W2, WF), json.loads(FRAGMENT.read_text("utf-8"))["workflow"]):
        steps = _steps(wf)
        sentence = _derivation(steps["s01b_order_facts"], "order_sentence")
        assert "giờ chốt đơn" not in sentence.lower() and "commit_vn" not in sentence
        assert "sửa cuối" in sentence  # the rest of the sentence stays
        info = steps["s03c_evidence"]["params"]["info"]
        assert "commit_vn" not in [i["from"] for i in info] and "Ngày/giờ tạo đơn" in [i["label"] for i in info]
        assert wf["version"] == "1.12.1"  # #2812; 1.8.0 R-13 (#3171)
        assert "mã user" not in wf["description"] and "mã user" not in steps["s00b_ticket_facts"]["title"]


def test_fb_0023_missing_info_hands_w1_02_the_monitor_lane():
    # CONTRACT TEST, read before editing W1-02: it pins sub-strings of the W1-02 expressions that give a
    # missing-info SR-23.2 hand-off «Assignee = AMS Monitor, no 1. Confirm» (AMS FB-0023, #2646). If W1-02 is
    # rewritten with the same behaviour, update these sub-strings; do not delete the test. If the behaviour
    # changes, AMS signs it first (sheet «Happy Case» of SR-23.2).
    steps = _steps(_wf(W2, WF))
    rules = {r["id"]: r for r in steps["s03a_detect"]["params"]["rules"]}
    assert MISSING_INFO <= set(rules)
    handoff = steps["s03e_handoff"]["params"]["handoff_inputs"]
    assert handoff["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    text = steps["s03d_ticket_text"]
    assert _derivation(text, "handoff_pl") == "col['pl_row'] if col['has_pl'] == 1 else None"
    w102 = _steps(_wf(W1, "wf_ams_w1_02"))
    run = w102["s00_run_inputs"]
    uc = _derivation(run, "uc_unassigned")
    assert "not cell_text(col['assignee'])" in uc and "not col['team_handover']" in uc
    assert "not col['uc_unassigned']" in _derivation(run, "confirmed_run")  # no «1. Confirm» transition
    final = _derivation(w102["s02e_transform"], "assignee_final")
    assert "ticket_monitor" in final and "uc_monitor_ok" in final  # Assignee = the AMS Monitor
