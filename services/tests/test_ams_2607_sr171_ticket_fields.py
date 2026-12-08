"""#2607 (spec ams-sr-17-1-go-live R-6, OQ-3) — SR-17.1 asks for a missing shop code / new region and reads them from the ticket.

Same class as SR-23.2 (#2524, #2538) and INC-21.1: the use case had two REQUIRED inputs and no
``ams_required_fields`` row, so a ticket that lacked them was handed over with empty inputs and ended in
``shop_not_found`` / ``region_not_found`` (wrong cause, nobody asked). Data only:

* W1 ``ams_required_fields`` 1.4.1 / 1.4.2 (review MR !940): two SR-17.1 rows (``shop_code`` = the INC-21.1 shop pattern, ``new_region``
  = a labelled region name), read on summary + description + comments;
* ``wf_ams_sr_17_1`` 1.5.0 / 1.5.1: ``shop_code`` / ``new_region`` are optional; ``s00r_required`` (the shared
  ``ams_ticket_required_check``) + ``s00b_lookup`` take the typed value, else the value read from the ticket text;
  anything missing ⇒ verdict ``missing_info`` and no DSMS read.

Offline (no DB). Red when reverted: each test.
"""
from __future__ import annotations

import asyncio
import json
import re

import pandas as pd

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests._ams_required_check import required_check
from services.tests.test_ams_2333_required_data import TABLE, W1, _load, _run, lib  # noqa: F401 (lib: W1 skill fixture)
from services.tests.test_dsms_aegis_w6_guards import _workflow

WF = "wf_ams_sr_17_1"
MON = "giamsatmau@example.com"


def _rows() -> list[dict]:
    return next(t for t in _load(W1)["tables"] if t["name"] == TABLE)["rows"]


def _row(field: str) -> dict:
    return next(r for r in _rows() if r["use_case"] == "SR-17.1" and r["field"] == field)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(WF)["definition"]["steps"]}


def _gate(summary: str, description: str, comments: list | None = None) -> dict:
    """The use case's own gate ``s00r_required`` (the W1-01 skill) on one ticket."""
    return required_check([dict(summary=summary, description=description, comments=comments or [],
                                required=_rows(), provided={}, attachments=[], agent_comment_times=[],
                                use_case="SR-17.1")])[0]


def _lookup(summary: str, description: str, comments: list | None = None, *, shop: str = "", region: str = "",
            monitor: str = MON) -> dict:
    """``s00b_lookup`` as the workflow runs it: typed inputs, the gate's text / rules, the ticket's Monitor."""
    gate = _gate(summary, description, comments)
    row = {"shop_typed": shop, "region_typed": region, "key": gate["key"], "req_rules": gate["rules"],
           "monitor_email": monitor}
    out = asyncio.run(derive_column.execute(_steps()["s00b_lookup"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_the_sr171_rows_read_the_shop_like_inc211_and_a_labelled_region():
    shop, region = _row("shop_code"), _row("new_region")
    inc211 = next(r for r in _rows() if r["use_case"] == "INC-21.1" and r["field"] == "shop")
    assert shop["pattern"] == inc211["pattern"]  # one pattern for one field
    assert shop["source"] == region["source"] == "text"
    assert len(region["pattern"]) <= 200  # regex_match limit
    rx = re.compile(region["pattern"])
    for text, want in (("khu vuc moi: mien nam", "mien nam"), ("khu vuc: hcm 1.", "hcm 1"),
                       ("vung mien - mien mock a", "mien mock a"), ("shop 89901 sang khu vuc: dong nam bo", "dong nam bo"),
                       ("chuyen sang khu vuc mien trung", "mien trung")):
        m = rx.search(text)
        assert m and m.group(1).strip() == want, (text, m and m.groups())
    for vague in ("thay doi khu vuc shop 89901", "doi sang khu vuc moi", "chuyen sang khu vuc khac",
                  "khu vuc nao cung duoc", "khu vuc moi:", "khu vuc: ."):
        assert not rx.search(vague), vague  # a title / vague wording is not a region name


def test_an_empty_label_or_a_vague_mention_is_not_read_as_a_region_name():
    """Review: ``Khu vực mới:`` left blank above ``Mã shop: …`` read «ma shop: 89901» as the region (the value
    lead-in crossed the line break), and «hỏi về khu vực của shop …» / «Đổi khu vực: shop …» read the shop phrase."""
    for desc in ("Khu vực mới:\nMã shop: 89901", "Mã shop: 89901\nKhu vực mới:", "Chuyển sang khu vực\nMã shop: 89901"):
        got = _lookup("Đổi khu vực", desc)
        assert (got["region"], got["missing_text"]) == ("", "khu vực mới"), desc
    for summary in ("Hỏi về khu vực của shop 89901", "Đổi khu vực: shop 89901"):
        got = _lookup(summary, "Mã shop: 89901")
        assert (got["region"], got["missing_text"]) == ("", "khu vực mới"), summary
    got = _lookup("Mã shop: 89901", "Khu vực mới:\nMiền Mock A")  # a value on the next line still counts
    assert got["region"] == "mien mock a"



def test_review_2_a_bulleted_template_or_a_shop_phrase_is_not_read_as_a_region_name():
    """Review 2 (MR !940): the label's separator crossed the line break (``khu vuc moi\\n- ma shop: 89901``),
    a leading «ma shop» was taken as the name, «về khu vực …» / plain «vùng» took any following words, and
    a number was taken as a region name. Every case below wrongly read a region before the fix (wrong
    direction: nobody is asked). Folded text, as the gate's ``key``."""
    rx = re.compile(_row("new_region")["pattern"])
    for text in ("khu vuc moi\n- ma shop: 89901", "chuyen sang khu vuc\n- ma shop: 89901",
                 "khu vuc moi\t\n- ma shop: 89901", "khu vuc moi: ma shop 89901",
                 "shop bi sai ve khu vuc hien tai", "hoi ve khu vuc nay", "kiem tra ve khu vuc dang bi sai",
                 "sang khu vuc hien tai", "thanh vung mien", "vung mien: 89901", "doi khu vuc - 89901",
                 "ve khu vuc mien nam", "vung: mien nam"):
        assert not rx.search(text), (text, rx.search(text) and rx.search(text).groups())
    for text, want in (("- khu vuc moi: mien mock a", "mien mock a"), ("chuyen thanh khu vuc mien bac", "mien bac"),
                       ("khu vuc moi:\tmien nam", "mien nam"), ("vung mien moi = dong nam bo", "dong nam bo")):
        m = rx.search(text)
        assert m and m.group(1).strip() == want, (text, m and m.groups())


def test_review_2_the_bulleted_ticket_is_asked_again_end_to_end():
    """Same template through the real gate + s00b_lookup: the region stays empty and is reported missing."""
    got = _lookup("Đổi khu vực shop", "- Khu vực mới\n- Mã shop: 89901")  # no separator, next bullet
    assert (got["shop"], got["region"], got["missing_text"], int(got["ready"])) == ("89901", "", "khu vực mới", 0)
    got = _lookup("Đổi khu vực shop", "- Khu vực mới: Đông Nam Bộ\n- Mã shop: 89901")
    assert (got["shop"], got["region"], got["missing_text"]) == ("89901", "dong nam bo", "")

def test_the_questions_do_not_answer_themselves():
    """W1-01 reads its own comments: the ``ask`` / ``label`` of each SR-17.1 row must match none of the two patterns."""
    from services.runtime.text_utils import strip_accents_vi
    rows = [_row("shop_code"), _row("new_region")]
    for r in rows:
        for text in (r["ask"], r["label"]):
            for p in rows:
                assert not re.search(p["pattern"], strip_accents_vi(text).lower()), (r["field"], p["field"], text)


def test_w1_01_asks_for_what_the_ticket_lacks_and_counts_a_comment_answer(lib):
    both = _run(lib, "SR-17.1", text="Nhờ AMS hỗ trợ giúp em.", comments=[])["s03r_required"]["rows_derived"][0]
    assert int(both["complete"]) == 0 and sorted(both["missing_list"]) == ["Khu vực mới", "Mã shop"]
    got = _run(lib, "SR-17.1", text="Nhờ AMS hỗ trợ giúp em.",
               comments=[{"author": "nv.mau02", "body": "Mã shop: 89901\nKhu vực mới: Miền Mock A"}])
    assert int(got["s03r_required"]["rows_derived"][0]["complete"]) == 1


def test_the_two_inputs_are_optional_so_a_missing_one_is_not_a_run_error():
    inputs = {i["name"]: i for i in _workflow(WF)["definition"]["inputs"]}
    assert inputs["shop_code"]["required"] is False and inputs["new_region"]["required"] is False
    assert inputs["issue_key"]["required"] is True


def test_the_gate_is_the_shared_skill_on_the_same_table():
    steps = _steps()
    assert steps["s00r_required"]["skill_ref"] == {"skill_id": "ams_ticket_required_check", "version": "1.2.0"}
    row = steps["s00r_required"]["inputs"]["rows"][0]
    assert row["use_case"] == "SR-17.1" and row["required"] == "${table.ams_required_fields}"
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"  # comments are read (the #2538 lesson)
    assert steps["s00b_lookup"]["depends_on"] == ["s00a_jira_get_issue", "s00r_required"]


def test_a_typed_value_wins_over_the_ticket_text():
    got = _lookup("Đổi khu vực shop 12345", "Khu vực mới: Miền Nam", shop="89901", region="Miền Mock A")
    assert (got["shop"], got["region"], got["missing_text"], int(got["ready"])) == ("89901", "Miền Mock A", "", 1)
    assert got["shop_lookup"] == [{"code": "89901", "monitor_email": MON}]


def test_the_values_are_read_from_the_description_or_a_comment_when_none_is_typed():
    got = _lookup("Thay đổi khu vực", "Mã shop: 89901", [{"author": "nv.mau02", "body": "Khu vực mới: Miền Mock A"}])
    assert (got["shop"], got["region"], int(got["ready"])) == ("89901", "mien mock a", 1)
    assert got["shop_lookup"] == [{"code": "89901", "monitor_email": MON}]


def test_a_missing_value_reads_nothing_and_names_what_is_missing():
    both = _lookup("Hỗ trợ", "Nhờ AMS giúp em")
    assert (both["missing_text"], int(both["ready"]), both["shop_lookup"]) == ("mã shop, khu vực mới", 0, [])
    region_only = _lookup("Đổi khu vực shop 89901", "Đổi sang khu vực mới giúp em")
    assert (region_only["shop"], region_only["region"], region_only["missing_text"]) == ("89901", "", "khu vực mới")
    assert region_only["shop_lookup"] == []


def test_no_monitor_still_reads_nothing_even_when_nothing_is_missing():
    got = _lookup("Đổi khu vực", "Mã shop: 89901\nKhu vực mới: Miền Mock A", monitor="")
    assert (got["missing_text"], int(got["has_monitor"]), int(got["ready"]), got["shop_lookup"]) == ("", 0, 0, [])


def test_the_conclusion_for_a_missing_value_is_missing_info_without_naming_an_actor():
    derived = {d["as"]: d["expr"] for d in _steps()["s01d_region_check"]["params"]["derivations"]}
    assert derived["verdict"].startswith("'missing_info' if missing_final != '' else ")
    assert "'Anh/chị bổ sung giúp em ' + missing_final" in derived["reply"]  # #2812: a plain request
    assert "AMS" not in derived["reply"]  # AD-11: the reply states facts only
    assert json.dumps(_steps()["s01a_find_dsms_shop"]["for_each"]["over"]) == '"${s00b_lookup.rows_derived.0.shop_lookup}"'


def test_versions():
    wf = _workflow(WF)
    assert wf["version"] == "1.8.0"  # 1.8.0: #2812 comment copy  # 1.5.1: handoff_carried (AD-15); 1.6.x: Area check (#2641)
    table = next(t for t in _load(W1)["tables"] if t["name"] == TABLE)
    assert "#2607" in table["description"]  # the W1 table version moves with every W1 MR
    assert next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.107.0"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
