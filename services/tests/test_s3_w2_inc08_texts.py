"""INC-08.1 #1888, first CI run: what the ticket note and the evidence image say about money and
the conclusion, offline on the shared golden engine (spec ams-inc-08-1-aegis AD-33). Split from
``test_s3_w2_golden`` (size budget); same engine and doubles."""
from __future__ import annotations

import asyncio
import json
import re

import pandas as pd
import pymupdf
import pytest

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_s3_w2_golden import (
    INC08, INC08_EVIDENCE, INC08_HANDOFF, _OneAnswer, _pack, _rows,
)


@pytest.fixture
def source_pdfs(monkeypatch):
    """The PDF the image was rasterized from (its text is what the image shows)."""
    from services.runtime.report_delivery import renderers

    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    return captured


def _inc08_order(payments: list[dict], total_bill=1790000, code: str = "ICT-T-1") -> dict:
    return {"orderCode": code, "orderStatusName": "Chờ thanh toán", "totalBill": total_bill,
            "payments": payments, "omsPayments": [
                {"paymentCode": p["paymentCode"], "total": p.get("total")} for p in payments]}


def _inc08_payment(code: str, is_payment: bool, total, remaining, dates=()) -> dict:
    return {"paymentCode": code, "isPayment": is_payment, "total": total,
            "remainingAmount": remaining,
            "methods": [{"name": "Chuyển khoản", "details": [
                {"createdDate": d, "transactionVendor": "TXN"} for d in dates]}]}


def _inc08_texts(order: dict, code: str = "ICT-T-1") -> tuple[dict, str, str]:
    """``(run, ticket note, image title)`` of one run (#2361: the money the image says is in its title), resolved as each step resolves them."""
    from services.runtime.executor import _resolve_value
    from services.tests._golden_fake_engine import GoldenEngine

    engine = GoldenEngine(compile_workflows(_pack(), "fptshop"), _OneAnswer(order),
                          tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS",
        "order_code": code}}, "finance.lead")
    (run,), (state,) = engine.runs.values(), engine._state.values()
    steps = {s["id"]: s for s in state["compiled"].definition["steps"]}
    note = _resolve_value(steps[INC08_HANDOFF]["inputs"], state["vars"])["inputs"]["ticket_note"]
    image = _resolve_value(steps[INC08_EVIDENCE]["inputs"], state["vars"])["title"]
    return run, note, image


def test_inc08_a_code_without_remaining_never_reads_as_nothing_owed():
    """The CI order: gateway amount and remainingAmount absent, unpaid. Both texts say the amount
    is not determined and give the bill; the conclusion and routing facts stay as they were."""
    run, note, image = _inc08_texts(_inc08_order([_inc08_payment("P-1", False, None, None)]))
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert (row["check_id"], row["unknown_remaining"], row["owing_total"]) == ("not_paid", 1, 0)
    wanted = ("tổng hoá đơn 1.790.000 đ; tổng đã thu 0 đ; "
              "chưa xác định được số còn thiếu (1 mã chưa có số còn phải thu)")
    assert wanted in note and "còn thiếu 0" not in note
    assert image == "Kết luận: Chưa thu — đã thu 0 đ / tổng đơn 1.790.000 đ"  # #2361


def test_inc08_one_unknown_code_keeps_what_the_others_owe_without_calling_it_the_total():
    _run, note, _image = _inc08_texts(_inc08_order([
        _inc08_payment("P-1", False, 500000, 500000), _inc08_payment("P-2", False, None, None)]))
    assert ("chưa xác định được số còn thiếu (1 mã chưa có số còn phải thu; các mã còn lại còn "
            "thiếu 500.000 đ)") in note
    assert "tổng còn thiếu" not in note


def test_inc08_a_paid_code_without_an_amount_never_reads_as_nothing_collected():
    """The same trap on the other total: isPayment true, no amount ⇒ not "đã thu 0 đ"."""
    _run, note, image = _inc08_texts(_inc08_order([_inc08_payment("P-1", True, None, 0)]))
    assert "chưa xác định được tổng đã thu (1 mã chưa có số đã thu)" in note
    assert "tổng đã thu 0" not in note and "tổng còn thiếu 0 đ" in note
    assert "đã thu chưa xác định (1 mã chưa có số đã thu)" in image and "đã thu 0" not in image


def test_inc08_a_collected_code_without_remaining_counts_only_the_owing_as_unknown():
    _run, note, _image = _inc08_texts(_inc08_order([
        _inc08_payment("P-1", True, 700000, 0), _inc08_payment("P-2", False, None, None)]))
    assert "tổng đã thu 700.000 đ; chưa xác định được số còn thiếu" in note


def test_inc08_no_bill_is_stated_and_a_widened_column_keeps_whole_numbers():
    """F-8 / #1795, local to this sentence: one null beside a number makes the column float."""
    _run, note, image = _inc08_texts(_inc08_order(
        [_inc08_payment("P-1", True, 100, 0), _inc08_payment("P-2", False, None, 9)],
        total_bill=None))
    for text in (note, image):
        assert not re.search(r"\d\.0\b", text)
    assert "tổng hoá đơn chưa có; tổng đã thu 100 đ; tổng còn thiếu 9 đ" in note
    assert image.endswith("đã thu 100 đ / tổng đơn chưa có")


def test_inc08_normal_totals_stay_exact_to_the_dong():
    _run, note, image = _inc08_texts(_inc08_order(
        [_inc08_payment("P-1", True, 29190000, 0), _inc08_payment("P-2", False, 1000001, 1000001)],
        total_bill=30190001))
    wanted = "tổng hoá đơn 30.190.001 đ; tổng đã thu 29.190.000 đ; tổng còn thiếu 1.000.001 đ"
    assert wanted in note
    assert image.endswith("đã thu 29.190.000 đ / tổng đơn 30.190.001 đ")


@pytest.mark.parametrize(("payment", "bill", "wanted"), [
    (("P-1", True, 1000000, -1000000), 5, "tổng đã thu 2.000.000 đ; tổng còn thiếu -1.000.000 đ"),
    (("P-1", True, 1234567.5, 0.25), 1234567.5,
     "tổng hoá đơn 1.234.567,5 đ; tổng đã thu 1.234.567,25 đ; tổng còn thiếu 0,25 đ"),
    (("P-1", False, 999, 999), 1000, "tổng hoá đơn 1.000 đ; tổng đã thu 0 đ; tổng còn thiếu 999 đ"),
    (("P-1", True, 99999999999, 0), 99999999999, "tổng đã thu 99.999.999.999 đ"),
])
def test_inc08_the_sentence_writes_a_number_the_way_the_table_does(payment, bill, wanted):
    """A negative or decimal amount: "." only ever marks thousands in a Vietnamese note."""
    _run, note, _image = _inc08_texts(_inc08_order([_inc08_payment(*payment)], total_bill=bill))
    assert wanted in note


def test_inc08_a_code_whose_payment_state_is_absent_never_reads_as_nothing_collected():
    """isPayment is nullable on the contract: no state and no amount is unknown, not 0 đ, and its
    cell in the image says so rather than "Chưa thu". The conclusion rules stay as they are."""
    run, note, image = _inc08_texts(_inc08_order([_inc08_payment("P-1", None, None, None)]))
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    assert row["check_id"] == "not_paid"
    assert "chưa xác định được tổng đã thu (1 mã chưa có số đã thu)" in note
    assert "tổng đã thu 0" not in note
    assert "đã thu chưa xác định (1 mã chưa có số đã thu)" in image
    assert run["outputs"][INC08_EVIDENCE]["report"]["frame"][0]["Trạng thái"] is None


def test_inc08_what_the_others_owe_is_stated_when_it_is_negative_too():
    _run, note, _image = _inc08_texts(_inc08_order([
        _inc08_payment("P-1", False, 5, -5), _inc08_payment("P-2", False, None, None)]))
    assert "các mã còn lại còn thiếu -5 đ" in note


def test_inc08_only_the_amounts_are_declared_quantities_and_the_code_stays_digits(source_pdfs):
    """The whole path: a digits-only order code through the real render of s03f's params."""
    from services.runtime.operations import report
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    code = "80202665961794886875"
    run, _note, _image = _inc08_texts(_inc08_order(
        [_inc08_payment("592086099", True, 29190000, 0)], total_bill=29190000, code=code), code)
    wf = next(w for w in _pack()["workflows"] if w["id"] == INC08)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == INC08_EVIDENCE)
    assert {e["as"] for e in step["params"]["column_map"] if e.get("number")} == {"Số tiền"}
    frame = pd.DataFrame(run["outputs"][INC08_EVIDENCE]["report"]["frame"])
    asyncio.run(report.execute(
        {"column_map": [{**e, "from": e["as"]} for e in step["params"]["column_map"]],
         "columns": step["params"]["columns"], "deliverables": [
             {"channel": "download", "format": "png", "filename": "e.png"}]},
        frame, OpContext(expr=ExprEngine())))
    with pymupdf.open(stream=source_pdfs[0], filetype="pdf") as document:
        cells = document[0].get_text().split("\n")
    assert {code, "29.190.000"} <= set(cells)


@pytest.mark.parametrize("payments", [
    [("P-1", True, 100, 0)], [("P-1", True, 100, 0), ("P-2", False, 9, 9)],
    [("P-1", False, 9, 9)]])
def test_inc08_the_texts_read_the_conclusion_as_words(payments):
    """The labels of the run page, no rule code and no double prefix; isPayment only as a field.
    #2335 (R-6): the evidence image keeps the AMS reason; the ticket note says the conclusion in
    the requester's words (``ams_w2_conclusions.requester_reply_result``), no system name."""
    run, note, image = _inc08_texts(_inc08_order([_inc08_payment(*p) for p in payments]))
    (row,) = _rows(run["outputs"]["s03a_detect"]["decisions"])
    wf = next(w for w in _pack()["workflows"] if w["id"] == INC08)
    labels = wf["definition"]["result_steps"][0]["value_labels"]["check_id"]
    assert image.casefold().startswith(f"Kết luận: {labels[row['check_id']]} — đã thu ".casefold())
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    said = next(r["requester_reply_result"] for r in table["rows"]
                if (r["use_case"], r["project"], r["conclusion"]) == ("INC-08.1", "FADS",
                                                                      row["check_id"]))
    assert f"Kết luận: {said}" in note
    for word in ("isPayment", "OMS", "RSA"):
        assert word not in note, word
    for text in (note, image):
        assert "Bước 4.2" not in text
        assert row["check_id"] not in text


def test_inc08_every_rule_reason_starts_with_its_label():
    wf = next(w for w in _pack()["workflows"] if w["id"] == INC08)
    labels = wf["definition"]["result_steps"][0]["value_labels"]["check_id"]
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s03a_detect")
    assert {r["id"] for r in step["params"]["rules"]} == set(labels)
    for rule in step["params"]["rules"]:
        assert rule["reason"].startswith(f"{labels[rule['id']]} — "), rule["id"]


def test_inc08_the_image_note_only_uses_characters_its_font_can_draw():
    """A sign the bundled font lacks (the arrow of "OMS ↔ cổng") draws as a silent blank."""
    from services.runtime.report_delivery import renderers

    font = pymupdf.Font(fontfile=str(renderers._ASSET_DIR / "NotoSans-Regular.ttf"))
    wf = next(w for w in _pack()["workflows"] if w["id"] == INC08)
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    texts = [r["reason"] for r in steps["s03a_detect"]["params"]["rules"]]
    texts.append(steps[INC08_EVIDENCE]["inputs"]["source_note"])
    texts.extend(d["expr"] for d in steps["s03e_ticket_text"]["params"]["derivations"]
                 if d["as"] == "image_title")
    texts.extend(d["expr"] for d in steps["s01p_order_facts"]["params"]["derivations"]
                 if d["as"].endswith("_text") and d["as"] != "oms_text")  # oms_text: note only
    texts.extend(d["expr"] for d in steps["s03d_order_lines"]["params"]["derivations"]
                 if d["as"].startswith("title_part"))
    texts.append(steps["s01b_order_list"]["params"]["derivations"][1]["expr"])  # unresolved
    missing = {c for text in texts for c in text if not font.has_glyph(ord(c))}
    assert not missing


@pytest.mark.parametrize(("raw", "shown"), [
    ("2026-11-02T04:31:43.4580778+00:00", "02/11/2026 11:31"),   # as ICT answered on CI: UTC ⇒ VN +7
    ("2026-10-01T02:00:00.000Z", "01/10/2026 09:00"),
    ("2026-10-21T09:10:00", "21/10/2026 09:10"),                  # no zone: already the tenant's time
    ("2026-11-02T11:31:43+07:00", "02/11/2026 11:31"),            # another offset: shifted, none named
    ("hôm qua", "hôm qua"),                                       # not an ISO time: as sent
])
def test_inc08_paid_dates_travel_raw_and_are_drawn_in_vn_time_without_a_zone_name(raw, shown):
    """#2361: the pack passes the source's value untouched (no ' UTC' suffix); the one renderer
    shows every ISO date-time as ``dd/mm/yyyy hh:mm`` in the tenant's time, zone unnamed."""
    from services.runtime.report_delivery.renderers import _cell_text

    run, _note, _image = _inc08_texts(_inc08_order([_inc08_payment("P-1", True, 5, 0, [raw])]))
    cell = run["outputs"][INC08_EVIDENCE]["report"]["frame"][0]["Ngày thu"]
    assert cell == raw and "UTC" not in cell
    assert _cell_text(cell, "—") == shown


@pytest.mark.parametrize(("payment", "present", "absent"), [
    (("P-1", False, None, None), "chưa xác định được số còn thiếu", "còn thiếu 0 đ"),
    (("P-1", False, 3120000, 3120000), "tổng còn thiếu 3.120.000 đ", "chưa xác định"),
])
def test_inc08_what_the_narrative_receives_across_the_hand_off(tmp_path, payment, present, absent):
    """One value traced across the hand-off: INC-08.1's note, handed to W1-02, lands verbatim in
    the comment block ``s02e_transform.ticket_note_block`` (what the ticket shows). #2335 (spec
    ams-use-case-contract R-6, coordinator decision): the note no longer reaches the drafting
    model's context — the model cannot restate (or garble) it."""
    from services.runtime.executor import _resolve_value
    from services.tests.test_s1_w1_pack import GOLDEN as W1_GOLDEN
    from services.tests.test_s1_w1_pack import _pack as w1_pack
    from services.tests.test_s1_w1_pack import TENANT as W1_TENANT
    from services.tests.test_s1_w1_02_pic_evidence import W1_02_NARRATIVE

    _run, note, _image = _inc08_texts(_inc08_order([_inc08_payment(*payment)]))
    assert present in note
    lines = (W1_GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:])
                if c["id"] == "no_team_no_evidence_stays_as_before")
    case["trigger"]["inputs"]["ticket_note"] = note
    golden = tmp_path / "w1.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    _code, _scores, engine = run_golden(golden, tmp_path / "out",
                                        compile_workflows(w1_pack(), W1_TENANT), tenant=W1_TENANT)
    (state,) = engine._state.values()
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == W1_02_NARRATIVE)
    context = json.dumps(_resolve_value(step["inputs"], state["vars"])["context"],
                         ensure_ascii=False, default=str)
    block = state["vars"]["s02e_transform"]["rows_derived"]["records"][0]["ticket_note_block"]
    assert present in block  # the note really is in the comment: the absence below means it
    assert absent not in block
    assert present not in context  # #2335: never in what the model sees


def _inc08_card(order: dict) -> tuple[dict, dict, dict]:
    """``(conclusion row by column, its column labels, totals table)`` as the run page and the
    chat card receive them (``result_tables``, the one builder), plus the key columns' check."""
    from services.runtime.run_result_tables import result_tables
    from services.tests._golden_fake_engine import GoldenEngine

    engine = GoldenEngine(compile_workflows(_pack(), "fptshop"), _OneAnswer(order),
                          tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS",
        "order_code": "ICT-T-1"}}, "finance.lead")
    (run,), (state,) = engine.runs.values(), engine._state.values()
    tables = {t["step_id"]: t for t in result_tables(
        [{"step_id": s["step_id"], "status": s["status"], "outputs_json": s["outputs"]}
         for s in run["steps"]], state["compiled"].definition)}
    head = tables["s03g_result"]  # #2024: the declared conclusion table (AD-68)
    row = dict(zip(head["columns"], head["rows"][0], strict=True))
    labels = dict(zip(head["columns"], head["column_labels"], strict=True))
    return {k: row[k] for k in head["key_columns"]} | {"_raw": row}, labels, tables


@pytest.mark.parametrize(("payments", "bill", "paid", "owing", "raw"), [
    ([("P-1", False, None, None)], 1790000,
     "0 đ", "chưa xác định (1 mã chưa có số còn phải thu)", (0, 0)),
    ([("P-1", True, None, 0)], 1790000,
     "chưa xác định (1 mã chưa có số đã thu)", "0 đ", (0, 0)),
    ([("P-1", False, 500000, 500000), ("P-2", False, None, None)], 1790000,
     "0 đ", "chưa xác định (1 mã chưa có số còn phải thu)", (0, 500000)),
    ([("P-1", True, 29190000, 0)], 29190000, "29.190.000 đ", "0 đ", (29190000, 0)),
    ([("P-1", False, 3120000, 3120000)], 3120000, "0 đ", "3.120.000 đ", (0, 3120000)),
])
def test_inc08_the_result_card_says_not_determined_and_a_known_zero_stays_zero(
        payments, bill, paid, owing, raw):
    """The chat card's key fields read the display columns; the numeric facts the rules and
    goldens read are unchanged, and shown only under a label saying what they sum."""
    card, labels, _tables = _inc08_card(
        _inc08_order([_inc08_payment(*p) for p in payments], total_bill=bill))
    assert (card["paid_display"], card["owing_display"]) == (paid, owing)
    assert "paid_total" not in card and "owing_total" not in card
    assert len(card) - 1 <= 8  # #1818 OQ-1, "_raw" aside
    row = card["_raw"]
    assert (row["paid_total"], row["owing_total"]) == raw
    assert (labels["paid_display"], labels["owing_display"]) == ("Tổng đã thu", "Tổng còn thiếu")
    assert labels["owing_total"] == "Tổng còn thiếu (cộng các mã có số)"
    assert labels["paid_total"] == "Tổng đã thu (cộng các mã có số)"


def test_inc08_the_totals_table_labels_its_sums_as_sums():
    _card, _labels, tables = _inc08_card(_inc08_order([_inc08_payment("P-1", False, None, None)]))
    totals = tables["s01g_payment_totals"]
    shown = dict(zip(totals["columns"], totals["column_labels"], strict=True))
    row = dict(zip(totals["columns"], totals["rows"][0], strict=True))
    assert shown["Tổng còn thiếu"] == "Tổng còn thiếu (cộng các mã có số)"
    assert row["Số mã chưa có số còn phải thu"] == 1



def test_inc08_the_image_and_its_conclusion_texts_name_no_system_or_field():
    """#2361 (spec ams-use-case-contract R-12): what the reader of the ticket sees — the image's
    title / footer / columns and the rule reasons that become the conclusion — names no run id,
    API, RSA, OMS or field name; the footer is the source alone (the renderer adds the moment)."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == INC08)
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    image = steps[INC08_EVIDENCE]
    assert image["inputs"]["title"] == "${s03e_ticket_text.rows_derived.0.image_title}"
    assert image["inputs"]["source_note"] == "Nguồn: hệ thống FPTShop"
    assert image["params"]["columns"] == ["Mã đơn", "Hình thức", "Số tiền", "Trạng thái", "Ngày thu"]
    seen = [image["inputs"]["source_note"], *image["params"]["columns"],
            *(r["reason"] for r in steps["s03a_detect"]["params"]["rules"]),
            *wf["definition"]["result_steps"][0]["value_labels"]["check_id"].values()]
    for text in seen:
        for word in ("run_", "${run_id}", "API", "RSA", "OMS", "isPayment", "(Asia/"):
            assert word not in text, (word, text)
