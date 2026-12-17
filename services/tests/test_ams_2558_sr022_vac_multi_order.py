"""#2558 SR-02.2 VAC (VADS): a ticket with several order codes is processed (max 3), not asked again.

Business is pack DATA (no platform code): the W1 required-fields row ``ams_required_fields[SR-02.2-VAC]`` that reads the FIRST code of a
ticket, and ``wf_ams_sr_02_2_vac`` 1.1.0 (ordered code list, one order read per code, one promotion read per distinct code, one verdict
per order ranked by ``ams_w2_conclusions.priority``, a stop for anything not checked).

Every behaviour below has its own mutant: the pack (or the W1 table) with that one design item reverted must make a REAL golden case or a
real run fail. Red when reverted: the added first-code row; the row order; the labelled SO first and never cut by the cap; the
correction / two labelled SO rows still asking; the ``len(rows_mapped) != n_orders`` stop; the stale check against ANY code; the first
sentence naming every stopped order within 200 chars; the evidence count; the priority ranking and «stop beats a row»; the one-order text
(byte-equal); the shared promotion read once.
"""
from __future__ import annotations

import json
import re

import pytest

from services.runtime.specs.no_handback import MAX_REASON_CHARS, first_sentence
from services.tests.test_ams_2086_sr021_vac_required import _derive, _w1_steps, required_check
from services.tests.test_ams_2087_sr022_vac_pack import (
    GOLDEN, W1, W2, WF, _cases, _engine_run, _failing, _load, _mutant, _steps, _table, _wf)
from services.tests._vac_tickets import VECTORS

VAC21, VAC22 = "SR-02.1-VAC", "SR-02.2-VAC"
A, B, C = "58032873381795656441390", "58123089031795331479379", "58244175261791963149652"
#: the vectors whose order code changes under SR-02.2-VAC: the FIRST code of the text instead of an ask (the other 30 are unchanged)
CHANGED = {"no_so_row_two_codes_in_description", "so_cell_two_codes_comma", "so_cell_two_codes_jira_break", "km_code_plus_two_orders",
           "old_template_two_codes_newline"}


def _w1_rows():
    return json.loads(json.dumps(_table(_load(W1), "ams_required_fields")["rows"]))


def _gate(tickets, rows, use_case=VAC22):
    """Per ticket ``(order_code, present, values)`` through the three places that read the code (W1 line step, the shared required check,
    W1 ``s03r_required_values``) with ``rows`` as the table: the same evaluation as ``run_gate`` of the SR-02.1 test, over a given table."""
    steps = _w1_steps()
    data = [dict(use_case=use_case, required=rows, summary=t.get("summary", ""), description=t.get("description", ""),
                 comments=t.get("comments", []), reporter="sangpt19", reporter_name="", supplied="", excluded_indexes="") for t in tickets]
    pre = _derive(steps["s03l_line_values"], data)
    gate = required_check([dict(use_case=use_case, required=p["required"], provided={"order_code": p["order_code"]}, description=r["description"],
                                summary=r["summary"], comments=r["comments"], attachments=[], agent_comment_times=[]) for p, r in zip(pre, data, strict=True)])
    vals = _derive(steps["s03r_required_values"], [dict(rules=g["rules"], initial_present=g["present"], provided=g["provided"], text=g["text"],
                                                        ticket_raw=g["ticket_raw"]) for g in gate])
    return [(p["order_code"], v["present"], v["values"]) for p, v in zip(pre, vals, strict=True)]


def _expected22():
    """SR-02.2-VAC: exactly the SR-02.1-VAC expectation, except the five changed vectors read the first code of the text."""
    first = re.compile(r"58\d{21}")
    out = {}
    for name, t, code, _desc in VECTORS:
        text = t["summary"] + "\n" + t["description"]
        out[name] = first.search(text).group(0) if name in CHANGED else code
    return out


def _wrong22(rows):
    """Vectors whose order code, value, «present» of the code or description bit differ from the strict SR-02.2 expectation
    (the first code for the 5 CHANGED vectors, never ``!= ''``)."""
    got = _gate([t for _n, t, _c, _d in VECTORS], rows)
    exp = _expected22()
    return {n for (n, _t, _c, desc), (c, present, values) in zip(VECTORS, got, strict=True)
            if c != exp[n] or values.get("order_code", "") != exp[n] or not present or present[0] != (1 if exp[n] else 0)
            or (desc is not None and (len(present) < 2 or present[1] != desc))}


# ---------------------------------------------------------------------------------------------- W1: the row
def test_the_five_two_code_vectors_read_the_first_code_and_the_other_thirty_are_unchanged():
    assert _wrong22(_w1_rows()) == set()
    exp = _expected22()
    assert {n for n, *_ in VECTORS if exp[n] != next(c for m, _t, c, _d in VECTORS if m == n)} == CHANGED
    assert all(exp[n] for n in CHANGED)  # strict: the first code, never "non-empty"


def test_the_vector_check_covers_present_and_the_description_bit_not_only_the_code():
    """Red when the check is weakened back to «order_code only»: a never-matching description row leaves every code right but 29 of 35 vectors wrong."""
    rows = _w1_rows()
    next(r for r in rows if r["use_case"] == VAC22 and r["field"] == "description")["pattern"] = "(?P<value>ZZZNEVERZZZ)"
    assert len(_wrong22(rows)) == 29 and len(VECTORS) == 35


def test_the_added_row_is_what_makes_the_difference():
    rows = [r for r in _w1_rows() if not (r["use_case"] == VAC22 and r["pattern"].startswith("(?s)"))]
    assert _wrong22(rows) == CHANGED


def test_the_added_row_must_come_after_the_list_row_the_order_is_pinned():
    rows = _w1_rows()
    i = next(i for i, r in enumerate(rows) if r["use_case"] == VAC22 and r["pattern"].startswith("(?s)"))
    rows[i - 1], rows[i] = rows[i], rows[i - 1]
    assert _wrong22(rows) == CHANGED


def test_the_added_row_is_the_list_row_anchored_one_grammar_and_the_rest_equals_sr021():
    from services.tests.test_ams_2087_sr022_vac_required import _expected_rows22
    rows = _w1_rows()
    own = [r for r in rows if r["use_case"] == VAC22]
    assert len(own) == 4 and own == _expected_rows22(rows)
    fallback = next(r for r in own if r["tier"] == "fallback")
    added = [r for r in own if r["pattern"].startswith("(?s)\\A")]
    assert len(added) == 1 and added[0] == dict(fallback, pattern="(?s)\\A.*?" + fallback["pattern"])
    assert own.index(added[0]) == own.index(fallback) + 1


def test_a_correction_or_two_labelled_so_rows_still_ask_and_do_not_pick_a_code():
    rows = _w1_rows()
    names = {n for n, *_ in VECTORS}
    assert "so_row_reporter_corrects" in names and "so_row_reporter_repeats" in names
    assert "so_row_reporter_corrects" not in CHANGED  # still '' = asked (the data cannot tell a correction from two SO rows)
    # red when reverted: without the labelled row the first-code row would pick A for a correction
    no_label = [r for r in rows if not (r["use_case"] == VAC22 and r["field"] == "order_code" and not r["tier"])]
    assert "so_row_reporter_corrects" in _wrong22(no_label)


# ---------------------------------------------------------------------------------------------- W2: golden mutants
def _ids(*names):
    return {f"vac_multi_{n}" for n in names}


def _fails(pack, *names):
    return _failing(pack, _ids(*names))


def _swap(pack, step_id, as_, old, new):
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == step_id)
    d = next(x for x in step["params"]["derivations"] if x["as"] == as_)
    assert old in d["expr"], (step_id, as_, old)
    d["expr"] = d["expr"].replace(old, new)
    return pack


def test_the_golden_cases_pass_on_the_shipped_pack():
    ids = {i for i in _cases() if i.startswith("vac_multi_")}
    assert len(ids) >= 23 and _failing(_load(W2), ids) == set()


def test_the_labelled_so_stays_first_and_the_cap_never_drops_it():
    name = "labelled_so_fourth_of_four_is_kept_and_the_fourth_is_named"
    pack = _mutant("s00l_line_values", "order_raw", "col['lab_codes'] + col['list_raw']", "col['list_raw']")
    _swap(pack, "s00b_ticket_facts", "codes", "([col['code']] + [c for c in (col['order_all'] or []) if c != col['code']])[:3]", "(col['order_all'] or [])[:3]")
    assert f"vac_multi_{name}" in _fails(pack, name)


def test_the_fourth_code_is_named_and_no_reply_is_sent():
    pack = _swap(_load(W2), "s03b_ticket_lane", "lane", "(col['dropped'] == 0 or (col['ask_order'] == 0 and col['ask_promo'] == 0))", "True")
    assert "vac_multi_dropped_code_with_a_reply_verdict_stops_and_sends_no_reply" in _fails(pack, "dropped_code_with_a_reply_verdict_stops_and_sends_no_reply")
    pack = _swap(_load(W2), "s03d_ticket_text", "reply_pass", " and col['dropped'] == 0", "")
    assert "vac_multi_all_three_read_orders_ok_but_a_fourth_code_sends_no_reply" in _fails(
        pack, "all_three_read_orders_ok_but_a_fourth_code_sends_no_reply")


def test_a_chat_order_code_is_stale_only_when_it_is_none_of_the_ticket_codes():
    pack = _swap(_load(W2), "s00b_ticket_facts", "pre_stop", "cell_text(col['incoming_so']) not in col['codes']", "cell_text(col['incoming_so']) != col['code']")
    assert "vac_multi_chat_order_code_is_the_second_code_not_stale" in _fails(pack, "chat_order_code_is_the_second_code_not_stale")


def test_the_priority_ranks_every_verdict_so_the_worst_order_wins_whatever_the_text_order():
    rank = ["order_not_found", "promotion_not_found", "not_on_order_unknown", "not_on_order_reason", "applied_config_differs", "no_promo_on_order", "applied_ok"]
    got = {r["conclusion"]: r["priority"] for r in _table(_load(W2), "ams_w2_conclusions")["rows"] if r["use_case"] == VAC22}
    assert [got[c] for c in rank] == [1, 2, 3, 4, 5, 6, 7]
    # #3351: a not-found order is an ask whatever its position (the lane reads the verdict of every order, not the top priority);
    # red when the ask flag of «order not found» is cut off
    pack = _swap(_load(W2), "s03b_ticket_lane", "ask_order", "1 if 'order_not_found' in", "0 if 'order_not_found' in")
    assert "vac_multi_not_found_listed_second_still_wins_over_an_ok_order" in _fails(pack, "not_found_listed_second_still_wins_over_an_ok_order")


def test_an_order_not_checked_stops_the_whole_ticket_a_row_never_hides_it():
    pack = _swap(_load(W2), "s03b_ticket_lane", "lane", "or col['n_unsettled'] > 0 else 'ask'", " else 'ask'")
    assert "vac_multi_system_error_on_one_order_stops_with_every_order_named" in _fails(pack, "system_error_on_one_order_stops_with_every_order_named",
                                                                                     "403_without_a_code_on_one_order_stops_the_ticket")


def test_the_shared_promotion_is_read_once_per_distinct_code():
    pack = _swap(_load(W2), "s01c_promo_plan", "lookup_all", "col['applied_uni']", "col['applied_all']")
    assert "vac_multi_a_code_applied_on_both_orders_is_read_once" in _fails(pack, "a_code_applied_on_both_orders_is_read_once")


def test_one_order_keeps_its_text_byte_for_byte_no_order_prefix():
    pack = _swap(_load(W2), "s03b_order_lines", "multi", "1 if col['n_orders'] > 1 else 0", "1")
    failing = _failing(pack, {"vac_promo_applied_ok_real_order", "vac_promo_code_not_found_asked_by_the_requester_is_a_reply"})
    assert failing == {"vac_promo_applied_ok_real_order"}   # the not-found case is an ask now (lane ask, no order prefix at all): see the next test
    pack = _swap(_load(W2), "s03b_order_lines", "multi", "1 if col['n_orders'] > 1 else 0", "1")
    ask = _cases()["vac_promo_code_not_found_asked_by_the_requester_is_a_reply"]["expect"]["decisions"]
    assert ask["outputs.s03b_ticket_lane.rows_derived.0.lane"] == "ask" and ask["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02"


def test_one_order_keeps_its_png_name_and_the_handoff_keys_and_only_gains_an_empty_list():
    case = _cases()["vac_promo_applied_ok_real_order"]["expect"]["decisions"]
    assert case["outputs.s03e_handoff.inputs.evidence_filename"] == {"$present": True}
    step = _steps()["s03c_evidence"]
    assert step["inputs"]["filename"] == "vac-promotion-check-${run_id}.png" and "group_by" not in step["params"]
    multi = _steps()["s03c_evidence_orders"]
    assert multi["inputs"]["filename"] == "vac-promotion-{Mã đơn}-check-${run_id}.png" and multi["params"]["max_groups"] == 3
    keys = set(_steps()["s03e_handoff"]["params"]["handoff_inputs"])
    assert keys == {"assignee_team", "epic", "evidence_files", "evidence_filename", "evidence_ref", "issue_key", "issue_type", "labels", "monitor", "pl",
                    "project_key", "reply_cause", "reply_result", "assignee", "confirmed", "issue_type_to", "reply_greeting", "team_comment"}


# ---------------------------------------------------------------------------------------------- W2: real runs
def _issue(key, summary, description, order=""):
    return ({"attachments": [], "comments": [], "description": description, "issuetype": "Support Request", "key": key, "labels": [], "links": [],
             "reporter": "sangpt19", "reporter_name": "sangpt19", "status": "Open", "summary": summary, "monitor": "monitor.mau",
             "monitor_email": "monitor.mau@mock.example", "monitor_name": "Monitor Mẫu"}, order)


def _wiki(so, text):
    return f"||*Shop*|58032|\n||*SO/Chứng từ*|{so}|\n||*Mô tả*|{text}|\n||*Người báo*|sangpt19|\n||*OA*|1234567890123456789|"


OA, OB = "58002486461795769764914", "58002613731795850222234"
E500, E403, E504 = "58002999990000000000500", "58002999990000000000403", "58002999990000000000504"
KM = "KM-1126-0029"


def _run(summary, text, pack=None, so=None):
    issue, order = _issue("VADS-93001", summary, _wiki(so or "", text))
    return _engine_run(issue, order, pack)


def _row(run, step, key="rows_derived"):
    out = run["outputs"][step][key]
    return (out["records"] if isinstance(out, dict) else out)[0]


def test_three_stopped_orders_are_all_named_in_the_first_sentence_within_the_cap():
    run = _run("Check KM", f"{E500} {E403} {E504} {KM}")
    row = _row(run, "s03d_ticket_text")
    first = first_sentence(row["stop_reason"])
    assert len(first) <= MAX_REASON_CHARS and "…" in first
    assert all(s in first for s in ("000500", "000403", "000504")), first
    assert "success" not in first.lower() and "Đã kiểm" not in first and first.startswith("Chưa kiểm được đơn ")
    assert "s03e_handoff" not in run["outputs"] or not run["outputs"]["s03e_handoff"].get("handoff")
    # red when reverted: a text that names ONE stopped order only (not every order) is caught
    pack = _swap(_load(W2), "s03d_ticket_text", "stop_first", "join_text(col['unchecked'], ', ')", "(col['unchecked'] or [''])[0]")
    first2 = first_sentence(_row(_run("Check KM", f"{E500} {E403} {E504} {KM}", pack), "s03d_ticket_text")["stop_reason"])
    assert "000500" in first2 and not all(s in first2 for s in ("000500", "000403", "000504"))


def test_a_stopped_ticket_with_a_checked_order_says_which_orders_were_checked():
    row = _row(_run("Check KM", f"{E500} {OA} {KM}"), "s03d_ticket_text")
    first = first_sentence(row["stop_reason"])
    assert first.startswith("Đã kiểm đơn …764914 (có trên đơn); chưa kiểm được đơn …000500 (chưa đọc được đơn).")


def _vanishing_pack(guard=True):
    """The «applied_ok» verdict rule is dropped from the rule table: that order's row vanishes from rows_mapped."""
    pack = _load(W2)
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s03a_detect")
    step["params"]["rules"] = [r for r in step["params"]["rules"] if r["id"] != "applied_ok"]
    if not guard:
        _swap(pack, "s03b_ticket_lane", "lane", "col['n_rows'] != col['n_orders'] or ", "")
        # the evidence count must not hide the vanished order either: this mutant removes the count guard of the evidence too
        _swap(pack, "s03d_ticket_text", "evidence_ok", "len(col['dels']) == col['n_orders'] and ", "")
        _swap(pack, "s03d_ticket_text", "evidence_ok", " and len(col['missing_images']) == 0", "")
    return pack


def test_a_vanished_verdict_row_stops_the_ticket_never_a_success_on_the_rest():
    text = f"{OA} {OB} {KM}"
    run = _run("Check KM", text, _vanishing_pack())
    assert _row(run, "s03b_ticket_lane")["lane"] == "stop"
    assert "s03e_handoff" not in run["outputs"] or not run["outputs"]["s03e_handoff"].get("handoff")
    assert first_sentence(_row(run, "s03d_ticket_text")["stop_reason"]).startswith("Chưa có kết luận cho đủ các đơn của phiếu (có 1 trên 2 đơn)")
    run = _run("Check KM", text, _vanishing_pack(guard=False))
    assert _row(run, "s03b_ticket_lane")["lane"] == "w1_02"  # red when the count guard is removed: a conclusion on 1 of 2 orders


def _one_image_pack(guard=True):
    """A group without an image: the evidence grid only carries the FIRST order, so only one PNG exists for two orders."""
    pack = _swap(_load(W2), "s02d_grid_rows", "grid_all", "for it in (col['items'] or [])", "for it in (col['items'] or [])[:1]")
    if not guard:
        _swap(pack, "s03d_ticket_text", "evidence_ok", "len(col['dels']) == col['n_orders'] and ", "")
        _swap(pack, "s03d_ticket_text", "evidence_ok", " and len(col['missing_images']) == 0", "")
    return pack


def test_a_missing_image_is_a_visible_stop_never_a_silent_no_handoff():
    text = f"{OA} {OB} {KM}"
    run = _run("Check KM", text, _one_image_pack())
    row = _row(run, "s03d_ticket_text")
    assert row["conclusion_ready"] == 0 and row["handoff_ready"] == 0
    assert first_sentence(row["stop_reason"]).startswith("Chưa kiểm được đủ ảnh bằng chứng: đơn …") and "chưa có ảnh" in row["stop_reason"]
    assert _row(_run("Check KM", text, _one_image_pack(guard=False)), "s03d_ticket_text")["conclusion_ready"] == 1  # red without the count / name guard


def test_two_orders_get_two_pngs_named_by_order_and_the_handoff_lists_the_second():
    run = _run("Check KM", f"{OA} {OB} {KM}")
    names = [d["filename"] for d in run["outputs"]["s03c_evidence_orders"]["report"]["deliverables"]]
    assert len(names) == 2 and all(re.fullmatch(r"vac-promotion-58\d{21}-check-run_[0-9a-f]{16}\.png", n) for n in names), names
    hand = run["outputs"]["s03e_handoff"]["inputs"]
    assert hand["evidence_filename"] == names[0] and [f["filename"] for f in hand["evidence_files"]] == names[1:]
    assert "s03c_evidence" not in run["outputs"] or not run["outputs"]["s03c_evidence"].get("report")


@pytest.mark.parametrize("step", ["s03c_evidence", "s03c_evidence_orders"])
def test_both_evidence_steps_read_the_lane_so_a_stop_never_renders_an_image(step):
    assert "s03b_ticket_lane.rows_derived.0.lane == 'w1_02'" in _steps()[step]["guard"]


def test_every_new_reference_to_a_skippable_step_is_optional():
    """A skipped step is read with ``?`` (a run stops with a reason, never an UnresolvedReference)."""
    text = json.dumps(_wf(_load(W2))["definition"]["steps"], ensure_ascii=False)
    for skippable in ("s01a_get_vaccine_order_check", "s02a_get_vaccine_promotion", "s03c_evidence", "s03c_evidence_orders"):
        for m in re.finditer(r"\$\{" + skippable + r"\.[^}]*\}", text):
            assert m.group(0).endswith("?}"), m.group(0)


def test_every_multi_order_case_hands_off_only_through_the_lane_it_declares():
    """The several-order twin of test_ams_2087's «lane of each verdict» loop (the PNG keys differ: s03c_evidence_orders)."""
    seen = set()
    for cid, c in _cases().items():
        if not cid.startswith("vac_multi_"):
            continue
        d = c["expect"]["decisions"]
        lane = d.get("outputs.s03b_ticket_lane.rows_derived.0.lane")
        a = d.get("outputs.s03e_handoff.target_workflow")
        if lane in ("w1_02", "ask"):
            assert a == "wf_ams_w1_02" or a is None, cid   # #3351: every conclusion and every ask goes through W1-02, no W1-04 lane
        elif lane == "stop":
            assert a == {"$present": False} and d["writes"] == 0, cid
        seen.add(lane)
    assert {"w1_02", "ask", "stop"} <= seen


def test_the_orders_evidence_step_is_the_single_step_plus_the_order_column():
    one, many = _steps()["s03c_evidence"], _steps()["s03c_evidence_orders"]
    assert {k: one["inputs"][k] for k in ("source_note", "header", "rows")} == {k: many["inputs"][k] for k in ("source_note", "header", "rows")}
    assert many["params"]["info"] == one["params"]["info"]
    assert many["params"]["column_map"] == [{"as": "Mã đơn", "from": "order_code"}] + one["params"]["column_map"]
    assert many["params"]["columns"] == ["Mã đơn"] + one["params"]["columns"]


def test_a_ticket_with_a_dropped_code_and_a_reply_verdict_stops_but_keeps_what_the_checked_orders_found():
    issue, order = _issue("VADS-93002", "Check KM", _wiki("", f"58002999991799999999999 {OB} 58002734191795775040436 58002999990000000000011 {KM}"))
    run = _engine_run(issue, order)
    row = _row(run, "s03d_ticket_text")
    assert _row(run, "s03b_ticket_lane")["lane"] == "stop"
    assert not run["outputs"].get("s03e_handoff", {}).get("handoff")
    assert len(first_sentence(row["stop_reason"])) <= MAX_REASON_CHARS
    assert "Đã kiểm đơn …999999 (không tìm thấy đơn), …222234 (chưa thấy trên đơn), …040436 (chưa thấy trên đơn)." in row["stop_reason"]
    # red when the findings are dropped from the reason
    pack = _swap(_load(W2), "s03d_ticket_text", "stop_reason", "len(col['checked']) > 0 else ''", "len(col['checked']) > 99 else ''")
    issue, order = _issue("VADS-93002", "Check KM", _wiki("", f"58002999991799999999999 {OB} 58002734191795775040436 58002999990000000000011 {KM}"))
    assert "Đã kiểm đơn" not in _row(_engine_run(issue, order, pack), "s03d_ticket_text")["stop_reason"]


def test_the_grid_of_an_order_lists_only_the_codes_asked_or_applied_on_that_order():
    run = _run("Check KM", f"{OA} 58002999990000000000015 {KM}")  # the second order also applies KM-1126-0104, the first does not
    grids = [[(g["code"]) for g in r["grid"]] for r in (lambda t: t["records"] if isinstance(t, dict) else t)(run["outputs"]["s02b_promo_facts"]["rows_derived"])]
    assert len(grids) == 2 and "KM-1126-0104" not in set(grids[0]) and "KM-1126-0104" in set(grids[1]) and KM in set(grids[0])
    pack = _swap(_load(W2), "s02b_promo_facts", "blocks", " if col['asked_f'][i] == 1 or col['on_f'][i] == 1]", "]")
    run2 = _run("Check KM", f"{OA} 58002999990000000000015 {KM}", pack)
    g2 = [[g["code"] for g in r["grid"]] for r in (lambda t: t["records"] if isinstance(t, dict) else t)(run2["outputs"]["s02b_promo_facts"]["rows_derived"])]
    assert "KM-1126-0104" in set(g2[0])  # reverted: the foreign code is listed again
