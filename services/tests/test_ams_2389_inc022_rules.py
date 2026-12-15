"""#2389 — the rules of wf_ams_inc_02_2 1.1.0 (spec ams-inc-02-2-aegis R-1, R-3..R-6, R-14, AD-14, AD-19..AD-21),
run on the pack's OWN expressions through the real ``column_derive`` op and the rule condition mask.

* s00b / s00c — the input gate: three required inputs (link / SKU / UPC · picture or clip · a named spec
  or a bug sentence), the typed / W1-01 value wins, the App channel, a used-device code (AD-21);
* s00f / s01c / s02c — the SKU of the run (UPC-only ⇒ the one SKU, several ⇒ ask), the slug sent with
  ?sku= (link, default SKU, SKU search), the template steps only when both category levels are known;
* s02e — one state per compared spec (ok / fe_missing / value_mismatch / be_missing / image_mismatch /
  image_missing / unchecked): the value normalisation, the multi-value sets, the unit join, SKU over UPC,
  the internal attributes left out; the ticket-level state ladder and its sentences;
* s03a — every fact fires exactly one rule; s03d — the W1-04 sentences.

Red when reverted: every state and every rule has a test that REMOVES it (the branch / the rule) and
asserts the outcome changes.
"""
from __future__ import annotations

import asyncio
import re

import pandas as pd
import pytest

from services.runtime.workforce_seed import load_pack

PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_2"
MON = "monitor.mau01@mock.example"
GREET = "Dear anh/chị [~nv.mau02],"
STATES = ("ok", "both_empty", "fe_missing", "missing_unit", "duplicate_unit", "value_mismatch", "be_missing",
          "image_mismatch", "image_missing", "unchecked")


def _steps() -> dict[str, dict]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


STEPS = _steps()


def _derive(step_id: str, row: dict, params: dict | None = None) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = params or STEPS[step_id]["params"]
    full = {k: None for k in STEPS[step_id]["inputs"]["rows"][0]}
    full.update(row)
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([full]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _fires(rules: list[dict], fact: dict) -> list[str]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def _mock(server: str, tool: str, **args):
    import tools.mcp_mock as m

    return m.resolve_output(server, tool, args)


# ── s00b: pictures ────────────────────────────────────────────────────────────────────────────

def _att(name, mime="image/png", size=2048, i="1"):
    return {"id": i, "filename": name, "mime_type": mime, "size": size}


def test_the_media_gate_counts_pictures_and_clips_and_reads_only_png_jpeg_up_to_3_mb_and_10_images():
    got = _derive("s00b_media_check", {"ticket_attachments": [
        _att("a.png"), _att("b.HEIC", "image/heic"), _att("c.jpg", size=3_000_001), _att("d.mp4", "video/mp4"),
        _att("inc-02-2-evidence-run_a1b2c3d4e5f6a7b8.png")], "ticket_error": "", "monitor_email": MON})
    assert got["has_media"] and got["image_count"] == 1 and got["image_items"][0]["filename"] == "a.png"
    assert {x["file"]: x["why"] for x in got["image_not_read"]} == {
        "b.HEIC": "chưa đọc được ảnh định dạng HEIC", "c.jpg": "tệp lớn hơn 3 MB"}
    assert got["monitor"] == MON and got["has_monitor"]
    many = _derive("s00b_media_check", {"ticket_attachments": [_att(f"p{k}.png", i=str(k)) for k in range(12)],
                                        "ticket_error": ""})
    assert many["image_count"] == 10 and len(many["image_not_read"]) == 2   # AD-17: at most 10 pictures
    pdf = _derive("s00b_media_check", {"ticket_attachments": [_att("bb.pdf", "application/pdf")], "ticket_error": ""})
    assert not pdf["has_media"]                                              # a pdf is no picture
    evid = _derive("s00b_media_check", {"ticket_attachments": [_att("inc-02-2-evidence-run_a1b2c3d4e5f6a7b8.png")],
                                        "ticket_error": ""})
    assert not evid["has_media"]                       # the workflow's own evidence image is never input
    unread = _derive("s00b_media_check", {"ticket_attachments": [], "ticket_error": "auth", "monitor_email": MON})
    assert (unread["ticket_read"], unread["monitor"], unread["ticket_error_text"]) == (
        False, "", "không có quyền đọc ticket")


# ── s00c: the input gate ──────────────────────────────────────────────────────────────────────

GATE = {"ref": "", "summary": "Web FPTShop sai thông số (mẫu)", "description": "", "ticket_read": True,
        "has_media": True, "monitor": MON}


def _gate(**over):
    return _derive("s00c_inputs", {**GATE, **over})


@pytest.mark.parametrize(("text", "slug", "sku", "upc"), [
    ("Trang https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001 sai RAM.", "dien-thoai/mau-a", "99022001", ""),
    ("Link: https://fptshop.com.vn/dien-thoai/mau-a.", "dien-thoai/mau-a", "", ""),      # no ?sku=, trailing dot
    ("[https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001|smart-link] sai RAM", "dien-thoai/mau-a", "99022001", ""),
    ("Ngày 20261123, SKU: 99022003 sai RAM", "", "99022003", ""),                 # a number after «SKU» wins
    ("Máy 99022001 sai RAM", "", "99022001", ""),                                   # a bare 8-digit run
    ("Sản phẩm UPC: UPC-MOCK-2208 sai RAM", "", "", "UPC-MOCK-2208"),               # labelled UPC
])
def test_the_product_reference_is_read_from_the_ticket_link_first(text, slug, sku, upc):
    got = _gate(description=text)
    assert (got["link_slug"], got["sku"], got["upc"]) == (slug, sku, upc)
    assert got["has_ref"]


def test_a_typed_or_handed_reference_wins_and_names_the_ticket_code():
    got = _gate(ref="99022001", description="SKU 99022003 sai RAM (mẫu)")
    assert got["sku"] == "99022001" and "ticket ghi 99022003" in got["typed_note"]
    same = _gate(ref="99022003", description="SKU 99022003 sai RAM (mẫu)")
    assert same["typed_note"] == ""
    # W1-01 hands sku matching the ticket URL's ?sku= ⇒ keep link_slug and no false typed_note (G8 P2-1)
    handed = _gate(ref="99022001", description="Trang https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001 sai RAM")
    assert (handed["link_slug"], handed["sku"], handed["typed_note"]) == ("dien-thoai/mau-a", "99022001", "")
    link = _gate(ref="https://fptshop.com.vn/dien-thoai/mau-c?sku=99022003", description="")
    assert (link["link_slug"], link["link_sku"]) == ("dien-thoai/mau-c", "99022003")
    row = STEPS["s00c_inputs"]["inputs"]["rows"][0]
    assert row["ref"] == "${product_ref || sku || ''}"      # W1-01 hands «sku»; typed product_ref wins


def test_a_used_device_code_is_a_sku_never_a_upc_and_is_flagged():
    got = _gate(description="Trang https://fptshop.com.vn/may-doi-tra/dien-thoai-mau-a?sku=MDT-MOCK-2206-0001 sai RAM")
    assert (got["sku"], got["used_device"], got["upc"]) == ("MDT-MOCK-2206-0001", True, "")
    # G8 P2-2: may-doi-tra link without ?sku= is flagged used_device; 12-digit labelled SKU stays SKU (not UPC)
    no_q = _gate(description="Trang https://fptshop.com.vn/may-doi-tra/dien-thoai-mau-a sai RAM")
    assert (no_q["link_slug"], no_q["used_device"]) == ("may-doi-tra/dien-thoai-mau-a", True)
    sku12 = _gate(description="Máy đổi trả SKU " + "1234" + "5678" + "9012" + " sai RAM")
    assert (sku12["sku"], sku12["upc"], sku12["used_device"]) == ("1234" + "5678" + "9012", "", True)
    assert not _gate(description="SKU 99022001 sai RAM")["used_device"]


@pytest.mark.parametrize("text", ["Trang thiếu thông số kỹ thuật", "Web sai thông số", "không hiển thị thông số",
                                  "Thông tin sản phẩm bị thiếu", "thieu thong so"])
def test_a_bug_sentence_is_enough_without_a_named_spec(text):
    got = _gate(description="SKU 99022001. " + text)
    assert got["has_bug"] and got["has_spec_or_bug"] and got["ready"]


def test_s00c_gate_accepts_bug_sentences_and_rejects_generic_prose_without_hardcoded_spec_terms():
    s00c_names = {d["as"] for d in STEPS["s00c_inputs"]["params"]["derivations"]}
    s02e_names = {d["as"] for d in STEPS["s02e_spec_compare"]["params"]["derivations"]}
    assert not {"spec_terms", "named_terms"} & s00c_names
    assert not {"ram_group", "storage_group", "ram_prop_rx", "storage_prop_rx"} & s02e_names
    assert _gate(summary="", description="SKU 99022001 hiển thị Dung lượng pin và RAM khác (mẫu)")["has_spec_or_bug"]
    assert _gate(summary="", description="SKU 99022020 thiếu công suất và kích thước")["has_spec_or_bug"]
    assert not _gate(summary="", description="SKU 99022001 promotion chrome")["has_spec_or_bug"]
    assert not _gate(summary="", description="Khách mang máy đến shop, ảnh sắc nét, SKU 99022001")["has_spec_or_bug"]
    assert _gate(summary="", description="SKU 99022001 sai mạng di động")["has_spec_or_bug"]


@pytest.mark.parametrize(("over", "missing"), [
    ({"description": "Web thiếu thông số RAM"}, "ref"),
    ({"summary": "Hỗ trợ", "description": "SKU 99022001 nhờ kiểm tra"}, "spec"),
    ({"description": "SKU 99022001 sai RAM", "has_media": False}, "media"),
    ({"description": "SKU 99022001 sai RAM", "ticket_read": False}, "ticket"),
])
def test_each_missing_input_stops_the_lookup(over, missing):
    got = _gate(**over)
    assert not got["ready"] and not got["lookup"] and got["upc_items"] == []
    assert {"ref": not got["has_ref"], "spec": not got["has_spec_or_bug"], "media": not got["has_media"],
            "ticket": not got["ticket_read"]}[missing]


def test_the_app_channel_and_the_ticket_size_guard():
    assert _gate(description="Trên app FPTShop, SKU 99022001 sai RAM")["channel"] == "app"
    assert _gate(description="Trên ứng dụng, SKU 99022001 sai RAM")["channel"] == "app"
    assert _gate(summary="App FPTShop sai RAM",
                 description="Trên app, sản phẩm https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001 sai RAM")["channel"] == "app"
    assert _gate(summary="Web/App FPTShop – Detail sản phẩm sai RAM",
                 description="Trên app FPTShop, SKU 99022001 sai RAM")["channel"] == "app"
    assert _gate(description="Trên web, SKU 99022001 sai RAM, happy")["channel"] == "web"
    # AD-27: «Web/App» / «App/Web» (with or without spaces) is a generic label, never forces App
    assert _gate(summary="[AI TEST] INC-02.2 Web/App FPTShop – Trang chi tiết sản phẩm thiếu thông số kỹ thuật",
                 description="Trang https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001 trên web FPTShop thiếu thông số")["channel"] == "web"
    assert _gate(summary="Web / App FPTShop sai thông số RAM",
                 description="Link https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001")["channel"] == "web"
    assert _gate(summary="App/Web FPTShop sai thông số RAM", description="SKU 99022001 sai RAM")["channel"] == "web"
    assert _gate(summary="App / Web FPTShop sai thông số RAM", description="SKU 99022001 sai RAM")["channel"] == "web"
    assert _gate(summary="Web FPTShop sai thông số RAM",
                 description="Trên web hiển thị khác trên app, link https://fptshop.com.vn/dien-thoai/mau-a?sku=99022001")["channel"] == "web"
    assert _gate(summary="Web/App FPTShop sai RAM",
                 description="Link https://fptshop.com.vn/dien-thoai/app-mau-a?sku=99022001")["channel"] == "web"
    long = _gate(description="x" * 10001 + " SKU 99022001 sai RAM")
    assert long["text_too_long"] and not long["has_ref"]               # an oversized ticket is not scanned


def test_a_upc_only_ticket_reads_the_upc_as_the_monitor():
    got = _gate(description="UPC: UPC-MOCK-2208 thiếu thông số RAM")
    assert got["upc_only"] and got["upc_items"] == [{"key": "ticket", "monitor_email": MON, "upc": "UPC-MOCK-2208"}]
    assert not _gate(description="UPC: UPC-MOCK-2208, SKU 99022001 sai RAM")["upc_only"]   # a SKU wins


# ── s00f / s01c / s02c: the SKU, the slug, the template scope ─────────────────────────────────

TARGET = {"lookup": True, "sku_in": "", "link_slug": "", "link_sku": "", "upc_only": True, "channel": "web",
          "monitor": MON, "image_count": 1, "upc_item": {"productId": 2208}, "upc_report": [], "skus_report": []}


def test_a_upc_with_one_sku_runs_with_it_and_several_skus_ask_the_requester():
    one = _derive("s00f_target", {**TARGET, "sku_list": [{"sku": "99022009", "isActive": True}]})
    assert (one["sku"], one["go"], one["upc_many"]) == ("99022009", True, False)
    assert one["items"] == [{"key": "ticket", "monitor_email": MON, "sku": "99022009", "slug": ""}]
    many = _derive("s00f_target", {**TARGET, "sku_list": [{"sku": "1"}, {"sku": "2"}, {"sku": "3", "isActive": False}]})
    assert (many["go"], many["upc_many"], many["upc_sku_count"], many["upc_skus_text"]) == (False, True, 2, "1, 2")
    failed = _derive("s00f_target", {**TARGET, "upc_report": [{"index": 0, "status": "failed"}]})
    assert failed["upc_read_failed"] and not failed["go"]
    app = _derive("s00f_target", {**TARGET, "upc_only": False, "sku_in": "99022001", "channel": "app"})
    assert app["go_images"] and app["need_slug"]


FE_T = {"go": True, "sku_in": "", "link_slug": "", "link_sku": "", "found": None, "variant": None}


def test_the_slug_sent_always_carries_the_sku():
    link = _derive("s01c_fe_target", {**FE_T, "sku_in": "99022001", "link_slug": "dien-thoai/mau-a",
                                      "link_sku": "99022001"})
    assert link["fe_slug"] == "dien-thoai/mau-a?sku=99022001" and not link["default_used"]
    variant = _mock("ict-product-read", "getProductVariant", slug="dien-thoai/mau-a")
    default = _derive("s01c_fe_target", {**FE_T, "link_slug": "dien-thoai/mau-a", "variant": variant})
    assert (default["sku"], default["fe_slug"], default["default_used"]) == (
        "99022001", "dien-thoai/mau-a?sku=99022001", True)                      # R-3 / AD-14: the default SKU
    found = _mock("ict-product-search", "getProductsBySkus", sku="99022001")["items"]
    search = _derive("s01c_fe_target", {**FE_T, "sku_in": "99022001", "found": found})
    assert search["fe_slug"] == "dien-thoai/mau-a?sku=99022001"
    gone = _derive("s01c_fe_target", {**FE_T, "link_slug": "dien-thoai/x", "variant": {"tool_error": "http",
                                                                                       "degraded": True}})
    assert gone["fe_slug"] == "" and gone["variant_error"] == "http"           # no product: no page read
    none = _derive("s01c_fe_target", {**FE_T, "sku_in": "99022099", "found": []})
    assert none["fe_slug"] == ""


def test_the_template_is_read_only_with_both_category_levels():
    upc = _mock("ict-pim-portal-read", "getUpcByUpc", upc="UPC-MOCK-2201")
    got = _derive("s02c_pim_scope", {"go": True, "upc_only": False, "monitor": MON, "upc_a": None, "upc_b": upc})
    assert got["template_items"] == [{"key": "step_2", "monitor_email": MON, "step": 2, "cat": "CAT-MOCK-PHONE",
                                      "sub": "CAT-MOCK-SMARTPHONE", "upc": "UPC-MOCK-2201"}]
    one = _mock("ict-pim-portal-read", "getUpcByUpc", upc="UPC-MOCK-2210")
    assert _derive("s02c_pim_scope", {"go": True, "upc_only": False, "monitor": MON, "upc_b": one})[
        "template_items"] == []
    uo = _derive("s02c_pim_scope", {"go": True, "upc_only": True, "monitor": MON, "upc_a": upc, "upc_b": None})
    assert uo["has_template"]                                  # a UPC-only run reuses the gate's UPC read


# ── s02e: one state per compared spec ─────────────────────────────────────────────────────────

def _tpl():
    return [{"items": _mock("ict-pim-portal-read", "getSpecTemplate", type="SKU", stepId=2,
                            categoryUniqueId="c", subCategoryUniqueId="s")}]


def _cmp_row(sku="99022001", slug="dien-thoai/mau-a", upc="UPC-MOCK-2201", **over):
    row = {"ticket_read": True, "has_media": True, "has_ref": True, "has_spec_or_bug": True, "has_monitor": True,
           "channel": "web", "text_no_link": "", "used_device": False, "upc_only": False, "upc_in": "",
           "upc_found": False, "upc_many": False, "upc_sku_count": 0, "upc_skus_text": "", "go": True,
           "go_images": False, "sku": sku, "fe_slug": f"{slug}?sku={sku}", "default_used": False, "variant_error": "",
           "fe_item": _mock("ict-product-read", "getProductAttributes", slug=f"{slug}?sku={sku}"),
           "sku_item": _mock("ict-pim-portal-read", "getSkuBySku", sku=sku),
           "upc_item": _mock("ict-pim-portal-read", "getUpcByUpc", upc=upc), "tpl_items": _tpl(),
           "img_pairs": None, "app_image_count": None, "image_errors": None, "unusable_text": None,
           "image_not_read": []}
    row.update(over)
    return row


def _cmp(**over):
    return _derive("s02e_spec_compare", _cmp_row(**over))


def _state(got, prop):
    return next(r["state"] for r in got["rows"] if r["p"] == prop)


def _pairs(*pairs):
    return [{"label": label, "value": value, "readable": value != "", "fl": label.lower(), "file": "a.png"}
            for label, value in pairs]


CASES = {  # state → (row overrides, the spec)
    "ok": ({"text_no_link": "sai thong so ram"}, "ram"),
    "both_empty": ({"sku": "99022017", "slug": "may-tinh-xach-tay/mau-ram-ocung-khop-11-cpu-14-gpu",
                    "upc": "UPC-MOCK-2217", "text_no_link": "sai thong so ram"}, "ramspeed"),
    "fe_missing": ({"sku": "99022002", "slug": "dien-thoai/mau-b", "upc": "UPC-MOCK-2202",
                    "text_no_link": "khong hien thi dung luong pin"}, "batterycapacity"),
    "missing_unit": ({"sku": "99022014", "slug": "dien-thoai/mau-cpu-thieu-don-vi", "upc": "UPC-MOCK-2201",
                      "text_no_link": "sai thong so cpu"}, "cpuspeed"),
    "duplicate_unit": ({"sku": "99022015", "slug": "dien-thoai/mau-cpu-lap-don-vi", "upc": "UPC-MOCK-2201",
                        "text_no_link": "sai thong so cpu"}, "cpuspeed"),
    "value_mismatch": ({"sku": "99022003", "slug": "dien-thoai/mau-c", "upc": "UPC-MOCK-2203",
                        "text_no_link": "sai trong luong"}, "weight"),
    "be_missing": ({"sku": "99022004", "slug": "dien-thoai/mau-d", "upc": "UPC-MOCK-2204",
                    "text_no_link": "thieu trong luong"}, "weight"),
    "image_mismatch": ({"channel": "app", "go_images": True, "app_image_count": 1, "text_no_link": "sai ram",
                        "img_pairs": _pairs(("RAM", "6 GB"))}, "ram"),
    "image_missing": ({"channel": "app", "go_images": True, "app_image_count": 1, "text_no_link": "sai ram",
                       "img_pairs": _pairs(("Dung lượng pin", "4000 mAh"))}, "ram"),
    "unchecked": ({"sku": "99022008", "slug": "dien-thoai/mau-h", "text_no_link": "sai ram"}, "ram"),
}


@pytest.mark.parametrize("state", STATES)
def test_each_state_is_reached_and_is_red_when_its_branch_is_removed(state):
    over, prop = CASES[state]
    got = _cmp(**over)
    # Rule 4 (1.2.8): both_empty is classified in spec_rows / both_empty_rows and omitted from rows
    pool = "spec_rows" if state == "both_empty" else "rows"
    assert next(r["state"] for r in got[pool] if r["p"] == prop) == state, got[pool]
    if state == "both_empty":
        assert all(r["p"] != prop for r in got["rows"])
    if state == "ok":
        return
    params = {**STEPS["s02e_spec_compare"]["params"]}
    ders = []
    for d in params["derivations"]:
        if d["as"] == "spec_rows":
            expr, n = re.subn(r"'" + state + r"' if (.*?) else ", "", d["expr"])
            assert n >= 1, state
            d = {**d, "expr": expr}
        ders.append(d)
    mutated = _derive("s02e_spec_compare", _cmp_row(**over), {**params, "derivations": ders})
    assert next((r["state"] for r in mutated[pool] if r["p"] == prop), "gone") != state


def test_unchecked_also_names_an_unreadable_app_value_and_a_web_page_not_read():
    blur = _cmp(channel="app", go_images=True, app_image_count=1, text_no_link="sai ram", img_pairs=_pairs(("RAM", "")))
    assert _state(blur, "ram") == "unchecked" and blur["rows"][0]["img"] == "mờ, không đọc chắc"  # OQ-11 (a)
    noweb = _cmp(text_no_link="sai ram", fe_item={})
    assert _state(noweb, "ram") == "unchecked" and not noweb["fe_read"]


def test_values_are_normalised_sets_and_units_join_the_value():
    pim = _cmp(sku="99022007", slug="dien-thoai/mau-g", upc="UPC-MOCK-2207",
               text_no_link="sai thong so dung luong luu tru kich thuoc man hinh")
    assert [(r["pim"], r["fe"], r["state"]) for r in pim["rows"]] == [
        ("256 GB", "256 GB", "ok"), ("6,2 inch", "6.2 inch", "ok")]       # value + unit; «,» = «.»
    space = _cmp(sku="99022003", slug="dien-thoai/mau-c", upc="UPC-MOCK-2203", text_no_link="sai ram")
    assert _state(space, "ram") == "ok"                                   # «8 GB» = «8GB»
    order = _cmp(text_no_link="sai mang di dong")
    assert order["rows"][0]["fe"] == "5G, 4G, 3G, 2G" and _state(order, "network") == "ok"   # same set
    fewer = _cmp(sku="99022006", slug="dien-thoai/mau-f", upc="UPC-MOCK-2206", text_no_link="sai mang di dong")
    assert _state(fewer, "network") == "value_mismatch"                   # 4 PIM rows vs 3 web values
    nbsp = _cmp(text_no_link="sai ram", fe_item={"skuCode": "99022001", "groups": [{"groupName": "g", "attributes": [
        {"propertyName": "RAM", "displayName": "RAM", "values": [{"value": "8\u00a0gb"}]}]}]})
    assert _state(nbsp, "ram") == "ok"                    # NBSP, case, and a propertyName in another case
    option = _cmp(text_no_link="sai he dieu hanh")
    assert option["rows"][0]["pim"] == "Android 14"       # unit null ⇒ the option label, not its code


def test_fe_unit_joining_missing_unit_duplicate_unit_and_mismatch():
    """AD-27 (owner 2026-11-27, docs/estore-spec-unit.md): compare webDisplay (value + unit as FE
    HighlightSpecs renders) against pimDisplay (value + unit), classifying missing_unit, duplicate_unit,
    and value_mismatch clearly for AMS."""
    def _pair(pim_val: str, fe_val, *, prop: str = "cpuSpeed", label: str = "Tốc độ CPU tối thiểu",
              pim_unit: str | None = None, fe_unit: str | None = None, fe_disp=None):
        over = dict(
            text_no_link="",
            fe_item={"skuCode": "99022001", "groups": [{"groupName": "g", "attributes": [
                {"propertyName": prop, "displayName": label, "unit": fe_unit,
                 "values": [{"value": fe_val, "displayValue": fe_val if fe_disp is None else fe_disp}]}]}]},
            sku_item={"sku": "99022001", "attributeValues": [
                {"propertyName": prop, "propertyDisplayName": label,
                 "value": pim_val, "name": pim_unit or pim_val, "unit": pim_unit}]},
            upc_item={"attributeValues": []},
            tpl_items=None,
        )
        got = _cmp(**over)
        return next(r for r in got["rows"] if r["p"] == prop.lower()), got

    # 1. Web "2.3" + unit "GHz" vs PIM "2.3 GHz" => ok (and case-insensitive unit "Ghz")
    r_ok, _ = _pair("2.3", "2.3", pim_unit="GHz", fe_unit="GHz")
    assert (r_ok["state"], r_ok["fe"], r_ok["pim"]) == ("ok", "2.3 GHz", "2.3 GHz")
    assert _pair("2.3", "2.3", pim_unit="GHz", fe_unit="Ghz")[0]["state"] == "ok"
    assert _pair("2.3", "2.3 GHz", pim_unit="GHz", fe_unit=None)[0]["state"] == "ok"     # BE baked unit in value
    assert _pair("2.3 GHz", "2.3", pim_unit="GHz", fe_unit="GHz")[0]["state"] == "ok"     # PIM dedups unit
    # 2. Web "2.3" + unit null vs PIM "2.3 GHz" => missing_unit (Web thiếu đơn vị)
    r_miss, g_miss = _pair("2.3", "2.3", pim_unit="GHz", fe_unit=None)
    assert (r_miss["state"], r_miss["state_text"], r_miss["fe"]) == ("missing_unit", "Web thiếu đơn vị", "2.3")
    assert g_miss["n_mismatch"] == 1 and "Web thiếu đơn vị" in g_miss["mismatch_lines"][0]
    assert _pair("2.3", "2,3", pim_unit="GHz", fe_unit=None)[0]["state"] == "missing_unit"
    # 3. Web "2.3 GHz" + unit "GHz" vs PIM "2.3 GHz" => duplicate_unit (FE PDP renders "2.3 GHz GHz")
    r_dup, g_dup = _pair("2.3", "2.3 GHz", pim_unit="GHz", fe_unit="GHz")
    assert (r_dup["state"], r_dup["state_text"], r_dup["fe"]) == ("duplicate_unit", "Web lặp đơn vị", "2.3 GHz GHz")
    assert g_dup["n_mismatch"] == 1 and "Web lặp đơn vị" in g_dup["mismatch_lines"][0]
    # 4. Different unit or different value => value_mismatch
    assert _pair("2.4", "2.3 GHz", pim_unit="GHz", fe_unit=None)[0]["state"] == "value_mismatch"
    assert _pair("2.4", "2.3", pim_unit="GHz", fe_unit="GHz")[0]["state"] == "value_mismatch"
    assert _pair("2.4", "2.3", pim_unit="GHz", fe_unit=None)[0]["state"] == "value_mismatch"
    assert _pair("2.3", "2.3", pim_unit="GHz", fe_unit="MHz")[0]["state"] == "value_mismatch"
    # 5. Neither has valid unit => compare value only ("-" / "N/A" ignored as unit)
    assert _pair("6", "6", pim_unit=None, fe_unit=None)[0]["state"] == "ok"
    assert _pair("6", "8", pim_unit=None, fe_unit=None)[0]["state"] == "value_mismatch"
    assert _pair("2.3", "2.3", pim_unit="-", fe_unit=None)[0]["state"] == "ok"
    assert _pair("2.3", "2.3", pim_unit="N/A", fe_unit=None)[0]["state"] == "ok"
    # 6. FE bool -> Có/Không and displayValue with baked unit (real BFF rom shape)
    assert _pair("Có", True, prop="fastCharge", label="Sạc nhanh")[0]["state"] == "ok"
    assert _pair("256", "256", prop="rom", label="ROM", pim_unit="GB", fe_unit=None, fe_disp="256 GB")[0]["state"] == "ok"
    assert _pair("Android 14", "Android 15", prop="os", label="Hệ điều hành")[0]["state"] == "value_mismatch"


def test_the_sku_value_wins_over_the_upc_value_and_internal_attributes_are_not_compared():
    got = _cmp(sku="99022005", slug="dien-thoai/mau-e", upc="UPC-MOCK-2205", text_no_link="sai ram")
    assert got["rows"][0]["pim"] == "12 GB" and _state(got, "ram") == "value_mismatch"
    bug = _cmp(text_no_link="thieu thong so ky thuat")
    compared = {r["p"] for r in bug["rows"]}
    assert compared == {"ram", "rom", "screensize", "batterycapacity", "weight", "origin", "os", "network"}
    assert not {"inputvat", "boxlength", "boxweight", "chargingpower"} & compared   # AD-19 / R-4
    assert {"inputvat", "boxlength"} <= {x["p"] for x in bug["upc_rows"]}           # read, just not compared
    named = _cmp(text_no_link="sai thong so chat lieu")    # a named term that no spec carries ⇒ the web set
    assert {r["p"] for r in named["rows"]} == compared and named["named_props"] == []


def test_labels_come_from_the_template_and_fall_back_to_the_web_name():
    got = _cmp(text_no_link="sai ram")
    assert (got["rows"][0]["name"], got["rows"][0]["group"]) == ("RAM", "Cấu hình & Bộ nhớ")
    no_tpl = _cmp(text_no_link="sai xuat xu", tpl_items=None)
    assert (no_tpl["rows"][0]["name"], no_tpl["rows"][0]["group"]) == ("Xuất xứ", "Thiết kế & Trọng lượng")


def test_a_used_device_is_labelled_without_its_long_code():
    got = _cmp(sku="MDT-MOCK-2206-0001", used_device=True, text_no_link="sai ram")
    assert got["sku_label"] == "máy đổi trả" and "MDT-MOCK" not in got["pim_note"]
    assert "Chưa tìm thấy mã máy đổi trả trên PIM portal" in got["pim_note"]
    assert not any("MDT-MOCK" in str(v) for k, v in got.items() if k in (
        "spec_line", "mismatch_lines", "unchecked_lines", "sku_label", "pim_note", "default_note", "rows"))


# ── s02e: the ticket-level state ladder + one sentence per cause ─────────────────────────────

@pytest.mark.parametrize(("over", "state"), [
    ({"ticket_read": False, "has_ref": False, "has_monitor": False}, "ticket_unreadable"),
    ({"has_ref": False, "has_media": False, "has_monitor": False}, "need_input"),
    ({"has_spec_or_bug": False}, "need_input"),
    ({"has_media": False, "has_monitor": False}, "need_media"),
    ({"has_monitor": False}, "no_monitor"),
    ({"rPS": [{"index": 0, "status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}]},
     "lookup_error"),
    ({"image_errors": [{"file": "a.png", "why": "tải ảnh từ Jira lỗi (HTTP 500)"}]}, "lookup_error"),
    ({"upc_many": True}, "need_input"),
    ({"fe_item": {}}, "product_unresolved"),
    ({"upc_only": True, "upc_found": False}, "product_unresolved"),
    ({"channel": "app", "go_images": True, "app_image_count": 0}, "need_media"),
    ({}, "checked"),
])
def test_the_ticket_state_is_read_top_down(over, state):
    assert _cmp(**over)["state"] == state


@pytest.mark.parametrize(("report", "item", "line"), [
    ({"status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}, None,
     "Monitor chưa có quyền đọc SKU trên PIM portal."),
    ({"status": "failed", "error": "McpCallError: call failed, status: 403, response: {}"}, None,
     "Monitor chưa có quyền đọc SKU trên PIM portal."),
    ({"status": "failed", "reason": "http", "error": "McpCallError: x: call failed, status: 504, response: {}"},
     None, "Lỗi hệ thống khi đọc SKU trên PIM portal (HTTP 504)."),
    ({"status": "failed", "reason": "auth"}, None,
     "Phiên đăng nhập công ty của Monitor chưa sẵn sàng khi đọc SKU trên PIM portal."),
])
def test_each_lookup_error_is_one_sentence_naming_the_source(report, item, line):
    got = _cmp(rPS=[{"index": 0, **report}], iPS=[item])
    assert got["error_lines"] == [line]


def test_the_soft_variant_read_fails_only_on_a_session_or_permission_error():
    nf = _cmp(rVA=[{"index": 0, "status": "degraded"}], iVA=[{"tool_error": "http", "degraded": True}])
    assert nf["error_lines"] == []                   # its 404 = no product (product_unresolved), not a failure
    auth = _cmp(rVA=[{"index": 0, "status": "degraded"}], iVA=[{"tool_error": "sso_relogin", "degraded": True}])
    assert auth["state"] == "lookup_error"


def test_the_missing_input_sentences_one_per_cause():
    got = _cmp(has_ref=False, has_media=False)
    assert got["missing_lines"] == ["Ticket chưa có link trang sản phẩm hoặc mã SKU.",
                                    "Ticket chưa có ảnh chụp màn chi tiết sản phẩm."]
    upc = _cmp(upc_many=True, upc_in="UPC-MOCK-2208", upc_sku_count=3, upc_skus_text="1, 2, 3")
    assert upc["missing_lines"] == ["Ticket chỉ có mã UPC UPC-MOCK-2208 mà UPC này có 3 SKU (1, 2, 3) — chưa "
                                    "biết SKU cần kiểm."]
    heic = _cmp(channel="app", go_images=False, image_not_read=[{"file": "a.heic", "why": "chưa đọc được ảnh định "
                                                                 "dạng HEIC"}])
    assert heic["state"] == "need_media" and heic["media_lines"] == [
        "Ảnh đính kèm chưa có màn chi tiết sản phẩm trên App đọc được (a.heic: chưa đọc được ảnh định dạng HEIC)."]
    app = _cmp(channel="app", go_images=True, app_image_count=0, unusable_text="a.png: không phải màn chi tiết "
               "sản phẩm trên App")
    assert app["media_lines"] == ["Ảnh đính kèm chưa có màn chi tiết sản phẩm trên App đọc được (a.png: không phải "
                                  "màn chi tiết sản phẩm trên App)."]


# ── s03a: the conclusion table ───────────────────────────────────────────────────────────────

FACTS = {
    "ticket_unreadable": {"state": "ticket_unreadable"}, "need_input": {"state": "need_input"},
    "need_media": {"state": "need_media"}, "no_monitor": {"state": "no_monitor"},
    "lookup_error": {"state": "lookup_error"}, "product_unresolved": {"state": "product_unresolved"},
    "spec_mismatch": {"state": "checked", "n_compared": 3, "n_mismatch": 1, "n_unchecked": 1, "has_checked_result": True},
    "web_display_mismatch": {"state": "checked", "n_compared": 3, "n_mismatch": 0, "n_unchecked": 0, "n_display": 1,
                             "has_checked_result": True},
    "spec_match": {"state": "checked", "n_compared": 3, "n_mismatch": 0, "n_unchecked": 0, "has_checked_result": True},
    "spec_unchecked": {"state": "checked", "n_compared": 3, "n_mismatch": 0, "n_unchecked": 1, "has_checked_result": True},
    "manual_check": {"state": "checked", "n_compared": 0, "n_mismatch": 0, "n_unchecked": 0, "has_checked_result": False},
}


def test_each_fact_fires_exactly_one_rule_and_each_rule_is_red_when_removed():
    rules = STEPS["s03a_detect"]["params"]["rules"]
    # top-down, the catch-all last; lookup_error has three rules (#3227: a failed picture/claim read stops the verdict)
    assert [r["id"] for r in rules] == [
        "ticket_unreadable", "need_input", "need_media", "no_monitor", "lookup_error", "product_unresolved",
        "spec_mismatch", "web_display_mismatch", "lookup_error", "lookup_error", "spec_match", "spec_unchecked",
        "manual_check"]
    for want, fact in FACTS.items():
        full = {"n_compared": 0, "n_mismatch": 0, "n_unchecked": 0, "n_display": 0, "display_read_failed": False,
                "has_checked_result": False, **fact}
        assert _fires(rules, full) == [want], want
        assert _fires([r for r in rules if r["id"] != want], full) == [], want


def test_the_two_hand_offs_are_disjoint_and_cover_every_conclusion_but_the_stops():
    ask = STEPS["s03e_reply_handoff"]["guard"]
    w102 = STEPS["s03f_handoff"]["guard"]
    to_ask = set(re.findall(r"'([a-z_]+)'", ask))
    to102 = set(re.findall(r"'([a-z_]+)'", w102))
    assert to102 == {"spec_mismatch", "spec_unchecked", "spec_match", "web_display_mismatch"}
    assert to_ask == {"need_input", "need_media", "product_unresolved", "lookup_error"}
    assert not to_ask & to102
    assert set(FACTS) - to_ask - to102 == {"ticket_unreadable", "no_monitor", "manual_check"}


# ── s03d: sentences ──────────────────────────────────────────────────────────────────────────

NOTE = {"reason": "r", "sku_label": "99022001", "channel_label": "Web", "n_compared": 2, "n_ok": 1, "n_mismatch": 1,
        "n_unchecked": 0, "named_rows_n": 2, "table_pick_extra": 0, "unchecked_block": "", "unchecked_extra": 0,
        "mismatch_lines": ["RAM: PIM «8 GB», web «6 GB» — Web khác PIM."], "unchecked_lines": [],
        "ok_names": "", "error_lines": ["Lỗi hệ thống khi đọc SKU trên PIM portal (HTTP 504)."],
        "missing_lines": ["Ticket chưa có link trang sản phẩm hoặc mã SKU."],
        "media_lines": ["Ticket chưa có ảnh chụp màn chi tiết sản phẩm."], "product_line": "Không tìm thấy x.",
        "pim_note": "", "default_note": "", "typed_note": "", "evidence_ref": "minio://x",
        "reporter": "Nhân viên Mẫu 02", "reporter_name": "nv.mau02",
        "reported_summary": "thông số RAM, Trọng lượng",
        "wiki_table": "||Thông số||PIM||Web||Kết quả||\n|RAM|8 GB|6 GB|Web khác PIM|",
        "summary_line": "Đã đối chiếu 2 thông số: 1 khớp, 1 lệch."}


@pytest.mark.parametrize("check_id", ["spec_match", "need_input", "need_media", "product_unresolved", "lookup_error"])
def test_the_w1_04_sentences_greet_only_the_requester(check_id):
    got = _derive("s03d_ticket_note", {**NOTE, "check_id": check_id})
    assert got["reply_greeting"] == ("" if check_id == "lookup_error" else GREET)
    assert "[~reporter]" not in got["reply_greeting"]
    assert got["reporter"] is None and got["reporter_name"] is None
    assert got["reply_result"] and got["reply_cause"] and got["reply_action"]
    assert ("Monitor kiểm tra" in got["reply_action"]) == (check_id == "lookup_error")
    assert ("nhờ Monitor/AMS hỗ trợ mở lại" in got["reply_action"]) == (check_id == "spec_match")
    assert "1. Confirm" not in " ".join(str(got[k]) for k in ("reply_result", "reply_cause", "reply_action"))


def test_the_requester_greeting_uses_reporter_name_or_falls_back_cleanly():
    named = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_match", "reporter_name": "nv.mau09"})
    assert named["reply_greeting"] == "Dear anh/chị [~nv.mau09],"
    display = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_match", "reporter_name": "",
                                           "reporter": "Nhân viên Mẫu 02"})
    assert display["reply_greeting"] == "Dear anh/chị Nhân viên Mẫu 02,"
    empty = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_match", "reporter_name": "", "reporter": ""})
    assert empty["reply_greeting"] == "Dear anh/chị,"
    none_ = _derive("s03d_ticket_note", {**NOTE, "check_id": "need_media", "reporter_name": None, "reporter": None})
    assert none_["reply_greeting"] == "Dear anh/chị,"


def test_the_ticket_note_lists_each_spec_and_never_tells_ams_what_to_do():
    mis = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_mismatch"})
    assert "Requester báo: thông số RAM, Trọng lượng\nSKU: 99022001" in mis["ticket_note"]
    assert "||Thông số||PIM||Web||Kết quả||\n|RAM|8 GB|6 GB|Web khác PIM|" in mis["ticket_note"]
    assert "AMS" not in mis["ticket_note"] and "chuyển PL" not in mis["ticket_note"]
    vague = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_mismatch", "named_rows_n": 0,
                                         "reported_summary": "không xác định được thông số requester nêu (đối chiếu toàn bộ thông số của SKU)"})
    assert "Không xác định được thông số requester nêu" in vague["ticket_note"]
    unc = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_unchecked", "n_compared": 1, "n_ok": 0,
                                       "n_mismatch": 0, "n_unchecked": 1, "wiki_table": "",
                                       "unchecked_block": "Thông số chưa đối chiếu được:\n- RAM: PIM «—», Web «8 GB» — Chưa đối chiếu được (chưa tìm thấy SKU trên PIM portal).",
                                       "summary_line": "Đã đối chiếu 1 thông số: 0 khớp, 0 lệch, 1 chưa đối chiếu được.",
                                       "unchecked_lines": ["RAM: x."],
                                       "pim_note": " Chưa tìm thấy SKU 1 trên PIM portal."})
    assert "Thông số chưa đối chiếu được:" in unc["ticket_note"] and "Chưa tìm thấy SKU 1" in unc["ticket_note"]
    assert "||Thông số||" not in unc["ticket_note"]
    assert "AMS" not in unc["ticket_note"]
    ok_note = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_match", "n_compared": 2, "n_ok": 2, "n_mismatch": 0})["ticket_note"]
    assert "Requester báo: thông số RAM, Trọng lượng\nSKU: 99022001\nKết luận: Khớp 2/2 thông số giữa PIM portal và trang Web." == ok_note
    assert "AMS" not in ok_note and "||Thông số||" not in ok_note


# ── s02e on a real-size product page (AD-25): no list is looped inside a loop over itself ──────

def _big_page(n=320, app=False):
    """n specs on the web page (40 of them listed twice), PIM and the template; every 7th differs."""
    props = [f"Spec{i:03d}" for i in range(n)]
    label = {p: f"thong so {i:03d}" for i, p in enumerate(props)}
    attrs = [{"propertyName": p, "displayName": label[p],
              "values": [{"value": v, "displayValue": v} for v in ["9" if i % 7 == 0 else str(i)]]}
             for i, p in enumerate(props)]
    attrs += attrs[:40]                                           # the page repeats 40 specs
    row = _cmp_row(
        fe_item={"skuCode": "99022001", "groups": [{"groupName": f"Nhóm {g}", "attributes": attrs[g::4]}
                                                   for g in range(4)]},
        sku_item={"sku": "99022001", "attributeValues": [
            {"propertyName": p, "propertyDisplayName": label[p], "value": str(i), "name": "", "unit": ""}
            for i, p in enumerate(props)]},
        upc_item={"attributeValues": []},
        tpl_items=[{"items": [{"items": [{"label": "Nhóm T", "list": [
            {"propertyName": p, "label": label[p], "groupName": "G"} for p in props]}]}]}])
    if app:
        row.update(channel="app", go_images=True, app_image_count=3, img_pairs=_pairs(
            *[(label[p], str(i + (1 if i % 2 else 0))) for i, p in enumerate(props[:24])]))
    return props, row


def test_a_page_of_320_specs_with_repeats_is_compared_within_the_engine_ceiling():
    props, row = _big_page()
    got = _derive("s02e_spec_compare", row)                       # the live run stopped at fe_props
    assert len(got["fe_list"]) == 360 and len(got["fe_props"]) == 320
    firsts = [p.lower() for g in range(4) for p in ([f"Spec{i:03d}" for i in range(320)] + props[:40])[g::4]]
    assert got["fe_props"] == list(dict.fromkeys(firsts))         # first appearance, in page order
    assert [r["p"] for r in got["rows"]] == got["fe_props"] and got["n_compared"] == 320
    wrong = {f"spec{i:03d}" for i in range(0, 320, 7)} - {"spec009"}   # 9 == 9
    assert {r["p"] for r in got["rows"] if r["state"] == "value_mismatch"} == wrong
    assert got["n_mismatch"] == len(wrong) and got["state"] == "checked"
    assert next(r for r in got["rows"] if r["p"] == "spec001")["name"] == "thong so 001"


def test_app_pictures_on_a_page_of_320_specs_stay_within_the_engine_ceiling():
    _props, row = _big_page(app=True)
    got = _derive("s02e_spec_compare", row)
    seen = {m["p"]: [pr["value"] for pr in m["pairs"]] for m in got["img_matches"] if m["pairs"]}
    assert seen == {f"spec{i:03d}": [str(i + (1 if i % 2 else 0))] for i in range(24)}
    by = {r["p"]: r["state"] for r in got["rows"]}
    assert by["spec001"] == "image_mismatch" and by["spec002"] == "ok" and len(got["rows"]) == 320


# #3227 display read: lists that are scanned more than once per element, all small by construction (vision schema = 8 label/value
# slots per picture; claim cases = the sentences of one ticket; spec forms of one product) or scanned in sequence, not nested.
BOUNDED_RESCANS_3227 = {("s00i_claims", "forms"), ("s01i2_web_specs", "pairs2"), ("s01i2_web_specs", "pairs4"),
                        ("s02g2_case_class", "sysv"), ("s02g_display_check", "web_disp"), ("s02g_display_check", "cl_ok"),
                        ("s03d_ticket_note", "disp_rows")}


def test_no_inc022_derivation_scans_a_list_inside_a_loop_over_the_same_list():
    """The shape that broke: `… for x in col['A'] … [… for y in col['A'] …]` is O(n²) in the engine's count."""
    for step_id, step in STEPS.items():
        for d in (step.get("params") or {}).get("derivations") or []:
            for name in set(re.findall(r" in col\['(\w+)'\]", d["expr"])):
                hits = len(re.findall(r" for [\w, ]+ in (?:enumerate\()?\(?col\['" + name + r"'\]", d["expr"]))
                assert hits <= 1 or name in ("fe_idx", "pim_idx", "pv_by", "fv_by", "fd_by") \
                    or (step_id, name) in BOUNDED_RESCANS_3227, (step_id, d["as"], name)


# ── AD-28 (1.2.5): dynamic label/group matching, both_empty, PL ICT2.1, Jira wiki table ──

def test_url_stripping_and_dynamic_laptop_ram_storage_matching():
    gate = _gate(
        summary="Web/App FPTShop – Trang chi tiết sản phẩm thiếu thông số kỹ thuật (mẫu)",
        description="Trang https://fptshop.com.vn/may-tinh-xach-tay/mau-ram-ocung-khop-11-cpu-14-gpu?sku=99022017 "
                    "trên web thiếu thông số RAM và ổ cứng (mẫu).",
    )
    assert gate["channel"] == "web" and "cpu" not in gate["text_no_link"] and "gpu" not in gate["text_no_link"]
    laptop = dict(sku="99022017", slug="may-tinh-xach-tay/mau-ram-ocung-khop-11-cpu-14-gpu", upc="UPC-MOCK-2217")
    both = _cmp(**laptop, text_no_link=gate["text_no_link"])
    assert both["named_props"] == ["ramcapacity", "ramtype", "ramspeed", "harddrivecapacity", "harddrivetype"]
    ram_only = _cmp(**laptop, text_no_link="sai thong so ram va bo nho ram")
    # Rule 4 (1.2.8): ramspeed is both_empty -> dropped from rows, ok_summary, wiki_table, totals
    assert [r["p"] for r in ram_only["rows"]] == ["ramcapacity", "ramtype"]
    assert ram_only["n_mismatch"] == 0 and ram_only["n_both_empty"] == 0 and ram_only["n_both_empty_dropped"] == 1
    for term in ("o cung", "ssd", "hdd", "luu tru", "bo nho trong", "rom"):
        sto = _cmp(**laptop, text_no_link=f"thieu {term}")
        assert [r["p"] for r in sto["rows"]] == ["harddrivecapacity", "harddrivetype"], term
        assert sto["n_mismatch"] == 0
    phone = _cmp(text_no_link="thieu o cung")
    assert [r["p"] for r in phone["rows"]] == ["rom"] and phone["rows"][0]["state"] == "ok"


def test_dynamic_matching_on_water_purifier_specs_group_synonyms_and_vague_fallback():
    wp = dict(sku="99022020", slug="may-loc-nuoc/mau-may-loc-nuoc-kg11a6", upc="UPC-MOCK-2220")
    two = _cmp(**wp, text_no_link="may loc nuoc kangaroo kg11a6 thieu cong suat va kich thuoc, kem anh chup man hinh")
    assert two["named_props"] == ["dimensions", "power"] and two["n_compared"] == 2 and two["n_mismatch"] == 2
    grp = _cmp(**wp, text_no_link="may loc nuoc thieu thong so co ban")
    assert grp["named_props"] == ["filtertype", "voltage", "power"] and grp["n_compared"] == 3 and grp["n_mismatch"] == 1
    assert "|Loại máy lọc|" not in grp["wiki_table"] and "|Công suất|580 W|—|Web không hiển thị|" in grp["wiki_table"]
    syn = _cmp(**wp, text_no_link="may loc nuoc sai kich co va khoi luong")
    assert syn["named_props"] == ["dimensions", "weight"] and syn["n_compared"] == 2 and syn["n_mismatch"] == 1
    vague = _cmp(**wp, text_no_link="may loc nuoc thieu thong so ky thuat")
    assert vague["named_props"] == [] and vague["n_compared"] == 7 and vague["n_mismatch"] == 2
    assert len(vague["table_lines"]) == 2 and "|Xuất xứ|" not in vague["wiki_table"]
    assert vague["reported_summary"] == "chưa nêu tên thông số cụ thể"
    assert vague["expanded_scope"] == "toàn bộ thông số của SKU"


def test_both_empty_is_never_be_missing_or_mismatch():
    got = _cmp(
        text_no_link="sai ram",
        fe_item={"skuCode": "99022017", "groups": [{"groupName": "RAM", "attributes": [
            {"propertyName": "ramSpeed", "displayName": "Tốc độ RAM", "unit": None, "values": []}]}]},
        sku_item={"sku": "99022017", "attributeValues": [
            {"propertyName": "ramSpeed", "propertyDisplayName": "Tốc độ RAM", "value": "", "name": "", "unit": None}]},
        upc_item={"attributeValues": []}, tpl_items=None,
    )
    # Rule 4 (1.2.8): both_empty is omitted from rows / wiki_table / ok_lines / totals,
    # tracked in both_empty_named_names -> spec_match short sentence (no empty table / PNG).
    assert got["rows"] == [] and got["wiki_table"] == "" and got["ok_lines"] == []
    assert got["n_mismatch"] == 0 and got["n_both_empty"] == 0 and got["n_compared"] == 0
    assert got["both_empty_named_names"] == ["Tốc độ RAM"] and got["has_checked_result"] is True
    rules = STEPS["s03a_detect"]["params"]["rules"]
    assert _fires(rules, {"state": got["state"], "n_compared": got["n_compared"],
                          "n_mismatch": got["n_mismatch"], "n_unchecked": got["n_unchecked"], "n_display": 0,
                          "display_read_failed": False, "has_checked_result": got["has_checked_result"]}) == ["spec_match"]


def test_conclusion_pl_and_per_spec_sentences_in_ticket_note_and_w1_04_reply():
    concl_rows = next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == "ams_w4_conclusions")["rows"]
    wiki = ("||Thông số||PIM||Web||Kết quả||\n"
            "|Dung lượng ổ cứng|512 GB|—|Web không hiển thị|")
    base = {**NOTE, "conclusions_cfg": concl_rows, "project_key": "FADS",
            "evidence_filename": "inc-02-2-evidence-run_001.png",
            "reported_summary": "RAM, ổ cứng", "wiki_table": wiki,
            "summary_line": "Đã đối chiếu 2 thông số: 1 khớp, 1 lệch."}
    mis = _derive("s03d_ticket_note", {**base, "check_id": "spec_mismatch", "n_compared": 2, "n_ok": 1, "n_mismatch": 1})
    assert mis["conclusion_pl"] == "ICT2.1" and mis["evidence_files"] == []
    assert mis["handoff_skip_narrative"] is True
    assert "||Thông số||PIM||Web||Kết quả||" in mis["ticket_note"]
    assert "|Dung lượng ổ cứng|512 GB|—|Web không hiển thị|" in mis["ticket_note"]
    assert "|Dung lượng RAM|" not in mis["ticket_note"]
    assert "Chi tiết đầy đủ trong ảnh đính kèm." in mis["ticket_note"]
    assert "(PL ICT2.1)" in mis["ticket_note"]
    unc = _derive("s03d_ticket_note", {**base, "check_id": "spec_unchecked", "n_compared": 1, "n_ok": 0,
                                       "n_mismatch": 0, "n_unchecked": 1, "wiki_table": "",
                                       "unchecked_block": "Thông số chưa đối chiếu được:\n- RAM: PIM «—», Web «8 GB» — Chưa đối chiếu được (chưa tìm thấy SKU trên PIM portal).",
                                       "summary_line": "Đã đối chiếu 1 thông số: 0 khớp, 0 lệch, 1 chưa đối chiếu được.",
                                       "unchecked_lines": ["RAM: x."]})
    assert unc["conclusion_pl"] == "ICT2.1" and unc["evidence_files"] == []
    assert unc["handoff_pl_classify_only"] is True and unc["handoff_reply_only"] is False  # #3037
    typed = _derive("s03d_ticket_note", {**base, "check_id": "spec_unchecked", "pl_in": "ICT5"})
    assert typed["handoff_pl"] == "ICT5" and typed["handoff_pl_classify_only"] is False  # team
    assert unc["handoff_skip_narrative"] is True
    ok = _derive("s03d_ticket_note", {**base, "check_id": "spec_match", "n_compared": 2, "n_ok": 2, "n_mismatch": 0})
    assert ok["conclusion_pl"] == "ICT2.1" and ok["handoff_pl_classify_only"] is True
    assert ok["handoff_reply_only"] is True and ok["handoff_reply_to_testing"] is True
    assert ok["reply_greeting"] == GREET
    assert "||Thông số||" not in ok["reply_cause"] and "||Thông số||" not in ok["reply_text"]
    assert "Đã đối chiếu 2 thông số: 2 khớp." in ok["reply_cause"]
    assert "Chi tiết trong ảnh đính kèm." in ok["reply_cause"] and "Chi tiết trong ảnh đính kèm." in ok["reply_text"]
    assert "Nguyên nhân:" not in ok["reply_text"] and "mở lại ticket" in ok["reply_text"]
    assert ok["evidence_files"] == [] and ok["has_evidence"] is True
    err = _derive("s03d_ticket_note", {**base, "check_id": "lookup_error"})
    assert err["evidence_files"] == [] and err["reply_greeting"] == ""


def test_w1_02_and_w1_04_preserve_jira_wiki_table_markup_and_newlines():
    """Verify W1-02 (s02e_transform) keeps mismatch Jira wiki table intact and W1-04 (s01b_reply_check)
    renders concise table-free spec_match reply cleanly."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    w1 = load_pack("ams-w1-ticket-coordination")
    w104_step = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_04"
                     for s in w["definition"]["steps"] if s["id"] == "s01b_reply_check")
    ok = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_match", "n_compared": 2, "n_ok": 2, "n_mismatch": 0,
                                      "evidence_filename": "inc-02-2-evidence-run_001.png"})
    row4 = {k: None for k in w104_step["inputs"]["rows"][0]}
    row4.update({"issue_key": "FADS-9999", "result": ok["reply_result"], "cause": ok["reply_cause"],
                 "requester_action": ok["reply_action"], "keep_status": True, "greeting": ok["reply_greeting"]})
    out4 = asyncio.run(derive_column.execute(w104_step["params"], pd.DataFrame([row4]), OpContext(expr=ExprEngine()))).iloc[0]
    assert out4["ready"] == 1 and out4["leaks"] == []
    assert "||Thông số||" not in out4["reply_text"]
    assert "Đã đối chiếu 2 thông số: 2 khớp. Chi tiết trong ảnh đính kèm." in out4["reply_text"]
    w102_step = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_02"
                     for s in w["definition"]["steps"] if s["id"] == "s02e_transform")
    mis = _derive("s03d_ticket_note", {**NOTE, "check_id": "spec_mismatch"})
    row2 = {k: None for k in w102_step["inputs"]["rows"][0]}
    row2.update({"ticket_note": mis["ticket_note"]})
    out2 = asyncio.run(derive_column.execute(
        {"column_formats": {}, "derivations": [d for d in w102_step["params"]["derivations"]
                                               if d["as"] in ("note_text", "ticket_note_block", "has_note")]},
        pd.DataFrame([row2]), OpContext(expr=ExprEngine()),
    )).iloc[0]
    assert out2["has_note"] and "||Thông số||PIM||Web||Kết quả||\n|RAM|8 GB|6 GB|Web khác PIM|" in out2["ticket_note_block"]
