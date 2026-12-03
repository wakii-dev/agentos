"""INC-21.1 (#2129): AMS sheet step 4.2 (ngành hàng / loại hàng of the SKU) is read through be-rsa-v2,
not from PIM direct — ``s02_get_product_by_sku`` calls ``mcp_ict_boom_read_get_product_by_sku``
(aegis ``ict-boom-read.getProductBySku`` = GET product-redis/{sku}, ONE flat object per SKU).
Split from ``test_s3_w2_inc211.py`` (test size budget); helpers come from that module (one source).

Pinned (each red when the change is reverted):
  * one source: no ``ict-pim-category-read`` server / ``getProductCategories`` tool / PIM skill in the
    draft, the authoring overlay or the finished pack (``_comment`` history aside);
  * s02 = the new skill (only ``sku``, no shop), s03a / s03b follow it, the library has it @1.0.0;
  * s03d reads the flat keys and NEVER ``rootIndustry`` / ``rootProductType`` (the decoy of the real
    answers: a laptop is industry 05, its rootIndustry is 04 «Máy tính»), keeps its column names;
  * ``{}`` (unknown SKU) ⇒ 8a ``need_info``; an s02 item error ⇒ ``lookup_failed``, visible, with
    the business label «Ngành/loại hàng (RSA):».
"""
from __future__ import annotations

import copy
import json

import pytest

from services.tests._golden_fake_engine import PACKS
from services.tests.test_s3_w2_inc211 import (
    ALL3, FLAGS, GOLDEN, PACK_FILE, USED, WF, _decide, _derive, _pack, _step, _wf,
)
from services.tests.test_s3_w2_inc211_masterdata import _conclude, _reply, _sku

STEM = PACK_FILE[:-5]
NEW_SKILL = ("mcp_ict_boom_read_get_product_by_sku", "1.0.0")
OLD = ("ict-pim-category-read", "getProductCategories", "mcp_ict_pim_category_read")
LABEL = "Ngành/loại hàng (RSA):"
#: the REAL pairs be-rsa product-redis answered on CI (handoff rsa-product-redis-sample-2129): SKU →
#: (productSector.uniqueId, productType.uniqueId, rootIndustry.uniqueId — the DECOY, never read)
REAL = {"00932608": ("02", "111"), "00923433": ("05", "124"), "00928647": ("05", "124"),
        "00924151": ("05", "124"), "00924152": ("05", "124"), "L6555777B5L000770": ("04", "517")}
DECOY = {"00924151": "04", "L6555777B5L000770": "03"}


def _strings(node, skip=("_comment",)):
    """Every string of a JSON tree outside the ``_comment`` history lines."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k not in skip:
                yield from _strings(v, skip)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, skip)
    elif isinstance(node, str):
        yield node


def _flat(sku: str, industry: str, type_: str, **decoy) -> dict:
    """One answer of ``getProductBySku`` as the aegis select shapes it (+ keys it would never carry,
    to prove s03d reads none of them)."""
    return {"skuCode": sku, "skuName": f"Sản phẩm {sku}", "industryCode": industry,
            "industryName": f"Ngành {industry}", "productTypeCode": type_,
            "productTypeName": f"Loại {type_}", **decoy}


def _facts(pim, **kw) -> dict:
    row = _sku(**kw)
    row["pim"] = pim
    return _derive(_step("s03d_sku_facts")["params"], row)


# ── one source ──────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("where", ["draft", "overlay", "finished"])
def test_no_pim_category_server_tool_or_skill_is_left_in_the_workflow_pack(where):
    path = {"draft": PACKS / "drafts" / PACK_FILE, "overlay": PACKS / "authoring" / PACK_FILE,
            "finished": PACKS / PACK_FILE}[where]
    doc = json.loads(path.read_text(encoding="utf-8"))
    servers = doc["mcp_servers"] if where != "overlay" else doc["pack"]["mcp_servers"]
    assert OLD[0] not in (servers if isinstance(servers, dict) else {s["server_key"] for s in servers})
    left = sorted({s for s in _strings(doc) for bad in OLD if bad in s})
    assert left == [], left[:3]


def test_the_boom_server_row_grants_the_new_read_and_nothing_to_print():
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert servers["ict-boom-read"]["allow_tools"] == ["getBoomStatus", "getProductBySku",
                                                       "getShopStock"]
    draft = json.loads((PACKS / "drafts" / PACK_FILE).read_text(encoding="utf-8"))
    assert {s["server_key"]: s["allow_tools"] for s in draft["mcp_servers"]}["ict-boom-read"] == [
        "getBoomStatus", "getProductBySku", "getShopStock"]


def test_s02_is_the_new_skill_with_only_the_sku_and_the_chain_follows_it():
    finished = _step("s02_get_product_by_sku")
    assert (finished["skill_ref"]["skill_id"], finished["skill_ref"]["version"]) == NEW_SKILL
    assert finished["params"] == {"sku": "${item.sku}"}  # path-only: no shop on this read
    assert finished["depends_on"] == ["s01_get_boom_status"]
    assert _step("s03a_get_shop_stock")["depends_on"] == ["s02_get_product_by_sku"]
    row = _step("s03b_sku_list")["inputs"]["rows"][0]
    assert (row["pim_items"], row["pim_report"]) == ("${s02_get_product_by_sku.items}",
                                                     "${s02_get_product_by_sku.report}")
    draft = json.loads((PACKS / "drafts" / PACK_FILE).read_text(encoding="utf-8"))
    (step,) = [s for w in draft["workflows"] for s in w["definition"]["steps"]
               if s["id"] == "s02_get_product_by_sku"]
    assert (step["skill_ref"]["skill_id"], step["skill_ref"]["version"]) == NEW_SKILL
    assert step["source_ref"].endswith("INC-21.1#2")  # still the AMS sheet step 4.2
    assert "PIM" in step["title"]  # the sheet's own words stay
    lib = json.loads((PACKS / "library-ict-sales.json").read_text(encoding="utf-8"))
    (skill,) = [s for s in lib["skills"] if (s["skill_id"], s["version"]) == NEW_SKILL]
    assert (skill["mcp_server"], skill["tools"]) == ("ict-boom-read", ["getProductBySku"])
    assert [p["name"] for p in skill["parameters"]] == ["sku"]


def test_s03d_never_reads_a_category_list_a_level_or_the_root_tree():
    exprs = {d["as"]: d["expr"] for d in _step("s03d_sku_facts")["params"]["derivations"]}
    assert "cats" not in exprs
    for name in ("pim_item", "pim_found", "industry_code", "industry_name", "product_type_code",
                 "product_type_name"):
        e = exprs[name]
        assert not any(w in e.casefold() for w in ("root", "categories", "level", "'items'")), (name, e)
    assert exprs["pim_found"] == "1 if cell_text(map_value('skuCode', col['pim'], '')) != '' else 0"


# ── s03d on the flat answer ─────────────────────────────────────────────────────────────────────


def test_a_flat_answer_with_the_decoy_gives_the_sector_not_the_root_industry():
    """The real laptop: sector 05 / type 124, rootIndustry 04. Industry 05 ⇒ warehouse 010, and the
    pair (5, 124) is in the masterdata (all three groups): found, not the used-phone path."""
    pim = _flat("00924151", "05", "124", rootIndustry={"name": "Máy tính", "uniqueId": "04"},
                rootProductType={"name": "Laptop", "uniqueId": "04001"})
    got = _facts(pim, pair=("05", "124"))
    assert (got["pim_found"], got["industry_code"], got["industry_name"], got["product_type_code"],
            got["product_type_name"]) == (1, "05", "Ngành 05", "124", "Loại 124")
    assert got["required_whs"] == "99901010"  # shop 99901 + 010, not 060
    assert (got["md_industry"], got["md_type"], got["md_found"], got["md_groups"]) == (
        "5", "124", 1, list(ALL3))
    assert got["md_text"].startswith("ngành 5 / loại 124")
    got, _facts_row = _conclude(pair=("05", "124"), present=ALL3)
    assert got == "boom_shown"


def test_a_used_phone_is_industry_04_whatever_the_root_industry_says():
    pim = _flat("L6555777B5L000770", "04", "404", rootIndustry={"uniqueId": "03"})
    got = _facts(pim)
    assert (got["industry_code"], got["required_whs"]) == ("04", "99901060")  # 060 = Máy cũ
    assert got["stock_ok"] == 1  # USED stocks 99901060
    # and the other way round: root 04, sector 05 ⇒ 010 (so the stock row in 060 is NOT enough)
    got = _facts(_flat("00924151", "05", "124", rootIndustry={"uniqueId": "04"}))
    assert (got["required_whs"], got["stock_ok"]) == ("99901010", 0)


@pytest.mark.parametrize(("sku", "pair"), sorted(REAL.items()))
def test_the_real_be_rsa_pairs_of_the_ci_sample_read_as_the_same_columns(sku, pair):
    got = _facts(_flat(sku, *pair, rootIndustry={"uniqueId": DECOY.get(sku, "04")}))
    assert (got["industry_code"], got["product_type_code"], got["pim_found"],
            got["industry_known"]) == (*pair, 1, 1)
    assert got["required_whs"] == "99901" + ("060" if pair[0] == "04" else "010")


def test_the_column_names_the_result_and_the_goldens_read_stay_put():
    names = {d["as"] for d in _step("s03d_sku_facts")["params"]["derivations"]}
    assert {"pim_found", "pim_item", "industry_code", "industry_name", "product_type_code",
            "product_type_name", "industry_known", "md_industry", "md_type", "sku_name"} <= names
    got = _facts(_flat("00924151", "05", "124"))
    assert got["sku_name"] == "Sản phẩm 00924151"  # boom itemName wins, else the product name


def test_an_empty_answer_is_8a_need_info_not_found():
    """``{}`` = be-rsa has no such SKU (data null ⇒ GJSON {}): 8a, the requester checks the code."""
    for pim in ({}, None):
        got = _facts(pim)
        assert (got["pim_found"], got["industry_known"], got["need_info"]) == (0, 0, 1), pim
        assert "không có trên PIM" in got["missing_info"] and got["sku"] in got["missing_info"]
        assert _decide(_step("s05a_detect")["params"]["rules"],
                       [{f: got[f] for f in FLAGS}]) == ["need_info"]
        assert "bổ sung" in _reply(got, "need_info") or "thiếu" in _reply(got, "need_info")
    # an answer without the industry (sector missing) also asks, with the industry text
    pim = _flat("99", "05", "124")
    del pim["industryCode"], pim["industryName"]
    got = _facts(pim)
    assert (got["pim_found"], got["industry_known"], got["need_info"]) == (1, 0, 1)
    assert "PIM chưa có ngành hàng" in got["missing_info"]


# ── an s02 item error stays visible ─────────────────────────────────────────────────────────────


def _s03b(pim_report, pim_items=None, boom_error="") -> dict:
    row = {"codes": ["99000106"], "ready": 1, "shop": "99901", "skus_text": "99000106",
           "missing_text": "", "groups_wanted": list(ALL3), "groups_named": 0, "print_symptom": 0,
           "boom_items": [USED["boom"]], "boom_report": [{"status": "failed", "error": boom_error}
                                                         if boom_error else {}],
           "pim_items": pim_items if pim_items is not None else [None], "pim_report": pim_report,
           "stock_items": [USED["stock"]], "stock_report": [{}], "use_case": "INC-21.1",
           "project": "FADS", "ticket_created": None, "md_table": [{"x": 1}],
           "err_labels": next(t for t in _pack()["tables"]
                                 if t["name"] == "ams_tool_error_labels")["rows"]}  # #2406: s03b binds the shared table
    return _derive(_step("s03b_sku_list")["params"], row)


def test_a_failed_s02_call_is_lookup_failed_with_the_rsa_label_never_silent():
    err = "McpCallActivityError: RSA_ERROR:00500 Internal server error"
    got = _s03b([{"status": "failed", "error": err}])
    (sku,) = got["skus"]
    assert sku["lookup_error"] == f"{LABEL} {err}" and "PIM:" not in sku["lookup_error"]
    assert got["failed_count"] == 1 and got["failed_text"].startswith("99000106 (" + LABEL)
    # the facts + rules: the SKU is "not looked up", ranked above need_info / Data / 8d
    row = {**USED, "lookup_error": sku["lookup_error"], "pim": None}
    facts = _derive(_step("s03d_sku_facts")["params"], row)
    assert (facts["lookup_ok"], facts["lookup_note"]) == (0, sku["lookup_error"])
    assert _decide(_step("s05a_detect")["params"]["rules"],
                   [{f: facts[f] for f in FLAGS}]) == ["lookup_failed"]
    assert "Chưa tra được SKU" in _reply({**facts, "sku": "99000106"}, "lookup_failed")
    assert LABEL in _reply({**facts, "sku": "99000106"}, "lookup_failed")
    # an all-failed run says why in the hand-over reason (the text s05h reads)
    assert "${s03b_sku_list.rows_derived.0.failed_text}" in json.dumps(_step("s05h_handoff"))


def test_the_three_lookups_keep_their_own_label_when_several_fail_together():
    got = _s03b([{"status": "failed", "error": "e2"}], boom_error="e1")
    assert got["skus"][0]["lookup_error"] == f"RSA In Bom: e1; {LABEL} e2"


def test_a_successful_s02_call_has_no_lookup_error_and_passes_the_flat_object_through():
    flat = _flat("99000106", "04", "404")
    (sku,) = _s03b([{}], pim_items=[flat])["skus"]
    assert sku["lookup_error"] == "" and sku["pim"] == flat


# ── goldens ─────────────────────────────────────────────────────────────────────────────────────


def test_the_goldens_count_the_new_call_and_no_case_mentions_the_pim_server():
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    cases = [json.loads(x) for x in lines[1:]]
    head = json.loads(lines[0])["golden_config"]
    assert "ict-pim-category-read" not in head["mock_servers"]
    key = "calls.ict-boom-read.getProductBySku"
    for c in cases:
        dec = c["expect"]["decisions"]
        assert not [k for k in dec if k.startswith("calls.") and "pim" in k.casefold()], c["id"]
        # one s02 call per SKU read, exactly as many as the s01 / s03a calls of the case
        assert dec[key] == dec["calls.ict-boom-read.getBoomStatus"], c["id"]
        assert not [t for e in c["expect"]["evidence"] for t in e.get("tools", [])
                    if "pim" in t.casefold()], c["id"]
    by_id = {c["id"]: c for c in cases}
    # an unknown SKU answers {} ⇒ 8a (the case existed before; same decision)
    unknown = by_id["sku_not_on_pim_asks_requester"]["expect"]["decisions"]
    assert unknown["outputs.s05a_detect.decisions.0.check_id"] == "need_info"
    assert unknown[key] == 1


def test_the_workflow_version_and_the_published_pim_skill():
    # #2259: 1.5.1 — the W1-02 hand-off carries item_key + item_version + single_card
    assert _wf()["version"] == "1.13.0" and _wf()["id"] == WF  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0; #2515: 1.10.0; #2513: 1.9.0; #2501: 1.7.1; #2498 / #2496: 1.7.0; #2472: 1.6.7 (ticket_note gọn); #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    lib = json.loads((PACKS / "library-ict-sales.json").read_text(encoding="utf-8"))
    pim = [s for s in lib["skills"] if s["skill_id"] == "mcp_ict_pim_category_read_get_product_categories"]
    assert [s["version"] for s in pim] == ["1.0.0"]  # immutable, kept; no workflow step calls it
    used = {(s["skill_ref"]["skill_id"]) for w in _pack()["workflows"]
            for s in w["definition"]["steps"] if isinstance(s.get("skill_ref"), dict)}
    assert "mcp_ict_pim_category_read_get_product_categories" not in used
    assert copy.deepcopy(NEW_SKILL)[0] in used
