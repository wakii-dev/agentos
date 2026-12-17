"""#3228 — wf_ams_inc_11_1 2.13.0: an image of ANOTHER order of the same ticket does not count for this order.

Reproduced on CI 2026-12-15 (run_20e01443f3054cfe, VADS-35717, 2 orders): both attached images show order 1 (short code
7566770) + Pay_Core.00908; order 2 got classes ['err','err'] (an error image without a code counts for every order, #3127),
``missing`` was [] and the ticket went to RSA. Now the gate runs ONE code matcher for [this order] + the ticket's other
orders (``s00d0_gate_rows.ticket_codes`` <- ``s00b_ticket_facts.codes``): an image without this order's code that carries a
sibling's code is ``sibling_order`` (not err, not other_order).
Real expression engine on the shipped packs (finished AND overlay); the real run's reads, customer data masked."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._ams_3018_gate import AGG, aggregate
from services.tests.test_ams_2700_inc11_image_gate import _ENGINE, _HEAD, _PACKS, FIX, OTHER, _ex, _pack, _ran, _steps, run_gate
from services.tests.test_ams_3018_inc11_w2_many_orders import _run

_REAL = json.loads((Path(__file__).parent / "fixtures" / "ams_3228" / "run_20e01443f3054cfe_gate.json").read_text("utf-8"))
O1, O2 = _REAL["codes"]  # 58002100081796717566770 / 58002386961794978467564
O3 = "58002386961794978461111"
SIB_LABEL = "ảnh của đơn khác trong ticket"
RAWS = [r["raw"] for r in _REAL["reads"]]  # both show order 1 (7566770) + Pay_Core.00908
_OVERLAY = _PACKS / "authoring" / "ams-w2-order-payment-investigation.json"
ERR = "\n⚠ Pay_Core.00908 X\n"
PAD = "Thông tin thanh toán Nhà cung cấp Tiệm Chủng Long Châu Giao dịch hết hạn sau\n"


def rows(reads, codes, ex="ran", pack=None, **kw) -> list[dict]:
    """The s00d rows of a ticket: one per order, ``ticket_codes`` = the other orders (as s00d0 hands them)."""
    return [run_gate(reads, ex=ex, pack=pack, order_code=c, ticket_codes=[x for x in codes if x != c],
                     original_lookup=[{"order_code": c}], original_lookup_code=[], **kw) for c in codes]


def _classes(rs: list[dict]) -> list[list[str]]:
    return [r["classes"] for r in rs]


def _vision(code: str, status: str = "verified") -> list[dict]:
    return _ex(order_code=(code, status))


# ── 1: the real run ────────────────────────────────────────────────────────────────────────────────────


def test_vads_35717_real_run_order_two_is_not_served_by_the_images_of_order_one():
    rs = rows(RAWS, [O1, O2], ex=_REAL["ex"])
    assert _classes(rs) == [["err", "err"], ["sibling_order", "sibling_order"]]
    assert [r["has_other"] for r in rs] == [0, 0] and rs[1]["class_summary"].count(SIB_LABEL) == 2
    out = aggregate(rs)
    assert out["kinds"] == ["err", "err"] and out["missing"] == [O2] and out["verdict"] == "clear"
    assert out["lookup"] == [] and out["lookup_code"] == []
    assert O2 in out["reply_body"] and O1 not in out["reply_body"] and out["image_check"] == f"Chưa thấy ảnh thông báo lỗi của đơn {O2}"
    assert out["has_other"] == 0 and out["other_code"] == ""


def test_the_s00d0_row_carries_the_other_orders_of_the_ticket_from_the_one_source():
    step = _steps(_pack())["s00d0_gate_rows"]
    assert step["inputs"]["rows"][0]["codes"] == "${s00b_ticket_facts.rows_derived.0.codes}"
    col = {"codes": [O1, O2, O3], "go": 1, "lookup": [], "lookup_code": [], "summary": "", "description": "", "reporter_name": "",
           "reporter": "", "reads": [], "ex": [], "fetch_failed": [], "ocr_unread": [], "not_read": [], "images_over": 0, "clips": []}
    for d in step["params"]["derivations"]:
        col[d["as"]] = _ENGINE.evaluate(d["expr"], {**col, "col": col})
    assert [o["ticket_codes"] for o in col["orders"]] == [[O2, O3], [O1, O3], [O1, O2]]
    col["codes"] = [O1]
    assert _ENGINE.evaluate(step["params"]["derivations"][0]["expr"], {**col, "col": col})[0]["ticket_codes"] == []


# ── 2-5: the rules that must stay ──────────────────────────────────────────────────────────────────────


def test_a_popup_without_any_order_code_still_counts_for_every_order():  # #3127
    rs = rows([FIX["m2_popup_error"]], [O1, O2])
    assert _classes(rs) == [["err"], ["err"]] and aggregate(rs)["verdict"] == "pass"


def test_an_image_showing_both_orders_and_the_error_is_an_error_image_for_both():
    rs = rows([RAWS[0] + "\n| Mã đơn | 8467564 |"], [O1, O2])
    assert _classes(rs) == [["err"], ["err"]] and aggregate(rs)["verdict"] == "pass"


def test_a_one_order_ticket_is_unchanged():
    rs = rows(RAWS, [O1], ex=_REAL["ex"])
    assert _classes(rs) == [["err", "err"]] and rs[0]["verdict"] == "pass" and aggregate(rs)["verdict"] == "pass"
    old = run_gate(RAWS, ex=_REAL["ex"], order_code=O1, ticket_codes=[], original_lookup=[{"order_code": O1}], original_lookup_code=[])
    assert old["classes"] == rs[0]["classes"] and old["reply_body"] == rs[0]["reply_body"] and old["note"] == rs[0]["note"]


def test_the_full_code_of_order_one_is_a_sibling_not_another_order():
    img = "<!-- page: 1 -->\n" + PAD + "| Mã đơn | " + O1 + " |" + ERR
    rs = rows([img], [O1, O2])
    assert _classes(rs) == [["err"], ["sibling_order"]]
    assert rs[1]["has_other"] == 0 and rs[1]["other_code"] == "" and rs[1]["verdict"] == "clear"
    assert aggregate(rs)["missing"] == [O2]
    # without the sibling list the same image is the old «another order» of #2915 for order 2
    alone = run_gate([img], order_code=O2, ticket_codes=[], original_lookup=[{"order_code": O2}], original_lookup_code=[])
    assert alone["classes"] == ["other_order"] and alone["other_code"] == O1


# ── the design review's extra cases ────────────────────────────────────────────────────────────────────


def test_a_sibling_read_only_by_vision_is_a_sibling():
    img = "<!-- page: 1 -->\n" + PAD + "Mã đơn hàng\n" + ERR  # the code is not in the OCR lines
    rs = rows([img], [O1, O2], ex=_vision("7566770"))
    assert _classes(rs) == [["err"], ["sibling_order"]]
    unv = rows([img], [O1, O2], ex=_vision("7566770", "unverified"))
    assert _classes(unv) == [["err"], ["err"]]  # an unverified read proves nothing: the old rule


def test_a_sibling_short_code_at_the_start_of_a_line_is_not_another_order():
    img = _HEAD.format(line="7566770 Hoàn tất") + ERR
    rs = rows([img], [O1, O2], ex=_vision("7566770"))
    assert _classes(rs) == [["err"], ["sibling_order"]] and rs[1]["other_heads"] == []
    alone = run_gate([img], ex=_vision("7566770"), order_code=O2, ticket_codes=[], original_lookup=[], original_lookup_code=[])
    assert alone["classes"] == ["other_order"]  # t_head: what the sibling list removes


def test_a_sibling_code_next_to_a_foreign_order_is_still_another_order():
    img = "<!-- page: 1 -->\n" + PAD + O1 + "\n" + OTHER + ERR
    rs = rows([img], [O1, O2])
    assert _classes(rs) == [["err"], ["other_order"]] and rs[1]["other_code"] == OTHER
    assert aggregate(rs)["verdict"] == "clear"


def test_two_orders_sharing_a_short_suffix_stay_ambiguous_and_both_get_the_image():
    twin = "58002199991796997566770"  # same last 7 digits as O1
    rs = rows(RAWS, [O1, twin], ex=_REAL["ex"])
    assert _classes(rs) == [["err", "err"], ["err", "err"]] and rs[1]["m_keep"] == [1, 0] and aggregate(rs)["verdict"] == "pass"


def test_three_orders_and_the_image_of_order_one_ask_for_orders_two_and_three():
    out = aggregate(rows(RAWS, [O1, O2, O3], ex=_REAL["ex"]))
    assert out["missing"] == [O2, O3] and out["verdict"] == "clear" and out["kinds"] == ["err", "err"]
    assert f"các đơn {O2}, {O3}" in out["reply_body"] and O1 not in out["reply_body"]


def test_a_new_image_of_order_two_completes_the_ticket():
    new = "<!-- page: 1 -->\n" + PAD + "| Mã đơn | 8467564 |" + ERR
    rs = rows(RAWS + [new], [O1, O2], ex=_REAL["ex"] + _ran(1))
    assert _classes(rs) == [["err", "err", "sibling_order"], ["sibling_order", "sibling_order", "err"]]
    out = aggregate(rs, new_files=["2.png"])
    assert out["missing"] == [] and out["verdict"] == "pass" and out["has_other"] == 0
    assert rs[0]["note"] == "" and rs[1]["note"] == ""  # a sibling image adds no «Xem lại ảnh» note on a pass


def test_the_same_image_again_is_the_same_ask():
    out = aggregate(rows(RAWS, [O1, O2], ex=_REAL["ex"]))
    facts = [_run("s00d1_gate_facts", r)["fact"] for r in rows(RAWS, [O1, O2], ex=_REAL["ex"])]
    row = {"go": 1, "orders_label": f"các đơn {O1}, {O2}", "in_lookup": [], "in_lookup_code": [], "facts": facts, "new_files": None,
           "ask_at": "2026-12-15T10:00:00.000+0700", "asked_body": out["reply_body"], "talk_after_ask": 0, "fresh_ids": [],
           "mismatch": 0, "mm_body": "", "mm_same": 0}
    assert _run(AGG, row)["same_ask"] == 1
    assert _run(AGG, {**row, "talk_after_ask": 1})["same_ask"] == 0


# ── one matcher: this order's own match and its match as a sibling are the same rules ──────────────────


@pytest.mark.parametrize("img, ex", [
    (RAWS[0], _REAL["ex"][:1]),                                            # short suffix in the lines + vision
    ("<!-- page: 1 -->\n" + PAD + O1 + ERR, "ran"),                        # full code
    ("<!-- page: 1 -->\n" + PAD + "5800210008 1796717566770" + ERR, "ran"),  # full code split by a space
    ("<!-- page: 1 -->\n" + PAD + "Mã đơn hàng" + ERR, _vision("7566770")),  # vision only
    ("<!-- page: 1 -->\n" + PAD + "Mã đơn hàng" + ERR, _vision("7566770", "unverified")),
    ("<!-- page: 1 -->\n" + PAD + "7566771" + ERR, "ran"),                 # one digit off
    (FIX["m2_popup_error"], "ran"),                                        # no code
])
def test_own_match_and_sibling_match_are_the_same_derivation(img, ex):
    own = run_gate([img], ex=ex, order_code=O1, ticket_codes=[], original_lookup=[], original_lookup_code=[])
    sib = run_gate([img], ex=ex, order_code=O2, ticket_codes=[O1], original_lookup=[], original_lookup_code=[])
    assert own["t_so_exact"] == sib["t_hit_m"][1] and own["t_hit_m"] == [own["t_so_exact"]]


# ── the overlay carries the same change ────────────────────────────────────────────────────────────────


def test_the_overlay_carries_the_same_change_and_the_new_label():
    ov = json.loads(_OVERLAY.read_text("utf-8"))
    o, f = ov["workflows"]["wf_ams_inc_11_1"]["steps"], _steps(_pack())
    for sid in ("s00d0_gate_rows", "s00d_image_gate"):
        assert o[sid]["params"]["derivations"] == f[sid]["params"]["derivations"], sid
    assert ov["pack"]["_comment"][0] == _pack()["_comment"][0] and "#3228" in _pack()["_comment"][0]
    labels = next(d["expr"] for d in f["s00d_image_gate"]["params"]["derivations"] if d["as"] == "class_labels")
    assert "'sibling_order': '" + SIB_LABEL + "'" in labels
