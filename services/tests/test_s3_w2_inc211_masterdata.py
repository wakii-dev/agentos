"""INC-21.1 (#2120): AMS sheet step 4.5 — the pair (ngành, loại hàng) looked up in the pack table
``ams_boom_masterdata`` inside ``s03d``; split from ``test_s3_w2_inc211.py`` (test size budget).
Helpers and fixtures come from that module (one source); no test function is imported."""
from __future__ import annotations

import copy
import json

from services.tests.test_s3_w2_inc211 import (  # noqa: F401 — shared helpers, one source
    ALL3, FLAGS, MASTERDATA, USED, _decide, _derive, _pack, _step, _wf,
)

# ── #2120: AMS sheet step 4.5 — the pair (ngành, loại) in MasterdataBomGia ───────────────────


def _sku(*, md=None, pair=("04", "404"), named=None, present=ALL3, price=4290000, promo="KM-1",
         in_boom=True, stock=1, **extra) -> dict:
    """One SKU as s03c hands it to s03d: its pair (be-rsa product-redis, flat), boom item, stock row, the groups the ticket
    named (``None`` ⇒ none) and the masterdata table (default :data:`MASTERDATA`)."""
    row = copy.deepcopy(USED)
    row["md_table"] = copy.deepcopy(MASTERDATA if md is None else md)
    row["md_loaded"] = 1 if row["md_table"] else 0  # s03b: 1 if the bound table has a row
    row["pim"].update(industryCode=pair[0], productTypeCode=pair[1])  # the flat getProductBySku answer
    row["groups_named"] = 0 if named is None else 1
    row["groups_wanted"] = list(ALL3) if named is None else list(named)
    row["stock"]["inventories"][0]["onHand"] = stock
    row["boom"] = {"totalCount": 1 if in_boom else 0, "items": [{
        "price": price, **({"hotSalePromotionCode": promo} if promo else {}),
        "templates": [{"groupCode": g} for g in present]}] if in_boom else []}
    row.update(extra)
    return row


def _conclude(**kw) -> tuple[str, dict]:
    facts = _derive(_step("s03d_sku_facts")["params"], _sku(**kw))
    return _decide(_step("s05a_detect")["params"]["rules"], [{f: facts[f] for f in FLAGS}])[0], facts


def _reply(facts: dict, check_id: str) -> str:
    return _derive(_step("s05d_sku_lines")["params"], {**facts, "check_id": check_id,
                                                        "reason": "r"})["reply"]


def test_a_pair_without_a_definition_is_8d_never_data():
    """T-8 G3 (FADS-47894 / 46385): stock, not on the boom data, and the pair has NO definition ⇒
    sheet 4.5 → Bước 8 (ngành hàng logs CR), not Data. Red on 1.3.2 (gave not_in_boom_data)."""
    for named in (None, ["BoomGia"]):
        got, facts = _conclude(pair=("04", "999"), named=named, in_boom=False)
        assert got == "no_masterdata", (named, facts["md_text"])
    assert (facts["md_found"], facts["md_text"]) == (0, "chưa có định nghĩa")
    reply = _reply(facts, "no_masterdata")
    assert "BoomGia" in reply and "chưa có mẫu BoomGia" in reply and "log CR" in reply
    assert "không có SKU" not in reply  # not the Data text
    # a pair the table has but with the wanted group not defined: also 8d (group-level)
    got, facts = _conclude(pair=("04", "513"), named=["BoomCauHinh"], present=["BoomGia"])
    assert (got, facts["undefined_text"]) == ("no_masterdata", "BoomCauHinh")


def test_a_defined_pair_not_on_the_boom_data_goes_to_data_with_the_group_it_defines():
    got, facts = _conclude(in_boom=False)  # none named: the three groups the pair defines
    assert (got, facts["defined_unexplained_text"]) == ("not_in_boom_data", ", ".join(ALL3))
    # the old zero-match hole: one named group the pair defines, nothing on the boom data
    got, facts = _conclude(in_boom=False, named=["BoomGia"])
    assert got == "not_in_boom_data" and facts["price_def"] == 0
    assert "đã định nghĩa mẫu BoomGia" in _reply(facts, "not_in_boom_data")
    # on the boom data but a DEFINED group missing and unexplained ⇒ Data too (own wording)
    got, facts = _conclude(present=["BoomGia", "BoomGia_Hotsale"])
    assert (got, facts["defined_unexplained_text"]) == ("not_in_boom_data", "BoomCauHinh")
    reply = _reply(facts, "not_in_boom_data")
    assert "có trên dữ liệu boom" in reply and "thiếu mẫu BoomCauHinh" in reply
    assert "Ngoài ra" not in reply


def test_a_defined_group_and_an_undefined_one_missing_goes_to_data_and_names_both():
    got, facts = _conclude(pair=("04", "513"), named=["BoomGia", "BoomCauHinh"], present=[],
                           in_boom=False)
    assert (got, facts["defined_unexplained_text"], facts["undefined_text"]) == (
        "not_in_boom_data", "BoomGia", "BoomCauHinh")
    reply = _reply(facts, "not_in_boom_data")
    assert "đã định nghĩa mẫu BoomGia" in reply and "chưa có mẫu BoomCauHinh" in reply


def test_price_zero_with_another_defined_group_missing_is_exactly_price_not_positive():
    """Review §3: the price rule and the Data rule used to match together (46 flag rows)."""
    got, facts = _conclude(price=0, present=["BoomGia_Hotsale"])
    assert got == "price_not_positive"  # ``_decide`` would give "a;b" for two matches
    assert (facts["price_def"], facts["defined_unexplained_text"]) == (1, "BoomCauHinh")
    assert "Ngoài ra còn thiếu mẫu BoomCauHinh" in _reply(facts, "price_not_positive")
    got, facts = _conclude(price=0, present=ALL3[1:2] + ALL3[2:], named=["BoomGia"])
    assert (got, facts["defined_unexplained_count"]) == ("price_not_positive", 0)
    # the price is no explanation for a group the pair does not define
    got, facts = _conclude(pair=("04", "999"), price=0, present=["BoomGia_Hotsale"])
    assert (got, facts["price_def"]) == ("no_masterdata", 0)


def test_hotsale_not_defined_and_no_promotion_is_exactly_8d():
    """Review §3: 8d and ``no_hotsale_promotion`` used to match together (144 flag rows)."""
    md = [{"industry_code": "4", "product_type_code": "404",
           "boom_groups": ["BoomGia", "BoomCauHinh"]}]
    got, facts = _conclude(md=md, named=["BoomGia_Hotsale"], present=["BoomGia", "BoomCauHinh"],
                           promo="")
    assert (got, facts["undefined_text"]) == ("no_masterdata", "BoomGia_Hotsale")
    # the pair defines Hotsale, no promotion applies ⇒ the by-design reply
    got, facts = _conclude(named=["BoomGia_Hotsale"], present=["BoomGia", "BoomCauHinh"], promo="")
    assert (got, facts["missing_hotsale"]) == ("no_hotsale_promotion", 1)
    # ... with a promotion the data is wrong ⇒ Data
    got, _ = _conclude(named=["BoomGia_Hotsale"], present=["BoomGia", "BoomCauHinh"])
    assert got == "not_in_boom_data"


def test_with_no_boom_type_named_the_sku_is_judged_on_the_groups_its_pair_defines():
    """Binding decision 3 (review P2 a/e): a pair defining only BoomGia whose boom data shows
    BoomGia is fine; naming BoomCauHinh turns it into 8d."""
    got, facts = _conclude(pair=("04", "513"), present=["BoomGia"])
    assert (got, facts["groups_checked"], facts["groups_missing"]) == (
        "boom_shown", ["BoomGia"], [])
    got, facts = _conclude(pair=("04", "513"), present=["BoomGia"], named=["BoomCauHinh"])
    assert (got, facts["groups_missing"]) == ("no_masterdata", ["BoomCauHinh"])
    # a pair with no definition at all and nothing named: all three are asked, as before
    _got, facts = _conclude(pair=("04", "999"), present=["BoomGia"])
    assert facts["groups_checked"] == list(ALL3) and facts["md_found"] == 0


def test_the_pair_key_is_the_integer_string_and_a_non_number_is_never_zero():
    """PIM answers "05" / "02"; the table keys are "5" / "2". "A12" and "" stay what they are
    (``int(num(x))`` would turn both into "0" and could join a pair "0")."""
    got, facts = _conclude(pair=("05", "124"), present=ALL3)
    assert (facts["md_industry"], facts["md_type"], facts["md_found"]) == ("5", "124", 1)
    assert facts["md_text"] == "ngành 5 / loại 124: " + ", ".join(ALL3) and got == "boom_shown"
    zero = [{"industry_code": "0", "product_type_code": "0", "boom_groups": list(ALL3)}]
    for industry, type_ in (("A12", ""), ("", "")):
        _got, facts = _conclude(md=zero, pair=(industry, type_), present=[])
        assert (facts["md_industry"], facts["md_type"], facts["md_found"]) == (industry, type_, 0)
    two = [*MASTERDATA, {"industry_code": "5", "product_type_code": "124", "boom_groups": ["BoomGia"]}]
    assert _derive(_step("s03d_sku_facts")["params"], _sku(md=two, pair=("5", "124")))[
        "md_groups"] == list(ALL3)  # a duplicated pair row is a union, never a second SKU row


def test_a_table_row_typed_with_a_leading_zero_or_a_space_joins_the_pim_pair():
    """Code review P2-1: the table is edited in «Bảng tra cứu» by a person; AMS writes the code as
    PIM / their sheet shows it ("05"), maybe with a stray blank. Only the PIM side used to be
    normalised ⇒ the row never matched ⇒ 8d "chưa có định nghĩa" for a pair AMS had just defined."""
    for industry, type_ in (("05", " 124"), (" 5", "124 "), ("005", "0124"), ("5", "124")):
        row = {"industry_code": industry, "product_type_code": type_, "boom_groups": list(ALL3)}
        for pim in (("05", "124"), ("5", "124"), (" 05 ", "124")):
            got, facts = _conclude(md=[row], pair=pim, present=ALL3)
            assert (facts["md_found"], facts["md_groups"], got) == (1, list(ALL3), "boom_shown"), (
                row, pim)
            assert (facts["md_industry"], facts["md_type"]) == ("5", "124")
    # a code that is no digit string is trimmed, then compared as it is (never "0")
    word = [{"industry_code": " A12 ", "product_type_code": "x", "boom_groups": list(ALL3)}]
    assert _conclude(md=word, pair=("A12", "x"))[1]["md_found"] == 1
    assert _conclude(md=word, pair=("0", "x"))[1]["md_found"] == 0
    # a blank table cell (a half-typed row) is never the key of a PIM pair without a type
    blank = [{"industry_code": "5", "product_type_code": "  ", "boom_groups": list(ALL3)}]
    assert _conclude(md=blank, pair=("05", ""), present=[])[1]["md_found"] == 0


def test_an_empty_masterdata_table_never_makes_8d():
    """Code review P2-3: all rows deleted in the portal ⇒ md_found 0 for every SKU ⇒ every stocked
    SKU 8d, silently. Now ``md_loaded`` = 0 and the SKU that would have been 8d is "not looked up",
    naming the table (loud for AMS, no wrong reply to the requester, no hand-over)."""
    empty = "Bảng tra cứu định nghĩa in boom (ams_boom_masterdata) đang rỗng"
    for named in (None, ["BoomGia"], list(ALL3)):
        for in_boom, present in ((False, ()), (True, ("BoomCauHinh",))):
            got, facts = _conclude(md=[], named=named, in_boom=in_boom, present=present)
            assert got == "lookup_failed", (named, in_boom, facts["groups_missing"])
            assert (facts["md_loaded"], facts["md_found"], facts["lookup_note"]) == (0, 0, empty)
            assert facts["md_text"] == "bảng tra cứu rỗng"
            lines = _derive(_step("s05d_sku_lines")["params"], {
                **facts, "check_id": "lookup_failed", "reason": "r", "sku": "99000106"})
            assert empty in lines["reply"] and empty in lines["detail"] and lines["reply_line"] == ""
    # what does not need the table is unchanged: no stock is 8c, a full boom is shown / print
    assert _conclude(md=[], stock=0, in_boom=False)[0] == "no_stock"
    assert _conclude(md=[], present=ALL3)[0] == "boom_shown"
    assert _conclude(md=[], present=ALL3, print_symptom=1)[0] == "print_config_suspect"
    # a lookup error keeps its own text; the table text is only for the SKU the error did not hit
    got, facts = _conclude(lookup_error="RSA In Bom: 500")
    assert (got, facts["lookup_note"]) == ("lookup_failed", "RSA In Bom: 500")
    # a table with a row is "loaded" even if the pair is not in it: that is the real 8d
    assert _conclude(pair=("04", "999"), in_boom=False)[0] == "no_masterdata"
    # the empty-table rule is a rule of its own: the 8d rule needs the table, and each is needed
    rules = _step("s05a_detect")["params"]["rules"]
    nm = next(r for r in rules if r["id"] == "no_masterdata")
    assert {"column": "md_loaded", "op": "==", "value": 1} in nm["conditions"]
    assert sum(r["id"] == "lookup_failed" for r in rules) == 2


def test_md_loaded_is_derived_once_from_the_bound_table_and_the_all_failed_text_names_it():
    derivations = _step("s03b_sku_list")["params"]["derivations"]
    assert [d["expr"] for d in derivations if d["as"] == "md_loaded"] == [
        "1 if len(col['md_table'] or []) > 0 else 0"]
    assert not [d for d in _step("s03d_sku_facts")["params"]["derivations"] if d["as"] == "md_loaded"]
    assert "md_loaded" in _step("s03c_sku_rows")["params"]["carry"]
    row = {"codes": ["99000106"], "ready": 1, "shop": "99901", "skus_text": "99000106",
           "missing_text": "", "groups_wanted": list(ALL3), "groups_named": 0, "print_symptom": 0,
           "boom_items": [None], "boom_report": [{"status": "failed", "error": "500"}],
           "pim_items": [None], "pim_report": [{}], "stock_items": [None], "stock_report": [{}],
           "use_case": "INC-21.1", "project": "FADS", "ticket_created": None,
           "err_labels": next(t for t in _pack()["tables"]  # #2406: s03b binds the shared table
                              if t["name"] == "ams_tool_error_labels")["rows"]}
    params = _step("s03b_sku_list")["params"]
    loaded = _derive(params, {**row, "md_table": MASTERDATA})
    assert loaded["md_loaded"] == 1 and "ams_boom_masterdata" not in loaded["failed_text"]
    assert loaded["failed_text"] == "99000106 (RSA In Bom: 500)"
    empty = _derive(params, {**row, "md_table": []})
    assert empty["md_loaded"] == 0
    assert empty["failed_text"] == ("99000106 (RSA In Bom: 500) · Bảng tra cứu định nghĩa in boom "
                                    "(ams_boom_masterdata) đang rỗng")
    # s05h reads that text when every SKU is "not looked up"
    assert "${s03b_sku_list.rows_derived.0.failed_text}" in json.dumps(_step("s05h_handoff"))


def test_the_new_result_column_shows_the_definition_in_the_table_the_evidence_and_the_note():
    _got, facts = _conclude(pair=("04", "513"), present=["BoomGia"])
    assert facts["md_text"] == "ngành 4 / loại 513: BoomGia"
    undefined = _derive(_step("s03d_sku_facts")["params"], _sku(pair=("04", "999")))
    assert undefined["md_text"] == "chưa có định nghĩa"
    line = _derive(_step("s05d_sku_lines")["params"], {**facts, "check_id": "boom_shown",
                                                       "reason": "r", "sku": "99000115"})
    assert "định nghĩa in boom: ngành 4 / loại 513: BoomGia" in line["detail"]  # → result + image
    assert "note_line" not in line  # #2496: the note line is the team line (result + reason)
    evidence = _step("s05e_evidence")["params"]
    assert {"as": "Định nghĩa in boom", "from": "md_text"} in evidence["column_map"]
    assert "Định nghĩa in boom" in evidence["columns"]
    assert "md_text" in _step("s05g_result")["params"]["columns"]
    result = _wf()["definition"]["result_steps"][0]
    assert result["columns"] == _step("s05g_result")["params"]["columns"]
    assert result["labels"]["md_text"] == "Định nghĩa in boom"


def test_the_masterdata_is_bound_once_carried_and_looked_up_inside_the_facts_step():
    """Review P1-2: no new step; the table rides s03b → s03c → s03d and is dropped at the end."""
    bound = _step("s03b_sku_list")["inputs"]["rows"][0]
    assert bound["md_table"] == "${table.ams_boom_masterdata}"
    assert bound["groups_named"] == "${s00c_ticket_fields.rows_derived.0.groups_named}"
    assert {"md_table", "md_loaded", "groups_named"} <= set(_step("s03c_sku_rows")["params"]["carry"])
    derivations = _step("s03d_sku_facts")["params"]["derivations"]
    assert derivations[-1] == {"as": "md_table", "expr": "None"}
    assert not [d for d in derivations if "int(num(" in d["expr"]]
    assert "${table.ams_boom_masterdata}" not in json.dumps(_step("s03d_sku_facts"))


# ── the shipped table ────────────────────────────────────────────────────────────────────────


def test_the_shipped_masterdata_table_is_a_clean_reference_table():
    import re

    from services.runtime.workforce_seed.pack_tables import MAX_ROWS, table_problems

    pack = _pack()
    assert table_problems(pack) == []  # install + pack_lint refuse a table that fails this
    table = next(t for t in pack["tables"] if t["name"] == "ams_boom_masterdata")
    assert table["version"] == "1.0.0"
    assert [(c["name"], c["type"]) for c in table["columns"]] == [
        ("industry_code", "string"), ("product_type_code", "string"), ("boom_groups", "array")]
    rows = table["rows"]
    pairs = [(r["industry_code"], r["product_type_code"]) for r in rows]
    assert len(rows) == 197 <= MAX_ROWS
    assert len(set(pairs)) == len(pairs)  # nothing enforces a unique key: a duplicate would double a SKU
    assert all(re.fullmatch(r"[1-9][0-9]*", code) for pair in pairs for code in pair), (
        "codes are integer strings without a leading zero (the lookup key of s03d)")
    assert all(r["boom_groups"] and set(r["boom_groups"]) <= set(ALL3)
               and len(set(r["boom_groups"])) == len(r["boom_groups"]) for r in rows)
    assert not any("name" in c["name"] for c in table["columns"])  # "Vỏ Case" reads as a person


def test_every_pim_pair_of_the_golden_mocks_is_either_defined_or_deliberately_not():
    """The synthetic SKUs 99000101…109 sit on pairs the masterdata does not define (02/202,
    03/303, 04/404); 99000111…115 on real ones — so a case is Data or 8d by its pair, on purpose."""
    rows = {(r["industry_code"], r["product_type_code"]): r["boom_groups"]
            for r in next(t for t in _pack()["tables"] if t["name"] == "ams_boom_masterdata")["rows"]}
    assert {("2", "202"), ("3", "303"), ("4", "404")}.isdisjoint(rows)
    assert rows[("2", "111")] == list(ALL3) and rows[("4", "513")] == ["BoomGia"]
