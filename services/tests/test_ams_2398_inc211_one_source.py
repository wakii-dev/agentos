"""#2398: W1 and INC-21.1 use one required-fields row and the real skill/bindings.

Exercise returned comments, normalization, capture extraction, and lookup guards with
shipped definitions. Removing the pack fix must make every new case fail.
"""
from __future__ import annotations

import asyncio
import copy
import json
import unicodedata
from pathlib import Path

import pandas as pd
import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
WF = "wf_ams_inc_21_1"
C = "s00c_ticket_fields"


def _pack(name):
    return json.loads((PACKS / name).read_text("utf-8"))


def _workflow():
    return next(w for w in _pack("ams-w2-order-payment-investigation.json")["workflows"]
                if w["id"] == WF)


def _step(sid):
    return next(s for s in _workflow()["definition"]["steps"] if s["id"] == sid)


def _rows():
    return next(t for t in _pack("ams-w1-ticket-coordination.json")["tables"]
                if t["name"] == "ams_required_fields")["rows"]


def _derive(params, row):
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    return asyncio.run(derive_column.execute(params, pd.DataFrame([row]),
                                             OpContext(expr=ExprEngine()))).iloc[0].to_dict()


def ticket_fields(summary, description="", comments=None, rows=None, **over):
    """Resolve the pack's actual s00r→s00c bindings, including the W1-owned table."""
    from services.runtime.executor import _resolve_value
    from services.runtime.workforce_seed.data_flow import bind_tables

    media = over.pop("has_media", True)
    ticket = {"summary": summary, "description": description, "comments": comments or [],
              "attachments": [{"filename": "loi.png", "mime_type": "image/png"}] if media else [],
              "monitor_email": over.pop("monitor_email", "monitor.mau21@mock.example")}
    names = {"shop_typed": "shop_code", "sku_typed": "sku", "skus_typed": "skus",
             "groups_typed": "boom_groups", "print_typed": "print_issue"}
    vars_ = {"s00a_jira_get_issue": ticket,
             "s00r_required_agent_comments": {"rows": over.pop("agent_comment_times", [])},
             **{names[k]: v for k, v in over.items()}}
    req = _step("s00r_required")
    bound = bind_tables(req["inputs"], {"ams_required_fields": rows if rows is not None else _rows()})
    req_row = _resolve_value(bound, vars_, fail_loud=True)["rows"][0]
    lib = _pack("library-ams-intake.json")
    skill = next(s for s in lib["skills"] if s["skill_id"] == req["skill_ref"]["skill_id"]
                 and s["version"] == req["skill_ref"]["version"])
    from services.tests._ams_required_check import required_check

    checked = required_check([req_row])[0]
    vars_["s00r_required"] = {"rows_derived": [checked]}
    media_step = _step("s00b_media_check")
    media_row = _resolve_value(media_step["inputs"], vars_, fail_loud=True)["rows"][0]
    vars_["s00b_media_check"] = {"rows_derived": [_derive(media_step["params"], media_row)]}
    step = _step(C)
    got = _derive(step["params"], _resolve_value(step["inputs"], vars_, fail_loud=True)["rows"][0])
    return got, checked


def _assert(summary, description="", comments=None, shop="31438", print_type=True,
            groups=None, **over):
    from services.tests.test_ams_2394_inc211_required_fields import _check
    from services.runtime.specs.guard import eval_guard_tristate

    got, checked = ticket_fields(summary, description, comments, **over)
    w1 = _check(summary=summary, description=description, comments=comments)
    for field in ("shop", "print_type"):
        i = next(i for i, r in enumerate(checked["rules"]) if r["field"] == field)
        j = next(i for i, r in enumerate(w1["rules"]) if r["field"] == field)
        assert checked["present"][i] == w1["present"][j]
    assert got["shop"] == shop
    assert got["shop_present"] == bool(shop)
    assert got["print_type_present"] == print_type
    assert ("mã shop" in got["missing"]) == (not bool(shop))
    assert ("loại in bom (boom giá thường / hotsale / cấu hình)" in got["missing"]) == (not print_type)
    if groups is not None:
        assert got["groups_wanted"] == groups
    if not shop or not print_type:
        assert got["lookup"] == got["run_skus"] == []
        for sid in ("s01_get_boom_status", "s02_get_product_by_sku", "s03a_get_shop_stock"):
            assert eval_guard_tristate(_step(sid)["guard"], {C: {"rows_derived": [got]}}) is False
    return got


@pytest.mark.parametrize("typed", [None, "Shop @31438", "31438", " 31438 ", "Shop abc"])
def test_raw_handoff_cell_never_reaches_rsa(typed):
    got = _assert("Không in được boom giá SKU 99000101", "|Cửa hàng|Shop @31438|",
                  shop_typed=typed, groups=["BoomGia"])
    assert got["ready"] == 1
    assert got["lookup"] == [{"sku": "99000101", "monitor_email": "monitor.mau21@mock.example"}]
    from services.runtime.executor import _resolve_value

    vars_ = {C: {"rows_derived": [got]}, "item": got["lookup"][0]}
    for sid in ("s01_get_boom_status", "s03a_get_shop_stock"):
        assert _resolve_value(_step(sid)["params"], vars_, fail_loud=True)["shop_code"] == "31438"


@pytest.mark.parametrize("text,shop", [
    ("Shop @31438", "31438"), ("Mã shop: 31221a", ""),
    ("Shop 3143", ""), ("Shop 31438123", ""),
    ("31438 Không in được", "31438"), ("[31438] Không in được", "31438"),
    ("|h3. +_*Mã shop*_+|31438|", "31438"),
    ("Mã shop:\n31438", "31438"), ("FPTShop 31438", ""),
    ("!image-31438.png! /secure/attachment/31438/a.png", ""),
])
def test_shop_extraction_uses_the_w1_pattern_and_normalized_key(text, shop):
    _assert(text + " boom giá SKU 99000101", shop=shop, groups=["BoomGia"])


@pytest.mark.parametrize("text,present,groups", [
    ("boom già", True, ["BoomGia"]), ("boom giam", False, None),
    ("boom giá / hotsale", True, ["BoomGia_Hotsale"]),
    ("boom giá-hotsale", True, ["BoomGia_Hotsale"]),
    ("boom cấu hình", True, ["BoomCauHinh"]),
    ("boom giá và cấu hình", True, ["BoomGia", "BoomCauHinh"]),
    (unicodedata.normalize("NFD", "boom giá"), True, ["BoomGia"]),
])
def test_print_presence_and_classification_share_folded_w1_tokens(text, present, groups):
    _assert("Shop 31438 SKU 99000101 " + text, print_type=present, groups=groups)


@pytest.mark.parametrize("author", ["requester", "monitor", "automation"])
@pytest.mark.parametrize("body", ["Mã shop: 31438", "||Mã shop||31438||", "Mã shop:\n31438"])
def test_shop_in_any_returned_comment_is_read(author, body):
    _assert("Không in được boom giá SKU 99000101", comments=[
        {"body": "Chưa tìm được lỗi", "author": "other"},
        {"body": body, "author": author},
    ], groups=["BoomGia"])


def test_print_type_in_comment_and_multiple_comment_order():
    _assert("SKU 99000101", comments=[{"body": "Mã shop: 31438"},
                                        {"body": "Không in được boom già"}], groups=["BoomGia"])


@pytest.mark.parametrize("typed", ["31438", "Shop abc", "Shop @31438"])
def test_chat_fields_cannot_hide_a_ticket_missing_shop_or_print_type(typed):
    _assert("SKU 99000101", comments=[{"body": "Mã shop:"},
        {"body": "Anh/chị bổ sung giúp em mã shop (5 số) đang lỗi"},
        {"body": "Anh/chị ghi rõ giúp em loại in bom đang lỗi trên ticket"}],
        shop="", print_type=False, shop_typed=typed, groups_typed=["BoomGia"])


@pytest.mark.parametrize("size", [10000, 10001])
def test_text_limit_uses_w1_truncation_instead_of_discarding_the_whole_ticket(size):
    prefix = "Shop 31438 boom giá SKU 99000101\n"
    got = _assert(prefix + "x" * (size - len(prefix)), groups=["BoomGia"])
    assert got["ready"] == 1


def test_shop_beyond_w1_truncation_stays_missing_even_with_a_typed_shop():
    _assert("boom giá SKU 99000101\n" + "x" * 10000, comments=[{"body": "Shop 31438"}],
            shop="", shop_typed="31438", groups=["BoomGia"])


@pytest.mark.parametrize("field", ["shop", "print_type"])
@pytest.mark.parametrize("duplicate", [False, True])
def test_missing_or_duplicate_required_rows_fail_loud(field, duplicate):
    from services.runtime.operations.base import OperationError

    rows = copy.deepcopy(_rows())
    row = next(r for r in rows if r["use_case"] == "INC-21.1" and r["field"] == field)
    if duplicate:
        rows.append(copy.deepcopy(row))
    else:
        rows.remove(row)
    label = "mã shop" if field == "shop" else "loại in bom"
    with pytest.raises(OperationError, match="Cấu hình INC-21.1 cần đúng một dòng " + label):
        ticket_fields("Shop 31438 boom giá SKU 99000101", rows=rows)


@pytest.mark.parametrize("summary", ["Shop @31438 boom giá", "31438 boom giá"])
def test_each_w1_shop_branch_captures_the_code_without_changing_presence(summary):
    from services.runtime.specs.expr_engine import evaluate
    from services.tests.test_ams_2394_inc211_required_fields import _check

    checked = _check(summary=summary)
    row = next(r for r in checked["rules"] if r["field"] == "shop")
    assert row["label"] not in checked["missing_list"]
    col = {"key": checked["key"], "pattern": row["pattern"]}
    assert evaluate("regex_extract(col['key'], col['pattern'], 1) or "
                    "regex_extract(col['key'], col['pattern'], 2)", {"col": col}) == "31438"


@pytest.mark.parametrize("summary,description,comments,groups", [
    ("Shop 31438 SKU 99000101 boom giá thường", "Ghi chú: hotsale cũng lỗi", [],
     ["BoomGia", "BoomGia_Hotsale"]),
    ("Shop 31438 SKU 99000101 boom giá hotsale", "", [], ["BoomGia_Hotsale"]),
    ("Shop 31438 SKU 99000101", "Không in được cấu hình", [{"body": "boom giá thường"}],
     ["BoomGia", "BoomCauHinh"]),
])
def test_print_groups_preserve_positions_in_the_folded_ticket_key(
        summary, description, comments, groups):
    got = _assert(summary, description, comments, groups=groups)
    assert got["groups_asked"] == groups
    assert got["groups_named"] == 1
    assert got["ready"] == 1
