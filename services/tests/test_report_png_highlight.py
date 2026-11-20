"""Report png ``highlight`` + ``info`` lines + library ``table_evidence_image@1.1.0``
(spec ams-inc-15-1-aegis R-11, T-11).

Real renders (reportlab + pymupdf, bundled font), no infra: the colour of a highlighted row is
sampled on the very PDF page the image is rasterized from, the info lines are read back as text.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pymupdf
import pytest

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.report_delivery import normalize_deliverables, renderers
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import infer_bump
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.validator import validate_skill_spec

PACK = Path(report.__file__).parents[1] / "workforce_seed" / "packs" / "library-report.json"
FLAG = "Dòng chính"
FRAME = pd.DataFrame([
    {"Mã giao dịch": "MOCK-OTHER-1", "Điểm": 120, FLAG: ""},
    {"Mã giao dịch": "MOCK-MAIN", "Điểm": -300, FLAG: "x"},
    {"Mã giao dịch": "MOCK-OTHER-2", "Điểm": 50, FLAG: None},
])
HEADER = {"order_code": "MOCK-ORDER-9", "customer_phone": "0000000000",
          "customer_name": "Khách Mẫu", "conclusion": "Điểm đã hoàn đúng", "source": "API mẫu"}
INFO = [{"label": "Mã đơn", "from": "order_code"}, {"label": "SĐT khách", "from": "customer_phone"},
        {"label": "Tên khách hàng", "from": "customer_name"},
        {"label": "Kết luận", "from": "conclusion"}, {"label": "Nguồn", "value": "Dữ liệu mẫu"}]


def _params(**deliverable) -> dict:
    return {"deliverables": [{"channel": "download", "format": "png", "filename": "e.png",
                              "title": "Bằng chứng mẫu", **deliverable}]}


def _render(params: dict, frame: pd.DataFrame = FRAME, blackboard: dict | None = None):
    ctx = OpContext(expr=ExprEngine())
    if blackboard is not None:
        ctx.extra["_blackboard"] = blackboard
    return asyncio.run(report.execute(params, frame, ctx)).deliveries[0]


@pytest.fixture
def source_pdfs(monkeypatch):
    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    return captured


def _pixel_right_of(pdf: bytes, text: str) -> tuple[int, int, int]:
    """RGB just right of ``text`` on the page — inside its cell, outside the glyphs."""
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        page = document[0]
        (rect,) = page.search_for(text)
        pixmap = page.get_pixmap(dpi=renderers.PNG_DPI, alpha=False)
        scale = renderers.PNG_DPI / 72
        return pixmap.pixel(int((rect.x1 + 3) * scale), int((rect.y0 + rect.y1) / 2 * scale))


def _yellow_pixels(png: bytes) -> int:
    pixmap = pymupdf.Pixmap(png)
    samples, n = pixmap.samples, pixmap.n
    return sum(1 for i in range(0, len(samples), n)
               if samples[i] > 240 and samples[i + 1] > 240 and samples[i + 2] < 60)


def _text(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        return "\n".join(page.get_text() for page in document)


def _bold_spans(pdf: bytes) -> dict[str, bool]:
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        spans = [s for b in document[0].get_text("dict")["blocks"] for line in b.get("lines", [])
                 for s in line["spans"]]
    return {s["text"].strip(): "Bold" in s["font"] for s in spans}


# ── highlight ───────────────────────────────────────────────────────────────

def test_the_flagged_row_is_yellow_and_bold_and_the_others_stay_white(source_pdfs):
    delivery = _render(_params(highlight={"column": FLAG, "equals": "x"}))
    pdf = source_pdfs[0]
    assert _pixel_right_of(pdf, "MOCK-MAIN") == (255, 255, 0)
    assert _pixel_right_of(pdf, "MOCK-OTHER-1") == (255, 255, 255)
    assert _pixel_right_of(pdf, "MOCK-OTHER-2") == (255, 255, 255)
    bold = _bold_spans(pdf)
    assert bold["MOCK-MAIN"] and not bold["MOCK-OTHER-1"] and not bold["MOCK-OTHER-2"]
    assert _yellow_pixels(delivery.content) > 0  # the png itself carries the colour


def test_fill_and_bold_are_configurable(source_pdfs):
    _render(_params(highlight={"column": FLAG, "equals": "x", "fill": "#00ff00", "bold": False}))
    assert _pixel_right_of(source_pdfs[0], "MOCK-MAIN") == (0, 255, 0)
    assert not _bold_spans(source_pdfs[0])["MOCK-MAIN"]


def test_no_match_highlights_nothing_and_a_number_flag_matches_as_shown(source_pdfs):
    assert _yellow_pixels(_render(_params(highlight={"column": FLAG, "equals": "y"})).content) == 0
    _render(_params(highlight={"column": "Điểm", "equals": -300}))
    assert _pixel_right_of(source_pdfs[-1], "MOCK-MAIN") == (255, 255, 0)


def test_a_highlight_column_the_image_lacks_fails_loud():
    with pytest.raises(OperationError, match="highlight column 'Không có'"):
        _render(_params(highlight={"column": "Không có", "equals": "x"}))


def test_without_highlight_and_info_the_pdf_story_is_unchanged(monkeypatch):
    """Defaults: the same flowables as before R-11 (no info block, no row style)."""
    seen = []
    real = renderers._fitted_table

    def spy(*args, **kwargs):
        table = real(*args, **kwargs)
        seen.append(table)
        return table

    monkeypatch.setattr(renderers, "_fitted_table", spy)
    request = normalize_deliverables(_params())[0]
    assert (request.info, request.highlight) == (None, None)
    delivery = _render(_params())
    assert _yellow_pixels(delivery.content) == 0
    assert not [cmd for cmd in seen[0]._bkgrndcmds]  # no BACKGROUND command added


# ── info lines ──────────────────────────────────────────────────────────────

def test_info_lines_print_under_the_title_from_the_header_record(source_pdfs):
    params = {**_params(info=INFO, source_note="Nguồn ghi chú"), "header_table": "header"}
    _render(params, blackboard={"header": pd.DataFrame([HEADER])})
    text = _text(source_pdfs[-1])
    for label, value in [("Mã đơn", "MOCK-ORDER-9"), ("SĐT khách", "0000000000"),
                         ("Tên khách hàng", "Khách Mẫu"), ("Kết luận", "Điểm đã hoàn đúng"),
                         ("Nguồn", "Dữ liệu mẫu")]:
        assert label in text and value in text
    order = [text.index(s) for s in ("Bằng chứng mẫu", "MOCK-ORDER-9", "Nguồn ghi chú",
                                     "Mã giao dịch")]
    assert order == sorted(order)  # title → info block → source line → table


def test_header_as_records_and_an_absent_value_says_so(source_pdfs):
    params = {**_params(info=[{"label": "Kết luận", "from": "conclusion"}]),
              "header_table": "header"}
    _render(params, blackboard={"header": [{"conclusion": None}]})
    assert "Kết luận" in _text(source_pdfs[-1]) and "chưa có" not in _text(source_pdfs[-1])
    assert "—" in _text(source_pdfs[-1])  # #2361: an absent value is a dash


@pytest.mark.parametrize("blackboard, match", [
    ({}, "no field 'order_code'"),                                  # header not bound
    ({"header": pd.DataFrame([{"other": 1}])}, "no field 'order_code'"),
    ({"header": pd.DataFrame([HEADER, HEADER])}, "has 2 rows"),
    ({"header": "not a table"}, "is not a table"),
])
def test_a_header_that_can_not_answer_fails_loud(blackboard, match):
    params = {**_params(info=[{"label": "Mã đơn", "from": "order_code"}]), "header_table": "header"}
    with pytest.raises(OperationError, match=match):
        _render(params, blackboard=blackboard)


@pytest.mark.parametrize("deliverable, match", [
    ({"info": []}, "non-empty array"),
    ({"info": [{"label": "A"}]}, "info' line"),
    ({"info": [{"label": "A", "value": "1", "from": "b"}]}, "info' line"),
    ({"info": [{"label": " ", "value": "1"}]}, "info' line"),
    ({"highlight": {"column": FLAG}}, "highlight' must be"),
    ({"highlight": {"column": FLAG, "equals": "x", "colour": "red"}}, "highlight' must be"),
    ({"highlight": {"column": FLAG, "equals": "x", "fill": "yellow"}}, "#RRGGBB"),
    ({"highlight": {"column": FLAG, "equals": "x", "bold": "yes"}}, "'bold'"),
    ({"highlight": {"column": FLAG, "equals": True}}, "'equals'"),
    ({"info": [{"label": "A", "value": True}]}, "'value'"),
])
def test_bad_shapes_fail_loud(deliverable, match):
    with pytest.raises(ValueError, match=match):
        normalize_deliverables(_params(**deliverable))


def test_info_and_highlight_belong_to_png_only():
    for extra in ({"info": [{"label": "A", "value": "1"}]},
                  {"highlight": {"column": "a", "equals": "x"}}):
        with pytest.raises(ValueError, match="require a png"):
            normalize_deliverables({"deliverables": [
                {"channel": "download", "format": "pdf", "filename": "a.pdf", **extra}]})


# ── the library skill 1.1.0 ─────────────────────────────────────────────────

def _version(version: str) -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    return next(s for s in pack["skills"]
                if s["skill_id"] == "table_evidence_image" and s["version"] == version)


def test_1_1_0_is_a_minor_of_1_0_0_with_the_same_key():
    old, new = _version("1.0.0"), _version("1.1.0")
    assert infer_bump(old["spec"], new["spec"]) == "minor"
    contract = lambda e: {i["name"]: i["required"] for i in e["spec"]["inputs"]}  # noqa: E731
    assert contract(new) == {**contract(old), "header": False, "info": False, "highlight": False}
    assert new["spec"]["provenance"] == old["spec"]["provenance"]
    assert (new["credential"], new["delegation_level"]) == ("none", "L0")


def test_1_1_0_passes_its_contract_case_through_the_real_binder_and_interpreter():
    entry = _version("1.1.0")
    case = case_for(entry)
    assert case["params"]["highlight"] and case["params"]["info"]
    assert case_trial(entry, case)
    bad = copy.deepcopy(case)
    bad["inputs"]["header"] = []  # no header row ⇒ an info line reading it fails loud
    with pytest.raises(Exception, match="order_code"):
        case_trial(entry, bad)


def test_1_1_0_without_the_new_params_binds_the_1_0_0_image():
    params = {"columns": ["Mã"], "column_map": [{"as": "Mã", "from": "code"}]}
    old = bind_usage(_version("1.0.0"), params)["operations"][0]["params"]
    new = bind_usage(_version("1.1.0"), params)["operations"][0]["params"]
    assert {k: v for k, v in new.items() if k != "header_table"} == old
    assert new["header_table"] == "header"
    assert validate_skill_spec(bind_usage(_version("1.1.0"), params)).ok


def test_1_1_0_bound_with_highlight_and_info_is_valid_and_names_no_use_case():
    entry = _version("1.1.0")
    spec = bind_usage(entry, {"columns": ["Mã"], "info": INFO,
                              "highlight": {"column": "Mã", "equals": "x"}})
    assert validate_skill_spec(spec).ok
    deliverable = spec["operations"][0]["params"]["deliverables"][0]
    assert deliverable["info"] == INFO and deliverable["highlight"]["equals"] == "x"
    text = json.dumps(entry, ensure_ascii=False).casefold()
    assert not {"ams", "jira", "inc-15.1", "voucher"} & set(text.replace('"', " ").split())


# ── review (stage 1): markup from external data, number flags ───────────────

def test_markup_in_info_and_highlighted_cells_is_printed_as_text(source_pdfs):
    """Values come from external systems: reportlab Paragraph markup must be escaped."""
    frame = pd.DataFrame([{"Mã": "<b>A</b> & <font color='red'>B</font>", FLAG: "x"},
                          {"Mã": "<br/>", FLAG: ""}])
    params = {**_params(info=[{"label": "<i>Nhãn</i>", "from": "v"},
                              {"label": "Lit", "value": "<para>&amp;</para>"}],
                        highlight={"column": FLAG, "equals": "x"}),
              "header_table": "header"}
    _render(params, frame, blackboard={"header": [{"v": "<u>x</u> & y"}]})
    text = _text(source_pdfs[-1])
    for literal in ("<b>A</b> & <font color='red'>B</font>", "<br/>", "<i>Nhãn</i>",
                    "<u>x</u> & y", "<para>&amp;</para>"):
        assert literal in text.replace("\n", ""), literal


def test_a_whole_float_equals_matches_and_a_quantity_column_compares_plain_digits(source_pdfs):
    frame = pd.DataFrame([{"Mã": "MOCK-A", "Điểm": -1000}, {"Mã": "MOCK-B", "Điểm": 5}])
    req = normalize_deliverables(_params(highlight={"column": "Điểm", "equals": 5.0}))[0]
    assert req.highlight["equals"] == "5"
    _render({**_params(highlight={"column": "Điểm", "equals": -1000}),
             "column_map": [{"as": "Mã", "from": "Mã"}, {"as": "Điểm", "from": "Điểm",
                                                          "number": True}]}, frame)
    assert "-1.000" in _text(source_pdfs[-1])  # shown grouped …
    assert _pixel_right_of(source_pdfs[-1], "MOCK-A") == (255, 255, 0)  # … matched on digits
