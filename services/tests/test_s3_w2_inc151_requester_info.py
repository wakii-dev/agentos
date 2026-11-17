"""INC-15.1 template step 2.1 — the requester must give all FOUR items on the ticket (GitLab #2150).

Mã đơn hàng, SĐT khách hàng, điểm cần hoàn, ảnh đính kèm: any one missing ⇒ the conclusion is
``missing_requester_info`` (Bước 8, no PL), never another one. The golden
(``wf_ams_inc_15_1.jsonl``, cases ``m1..m4`` / ``e*`` / ``n1``) pins the end-to-end run; this file pins
what a run cannot reach (an empty order code stops the run at the required input), the exact flag
logic of ``s00c_requester_info`` on ticket wording, and that the rule table stays exclusive.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests.test_s3_w2_golden import GOLDEN, PACK_FILE

WF = "wf_ams_inc_15_1"
PACK = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs" / PACK_FILE
MISSING = "missing_requester_info"
IMG = {"filename": "anh.png", "mime_type": "image/png"}


def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(row: dict) -> dict:
    """The ``s00c_requester_info`` derivations, evaluated in order on one input row."""
    col = {"order_code": "99001000000000000001502", "customer_phone": None, "description": None,
           "comments": None, "attachments": None, **row}
    for d in _steps()["s00c_requester_info"]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _fires(rules: list[dict], fact: dict) -> list[str]:
    import pandas as pd

    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def test_the_step_reads_the_ticket_and_feeds_the_decision():
    steps = _steps()
    info = steps["s00c_requester_info"]
    assert info["depends_on"] == ["s00b_ticket_facts"]
    assert steps["s01a_get_order_history"]["depends_on"] == ["s00c_requester_info"]
    row = info["inputs"]["rows"][0]
    assert row["attachments"] == "${s00a_jira_get_issue.attachments?}"
    assert row["description"] == "${s00a_jira_get_issue.description?}"
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    fact = steps["s04a_detect"]["inputs"]["facts"][0]
    assert fact["requester_ok"] == "${s00c_requester_info.rows_derived.0.requester_ok}"
    assert "requester_sentence" in steps["s04d_ticket_text"]["inputs"]["rows"][0]


@pytest.mark.parametrize(("row", "flags", "missing"), [
    ({"description": "Cần hoàn 50 điểm, SĐT khách 0901 234 567", "attachments": [IMG]},
     (1, 1, 1, 1), ""),
    # items may be spread over the description and the comments; a jpg by extension alone counts
    ({"description": "x", "comments": [{"body": "SĐT: +84 901 234 567"}, {"body": "Điểm cần hoàn: 1.250"}],
      "attachments": [{"filename": "IMG_01.JPG", "mime_type": ""}]}, (1, 1, 1, 1), ""),
    ({"customer_phone": "0901234567", "description": "hoàn 20 điểm", "attachments": [IMG]},
     (1, 1, 1, 1), ""),                                         # the typed phone counts
    ({"description": "Cần hoàn 50 điểm", "attachments": [IMG]},
     (1, 0, 1, 1), "SĐT khách hàng"),                           # the RSA order's phone is NOT enough
    ({"description": "SĐT khách 0901234567", "attachments": [IMG]},
     (1, 1, 0, 1), "điểm cần hoàn"),
    ({"description": "Đơn huỷ chưa hoàn điểm. SĐT 0901234567", "attachments": [IMG]},
     (1, 1, 0, 1), "điểm cần hoàn"),                            # the word 'điểm' alone is no amount
    ({"description": "Cần hoàn 50 điểm, SĐT 0901234567",
      "attachments": [{"filename": "bien-ban.pdf", "mime_type": "application/pdf"}]},
     (1, 1, 1, 0), "ảnh đính kèm"),
    ({"description": "Cần hoàn 50 điểm, SĐT 0901234567", "attachments": []},
     (1, 1, 1, 0), "ảnh đính kèm"),
    ({"order_code": "", "description": "Cần hoàn 50 điểm, SĐT 0901234567", "attachments": [IMG]},
     (0, 1, 1, 1), "mã đơn hàng"),                              # unreachable by a run (required)
    ({"order_code": "", "description": None, "attachments": None},
     (0, 0, 0, 0), "mã đơn hàng, SĐT khách hàng, điểm cần hoàn, ảnh đính kèm"),
    # a 23-digit order code on the ticket is not a phone number
    ({"description": "Đơn 99001000000000000001502 hoàn 5 điểm", "attachments": [IMG]},
     (1, 0, 1, 1), "SĐT khách hàng"),
    # #2213: the Jira form writes a wiki table — '*' / '|' between the label and the amount
    ({"description": "||*SO/Chứng từ*|99001000000000000001502|\r\n||*SĐT*|0901234567|\r\n"
                     "||*Điểm*|35|", "attachments": [IMG]}, (1, 1, 1, 1), ""),
    ({"description": "||*Điểm cần hoàn*| 1.250 |\r\n||*SĐT*|0901234567|", "attachments": [IMG]},
     (1, 1, 1, 1), ""),
    ({"description": "||*Điểm*| |\r\n||*SĐT*|0901234567|", "attachments": [IMG]},
     (1, 1, 0, 1), "điểm cần hoàn"),                            # an empty cell is no amount
])
def test_s00c_flags_one_item_each(row, flags, missing):
    col = _derive(row)
    assert (col["has_order"], col["has_phone"], col["has_points"], col["has_image"]) == flags
    assert col["requester_ok"] == int(all(flags))
    assert col["missing_text"] == missing
    assert (col["requester_sentence"] == "") is bool(all(flags))
    if missing:
        assert missing in col["requester_sentence"]


def test_missing_requester_info_is_first_and_every_other_rule_waits_for_it():
    rules = _steps()["s04a_detect"]["params"]["rules"]
    assert rules[0]["id"] == MISSING
    assert rules[0]["conditions"] == [{"column": "requester_ok", "op": "==", "value": 0}]
    assert "Bước 8" in rules[0]["reason"]
    for rule in rules[1:]:
        assert {"column": "requester_ok", "op": "==", "value": 1} in rule["conditions"], rule["id"]


def test_exactly_one_conclusion_for_every_fact_row_with_the_requester_flag():
    rules = _steps()["s04a_detect"]["params"]["rules"]
    for ok, found, cancelled, voucher, read, refunded, short in itertools.product((0, 1), repeat=7):
        if (read and not (found and cancelled and voucher)) or (not read and (refunded or short)):
            continue
        fact = {"requester_ok": ok, "order_found": found, "cancelled": cancelled,
                "voucher_line": voucher, "points_read": read, "refunded": refunded,
                "history_short": short}
        if not found:
            fact.update(cancelled=0, voucher_line=0)
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        assert (fired == [MISSING]) is (ok == 0), (fact, fired)


def test_step_8_has_no_pl_row_and_the_label_is_readable():
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == WF)
    labels = wf["definition"]["result_steps"][0]["value_labels"]["check_id"]
    assert MISSING in labels
    tables = json.loads(PACK.read_text("utf-8"))["tables"]
    table = next(x for x in tables if x.get("name") == "ams_w2_conclusions")
    assert MISSING not in json.dumps(table, ensure_ascii=False)


def _inc15_without_the_rule(steps: dict) -> None:
    rules = steps["s04a_detect"]["params"]["rules"]
    rules[:] = [r for r in rules if r["id"] != MISSING]
    for r in rules:
        r["conditions"] = [c for c in r["conditions"] if c["column"] != "requester_ok"]


def test_the_golden_is_red_when_the_requester_rule_is_removed(tmp_path):
    """Revert check: without the rule the four single-item cases conclude PL2.2 / not refunded."""
    pack = load_pack_file(PACK_FILE)
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    _inc15_without_the_rule({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert {"e_no_phone_anywhere", "m1_missing_phone", "m2_missing_points",
            "m3_missing_image_pdf_only", "m4_all_missing_but_order"} <= red
    assert "d_cancelled_not_refunded_no_serial" not in red  # a complete ticket is untouched


def test_missing_info_hands_over_monitor_only_and_never_names_the_reporter_as_assignee():
    """#2178: Bước 8 «thiếu thông tin» ⇒ W1-02 chạy monitor_only (Assignee = Monitor, giữ Open)."""
    steps = _steps()
    derive = {d["as"]: d["expr"] for d in steps["s04d_ticket_text"]["params"]["derivations"]}
    base = {"check_id": MISSING, "has_pl": 0, "pl_row": None, "assignee_row": None, "reporter": "nv.mau15"}
    assert evaluate(derive["monitor_only"], {"col": base}) is True
    assert evaluate(derive["handoff_assignee"], {"col": base}) in (None, "")
    other = {**base, "check_id": "not_refunded", "has_pl": 1, "pl_row": "PL2.2", "assignee_row": "u1"}
    assert evaluate(derive["monitor_only"], {"col": other}) is False
    assert evaluate(derive["handoff_assignee"], {"col": other}) == "u1"
    hand = steps["s04e_handoff"]["params"]["handoff_inputs"]
    assert hand["monitor_only"] == "${s04d_ticket_text.rows_derived.0.monitor_only}"
    assert "confirmed" not in hand


# ── #2213: template step 2.1 is a STOP — no lookup, no evidence image ─────────────────────────

OK = "s00c_requester_info.rows_derived.0.requester_ok == 1"
LOOKUP_AND_IMAGE_STEPS = (
    "s01a_get_order_history", "s01b_order_facts", "s02a_get_voucher_by_series_code",
    "s02b_voucher_rows", "s02c_voucher_evidence", "s03a_get_order_customer",
    "s03b_get_point_transactions_by_phone", "s03c_points_ledger", "s03d_points_marks",
    "s03e_points_rows", "s03f_points_sorted", "s03g_points_window", "s04c_points_evidence")
MISSING_CASES = {"e_no_phone_anywhere", "m1_missing_phone", "m2_missing_points",
                 "m3_missing_image_pdf_only", "m4_all_missing_but_order"}


def test_every_lookup_and_image_step_waits_for_the_four_items():
    steps = _steps()
    for sid in LOOKUP_AND_IMAGE_STEPS:
        assert steps[sid]["guard"].startswith(OK), sid
    # the conclusion + the hand-off still run, so the requester is answered (Bước 8)
    for sid in ("s04a_detect", "s04b_conclusion", "s04d_ticket_text", "s04e_handoff"):
        assert OK not in steps[sid]["guard"], sid
    fact = steps["s04a_detect"]["inputs"]["facts"][0]
    for key in ("cancelled", "order_found", "voucher_line"):
        assert fact[key].endswith("?}"), key       # read optionally: s01b may be skipped
    assert steps["s04d_ticket_text"]["inputs"]["rows"][0]["order_sentence"].endswith("?}")


def test_the_step_8_stop_is_expected_but_a_missing_monitor_still_degrades():
    from services.runtime.specs.guard import eval_guard_tristate

    unless = _steps()["s01b_order_facts"]["degrade_when_skipped"]["unless"]
    for monitor, ok, expected in ((1, 0, True), (0, 0, False), (0, 1, False)):
        vars_ = {"s00b_ticket_facts": {"rows_derived": [{"has_monitor": monitor}]},
                 "s00c_requester_info": {"rows_derived": [{"requester_ok": ok}]}}
        assert (eval_guard_tristate(unless, vars_) is True) is expected, (monitor, ok)


def _gating_reverted(steps: dict) -> None:
    for sid in LOOKUP_AND_IMAGE_STEPS:
        g = steps[sid]["guard"].removeprefix(OK).removeprefix(" and ")
        steps[sid]["guard"] = g or None


def _has_points_reverted(steps: dict) -> None:
    d = next(x for x in steps["s00c_requester_info"]["params"]["derivations"]
             if x["as"] == "has_points")
    assert "[ \\\\t*|]*" in d["expr"]
    d["expr"] = d["expr"].replace("[ \\\\t*|]*", "[ \\\\t]*")


@pytest.mark.parametrize(("revert", "must_be_red"), [
    (_gating_reverted, MISSING_CASES),
    (_has_points_reverted, {"p1_points_in_jira_wiki_table"}),
])
def test_the_golden_is_red_when_the_2213_fix_is_reverted(tmp_path, revert, must_be_red):
    pack = load_pack_file(PACK_FILE)
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    revert({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert must_be_red <= red
    assert "d_cancelled_not_refunded_no_serial" not in red  # a complete ticket is untouched
