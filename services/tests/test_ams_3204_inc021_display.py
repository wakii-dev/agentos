"""#3204 (spec ams-inc-02-1-aegis, FADS-53869; design display-read-design-v5) — wf_ams_inc_02_1 1.7.0:
the requester's claim text and attached pictures can conclude ``web_display_mismatch`` (PL ICT2.1,
handed to W1-02).

Everything runs the SHIPPED expressions on the real engine (``column_derive`` / ``rule_table_decision``
conditions / the real W1-02 comment builder). The model is never called: a claim / a vision read is a
dict given to the step that consumes it. Offline, no DB. Each test names the design item it pins
(T-01 … T-11); the "red when reverted" proof is the run against the 1.6.2 pack recorded in the MR.
"""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.workforce_seed import load_pack
from services.tests.test_ams_2321_inc021_monitor import (
    PACK_ID, _derive, _fires, _steps, _wf,
)
from services.tests.test_ams_2321_inc021_monitor import _facts_row as _facts_row_shipped
from services.tests.test_ams_2389_inc022_v129_comment_evidence import _render_w102
from services.tests.test_ams_3188_inc021_uncollected import _chain, _records

STEPS = _steps()
RULES = STEPS["s08a_detect"]["params"]["rules"]
COD_LABEL = "Thanh toán khi nhận hàng"
DEP_LABEL = "Số tiền cần đặt cọc"


# ── T-01: s08a — 17 rules, exactly one fires on every cell of the grid, 80/80 mutants caught ──────
STATES = ("ticket_unreadable", "need_media", "need_input", "no_monitor", "lookup_error", "checked")
FLAGS = ("positive_payment_error", "input_missing", "has_promo", "payment_unverified", "display_mismatch",
         "promo_found", "promo_loaded_on_web", "promo_condition_ok", "claim_read_failed")
GRID = [{"state": s, **dict(zip(FLAGS, v, strict=True))}
        for s in STATES for v in itertools.product((False, True), repeat=len(FLAGS))]


def _oracle(f: dict) -> str:
    """The decision written from the design (§4.3), not read from the pack."""
    if f["state"] != "checked" and f["state"] != "lookup_error":
        return f["state"]
    if f["positive_payment_error"]:
        return "payment_error_logged"
    if f["state"] == "lookup_error":
        return "lookup_error"
    if f["input_missing"]:
        return "input_unresolved"
    if not f["has_promo"]:
        if f["display_mismatch"]:
            return "web_display_mismatch"
        return "lookup_error" if (f["payment_unverified"] or f["claim_read_failed"]) else "config_ok"
    if not f["promo_found"]:
        return "promo_not_found"
    if not f["promo_loaded_on_web"]:
        return "promo_not_loaded_on_web"
    if not f["promo_condition_ok"]:
        return "promo_condition_mismatch"
    if f["display_mismatch"]:
        return "web_display_mismatch"
    return "lookup_error" if f["claim_read_failed"] else "config_ok"


def _fired(rules: list[dict], frame: pd.DataFrame) -> list[list[str]]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    out: list[list[str]] = [[] for _ in range(len(frame))]
    for r in rules:
        for i, hit in enumerate(conditions_mask(frame, r["conditions"], r.get("match") or "all")):
            if hit:
                out[i].append(r["id"])
    return out


def test_t01_s08a_has_17_rules_and_exactly_one_fires_on_all_3072_cells():
    assert len(RULES) == 17 and sum(len(r["conditions"]) for r in RULES) == 80
    assert len(GRID) == 3072
    fired = _fired(RULES, pd.DataFrame(GRID))
    wrong = [(g, got) for g, got in zip(GRID, fired, strict=True) if got != [_oracle(g)]]
    assert not wrong, wrong[:3]


def _mutants():
    for ri, rule in enumerate(RULES):
        for ci, cond in enumerate(rule["conditions"]):
            mutated = json.loads(json.dumps(RULES))
            c = mutated[ri]["conditions"][ci]
            if isinstance(c["value"], bool):
                c["value"] = not c["value"]
            elif c["op"] == "in":
                c["value"] = c["value"][:1]
            else:
                c["value"] = "lookup_error" if c["value"] == "checked" else "checked"
            yield ri, ci, mutated


def test_t01_every_one_of_the_80_conditions_is_pinned_by_the_grid():
    frame = pd.DataFrame(GRID)
    base = _fired(RULES, frame)
    survived = [(RULES[ri]["id"], RULES[ri]["conditions"][ci]) for ri, ci, m in _mutants()
                if _fired(m, frame) == base]
    assert not survived, survived


# ── helpers: the claim step (s00i) and the picture step (s00n) ────────────────────────────────────
def _claims(*slots: dict, status: str = "ok") -> dict:
    """``s00i_claims`` on the model's answer: ``slots`` = claim_1.., each {label, shown, symptom, ctx, where, quote}."""
    data = {f"claim_{k}_{n}": v for k, s in enumerate(slots, 1) for n, v in s.items()}
    return _derive("s00i_claims", {"ex": [{"extraction": {"data": data}}],
                                   "ex_report": [{"index": 0, "status": status}]},
                   STEPS["s00i_claims"]["params"])


def _slot(quote: str, label: str, shown: str, symptom: str = "shows", ctx: str = "observed",
          where: str = "screen") -> dict:
    return {"quote": quote, "label": label, "shown": shown, "symptom": symptom, "ctx": ctx, "where": where}


def _row(label: str, shown: str, quote: str | None = None, **kw) -> dict:
    return _slot(quote or f"{label} {shown}".strip(), label, shown, **kw)


def _kept(got: dict) -> bool:
    return bool(got["claim_items"])


def _image(*pics: dict) -> dict:
    """``s00n_image_read`` on the vision answers: each pic {file, ocr, screen_type, cod_value, need_value, dep_label_seen}."""
    read = [{"file": p["file"], "text": p["ocr"]} for p in pics]
    ex = [{"extraction": {"data": {k: v for k, v in p.items() if k not in ("file", "ocr")}}} for p in pics]
    return _derive("s00n_image_read", {"ex": ex, "ex_report": [{"status": "ok"}] * len(pics), "read": read,
                                       "ocr_unread": [], "not_read": [], "fetch_failed": []},
                   STEPS["s00n_image_read"]["params"])


OCR = "Thanh toán Thanh toán khi nhận hàng 882.000đ Số tiền cần đặt cọc 0đ Cần thanh toán 882.000đ Đặt hàng"


def _pic(**over) -> dict:
    return {"file": "a.png", "ocr": OCR, "screen_type": "checkout", "cod_value": "882.000đ",
            "need_value": "882.000đ", "dep_label_seen": "yes", **over}


# ── T-03: vn_amount — one token / several tokens, thousands dots, k, nghìn, tr ───────────────────
@pytest.mark.parametrize(("shown", "value"), [
    ("882k", 882000), ("882k.", 882000), ("(882k)", 882000), ("882.000đ", 882000), ("882.000đ.", 882000),
    ("0đ", 0), ("0đ.", 0), ("1.764.000", 1764000), ("“882k”", 882000), ("882k!", 882000),
    ("882 k", 882000), ("882 nghìn", 882000), ("882 tr", 882000000), ("0 đ", 0),
    # refused: no value ⇒ no verdict (never a guess)
    ("1.764k", None), ("882,5đ", None), ("KH", None), ("10c", None), ("-882k", None),
    ("882k nhưng", None), ("500.000đ/tháng", None), ("8 82k", None), ("882k 0đ", None),
    ("882 000đ", None), ("882 000", None), ("1 764 000đ", None),
])
def test_t03_vn_amount_parses_the_one_amount_it_is_sure_of(shown, value):
    got = _claims(_row(COD_LABEL, shown, f"Màn hình hiện {COD_LABEL} {shown}"))
    rows = [r for r in got["claim_rows"] if r["f"] == "cod"]
    if value is None:
        assert not rows
    else:
        assert [r["v"] for r in rows] == [value]


# ── T-04: label → target by the longest phrase, punctuation normalised ──────────────────────────
@pytest.mark.parametrize(("label", "field"), [
    (COD_LABEL, "cod"), ("COD:", "cod"), ("“Thanh toán khi nhận hàng”", "cod"), ("Cần thanh toán", "need"),
    ("'Cần thanh toán':", "need"), (DEP_LABEL, "dep_label"), (f"{DEP_LABEL}:", "dep_label"),
    ("«Số tiền cần đặt cọc»", "dep_label"), ("đặt cọc", "dep_label"),
    # the owner's decision: «Tổng tiền cần đặt cọc» is the TOTAL (no compare), not the deposit label
    ("Tổng tiền cần đặt cọc", None), ("Tổng tiền:", None), ("Dung lượng RAM", None),
])
def test_t04_the_label_maps_to_one_target_or_none(label, field):
    shown = "" if field == "dep_label" else "882k"
    got = _claims(_row(label, shown, f"Màn hình hiện {label} {shown}".strip()))
    fields = [r["f"] for r in got["claim_rows"]]
    assert fields == ([field] if field else [])


# ── T-05/T-06: post-check by symptom — the label sits in ONE clause and the value follows it ─────
KEEP = [
    ("the real FADS-53869 sentence", f"Thanh toán thẻ nạp Garena 100k · GIá trị đơn hàng là 882k và KH đã chọn thanh "
     f"toán đủ tiền là 882k nhưng trên màn hình thanh toán lại hiện thị {COD_LABEL} 882k", COD_LABEL, "882k"),
    ("final period", f"Màn hình thanh toán hiện {COD_LABEL} 882k.", COD_LABEL, "882k"),
    ("brackets", f"Web hiện {COD_LABEL} (882k)", COD_LABEL, "882k"),
    ("thousands dots", f"Màn hình hiện {COD_LABEL}: 882.000đ.", COD_LABEL, "882.000đ"),
    ("label twice, value in the 2nd clause", f"KH không chọn {COD_LABEL}. Nhưng màn hình hiện {COD_LABEL} 882k",
     COD_LABEL, "882k"),
    ("is", f"{COD_LABEL} là 882k", COD_LABEL, "882k"),
]
REJECT = [
    ("value belongs to another sentence", f"Web hiện {COD_LABEL} 0đ. Tổng tiền 882k", COD_LABEL, "882k"),
    ("across a semicolon", f"{COD_LABEL} bị ẩn; Tổng tiền 882k", COD_LABEL, "882k"),
    ("across a newline", f"{COD_LABEL}\nTổng tiền 882k", COD_LABEL, "882k"),
    ("value before the label", f"882k là {COD_LABEL}", COD_LABEL, "882k"),
    ("too far from the label", f"{COD_LABEL} của đơn này là một khoản rất lớn so với dự kiến 882k", COD_LABEL, "882k"),
    ("882 inside 882k", f"Màn hình hiện {COD_LABEL} 882k", COD_LABEL, "882"),
    ("jira table cell (known recall gap)", f"|{COD_LABEL}|882k|", COD_LABEL, "882k"),
    ("a number and another label in between", f"{COD_LABEL} 0đ, Tổng tiền 882k", COD_LABEL, "882k"),
    ("another label with no digit between", f"{COD_LABEL}, Tổng tiền 882k", COD_LABEL, "882k"),
    ("the owner's example: 0đ và Tổng tiền", f"Web hiện {COD_LABEL} 0đ và Tổng tiền 882k", COD_LABEL, "882k"),
]


@pytest.mark.parametrize(("name", "quote", "label", "shown"), KEEP, ids=[k[0] for k in KEEP])
def test_t06_a_claim_the_sentence_supports_is_kept(name, quote, label, shown):
    assert _kept(_claims(_slot(quote, label, shown)))


@pytest.mark.parametrize(("name", "quote", "label", "shown"), REJECT, ids=[k[0] for k in REJECT])
def test_t06_a_value_the_sentence_does_not_tie_to_the_label_is_dropped(name, quote, label, shown):
    assert not _kept(_claims(_slot(quote, label, shown)))


@pytest.mark.parametrize(("slot", "kept"), [
    (_slot("Trên web ô Dung lượng RAM bị trống", "Dung lượng RAM", "", "blank"), True),
    (_slot("Dung lượng RAM không hiển thị", "Dung lượng RAM", "", "missing"), True),
    (_slot("Trên web ô Dung lượng RAM bị trống", "Dung lượng RAM", "8GB", "blank"), False),
    (_slot("RAM bị trống", "Dung lượng RAM", "", "blank"), False),
    (_slot("Mong muốn ô Dung lượng RAM không bị trống", "Dung lượng RAM", "", "blank", ctx="expected"), False),
    (_slot("Ô Dung lượng RAM bị trống phải không?", "Dung lượng RAM", "", "blank"), False),
    (_slot("KH để trống Dung lượng RAM", "Dung lượng RAM", "", "blank", where="customer_action"), False),
    (_slot(f"Màn hình hiện nhãn {DEP_LABEL}", DEP_LABEL, "", "shows"), True),
    (_slot("Màn hình hiện nhãn đặt cọc", DEP_LABEL, "", "shows"), False),
    (_slot("Màn hình hiện " + "x" * 300 + f" {COD_LABEL} 882k", COD_LABEL, "882k"), False),
], ids=["blank", "missing", "blank-with-value", "label-not-in-quote", "expected", "question", "customer-action",
        "label-only", "label-not-in-quote-2", "quote-over-300"])
def test_t06_the_symptom_decides_what_the_quote_must_prove(slot, kept):
    assert _kept(_claims(slot)) is kept


def test_t06_two_different_values_for_one_field_give_no_row():
    got = _claims(_row(COD_LABEL, "882k", f"Màn hình hiện {COD_LABEL} 882k"),
                  _row(COD_LABEL, "500k", f"Màn hình hiện {COD_LABEL} 500k"))
    assert [r for r in got["claim_rows"] if r["f"] == "cod"] == []


# ── picture read: the vision answer must be PRINTED beside the label in the OCR text ──────────────
def test_t05_the_picture_wins_only_where_vision_and_ocr_agree():
    rows = _image(_pic())["image_rows"]
    assert {(r["f"], r["v"]) for r in rows} == {("cod", 882000.0), ("need", 882000.0), ("dep_label", True)}
    assert all(r["basis"] == "image" for r in rows)
    # a value the OCR text does not print beside the label is dropped, not trusted
    assert [r["f"] for r in _image(_pic(cod_value="777.000đ"))["image_rows"]] == ["need", "dep_label"]
    # the label is claimed seen but the OCR text has no such label: dropped
    no_label = _pic(ocr="Thanh toán Cần thanh toán 882.000đ", dep_label_seen="yes", cod_value="")
    assert "dep_label" not in [r["f"] for r in _image(no_label)["image_rows"]]
    # another screen: no row at all
    assert _image(_pic(screen_type="other"))["image_rows"] == []


def test_t05_two_pictures_that_disagree_on_a_field_drop_that_field():
    other = _pic(file="b.png", ocr=OCR.replace("882.000đ", "500.000đ", 1), cod_value="500.000đ")
    rows = _image(_pic(), other)["image_rows"]
    assert "cod" not in [r["f"] for r in rows]


# ── T-02: s07c — the display facts of one order ──────────────────────────────────────────────────
def _facts_row(**over) -> dict:
    """The shipped s07c row with the display switch ON (these tests pin the 1.7.0 behaviour; the
    OFF path is pinned in the «switch» section below)."""
    return _facts_row_shipped(**{"display_conclusion_on": True, **over})


def _facts(order: dict, *, claim_rows=None, image_rows=None, oms_total: int | None = None, **over) -> dict:
    """``s07c_facts`` on one order: gateway/OMS lines as in the order, claim rows / image rows as given."""
    total = int(order.get("totalBill") or 0)
    oms = total if oms_total is None else oms_total
    pays = [{"paymentCode": "PAY-1", "total": total, "isPayment": True}]
    omsp = [{"paymentCode": "PAY-1", "total": oms}] if order.get("omsPayments") is None else order["omsPayments"]
    order = {"orderCode": "O-1", "orderStatusName": "Confirmed", "payments": pays, "omsPayments": omsp, **order}
    order["omsPayments"] = omsp
    state, summary = _chain(pays, omsp)
    return _derive("s07c_facts", _facts_row(
        has_product=False, has_promo=False, sku_in=None, variant_code=None, has_order_code=True,
        order_code="O-1", order_code_seen="O-1", order_status="1", order_status_name="Confirmed",
        i_order=[order], recon_summary=_records(summary), recon_rows=_records(state),
        claim_rows=claim_rows, image_rows=image_rows, **over))


def _c(f: str, v, basis: str = "claim") -> dict:
    return {"f": f, "v": v, "basis": basis, "quote": "q"}


# the shape of the real FADS-53869 order: orderType "1", isCOD / amountCOD null, total 882000, deposit 0
REAL = {"orderType": "1", "isCOD": None, "amountCOD": None, "totalBill": 882000, "totalCustomerDeposit": 0}


def test_t02_the_real_fads_53869_order_has_no_cod_and_no_deposit_label():
    got = _facts(REAL)
    assert (got["cod_flag"], got["deposit_state"], got["exp_cod"], got["exp_dep_label"]) == ("unknown", "none", 0, False)
    assert got["display_mismatch"] is False and got["shown_rows"] == []


@pytest.mark.parametrize(("over", "rows", "mismatch"), [
    ({}, [_c("cod", 882000.0)], True),                                          # the claim of the real ticket
    ({}, [_c("cod", 0.0)], False),                                              # screen shows 0đ: consistent
    ({}, [_c("dep_label", True)], True),                                        # deposit label on an ordinary order
    ({}, [_c("need", 882000.0)], False),                                        # «Cần thanh toán» = the total is fine
    ({}, [_c("need", 777000.0)], True),
    ({"isCOD": "Y", "amountCOD": 882000}, [_c("cod", 882000.0)], False),        # a real COD order shows its COD
    ({"isCOD": "Y", "amountCOD": 882000}, [_c("cod", 500000.0)], True),
    ({"isCOD": "N", "amountCOD": None}, [_c("cod", 882000.0)], True),
    ({"orderType": "5", "totalCustomerDeposit": 300000}, [_c("dep_label", True)], False),  # a deposit order shows it
    ({"orderType": "10", "totalCustomerDeposit": 300000}, [_c("cod", 582000.0)], False),   # deposit: COD not compared
    ({"orderType": "5", "totalCustomerDeposit": 300000}, [_c("dep_label", False)], True),
], ids=["claim-cod", "cod-zero", "dep-label", "need-total", "need-wrong", "cod-ok", "cod-wrong", "isCOD-N",
        "type5-label", "type10-cod", "type5-no-label"])
def test_t02_a_row_is_wrong_only_where_the_system_value_is_sure(over, rows, mismatch):
    assert _facts({**REAL, **over}, claim_rows=rows)["display_mismatch"] is mismatch


def test_t02_isCOD_null_is_not_cod_only_if_the_money_is_all_recorded():
    """Owner decision: isCOD null ⇒ not COD iff Σ omsPayments.total == totalBill, else no verdict."""
    assert _facts(REAL, claim_rows=[_c("cod", 882000.0)])["display_mismatch"] is True
    partial = _facts(REAL, claim_rows=[_c("cod", 882000.0)], oms_total=500000)
    assert partial["exp_cod"] is None and partial["display_mismatch"] is False


def test_t02_the_picture_wins_over_the_claim_and_the_row_keeps_its_basis():
    got = _facts(REAL, claim_rows=[_c("cod", 882000.0)], image_rows=[_c("cod", 0.0, "image")])
    assert [(r["f"], r["v"], r["basis"]) for r in got["shown_rows"]] == [("cod", 0.0, "image")]
    assert got["display_mismatch"] is False
    # a field only the claim covers stays
    both = _facts(REAL, claim_rows=[_c("dep_label", True)], image_rows=[_c("cod", 0.0, "image")])
    assert {(r["f"], r["basis"]) for r in both["shown_rows"]} == {("cod", "image"), ("dep_label", "claim")}
    assert both["display_mismatch"] is True and both["display_claim_only"] is True  # the wrong row is the claim's


def test_t02_without_any_row_the_1_6_2_facts_are_unchanged():
    got = _facts(REAL)
    assert got["display_label"] == "" and got["display_detail"] == "" and got["display_lines"] == []
    assert got["status_label"] == "Số tiền thanh toán của đơn khớp hệ thống đơn hàng"


# ── T-07: a failed claim read never lowers a sure conclusion ─────────────────────────────────────
def test_t07_a_failed_claim_read_is_measured_not_said():
    """#3251 (owner 2026-12-16): a display read with no usable result never changes the verdict or the error lines
    (1.8.0 said it: ``claim_read_failed`` + an error line); only ``claim_read_seen`` keeps the measurement."""
    ok = _facts(REAL)
    failed = _facts(REAL, r_claim=[{"index": 0, "status": "failed", "reason": "model_down"}])
    assert failed["claim_read_seen"] is True and failed["claim_read_failed"] is False and ok["claim_read_failed"] is False
    assert failed["state"] == ok["state"] == "checked"
    assert failed["error_lines"] == ok["error_lines"] == []
    assert failed["lookup_failed"] == ok["lookup_failed"]


@pytest.mark.parametrize("report", [None, [], [None]], ids=["no-step", "empty", "none-item"])
def test_t07_the_flag_is_always_a_bool_even_when_the_step_was_skipped(report):
    assert _facts(REAL, r_claim=report)["claim_read_failed"] is False


def _note(check_id: str, **over) -> dict:
    row = {"check_id": check_id, "reason": "r", "detail": "d", "status_label": "s", "sku": "1", "has_promo": False,
           "missing_lines": [], "error_lines": [], "evidence_ref": "", "project_key": "FADS", "pl_in": "",
           "conclusions_cfg": [], "summary": "", "description": "", "epic_rules": [], "reporter": "NV",
           "reporter_name": "nv.mau01", "payment_unverified": False, "unverified_text": "", "link_kind": "",
           "other_read_failed": False, "display_label": "", "display_detail": "", "display_mismatch": False,
           "display_has_image": False, "claim_read_failed": False, "lookup_failed": False,
           "display_flag": True}
    row.update(over)
    row.setdefault("display_seen", bool(row["display_mismatch"]))
    return _derive("s08d_ticket_note", row, STEPS["s08d_ticket_note"]["params"])


def test_t07_a_sure_conclusion_only_gains_a_sentence_when_the_claim_read_failed():
    base = _note("payment_error_logged")["ticket_note"]
    stop = "" if re.search(r"[.!?][)\"]?\s*$", base) else "."
    assert _note("payment_error_logged", claim_read_failed=True)["ticket_note"] == (
        base + stop + " Chưa đọc được lời báo trong ticket.")


# ── T-08 (controls): without a display row or a failed read, the note is byte-equal to 1.6.2 ──────
def test_t08_the_five_controls_keep_the_1_6_2_note():
    for cid in ("config_ok", "lookup_error", "promo_not_found", "payment_error_logged", "need_input"):
        got = _note(cid)["ticket_note"]
        assert got.startswith("Kết quả kiểm tra khuyến mãi / thanh toán trên Web/App FPTShop: s. d"), (cid, got)
        assert "hiển thị" not in got and "lời báo" not in got


# ── T-09: the words that reach the ticket comment ────────────────────────────────────────────────
DISPLAY = {"display_mismatch": True, "display_label": "Màn hình Web/App hiển thị khác dữ liệu hệ thống"}
CLAIM_LINE = ("Theo lời báo của Requester, màn hình hiện «Thanh toán khi nhận hàng 882.000đ», trong khi dữ liệu "
              "hệ thống cho thấy đơn không thu hộ")
IMAGE_LINE = ("Ảnh Requester gửi cho thấy ô «Thanh toán khi nhận hàng» có hiện số tiền, trong khi dữ liệu hệ "
              "thống cho thấy đơn không thu hộ")
VISION_VALUE = "777.000đ"


def _display_note(rows_in: dict, **over) -> dict:
    facts = _facts(REAL, **rows_in)
    return _note("web_display_mismatch", display_label=facts["display_label"], display_detail=facts["display_detail"],
                 display_mismatch=facts["display_mismatch"], display_has_image=facts["display_has_image"],
                 payment_unverified=facts["payment_unverified"], **over)


def test_t09_the_claim_only_note_reaches_the_comment_body():
    note = _display_note({"claim_rows": [_c("cod", 882000.0)]}, evidence_ref="")
    body = _render_w102(note["ticket_note"])
    assert CLAIM_LINE in body and "Chuyển đội dự án kiểm tra hiển thị." in body
    assert "Chưa xác nhận bằng ảnh" in body and "Chi tiết trong ảnh bằng chứng" not in body
    assert note["handoff_pl"] == "" or note["handoff_pl"] == "ICT2.1"


def test_t09_a_value_read_from_the_picture_never_reaches_the_comment():
    """R-6 (#2335): the vision value «777.000đ» is only in the evidence picture, never in the text."""
    rows = {"image_rows": [_c("cod", 777000.0, "image"), _c("need", 882000.0, "image")]}
    note = _display_note(rows, evidence_ref="evidence-ref")
    body = _render_w102(note["ticket_note"])
    assert IMAGE_LINE in body and "Chi tiết trong ảnh bằng chứng đính kèm." in body
    for text in (body, note["ticket_note"], note["display_detail"] if "display_detail" in note else ""):
        assert VISION_VALUE not in text and "777000" not in text and "777" not in text
    # no evidence picture ⇒ no promise of one
    assert "Chi tiết trong ảnh bằng chứng" not in _render_w102(_display_note(rows, evidence_ref="")["ticket_note"])


def test_t09_a_need_value_read_from_the_picture_never_reaches_the_comment():
    """R-6 (#2335), «Cần thanh toán» branch: the vision value 777.000đ stays in the evidence picture."""
    rows = {"image_rows": [_c("need", 777000.0, "image")]}
    note = _display_note(rows, evidence_ref="evidence-ref")
    assert note["display_mismatch"] is True
    body = _render_w102(note["ticket_note"])
    assert "Cần thanh toán" in body and "Chi tiết trong ảnh bằng chứng đính kèm." in body
    for text in (body, note["ticket_note"], note.get("display_detail", "")):
        assert "777" not in text


def test_t09_a_picture_with_a_claim_keeps_the_claim_value_only_for_fields_the_picture_does_not_cover():
    rows = {"claim_rows": [_c("dep_label", True)], "image_rows": [_c("cod", 777000.0, "image")]}
    body = _render_w102(_display_note(rows, evidence_ref="evidence-ref")["ticket_note"])
    assert VISION_VALUE not in body and "777" not in body
    assert "«Số tiền cần đặt cọc»" in body


@pytest.mark.parametrize("check_id", ["payment_error_logged", "promo_not_found", "promo_not_loaded_on_web",
                                      "promo_condition_mismatch"])
def test_t09_a_sure_conclusion_keeps_its_words_and_gets_the_display_note_as_a_secondary_line(check_id):
    base = _note(check_id)["ticket_note"]
    got = _note(check_id, display_mismatch=True, display_detail=CLAIM_LINE)["ticket_note"]
    assert got.startswith(base.rstrip(".!?") ) and got.endswith(" Ghi chú hiển thị: " + CLAIM_LINE)


def test_t09_a_failed_claim_read_with_no_other_fault_says_so_and_asks_for_a_rerun():
    got = _note("lookup_error", claim_read_failed=True,
                error_lines=["Lỗi hệ thống khi đọc lời báo trong ticket (lỗi)."])["ticket_note"]
    assert "Chưa đọc được lời báo trong ticket nên chưa kết luận lệch hiển thị." in got
    assert got.endswith("Cần kiểm tra lại ticket rồi chạy lại.")


def test_t09_a_failed_picture_read_is_named_and_never_lowers_a_conclusion():
    """#3204 review P2-2 → #3251: a vision/fetch failure is not said (no error line, no conclusion change): the
    comment is the one of the switch-OFF path."""
    err = {"file": "a.png", "why": "đọc trên ảnh lỗi (dịch vụ vision)"}
    clean = _facts(REAL, claim_rows=[_c("cod", 882000.0)])
    got = _facts(REAL, claim_rows=[_c("cod", 882000.0)], image_errors=[err])
    assert got["error_lines"] == clean["error_lines"] == []
    for k in ("state", "read_failed", "lookup_failed", "claim_read_failed", "display_mismatch", "display_label",
              "display_detail", "status_label", "detail"):
        assert got[k] == clean[k], k


def test_t09_a_failed_claim_read_reaches_the_reply_cause_the_monitor_shows():
    """``s08f`` (W1-04) carries ``reply_*``, not ``ticket_note``: the error sentence must be in ``reply_cause``."""
    line = "Lỗi hệ thống khi đọc lời báo trong ticket (lỗi)."
    got = _note("lookup_error", claim_read_failed=True, error_lines=[line])
    assert line in got["reply_cause"]


# ── T-10: the conclusion row → PL ICT2.1, Epic FADS-1868 ──────────────────────────────────────────
def test_t10_web_display_mismatch_is_ict_2_1_and_goes_to_the_default_epic():
    pack = load_pack(PACK_ID)
    rows = next(t for t in pack["tables"] if t["name"] == "ams_w4_conclusions")["rows"]
    mine = [r for r in rows if r["use_case"] == "INC-02.1" and r["conclusion"] == "web_display_mismatch"]
    assert len(mine) == 1 and mine[0]["pl"] == "ICT2.1" and mine[0]["project"] == "FADS"
    epic_rules = next(t for t in pack["tables"] if t["name"] == "ams_w4_inc_02_epic_rules")["rows"]
    cfg = {"conclusions_cfg": rows, "epic_rules": epic_rules}
    note = _derive("s08d_ticket_note", {**{k: None for k in STEPS["s08d_ticket_note"]["inputs"]["rows"][0]},
                                        "check_id": "web_display_mismatch", "project_key": "FADS",
                                        "reporter": "NV", "reporter_name": "nv", "summary": "Hiển thị sai",
                                        "description": "web hiện sai", "pl_in": "", "has_promo": False,
                                        "missing_lines": [], "error_lines": [], "display_label": "x",
                                        "display_detail": "y", "display_mismatch": True, "display_has_image": False,
                                        "payment_unverified": False, "claim_read_failed": False,
                                        "lookup_failed": False, "other_read_failed": False, "link_kind": "",
                                        "unverified_text": "", "evidence_ref": "", "reason": "r", "detail": "d",
                                        "status_label": "s", "sku": "1", **cfg}, STEPS["s08d_ticket_note"]["params"])
    assert note["handoff_pl"] == "ICT2.1" and note["handoff_epic"] == "FADS-1868"


def test_t10_the_other_use_cases_keep_their_rows():
    rows = next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == "ams_w4_conclusions")["rows"]
    # INC-02.2 (#3227) has its own web_display_mismatch row (ICT2.1, switch OFF by default); no other use case does
    assert not [r for r in rows if r["use_case"] not in ("INC-02.1", "INC-02.2")
                and r["conclusion"] == "web_display_mismatch"]


# ── T-07b / T-07d: the new steps are wired by ancestors only, and draft + overlay = the shipped graph ──
def _ids_in(step: dict, ids: set[str]) -> set[str]:
    text = json.dumps({k: v for k, v in step.items() if k not in ("id", "depends_on", "title", "source_ref")},
                      ensure_ascii=False)
    return {m for m in re.findall(r"\b(s\d\d[a-z0-9]*_[a-z0-9_]+|ib_[a-z0-9_]+)\b", text) if m in ids}


def test_t07b_every_step_a_step_reads_is_its_own_ancestor():
    steps = {s["id"]: s for s in _wf(load_pack(PACK_ID))["definition"]["steps"]}
    parents = {i: set(s.get("depends_on") or []) for i, s in steps.items()}

    def ancestors(i: str, seen: set[str] | None = None) -> set[str]:
        seen = set() if seen is None else seen
        for p in parents[i]:
            if p not in seen:
                seen.add(p)
                ancestors(p, seen)
        return seen

    bad = {i: sorted(_ids_in(s, set(steps)) - ancestors(i) - {i}) for i, s in steps.items()}
    assert {i: v for i, v in bad.items() if v and i != "s08e_handoff"} == {}


def _finish_w4() -> dict:
    """The W4 draft + overlay through the generator's own ``finish`` (the cross-pack widening is not applied)."""
    from services.tests._dwf_finish_support import PACKS, ROOT  # noqa: F401  (puts scripts/ on sys.path)

    from _pack_from_template_build import _level, load_library
    from _pack_from_template_finish import finish, load_overlays
    from _pack_from_template_source import CATALOG

    overlay = load_overlays(PACKS / "authoring")[PACK_ID]
    draft = json.loads((PACKS / "drafts" / f"{PACK_ID}.json").read_text("utf-8"))
    for wf in draft["workflows"]:  # the draft keeps a text placeholder where the overlay supplies params
        for step in wf["definition"]["steps"]:
            if isinstance(step.get("params"), str):
                step["params"] = {}
    return finish(draft, overlay, load_library(PACKS), lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), PACK_ID)


def test_t07d_draft_and_overlay_finish_into_the_shipped_graph_of_inc_02_1():
    done = _finish_w4()
    mine = {s["id"]: s for w in done["workflows"] if w["id"] == "wf_ams_inc_02_1" for s in w["definition"]["steps"]}
    ship = {s["id"]: s for s in _wf(load_pack(PACK_ID))["definition"]["steps"]}
    assert list(mine) == list(ship)
    keys = ("skill_ref", "depends_on", "guard", "for_each", "type")
    assert {i: [s.get(k) for k in keys] for i, s in mine.items()} == {i: [s.get(k) for k in keys] for i, s in ship.items()}


def test_t07_the_new_reading_steps_exist_in_the_order_the_design_gives():
    ids = [s["id"] for s in _wf(load_pack(PACK_ID))["definition"]["steps"]]
    chain = ["s00g_claim_text", "s00h_claim_extract", "s00i_claims", "s00j_get_attachment", "s00k_image_ocr",
             "s00l_image_text", "s00m_image_fields", "s00n_image_read", "s07c_facts", "s08a_detect",
             "s08b0_view", "s08b1_display_rows", "s08b_result", "s08c_evidence", "s08d_ticket_note"]
    assert [i for i in ids if i in chain] == chain
    assert STEPS["s00h_claim_extract"]["skill_ref"]["skill_id"] == "document_field_extract"
    assert STEPS["s00m_image_fields"]["skill_ref"]["skill_id"] == "document_image_extract"
    assert "jira-files" in _wf(load_pack(PACK_ID))["definition"]["mcp_server_strategies"]


def test_r3_p3_switch_off_the_claim_extract_does_not_run_either():
    """OFF is neutral: the claim extract's only reader is the display part, so it shares the one switch (no extra model
    call, latency or failure point). Red when the s00h guard loses the switch (pack or authoring overlay)."""
    flag = "s00b_media_check.rows_derived.0.display_flag"
    authored = json.loads(AUTHORING.read_text("utf-8"))["workflows"]["wf_ams_inc_02_1"]["steps"]
    shipped = {s["id"]: s for s in _wf(load_pack(PACK_ID))["definition"]["steps"]}
    for by_id in (shipped, authored):
        assert flag in by_id["s00h_claim_extract"]["guard"]
        for sid in ("s00j_get_attachment", "s00k_image_ocr", "s00l_image_text", "s00m_image_fields",
                    "s00n_image_read"):
            assert by_id[sid].get("guard") is not None, sid
        assert "s00b_media_check.rows_derived.0.image_count > 0" in by_id["s00j_get_attachment"]["guard"]


def test_t07_the_whole_pack_version_pins_stay_in_step():
    wf = _wf(load_pack(PACK_ID))
    assert wf["version"] == "1.8.1"
    authored = json.loads((Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/authoring"
                           / f"{PACK_ID}.json").read_text("utf-8"))
    assert authored["workflows"]["wf_ams_inc_02_1"]["version"] == "1.8.1"


# ── the switch (owner 2026-12-16, #3243): web_display_mismatch ships ON; OFF stays neutral (forced in the tests) ──
AUTHORING = (Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/authoring"
             / f"{PACK_ID}.json")


def test_switch_ships_on_in_the_pack_and_in_the_overlay():
    """Red when the default is flipped back (#3243, owner 2026-12-16): the switch is one value in the pack, never the code."""
    assert STEPS["s00b_media_check"]["inputs"]["rows"][0]["display_conclusion_on"] is True
    authored = json.loads(AUTHORING.read_text("utf-8"))["workflows"]["wf_ams_inc_02_1"]["steps"]
    assert authored["s00b_media_check"]["inputs"]["rows"][0]["display_conclusion_on"] is True
    # a row that does not carry the switch at all (a skipped binding) is OFF, never ON
    assert _facts(REAL, claim_rows=[_c("cod", 882000.0)], display_conclusion_on=None)["display_mismatch"] is False


def _s08a_fact(got: dict, **over) -> dict:
    return {"state": got["state"], "has_promo": False, "input_missing": got["input_missing"],
            "promo_condition_ok": got["promo_condition_ok"], "promo_found": got["promo_found"],
            "promo_loaded_on_web": got["promo_loaded_on_web"],
            "positive_payment_error": got["positive_payment_error"],
            "payment_unverified": got["payment_unverified"], "display_mismatch": got["display_mismatch"],
            "claim_read_failed": got["claim_read_failed"], **over}


@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
def test_switch_fads_53869_concludes_only_when_on(on):
    got = _facts(REAL, claim_rows=[_c("cod", 882000.0)], display_conclusion_on=on)
    assert got["display_seen"] is True and got["display_class"] == "mismatch"   # measured either way
    assert got["display_flag"] is on and got["display_mismatch"] is on
    assert _fires(RULES, _s08a_fact(got)) == ["web_display_mismatch" if on else "config_ok"]


@pytest.mark.parametrize("on", [True, False], ids=["on", "off"])
@pytest.mark.parametrize(("over", "rows", "mismatch"), [
    ({}, [_c("cod", 882000.0)], True), ({}, [_c("cod", 0.0)], False), ({}, [_c("dep_label", True)], True),
    ({}, [_c("need", 882000.0)], False), ({}, [_c("need", 777000.0)], True), ({}, [], False),
    ({"isCOD": "Y", "amountCOD": 882000}, [_c("cod", 500000.0)], True),
], ids=["claim-cod", "cod-zero", "dep-label", "need-total", "need-wrong", "no-row", "cod-wrong"])
def test_switch_the_reading_runs_either_way_the_conclusion_follows_the_switch(on, over, rows, mismatch):
    got = _facts({**REAL, **over}, claim_rows=rows, display_conclusion_on=on)
    assert got["display_seen"] is mismatch and got["display_mismatch"] is (mismatch and on)
    assert got["display_class"] == ("mismatch" if mismatch else ("none" if not rows else "consistent"))
    off = _facts({**REAL, **over}, claim_rows=rows, display_conclusion_on=False)
    for k in ("state", "lookup_failed", "status_label", "detail", "error_lines", "payment_unverified"):
        assert got[k] == off[k], k


def test_switch_off_a_failed_reading_never_reaches_the_conclusion_or_the_error_lines():
    """OFF = the 1.6.2 facts: the failed claim / picture read is only measured (claim_read_seen), not said."""
    err = {"file": "a.png", "why": "đọc trên ảnh lỗi (dịch vụ vision)"}
    clean = _facts(REAL, display_conclusion_on=False)
    got = _facts(REAL, display_conclusion_on=False, image_errors=[err],
                 r_claim=[{"index": 0, "status": "failed", "reason": "model_down"}])
    assert got["claim_read_seen"] is True and got["claim_read_failed"] is False
    assert got["error_lines"] == clean["error_lines"] == []
    assert _fires(RULES, _s08a_fact(got)) == _fires(RULES, _s08a_fact(clean)) == ["config_ok"]
    on = _facts(REAL, display_conclusion_on=True, image_errors=[err],
                r_claim=[{"index": 0, "status": "failed", "reason": "model_down"}])   # #3251: ON says nothing either
    assert on["claim_read_seen"] is True and on["claim_read_failed"] is False and on["error_lines"] == []
    assert _fires(RULES, _s08a_fact(on)) == ["config_ok"]


@pytest.mark.parametrize("check_id", ["config_ok", "lookup_error", "payment_error_logged", "promo_not_found"])
def test_switch_off_the_display_difference_is_only_a_secondary_note(check_id):
    plain = _note(check_id, display_flag=False)["ticket_note"]
    seen = _note(check_id, display_flag=False, display_mismatch=False, display_seen=True,
                 display_detail=CLAIM_LINE, display_has_image=True, evidence_ref="evidence-ref")["ticket_note"]
    assert seen.startswith(plain.rstrip(".!?")) and seen.endswith(" Ghi chú hiển thị: " + CLAIM_LINE)
    assert "ảnh bằng chứng" not in seen          # OFF: the evidence picture does not carry the display rows
    assert "web_display_mismatch" not in seen and "Chuyển đội dự án" not in seen
    # nothing seen ⇒ byte-equal to the plain note
    assert _note(check_id, display_flag=False, display_seen=False, display_detail=CLAIM_LINE)["ticket_note"] == plain


def test_switch_off_a_picture_value_never_reaches_the_note():
    """R-6 (#2335) holds with the switch OFF too: the secondary note is the same value-free line."""
    facts = _facts(REAL, image_rows=[_c("cod", 777000.0, "image")], display_conclusion_on=False)
    assert facts["display_seen"] is True and facts["display_mismatch"] is False
    note = _note("config_ok", display_flag=False, display_seen=True, display_detail=facts["display_detail"],
                 evidence_ref="evidence-ref")["ticket_note"]
    assert "Ghi chú hiển thị:" in note and "777" not in note and "ảnh bằng chứng" not in note


# ── review r2 (P1-1 / P2-2): the switch is ONE value in s00b; OFF never reads a picture ──────────
_SHOTS = [{"id": "9001", "filename": "checkout.png", "mime_type": "image/png", "size": 2000},
          {"id": "9002", "filename": "other.heic", "mime_type": "image/heic", "size": 2000}]


def _media(on) -> dict:
    row = {"monitor_email": "m@x.vn", "ticket_attachments": _SHOTS, "ticket_error": None,
           "display_conclusion_on": on}
    return _derive("s00b_media_check", row)


def test_r2_p1_one_source_the_switch_lives_in_s00b_and_s07c_reads_it_from_there():
    assert STEPS["s00b_media_check"]["inputs"]["rows"][0]["display_conclusion_on"] is True
    authored = json.loads(AUTHORING.read_text("utf-8"))["workflows"]["wf_ams_inc_02_1"]["steps"]
    assert authored["s00b_media_check"]["inputs"]["rows"][0]["display_conclusion_on"] is True
    for row in (STEPS["s07c_facts"]["inputs"]["rows"][0], authored["s07c_facts"]["inputs"]["rows"][0]):
        assert row["display_conclusion_on"] == "${s00b_media_check.rows_derived.0.display_flag}"
    # a skipped binding is OFF, never ON
    assert _media(None)["display_flag"] is False and _media(None)["image_count"] == 0


def test_r2_p1_off_no_picture_is_listed_for_reading_on_keeps_the_reading():
    off, on = _media(False), _media(True)
    assert off["display_flag"] is False and off["image_items"] == [] and off["image_count"] == 0
    assert off["image_not_read"] == []
    assert on["display_flag"] is True and [f["id"] for f in on["image_items"]] == ["9001"]
    assert on["image_count"] == 1 and [f["file"] for f in on["image_not_read"]] == ["other.heic"]


@pytest.mark.parametrize("fault", ["__image_busy__", "__server_error__"])
@pytest.mark.parametrize("on", [False, True], ids=["off", "on"])
def test_r2_p1_a_jira_files_fault_never_holds_the_handoff_the_picture_read_degrades(tmp_path, fault, on):
    """OFF = origin/ci: the ticket is concluded and handed over although jira-files is down (the pictures are
    not fetched). ON: the 1.7.4 hotfix reads pictures softly (get_attachment@1.2.0, on_tool_error degrade, so INC-02.1
    publishes before jira-files is bound): the fault degrades the step and the ticket is still concluded and handed
    over (1.7.0 held the run). The item loses its code (only tool_error + degraded), s00l lists it as a failed download."""
    import copy
    import tempfile

    from services.tests._golden_fake_engine import compile_workflows, run_golden
    from services.tests._w4_inc022_doubles import inc021_doubles

    golden = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_inc_02_1.jsonl"
    lines = golden.read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == "inc021_display_image_cod")
    case["mock"].setdefault("fixtures", {})["jira-files"] = {"jira-files.jira_get_attachment": fault}
    case["mock"]["records"].pop("jira-files", None)
    # origin/ci's answer for this ticket: concluded (config_ok), succeeded, handed to W1-02 (reply only)
    case["expect"]["decisions"] = {"run.status": "succeeded", "outputs.s08a_detect.decisions.0.check_id": "config_ok",
                                   "outputs.s08f_handoff.target_workflow": "wf_ams_w1_02"}
    pack = copy.deepcopy(load_pack(PACK_ID))
    next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s00b_media_check")[
        "inputs"]["rows"][0]["display_conclusion_on"] = on   # the shipped pack is ON: force either state
    g = Path(tempfile.mkdtemp(dir=tmp_path)) / "g.jsonl"
    g.write_text(lines[0] + "\n" + json.dumps(case, ensure_ascii=False) + "\n", "utf-8")
    with inc021_doubles() as kw:
        _code, scores, _engine = run_golden(g, tmp_path / "out", compile_workflows(pack, "fptshop"),
                                            tenant="fptshop", **kw)
    assert [c["strict"] for c in scores["cases"]] == [True], scores["cases"]


def test_r2_p2_off_the_evidence_picture_keeps_exactly_the_old_rows():
    """s08b0 takes the display rows only on ``display_mismatch``: with the switch OFF a seen difference adds
    no row (and never a picture value) to the evidence picture."""
    rows = [{"f": "cod", "v": 777000.0, "sys": 0, "basis": "image", "verdict": "web_wrong"}]
    row = {"amounts_text": "", "check_id": "config_ok", "check_item": "Kiểm tra", "detail": "d", "display_detail": "x",
           "display_label": "y", "display_mismatch": False, "display_rows": rows, "order_code": "O-1",
           "status_label": "s", "target_promo": "", "target_sku": "1", "tb": 882000}
    got = _derive("s08b0_view", row)["view_rows"]
    assert got == [{"check_item": "Kiểm tra", "status_label": "s", "detail": "d"}]
    assert len(_derive("s08b0_view", {**row, "display_mismatch": True})["view_rows"]) == 2
