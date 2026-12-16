"""#2334 T-3a (spec ams-use-case-contract R-3, K4) — one end for every use case: UC → W1-02 →
W1-04, Epic left to AMS when the conclusion has none.

* W1-02 1.30.0 hands WF-W1-04 the requester reply after its own writes, one step per lane of
  #2226 (``s08_reply_handoff`` after ``s07c``, ``s08k_reply_handoff`` after ``s07kc``):
  ``item_key ${issue_key}:reply``, ``single_card``, ``keep_status`` true, the W1-04 input
  contract (result / cause / requester_action / greeting). Only a hand-off run with a reply;
  never a fields_only / monitor_only / transition_only / assign_only run. A reply without its
  cause (or result) is not handed on and the run says why (degrade, not silent).
* ``ams_w2_conclusions`` has an ``epic`` column (empty by default); W1-02's card says
  «Epic: kết luận chưa có — AMS gắn nếu ticket chưa có Epic» when the conclusion has no
  writable Epic (W1-02 cannot read the ticket's own Epic), and never writes customfield_10101.
* INC-08.1 1.8.0 hands W1-02 ``reply_result`` / ``reply_cause`` built ONLY from the requester
  columns ``requester_reply_result`` / ``requester_reply_cause`` of ``ams_w2_conclusions`` (the AMS
  reason of s03a never reaches the requester); an order not looked up says so («chưa tra được»).

Offline, no DB: the pack's expressions through ``specs.expr_engine`` (as ``column_derive``),
refs through ``executor._resolve_value``, guards through ``specs.guard``, the degrade sentence
through ``specs.run_terminal.degrade_causes``. The golden cases ``reply_*`` of
``wf_ams_w1_02.jsonl`` run the same paths on the fake engine. Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import (
    KEY, _derive, _guard, _resolve, _run_vars, _steps, _wf,
)

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
INC08 = "wf_ams_inc_08_1"
CARD_LANE, OLD_LANE = "s08k_reply_handoff", "s08_reply_handoff"
REPLY = {"reply_result": "Đơn 1: Đã thu đủ.", "reply_cause": "Đơn 1: đã ghi nhận thanh toán."}


def _reply_vars(**inputs) -> dict:
    return _run_vars(**{**REPLY, **inputs})


def _s00(vars_: dict) -> dict:
    return vars_["s00_run_inputs"]["rows_derived"][0]


def _both(vars_: dict) -> tuple[bool | None, bool | None]:
    steps = _steps()
    return tuple(_guard(steps[sid]["guard"], vars_) for sid in (OLD_LANE, CARD_LANE))


# ── the hand-off: one per lane, the W1-04 contract, the reply key ────────────

def test_the_conclusion_lane_hands_w1_04_the_reply_once_keeping_the_status():
    vars_ = _reply_vars()
    assert _both(vars_) == (False, True)
    step = _steps()[CARD_LANE]
    assert step["depends_on"] == ["s07kc_jira_transition"]
    assert step["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.3.0"}
    params = _resolve(step["params"], {**vars_, "s02a_jira_get_issue": {
        **vars_["s02a_jira_get_issue"], "updated": "2026-11-20T09:00:00.000+0700"}})
    assert params["target_workflow"] == "wf_ams_w1_04"
    assert params["allowed_targets"] == ["wf_ams_w1_04"]
    assert params["item_key"] == f"{KEY}:reply"
    assert params["item_version"] == "2026-11-20T09:00:00.000+0700"
    assert params["single_card"] is True
    assert params["handoff_inputs"] == {
        "issue_key": KEY, "result": REPLY["reply_result"], "cause": REPLY["reply_cause"],
        "requester_action": None, "greeting": None, "keep_status": True,
        "reply_body": None}  # #2497


@pytest.mark.parametrize("inputs", [{"ticket_monitor": ""}, {"ticket_monitor": "nhanvienmau01"}],
                         ids=["no_ticket_monitor", "monitor_outside_ams"])
def test_the_editable_card_lane_hands_w1_04_after_its_own_transition(inputs):
    assert _both(_reply_vars(**inputs)) == (True, False)
    old, new = _steps()[OLD_LANE], _steps()[CARD_LANE]
    assert old["depends_on"] == ["s07c_jira_transition"]
    assert old["params"] == new["params"]  # one hand-off, two lanes (#2226 mirror)


def test_the_hand_off_matches_the_w1_04_input_contract():
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    w4 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_04")["definition"]
    declared = {i["name"]: i for i in w4["inputs"]}
    for sid in (OLD_LANE, CARD_LANE):
        params = _steps()[sid]["params"]
        assert set(params["handoff_inputs"]) <= set(declared), sid
        assert set(params["business_keys"]) <= set(params["handoff_inputs"]), sid
    assert declared["keep_status"]["type"] == "boolean"
    w2_inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    for name in ("reply_result", "reply_cause", "reply_action", "reply_greeting"):
        assert w2_inputs[name]["required"] is False and w2_inputs[name]["handoff_only"], name


NO_HANDOFF = [
    ("fields_only", {"fields_only": True}),
    ("monitor_only", {"monitor_only": True, "fields_only": True}),
    ("transition_only", {"transition_only": True}),
    ("assign_only", {"assign_only": True}),
    ("run_by_hand", {"handoff": False}),
]


@pytest.mark.parametrize(("case", "inputs"), NO_HANDOFF, ids=[c[0] for c in NO_HANDOFF])
def test_a_run_without_a_conclusion_never_hands_w1_04(case, inputs):
    vars_ = _reply_vars(**inputs)
    assert _s00(vars_)["reply_run"] is False, case
    assert _both(vars_) == (False, False), case
    _assert_no_degrade(vars_)


def test_a_use_case_that_sends_no_reply_keeps_the_old_end():
    vars_ = _run_vars()
    assert _s00(vars_)["reply_run"] is False and _both(vars_) == (False, False)
    _assert_no_degrade(vars_)


# ── a reply without its cause is not handed on — the run says why ────────────

def _skipped(vars_: dict) -> dict:
    return {**vars_, OLD_LANE: {"skipped": True}, CARD_LANE: {"skipped": True}}


def _causes(vars_: dict) -> list[str]:
    from services.runtime.specs.run_terminal import degrade_causes

    steps = [s for s in _wf()["definition"]["steps"] if s["id"] in (OLD_LANE, CARD_LANE)]
    return [text for text, _ in degrade_causes(steps, {}, vars_=_skipped(vars_))]


def _assert_no_degrade(vars_: dict) -> None:
    assert _causes(vars_) == []


@pytest.mark.parametrize(("inputs", "missing"), [
    ({"reply_cause": ""}, "nguyên nhân"),
    ({"reply_cause": " \n "}, "nguyên nhân"),
    ({"reply_result": ""}, "kết quả"),
])
def test_a_reply_missing_its_cause_or_result_degrades_with_the_reason(inputs, missing):
    vars_ = _reply_vars(**inputs)
    assert _s00(vars_)["reply_run"] is True and _s00(vars_)["reply_missing"] == missing
    assert _both(vars_) == (False, False)
    assert _causes(vars_) == [f"Kết luận của quy trình kiểm tra chưa có {missing} — chưa "
                              "chuyển phản hồi requester; AMS bổ sung kết luận rồi "
                              "chạy lại."]


# ── Epic: none in the conclusion ⇒ a note on the card, no field ──────────────

NO_EPIC = "\n\nEpic: kết luận chưa có — AMS gắn nếu ticket chưa có Epic"
#: #2335 (K4 review P3): an Epic that was passed but cannot be written says so
BAD_EPIC = (" không ghi được (không phải mã ticket hoặc Jira không cho sửa trường Epic Link) "
            "— AMS gắn")


def _s02e(epic: str, editable: bool = True, monitor_only: str = "") -> dict:
    """``epic_ok`` → ``note_epic`` → ``epic_card_note`` and the planned ``fields`` of s02e on one
    row (the other fields preset empty, as on a run that writes only the Epic)."""
    from services.runtime.specs.expr_engine import evaluate

    col = {"epic": epic, "monitor_only": monitor_only, "due_write": None, "start_write": None, "labels": None,  # #2443
           "team_given": False, "team_person": "", "assignee_final": "", "pl_options": [],
           "chain_option": None, "monitor_ok": False, "monitor": "",
           "ef": {"customfield_10101": {"id": "customfield_10101"}} if editable else {}}
    for d in _steps()["s02e_transform"]["params"]["derivations"]:
        if d["as"] in ("epic_ok", "note_epic", "epic_card_note", "tracking_labels", "labels_final",
                       "fields"):
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


@pytest.mark.parametrize(("epic", "editable", "monitor_only", "note", "written"), [
    ("", True, "", NO_EPIC, None),
    ("TADS-6634", True, "", "\n\nEpic: TADS-6634", "TADS-6634"),
    ("TADS-6634", False, "", "\n\nEpic: TADS-6634" + BAD_EPIC, None),
    ("không phải mã", True, "", "\n\nEpic: không phải mã" + BAD_EPIC, None),
    ("", True, "true", "", None),
])
def test_the_card_names_the_epic_and_only_a_writable_one_is_planned(epic, editable, monitor_only,
                                                                    note, written):
    col = _s02e(epic, editable, monitor_only)
    assert col["epic_card_note"] == note
    assert col["fields"].get("customfield_10101") == written


def test_both_cards_show_the_epic_note():
    for card in ("s05_approval", "s05c_conclusion_approval"):
        summary = _steps()[card]["payload"]["summary"]
        vars_ = {"s02e_transform": {"rows_derived": [{"epic_card_note": NO_EPIC,
                                                      "ticket_note_block": ""}]},
                 "s02h_ticket_state": {"rows_derived": [{"monitor_note": ""}]}}
        assert NO_EPIC in _resolve(summary, vars_), card


def test_the_w2_conclusions_table_has_the_epic_and_requester_columns():
    pack = json.loads(W2.read_text("utf-8"))
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    for name in ("epic", *REQUESTER):
        assert {"name": name, "type": "string"} in table["columns"], name
    # #2383 (R-16): the epic is data per use case — only the INC-03.1 / INC-03.2 rows carry
    # TADS-18205 (the #2334 «all empty» assertion was the state before B named it)
    assert table["rows"] and {(r["use_case"], r["epic"]) for r in table["rows"]
                              if r["epic"] != ""} == {("INC-03.1", "TADS-18205"),
                                                      ("INC-03.2", "TADS-18205"),
                                                      ("INC-06.1", "TADS-47652"),  # #2807
                                                      ("INC-11.1", "VADS-8214"),  # #2842
                                                      ("INC-13.1", "TADS-1079"),  # #2416
                                                      ("INC-19.1", "TADS-2778"),  # #2484
                                                      ("SR-13.1", "TADS-2424"),  # #2627
                                                      ("SR-20.1", "FADS-3347")}  # #2756
    assert sum(1 for r in table["rows"] if r["epic"] == "TADS-18205") == 7
    filled = {r["conclusion"] for r in table["rows"] if r[REQUESTER[0]] and r[REQUESTER[1]]}
    assert filled == {"paid", "oms_gateway_mismatch", "partly_paid", "not_paid",
                      "need_info", "boom_shown", "no_stock", "no_hotsale_promotion",
                      "no_masterdata",
                      "order_read", "order_not_found", "info_incomplete", "missing_info",
                      "carrier_match", "payment_recorded", "payment_not_recorded",
                      "order_not_completed", "einvoice_not_read", "mismatch_found", "einvoice_temp_only",
                      "einvoice_issued", "einvoice_not_compared", "einvoice_issued_unchecked",
                      "applied_ok", "promotion_not_found",
                      "no_reward_rule"}  # + SR-03.1 (#2837); + INC-21.1 (#2395), SR-22.1 (#2132), INC-06.1 (#2499), SR-02.2 VAC (#2087)
    assert all(r["use_case"] in ("INC-08.1", "INC-21.1", "SR-13.1", "SR-22.1", "SR-23.1", "SR-23.3", "INC-06.1", "INC-11.1", "SR-02.1-VAC", "SR-02.2-VAC", "INC-26.01", "SR-03.1")
               for r in table["rows"] if r[REQUESTER[0]])  # #2681: INC-26.01 need_info = SR-13.1 row; #2837: SR-03.1  # + SR-13.1 need_info (#2172), SR-22.1 (#2132)
    overlay = json.loads((PACKS / "authoring" / W2.name).read_text("utf-8"))
    extension = next(t for t in overlay["pack"]["tables"] if t["name"] == "ams_w2_conclusions")
    for name in ("epic", *REQUESTER):
        assert {"name": name, "type": "string", "default": ""} in extension["columns"], name
    assert extension["version"] == table["version"] == "1.59.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.33.0: SR-24.01 orphan_book / book_has_transactions PL5.2 (#2377); 1.32.0: + SR-13.1 system_sent / need_info TADS / VADS (#2172); 1.31.0: SR-22.2 team rsa_offline (#2433); 1.30.0: INC-06.1 order_shipment_mismatch row removed (#2417); 1.29.0: INC-13.1 PL1.1 + epic TADS-1079 (#2416); 1.28.0: + INC-06.1 order_shipment_mismatch (#2414); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395)  # #2383: INC-03.x epic TADS-18205


# ── INC-08.1 hands W1-02 the requester's reply, never the AMS reason ─────────

REQUESTER = ("requester_reply_result", "requester_reply_cause")
#: words of the AMS-side reason / system that must never reach the requester
JARGON = ("isPayment", "OMS", "cổng thanh toán", "bảng đối chiếu", "RSA", "AMS")


def _inc08() -> dict[str, dict]:
    pack = json.loads(W2.read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    assert wf["version"] == "1.11.1"  # #2474: 1.11.0 (ghi chú mang nguyên nhân); #2334/#2335: 1.8.1 patch bump (ams_w2_conclusions 1.25.0, #2066); #2349: 1.9.0 Monitor SSO
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _row(conclusion: str) -> dict:
    pack = json.loads(W2.read_text("utf-8"))
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    return next(r for r in table["rows"]
                if (r["use_case"], r["project"], r["conclusion"]) == ("INC-08.1", "FADS", conclusion))


def test_inc08_reply_comes_only_from_the_requester_columns():
    steps = _inc08()
    ams_reason = "Chưa thu — chưa mã thanh toán nào đã thu, các nguồn ghi nhận khớp nhau"
    lines = [_derive(steps["s03d_order_lines"], {
        "orderCode": "ICT-1", "resolved": 1, "reason": ams_reason, "note_tail": "",
        "money_text": "tổng còn thiếu 5 đ", "unresolved_reason": None, "unresolved_reply": None,
        "paid_display": "0 đ", "bill_digits": "5", "total_bill": 5,
        **{k: _row("not_paid")[k] for k in REQUESTER}}),
        _derive(steps["s03d_order_lines"], {
            "orderCode": "ICT-2", "resolved": 0, "reason": None, "note_tail": None,
            "money_text": None, "unresolved_reason": "Không tìm thấy đơn ICT-2 trên RSA ICT — AMS …",
            "paid_display": None, "bill_digits": None, "total_bill": None,
            "unresolved_reply": "không tìm thấy đơn trên hệ thống, nhờ anh/chị kiểm tra lại mã "
                                "đơn trên ticket."})]
    row = _resolve(steps["s03e_ticket_text"]["inputs"]["rows"][0],
                   {"s03d_order_lines": {"rows_derived": lines}})
    text = _derive(steps["s03e_ticket_text"], row)
    assert text["reply_result"] == ("Đơn ICT-1: " + _row("not_paid")[REQUESTER[0]]
                                    + "\nĐơn ICT-2: chưa tra được.")
    assert text["reply_cause"] == ("Đơn ICT-1: " + _row("not_paid")[REQUESTER[1]]
                                   + "\nĐơn ICT-2: không tìm thấy đơn trên hệ thống, nhờ anh/chị "
                                   "kiểm tra lại mã đơn trên ticket.")
    for word in JARGON:
        assert word not in text["reply_result"] + text["reply_cause"], word


@pytest.mark.parametrize("conclusion", ["paid", "oms_gateway_mismatch", "partly_paid", "not_paid"])
def test_inc08_requester_sentences_carry_no_system_jargon_or_status_name(conclusion):
    import re

    text = " ".join(_row(conclusion)[k] for k in REQUESTER)
    for word in JARGON:
        assert word not in text, (conclusion, word)
    assert not re.search(r"[0-9]{1,2}[.] *(open|confirm|in progress|testing|done|closed)", text,
                         re.IGNORECASE)


def test_inc08_unresolved_orders_have_a_requester_wording_for_each_case():
    expr = next(d for d in _inc08()["s01b_order_list"]["params"]["derivations"]
                if d["as"] == "orders")["expr"]
    assert expr.count("'unresolved_reply':") == 1 and expr.count("'unresolved_reason':") == 1
    for word in ("RSA", "isPayment", "AMS"):
        start = expr.index("'unresolved_reply':")
        assert word not in expr[start:expr.index("'unresolved_reason':")], word


def test_inc08_hands_w1_02_the_reply_and_the_epic():
    handoff = _inc08()["s03h_handoff"]["params"]
    assert handoff["handoff_inputs"]["reply_result"] == "${s03e_ticket_text.rows_derived.0.reply_result}"
    assert handoff["handoff_inputs"]["reply_cause"] == "${s03e_ticket_text.rows_derived.0.reply_cause}"
    assert handoff["handoff_inputs"]["epic"] == "${s03c_conclusion_order.rows_sorted.0.epic?}"
    assert {"reply_result", "reply_cause"} <= set(handoff["business_keys"])
    w1_02 = {i["name"] for i in _wf()["definition"]["inputs"]}
    assert set(handoff["handoff_inputs"]) <= w1_02
