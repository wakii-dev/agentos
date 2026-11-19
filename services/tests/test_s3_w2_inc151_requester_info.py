"""INC-15.1 template step 2.1 — the requester must give all FOUR items on the ticket (GitLab #2150).

Mã đơn hàng, SĐT khách hàng, điểm cần hoàn, ảnh đính kèm: any one missing ⇒ the conclusion is
``missing_requester_info`` (Bước 8, no PL), never another one. The golden
(``wf_ams_inc_15_1.jsonl``, cases ``m1..m4`` / ``e*`` / ``n1``) pins the end-to-end run; this file pins
what a run cannot reach (the exact flag
logic of ``s00c_requester_info`` on ticket wording, and that the rule table stays exclusive.

#2275 (INC-15.1 1.9.0, spec ams-w1-intake-skills T-6): the four checks are rows of
``ams_ticket_required_fields`` read by the shared intake block (``ib_required`` →
``ib_gate``); ``s00c`` maps the gate to the SAME columns. The flag table below now runs through
that chain (same cases, same expected flags / missing text); the goldens run on the fake engine
with the W1 tables bound by name and the use-case detector double (``test_ams_2275``).
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests.test_ams_2275_intake_block import _new_s00c, install_view, intake_model
from services.tests.test_s3_w2_golden import GOLDEN, PACK_FILE

WF = "wf_ams_inc_15_1"
PACK = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs" / PACK_FILE
MISSING = "missing_requester_info"
IMG = {"filename": "anh.png", "mime_type": "image/png"}


def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(row: dict) -> dict:
    """``s00c_requester_info`` on one ticket: the block's completeness check over the table rows
    (``ib_required`` → ``ib_gate``) then the step's own mapping; the four flags are read back
    from the missing labels (#2275 — the step no longer computes them itself)."""
    col = _new_s00c(row, "99001000000000000001502")
    missing = col["missing_list"]
    for flag, label in (("has_order", "mã đơn hàng"), ("has_phone", "SĐT khách hàng"),
                        ("has_points", "điểm cần hoàn"), ("has_image", "ảnh đính kèm")):
        col[flag] = 0 if label in missing else 1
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
    assert info["depends_on"] == ["s00b_ticket_facts", "s00n_order_codes", "ib_gate"]  # #2275 / #2297
    assert steps["s01a_get_order_history"]["depends_on"] == ["s00c_requester_info"]
    assert set(info["inputs"]["rows"][0].values()) == {
        f"${{ib_gate.rows_derived.0.{k}}}" for k in ("missing_list", "missing_text",
                                                     "missing_sentence")} | {
        "${s00n_order_codes.rows_derived.0.n_codes}"}              # #2297: the order code is s00n's
    row = steps["ib_required"]["inputs"]["rows"][0]
    assert row["attachments"] == "${ib_get_issue.attachments?}"
    assert row["description"] == "${ib_get_issue.description?}"
    assert row["comments"] == "${ib_get_issue.comments?}"
    assert row["use_case"] == "INC-15.1" and row["required"] == "${table.ams_ticket_required_fields}"
    assert row["provided"] == {"order_code": "${order_code?}", "customer_phone": "${customer_phone?}"}
    facts = steps["s04a_facts"]["inputs"]["rows"][0]                      # #2297: one fact row per order
    assert facts["requester_ok"] == "${s00c_requester_info.rows_derived.0.requester_ok}"
    assert steps["s04a_detect"]["inputs"]["facts"] == "${s04a_facts.rows_derived.0.fact_rows}"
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
     (0, 1, 1, 1), "mã đơn hàng"),                              # reachable since #2297 (o5)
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
    pack = install_view(load_pack_file(PACK_FILE))
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    _inc15_without_the_rule({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau",
                                 model=intake_model)
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert {"e_no_phone_anywhere", "m1_missing_phone", "m2_missing_points",
            "m3_missing_image_pdf_only", "m4_all_missing_but_order"} <= red
    assert "d_cancelled_not_refunded_no_serial" not in red  # a complete ticket is untouched


def test_missing_info_hands_w1_04_and_never_w1_02():
    """#2260 (R-25): Bước 2.1 «thiếu thông tin» ⇒ Bước 8 = WF-W1-04 hỏi lại Requester, giữ nguyên
    trạng thái (keep_status), câu trả lời dựng từ phần còn thiếu; WF-W1-02 không nhận kết luận
    này (thay #2178 monitor_only). Mọi kết luận khác vẫn chỉ sang W1-02."""
    steps = _steps()
    order = {d["as"]: d["expr"] for d in steps["s04d_order_text"]["params"]["derivations"]}
    ticket = {d["as"]: d["expr"] for d in steps["s04d_ticket_text"]["params"]["derivations"]}
    assert "monitor_only" not in order and "monitor_only" not in ticket

    def run(check_id):
        row = {"check_id": check_id, "pl": None, "assignee": None, "team": None, "pl_in": None,
               "reason": "r", "order_sentence": "", "voucher_sentence": "", "points_sentence": "",
               "order_code": "99001000000000000001502", "n_orders": 1}
        for name, expr in order.items():
            row[name] = evaluate(expr, {"col": row})
        col = {"checks": [check_id], "keeps": [row["keeps_w1_02"]], "blocks": [row["block"]],
               "reply_results": [row["reply_result_line"]] if row["reply_result_line"] else [],
               "reply_causes": [], "reply_actions": [], "pls": [], "assignees": [], "teams": [],
               "codes_text": row["order_code"], "issue_key": "TADS-1", "issue_type": "",
               "missing_text": "SĐT khách hàng, ảnh đính kèm", "requester_sentence": "", "scope_note": "",
               "voucher_files": None, "points_files": None}
        for name, expr in ticket.items():
            col[name] = evaluate(expr, {"col": col})
        return col

    col = run(MISSING)
    assert col["handoff_assignee"] in (None, "") and col["route"] == "w1_04"
    assert col["reply_cause"] == "Ticket chưa có: SĐT khách hàng, ảnh đính kèm."
    assert col["reply_action"] == "Nhờ anh chị bổ sung SĐT khách hàng, ảnh đính kèm lên ticket."
    assert "99001000000000000001502" in col["reply_result"]
    other = run("not_refunded")
    assert (other["route"], other["reply_result"], other["reply_cause"], other["reply_action"]) == (
        "w1_02", "", "", "")

    to_w1_02, to_w1_04 = steps["s04e_handoff"], steps["s04f_handoff"]
    assert to_w1_02["params"]["target_workflow"] == "wf_ams_w1_02"
    assert "monitor_only" not in to_w1_02["params"]["handoff_inputs"]
    assert to_w1_04["params"]["target_workflow"] == "wf_ams_w1_04"
    assert to_w1_04["params"]["allowed_targets"] == ["wf_ams_w1_04"]
    assert to_w1_04["params"]["item_key"] == "${issue_key}:reply"
    hand = to_w1_04["params"]["handoff_inputs"]
    assert hand["keep_status"] is True
    assert {k: hand[k] for k in ("result", "cause", "requester_action")} == {
        "result": "${s04d_ticket_text.rows_derived.0.reply_result}",
        "cause": "${s04d_ticket_text.rows_derived.0.reply_cause}",
        "requester_action": "${s04d_ticket_text.rows_derived.0.reply_action}"}
    from services.runtime.specs.guard import eval_guard_tristate

    for check_id, w1_02, w1_04 in ((MISSING, False, True), ("not_refunded", True, False),
                                   ("refunded", True, False)):
        vars_ = {"s04b_conclusion": {"rows_mapped": [{"check_id": check_id}]},
                 "s04d_ticket_text": {"rows_derived": [{"route": "w1_04" if w1_04 else "w1_02"}]}}
        assert eval_guard_tristate(to_w1_02["guard"], vars_) is w1_02, check_id
        assert eval_guard_tristate(to_w1_04["guard"], vars_) is w1_04, check_id


def _missing_info_back_to_w1_02(steps: dict) -> None:
    """The #2178 hand-off for the missing-info conclusion only (the other comment-only ones, #2297,
    stay on W1-04): the ticket goes to W1-02 again when it holds a missing-info conclusion."""
    route = next(d for d in steps["s04d_ticket_text"]["params"]["derivations"] if d["as"] == "route")
    route["expr"] = ("'w1_02' if 1 in (col['keeps'] or []) or 'missing_requester_info' in (col['checks'] or []) "
                     "else 'w1_04'")


def test_golden_is_red_when_missing_info_goes_back_to_w1_02(tmp_path):
    """Red-on-revert (#2260): handing the missing-info conclusion to W1-02 again turns every
    missing-info case red; a complete ticket is untouched."""
    pack = install_view(json.loads(PACK.read_text("utf-8")))
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    _missing_info_back_to_w1_02({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau",
                                 model=intake_model)
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert red == MISSING_CASES


# ── #2213: template step 2.1 is a STOP — no lookup, no evidence image ─────────────────────────

OK = "s00c_requester_info.rows_derived.0.requester_ok == 1"
LOOKUP_AND_IMAGE_STEPS = (
    "s01a_get_order_history", "s01b_order_facts", "s02a_get_voucher_by_series_code",
    "s02b_voucher_rows", "s02c_voucher_evidence", "s03a_get_order_customer",
    "s03b_get_point_transactions_by_phone", "s03c_points_ledger", "s03d_points_marks",
    "s03e_points_rows", "s03f_points_sorted", "s03g_points_window", "s04c_points_evidence")
MISSING_CASES = {"e_no_phone_anywhere", "m1_missing_phone", "m2_missing_points",
                 "m3_missing_image_pdf_only", "m4_all_missing_but_order",
                 "o5_no_order_code_anywhere", "o6_typed_code_wrong_shape_dropped_and_said"}  # #2297


def test_every_lookup_and_image_step_waits_for_the_four_items():
    steps = _steps()
    for sid in LOOKUP_AND_IMAGE_STEPS:
        assert steps[sid]["guard"].startswith(OK), sid
    # the conclusion + the hand-off still run, so the requester is answered (Bước 8)
    for sid in ("s04a_facts", "s04a_detect", "s04b_conclusion", "s04d_order_text", "s04d_ticket_text",
                "s04e_handoff", "s04f_handoff"):
        assert OK not in steps[sid]["guard"], sid
    facts = steps["s04a_facts"]["inputs"]["rows"][0]
    for key in ("fact_items", "points", "vsents"):
        assert facts[key].endswith("?}"), key      # read optionally: s01b / s02b / s03e may be skipped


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


def _has_points_reverted(pack: dict) -> None:
    """#2213's wiki-table form, now the INC-15.1 «điểm cần hoàn» row of the table (#2275).
    The shared check already turns '*' / '|' into spaces before matching (one normalisation
    with SR-22/23), so the pre-#2213 pattern alone would stay green; the revert drops the
    separator tolerance between «điểm» and the amount altogether."""
    table = next(t for t in pack["tables"] if t["name"] == "ams_ticket_required_fields")
    row = next(r for r in table["rows"] if (r["use_case"], r["field"]) == ("INC-15.1", "points"))
    assert row["pattern"].count("[ \\t*|]*") == 2
    row["pattern"] = row["pattern"].replace("[ \\t*|]*", "")


@pytest.mark.parametrize(("revert", "must_be_red"), [
    (_gating_reverted, MISSING_CASES),
    (_has_points_reverted, {"p1_points_in_jira_wiki_table"}),
])
def test_the_golden_is_red_when_the_2213_fix_is_reverted(tmp_path, revert, must_be_red):
    pack = install_view(load_pack_file(PACK_FILE))
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    if revert is _has_points_reverted:
        revert(pack)
    else:
        revert({s["id"]: s for s in wf["definition"]["steps"]})
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau",
                                 model=intake_model)
    assert code == 1
    red = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert must_be_red <= red
    assert "d_cancelled_not_refunded_no_serial" not in red  # a complete ticket is untouched
