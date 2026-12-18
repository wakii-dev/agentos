"""#2724 SR-01.1 2.5.0 — AMS feedback on VADS-35362 (happy case) and VADS-35364 (Title/Description disagree), 2026-12-10.
SYNTHETIC paraphrases of the two tickets (invented codes and names; the ticket form is the AMS one: Shop | Mô tả | Người báo).

1. Routing: «Gỡ mã TCQG (tiêm chủng quốc gia) … trên profile» WITHOUT an image tied SR-01.1 / SR-18.1 (3 / 3) and W1-01 only asked the
   requester. SR-18.1 requires the user's image, SR-01.1 does not (the workflow builds the RSA image itself): a keyword row may now count only
   for a ticket without / with an image (``ams_use_case_route`` 1.4.0, column ``image``), and SR-01.1 has one such row.
2. Bước 2.1: a ticket that names BOTH the LC code and the TCQG code needs no name (VADS-35362 has none); the person must then hold both.
3. Title and Description naming different customers ⇒ ``title_desc_mismatch``, asked with the AMS comment, before any search.
4. W1-02 writes the tracking label (Oshin) on every handed-off conclusion. Start Date is no longer a hand-off value (#2724 passed
   ``start_on_conclusion``; #3343, B 2026-12-18: W1-02 writes it after its own transition, none when the ticket is not moved).

Red when reverted: without the image row the no-image ticket ties again; without ``both_codes`` the happy case is need_info; without the
Title/Description check VADS-35364 is need_info («đúng MỘT mã»); without the stop list a request phrase is read as a name.
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2724_sr011_pack import (
    LP, MONITOR, NAME, TQ, _check, _derive, _person, _table, _w1, _w1_table, _wf,
)
from services.tests.test_s1_w1_pack import effective_step

LP_B, TQ_B = "LP900000000000000012", "790000000000012"
IMG = [{"id": "1", "filename": "chung_tu_1.jpg", "mime_type": "image/jpeg"}]


def _summary(lp: str = LP) -> str:
    return f"[AI TEST] Gỡ mã TCQG (tiêm chủng quốc gia) KH {lp}"


def _desc(lp: str = LP, tq: str = TQ, extra: str = "") -> str:
    return (f"||*Shop*|58064|\n||*Mô tả*|58064 \n     Mã LC: {lp}\n     Mã TCQG: {tq}\n{extra}Nhờ Gỡ mã TCQG trên profile giúp em ạ|\n"
            "||*Người báo*|tester01|")


def _facts(summary: str, description: str, *, typed_code: str = "") -> dict:
    gate = _check(description, summary=summary, provided={"customer_code": typed_code, "full_name": ""})
    assert gate["complete"] == 1, gate["missing_list"]  # W1-01 lets these tickets through (the decision is SR-01.1's)
    row = {"cc_typed": typed_code, "conclusions": _table()["rows"], "description": description, "fn_typed": "", "key": gate["key"],
           "monitor_email_raw": MONITOR, "project": "VADS", "rules": gate["rules"], "summary": summary, "ticket_error": ""}
    return _derive("s00b_ticket_facts", row)


# ── 1. routing (W1-01 s07a, the real skill on the real keyword table) ─────────────────────────────────────


def _route(text: str, attachments) -> tuple[str, dict]:
    wf = _wf(_w1(), "wf_ams_w1_01")["definition"]
    step = effective_step(next(s for s in wf["steps"] if s["id"] == "s07a_project_key"))
    row = {"key": "VADS-1", "text": text, "use_case_code": "", "target_user": "", "comments": None, "attachments": attachments,
           "kw_rules": _w1_table("ams_use_case_keywords")["rows"]}
    r = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine()))).iloc[0]
    return r["use_case"] or "", dict(r["kw_scores"] or [])


def test_the_route_skill_and_the_keyword_table_carry_the_image_column():
    step = next(s for s in _wf(_w1(), "wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07a_project_key")
    assert step["skill_ref"] == {"skill_id": "ams_use_case_route", "version": "1.5.0"}
    table = _w1_table("ams_use_case_keywords")
    assert table["version"] == "1.52.0" and {"name": "image", "type": "string"} in table["columns"]
    rows = [r for r in table["rows"] if r.get("image")]
    assert rows == [{"use_case": "SR-01.1", "all_of": ["(?i)gỡ\\ mã\\ (?:\\S+\\ ){0,3}trên\\ profile"], "none_of": [], "weight": 0.5,
                     "project": "VADS", "image": "none"}]


def test_a_ticket_without_an_image_goes_to_sr011_and_one_with_an_image_stays_as_before():
    text = _summary() + " " + _desc()
    assert _route(text, []) == ("SR-01.1", {"SR-01.1": 3.5, "SR-16.1": 0.25, "SR-18.1": 3.0})  # VADS-35362: was a 3 / 3 tie
    assert _route(text, None)[0] == "SR-01.1"  # no attachment list at all = no image
    assert _route(text, IMG) == ("", {"SR-01.1": 3.0, "SR-16.1": 0.25, "SR-18.1": 3.0})  # with the user's image: unchanged (1.43.0)


@pytest.mark.parametrize("text", [
    "[58075] Gỡ mã TCQG trên profile KH ||*Mô tả*|Mã LCV: LP581840000000000001 - Mã TCQG: 605010120140001|",  # SR-18.1 sheet phrase
    "[58264] Gỡ mã TCQG ra khỏi profile (KH) ||*Mô tả*|LP581840000000000001 - 605010120140001 nhờ gỡ mã ra khỏi profile|",
])
def test_the_sr181_tickets_stay_sr181_with_or_without_an_image(text):
    assert _route(text, IMG)[0] == "SR-18.1" and _route(text, [])[0] == "SR-18.1"


def test_an_unknown_image_value_fails_loud():
    wf = _wf(_w1(), "wf_ams_w1_01")["definition"]
    step = effective_step(next(s for s in wf["steps"] if s["id"] == "s07a_project_key"))
    bad = [{"use_case": "UC-A", "all_of": ["(?i)gỡ"], "none_of": [], "weight": 1, "project": "", "image": "yes"}]
    row = {"key": "VADS-1", "text": "gỡ", "use_case_code": "", "target_user": "", "comments": None, "attachments": [], "kw_rules": bad}
    with pytest.raises(Exception):
        asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))


# ── 2. Bước 2.1: both codes and no name ───────────────────────────────────────────────────────────────────


def test_the_happy_case_without_a_name_but_with_both_codes_is_searched():
    got = _facts(_summary(), _desc())  # VADS-35362
    assert (got["code_kind"], got["code"], got["tq_ticket"], got["ticket_name"]) == ("lp", LP, TQ, "")
    assert (got["both_codes"], got["name_free"], got["title_desc_mismatch"], got["pre_stop"], got["ready"]) == (1, 1, 0, "", 1)
    typed = _facts(_summary(), _desc(), typed_code=LP.lower())  # W1-01 hands the LC code over: the ticket TCQG is still read
    assert (typed["code"], typed["tq_ticket"], typed["name_free"], typed["ready"]) == (LP, TQ, 1, 1)


def test_a_tcqg_code_alone_still_needs_the_name_and_sr011_asks_for_it():
    desc = "||*Shop*|58064|\n||*Mô tả*|Mã TCQG: 790000000000011 nhờ gỡ mã|\n||*Người báo*|tester01|"
    got = _facts("[58064] Gỡ mã TCQG", desc)
    assert (got["both_codes"], got["pre_stop"], got["missing_text"]) == (0, "need_info", "họ tên khách hàng")


def test_a_request_phrase_before_the_lc_code_is_not_a_name():
    desc = f"||*Mô tả*|\nGỡ mã TCQG KH {LP}\nMã TCQG: {TQ}|"
    got = _facts("Gỡ mã TCQG", desc)
    assert got["fn_name"].startswith("go ma tcqg") and got["ticket_name"] == ""  # «go ma tcqg kh» is the request, not the customer
    assert _facts("Kiểm tra KH", f"||*Mô tả*|58064 \\\\ {NAME} - {LP} - {TQ} \\\\ nhờ|")["ticket_name"] == "nguyen van thu"


def _s01b(items, *, ticket_name="", tq=TQ) -> dict:
    return _derive("s01b_compare", {"code": LP, "code_kind": "lp", "count": 1, "failed": 0, "issue_key": "VADS-1", "pre_stop": "",
                                    "rsa_items": items, "status": "succeeded", "ticket_name": ticket_name, "tq_ticket": tq, "total_raw": 1})


def test_without_a_name_the_person_must_hold_both_codes():
    assert _s01b([_person()])["verdict"] == "matched"
    assert len(_s01b([_person()])["evidence_job"]) == 1  # AMS 4.3: the image of the match
    assert _s01b([_person()], tq="790000000000099")["verdict"] == "mismatch"  # the LC code is found, its TCQG is another one
    assert _s01b([_person(tcqg=None)])["verdict"] == "mismatch"  # no TCQG on the system: nothing to confirm without a name
    assert _s01b([_person()], ticket_name="nguyen van thu", tq="790000000000099")["verdict"] == "matched"  # with a name: as before


# ── 3. Title / Description ────────────────────────────────────────────────────────────────────────────────


def test_title_and_description_naming_different_customers_stop_before_any_search():
    got = _facts(_summary(LP), _desc(LP_B, TQ_B))  # VADS-35364
    assert (got["title_desc_mismatch"], got["pre_stop"], got["ready"], got["lookup"]) == (1, "title_desc_mismatch", 0, [])
    typed = _facts(_summary(LP), _desc(LP_B, TQ_B), typed_code=LP_B)  # a code W1-01 picked does not hide the disagreement
    assert typed["pre_stop"] == "title_desc_mismatch"


@pytest.mark.parametrize("summary, description", [
    (_summary(LP), _desc(LP, TQ)),  # the same LC code on both sides
    ("[58064] Gỡ mã TCQG 790000000000099 ra khỏi profile", _desc(LP, TQ, "gỡ mã TCQG 790000000000099 ra khỏi profile\n")),  # the code to remove
    ("[58064] Gỡ mã TCQG", _desc(LP, TQ)),  # nothing to compare in the Title
])
def test_a_title_that_agrees_with_the_description_is_no_mismatch(summary, description):
    assert _facts(summary, description)["title_desc_mismatch"] == 0


def test_two_different_names_are_a_mismatch():
    summary = f"Kiểm tra KH \\\\ {NAME} - {LP}"
    desc = f"||*Mô tả*|58064 \\\\ Trần Thị Mẫu - {LP} - {TQ} \\\\ nhờ|"
    assert _facts(summary, desc)["pre_stop"] == "title_desc_mismatch"


def test_a_match_without_a_name_says_both_codes_matched_and_goes_to_the_team():
    """2.5.1 (E2E VADS-35386): the ticket has no name, so the reply must not say «mã và họ tên»."""
    row = next(r for r in _table()["rows"] if r["conclusion"] == "matched")
    base = {"epic_row": row["epic"], "evidence_filename": "x.png", "evidence_ref": "minio://g/x.png", "need_text": "",
            "assignee_row": row["assignee"], "pl_row": row["pl"], "reply_cause_row": row["requester_reply_cause"],
            "reply_result_row": row["requester_reply_result"], "reporter_name": "tester01", "tcqg_rel": "same",
            "team_row": row["team"], "ticket_unread": 0, "verdict": "matched"}
    no_name = _derive("s02d_ticket_text", {**base, "name_free": 1})
    assert no_name["reply_result"] == "mã LC Vaccine và mã TCQG trên ticket khớp với dữ liệu trên hệ thống."
    assert "họ tên" not in no_name["reply_text"] and "họ tên" not in no_name["ticket_note"]
    assert no_name["reply_only"] is False and no_name["team_comment"].startswith("Nhờ {assignee} hỗ trợ yêu cầu này giúp AMS ạ.")
    named = _derive("s02d_ticket_text", {**base, "name_free": 0})
    assert named["reply_result"] == row["requester_reply_result"]  # with a name: as before


# ── 4. what W1-02 receives ────────────────────────────────────────────────────────────────────────────────


def test_every_handed_off_conclusion_has_a_row_and_start_date_is_left_to_w1_02():
    rows = {r["conclusion"]: r for r in _table()["rows"]}
    t = rows["title_desc_mismatch"]
    assert (t["pl"], t["team"], t["epic"], t["assignee"]) == ("", "", "", "")
    step = next(s for s in _wf()["definition"]["steps"] if s["id"] == "s02d_ticket_text")
    # #3343 (B 2026-12-18): no per-use-case Start Date value — W1-02 writes it after ITS transition; an ask-back
    # conclusion that does not move the ticket writes none (#2724 had «'today' on every handed-off conclusion»)
    assert "start_on_conclusion" not in {d["as"] for d in step["params"]["derivations"]}
    handoff = next(s for s in _wf()["definition"]["steps"] if s["id"] == "s02e_handoff")
    assert not {"monitor_only", "fields_only", "labels", "start_on_conclusion"} & set(handoff["params"]["handoff_inputs"])  # W1-02 adds Oshin on this card
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    assert "start_on_conclusion" not in {i["name"] for i in w1_02["definition"]["inputs"]}
    assert any(s["id"] == "s07kf_start_date" for s in w1_02["definition"]["steps"])  # the lane these conclusions take
    assert json.dumps(_w1_table("ams_ticket_tracking_labels")["rows"]) == '[{"label": "Oshin"}]'
