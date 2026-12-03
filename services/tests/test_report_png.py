"""Report format ``png`` + library skill ``table_evidence_image`` (ams-inc-08-1-aegis T-18).

Real renders (reportlab + pymupdf, bundled font), no infra. The object store is the only
stand-in: ``upload_rendered_content`` and the bucket setting, as in test_report_delivery.
"""
from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path

import pandas as pd
import pymupdf
import pytest

from services.runtime import object_refs
from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.report_delivery import materialize, normalize_deliverables, renderers
from services.runtime.report_delivery.capabilities import OUTPUT_FORMATS
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs
from services.runtime.specs.report_artifact_output import materialize_report_artifacts
from services.runtime.specs.validator import validate_skill_spec

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TITLE = "Bằng chứng thanh toán đơn MOCK-0001"
NOTE = "Nguồn: dữ liệu đọc qua API lúc 06/11/2026 09:30, không phải ảnh chụp màn hình"
PACK = Path(report.__file__).parents[1] / "workforce_seed" / "packs" / "library-report.json"


def _params(**extra) -> dict:
    return {"deliverables": [{
        "channel": "download", "format": "png", "filename": "evidence.png",
        "title": TITLE, "source_note": NOTE,
    }], **extra}


def _render(frame: pd.DataFrame, **extra):
    artifact = asyncio.run(report.execute(_params(**extra), frame, OpContext(expr=ExprEngine())))
    return artifact, artifact.deliveries[0]


@pytest.fixture
def source_pdfs(monkeypatch):
    """The PDF each image was rasterized from (its text is what the image shows)."""
    captured: list[bytes] = []
    real = renderers._pdf_bytes

    def spy(*args, **kwargs):
        captured.append(real(*args, **kwargs))
        return captured[-1]

    monkeypatch.setattr(renderers, "_pdf_bytes", spy)
    return captured


def _text(pdf: bytes) -> str:
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        return "\n".join(page.get_text() for page in document)


def _inked_rows(pixmap: pymupdf.Pixmap, top: int, bottom: int) -> int:
    samples, stride = pixmap.samples, pixmap.stride
    return sum(1 for y in range(top, bottom)
               if any(byte < 200 for byte in samples[y * stride:(y + 1) * stride]))


# ── the render ──────────────────────────────────────────────────────────────

def test_renders_vietnamese_table_to_a_real_png(source_pdfs):
    frame = pd.DataFrame([
        {"Mã": "MOCK-0001", "Phương thức": "Chuyển khoản ngân hàng", "Số tiền": 1500000},
    ])
    artifact, delivery = _render(frame)
    assert delivery.format == "png" and delivery.media_type == "image/png"
    assert delivery.filename == "evidence.png"
    assert delivery.content.startswith(PNG_SIGNATURE)
    assert 1000 < len(delivery.content) <= renderers.PNG_MAX_BYTES
    image = pymupdf.Pixmap(delivery.content)
    assert image.width > 1500  # landscape A4 at PNG_DPI
    assert _inked_rows(image, 0, image.height) > 50
    assert artifact.row_count == 1
    # Vietnamese stays right: the rasterized PDF carries the text in the bundled font.
    text = _text(source_pdfs[0])
    for wanted in (TITLE, NOTE, "Phương thức", "Chuyển khoản ngân hàng", "1500000"):
        assert wanted in text.replace("\n", " ")
    with pymupdf.open(stream=source_pdfs[0], filetype="pdf") as document:
        spans = [span for block in document[0].get_text("dict")["blocks"]
                 for line in block["lines"] for span in line["spans"]]
        assert spans and all("NotoSans" in span["font"] for span in spans)


def test_the_image_says_when_it_was_fetched_to_the_minute_and_names_no_zone(source_pdfs):
    """AD-33 / #2361: an image on a ticket outlives the run; its footer carries the moment, as
    ``Thời gian kiểm tra hệ thống dd/mm/yyyy hh:mm`` — no seconds, no zone name (the tenant's own clock)."""
    _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    text = _text(source_pdfs[0]).replace("\n", " ")
    assert re.search(r"Thời gian kiểm tra hệ thống \d{2}/\d{2}/\d{4} \d{2}:\d{2}(?!:)", text)
    assert "Asia/" not in text and "Ảnh tạo lúc" not in text


def test_an_iso_time_with_a_zone_is_drawn_in_vn_time_and_names_no_zone(source_pdfs):
    """#2361: ``Z`` / an offset in a cell ⇒ the tenant's clock (+7), ``dd/mm/yyyy hh:mm``."""
    _render(pd.DataFrame([{"Ngày": "2026-11-02T04:31:43.45+00:00, 2026-10-01T02:00:00Z", "Mã": "x"}]))
    text = _text(source_pdfs[0]).replace("\n", " ")
    assert "02/11/2026 11:31, 01/10/2026 09:00" in text
    assert "UTC" not in text and "T04:31" not in text


def test_a_text_shaped_like_iso_but_not_a_time_is_drawn_as_sent(source_pdfs):
    """#2361: month 13 / hour 25 must not fail the whole render."""
    _render(pd.DataFrame([{"Ngày": "2026-13-45T25:00:00", "Mã": "x"}]))
    assert "2026-13-45T25:00:00" in _text(source_pdfs[0]).replace("\n", " ")


def test_the_footer_is_one_line_the_source_then_the_moment():
    """``Nguồn: … · Thời gian kiểm tra hệ thống …`` (#2361): the source note and the moment share one paragraph."""
    from services.runtime.report_delivery.capabilities import DeliveryRequest
    from services.runtime.report_delivery.image_info import source_line

    def line(language: str, note: str | None) -> str:
        return source_line(DeliveryRequest(channel="download", format="png", source_note=note),
                           renderers._drawn_at(language))

    assert re.fullmatch(r"Nguồn: hệ thống X · Thời gian kiểm tra hệ thống \d{2}/\d{2}/\d{4} \d{2}:\d{2}",
                        line("vi", "Nguồn: hệ thống X"))
    assert re.fullmatch(r"Source: X · System checked at \d{2}/\d{2}/\d{4} \d{2}:\d{2}",
                        line("en", "Source: X"))
    assert line("vi", None).startswith("Thời gian kiểm tra hệ thống ")  # no source note: the moment alone


def test_png_crops_the_blank_rest_of_the_page():
    _, delivery = _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    image = pymupdf.Pixmap(delivery.content)
    assert image.height < image.width / 2


def test_absent_values_say_so_and_a_real_zero_stays_zero(source_pdfs):
    frame = pd.DataFrame([
        {"Mã": "A", "Đã thu": 0, "Còn thiếu": None, "Ngày": None, "Ghi chú": ""},
        {"Mã": "B", "Đã thu": 1500000, "Còn thiếu": 250000.0, "Ngày": "2026-11-06", "Ghi chú": "  "},
    ])
    assert frame["Còn thiếu"].dtype == float  # the gap widened the column: 250000.0, NaN
    _render(frame)
    cells = _text(source_pdfs[0]).split("\n")
    assert cells.count("—") == 4 and "chưa có" not in cells  # #2361: a dash
    assert "0" in cells and "1500000" in cells
    assert "250000" in cells and "250000.0" not in cells
    assert not {"nan", "NaN", "None", "NaT"} & set(cells)


def _quantity(*names: str) -> list[dict]:
    return [{"as": name, "from": name, "number": True} for name in names]


def test_declared_quantities_read_with_thousands_and_keep_every_digit(source_pdfs):
    frame = pd.DataFrame([
        {"Mã": "A1", "Số tiền": 29190000, "Thuế": 1234.5, "Lệch": -1000000, "Đã thu": True},
        {"Mã": "B2", "Số tiền": 999, "Thuế": 0.125, "Lệch": 0, "Đã thu": False},
    ])
    _render(frame, column_map=_quantity("Số tiền", "Thuế", "Lệch"))
    cells = _text(source_pdfs[0]).split("\n")
    assert {"29.190.000", "1.234,5", "-1.000.000", "999", "0,125", "0"} <= set(cells)
    assert {"True", "False"} <= set(cells)  # a flag is not a number


def test_a_code_held_as_a_number_never_gets_separators(source_pdfs):
    """Only the author can tell an amount from an id: nothing is grouped undeclared, whatever
    its type, including a whole number widened to float by a gap in its column."""
    frame = pd.DataFrame([{"Mã đơn": 592086099, "Mã phiếu": 1234567.0, "Số tiền": 1500000},
                          {"Mã đơn": 592086100, "Mã phiếu": None, "Số tiền": 2500000}])
    assert frame["Mã phiếu"].dtype == float
    _render(frame, column_map=_quantity("Số tiền"), columns=["Mã đơn", "Mã phiếu", "Số tiền"])
    cells = _text(source_pdfs[0]).split("\n")
    assert {"592086099", "592086100", "1234567", "1.500.000", "2.500.000"} <= set(cells)
    assert not {"592.086.099", "1.234.567"} & set(cells)


def test_a_declared_quantity_survives_the_column_selection():
    """``number_columns`` rides on the report through both projections of ``execute``."""
    artifact, _ = _render(pd.DataFrame([{"x": 1, "y": 2}]),
                          column_map=[{"as": "Tiền", "from": "x", "number": True}],
                          columns=["Tiền"])
    assert artifact.columns == ["Tiền"]
    with pytest.raises(OperationError, match="'number' must be"):
        _render(pd.DataFrame([{"x": 1}]), column_map=[{"as": "T", "from": "x", "number": "yes"}])


@pytest.mark.parametrize(("value", "language", "shown"), [
    (1234567.5, "en", "1,234,567.5"), (1234567.5, "vi", "1.234.567,5"),
    (2 ** 63, "vi", "9.223.372.036.854.775.808"),
    (10 ** 400, "vi", "10." + ".".join(["000"] * 133)),
    (1e22, "vi", "10.000.000.000.000.000.000.000"), (1e-7, "vi", "0,0000001"),
    (-0.5, "vi", "-0,5"), (0, "vi", "0"), (float("inf"), "vi", "inf"), (True, "vi", "True"),
])
def test_a_quantity_keeps_every_digit_at_the_edges(value, language, shown):
    assert renderers._cell_text(value, "x", language, quantity=True) == shown


def test_a_code_stays_on_one_line_when_the_page_can_hold_it(source_pdfs):
    """Equal columns (the old layout) broke this code mid-token; the short columns give way."""
    code = "PAY-FRT-2026-11-02-0000592086099-A"
    frame = pd.DataFrame([{"Mã thanh toán": code, "Phương thức": "Chuyển khoản", "Số tiền": 5,
                           "Đã thu": "Chưa thu", "Số đã thu": 0, "Còn phải thu": 5,
                           "Ngày thu": "02/11/2026 04:31 UTC"}])
    _render(frame)
    with pymupdf.open(stream=source_pdfs[0], filetype="pdf") as document:
        assert code in [word[4] for word in document[0].get_text("words")]


def test_column_widths_follow_the_content_and_fill_the_page():
    measure = lambda text: 10.0 * len(text)  # noqa: E731 — one-line stand-in for the font
    wide, short = renderers._column_widths([["x" * 30], ["y"]], measure, 500)
    assert wide >= 300 + renderers._CELL_PADDING_PT and short < wide
    assert wide + short == pytest.approx(500)
    # more text than page: each column keeps its longest word first, the rest shares the room
    many = renderers._column_widths([["aaaa " * 40], ["bbbbbbbbbb"], ["c"]], measure, 400)
    assert many[1] >= 100 + renderers._CELL_PADDING_PT
    assert sum(many) == pytest.approx(400) and many[0] > many[2]
    # words that cannot all fit: scaled, still the whole page
    assert sum(renderers._column_widths([["a" * 90], ["b" * 90]], measure, 400)) == \
        pytest.approx(400)


def test_a_short_label_stays_on_one_line_and_the_longest_text_wraps():
    measure = lambda text: 10.0 * len(text)  # noqa: E731
    short, long_ = renderers._column_widths([["Đã thu"], ["một câu rất dài " * 10]], measure, 400)
    assert short >= 60 + renderers._CELL_PADDING_PT
    assert short + long_ == pytest.approx(400)


def test_one_huge_value_can_not_squeeze_the_other_columns_past_their_padding():
    """Scaling every column by the same factor left a short one narrower than its padding, which
    reportlab refuses: the short columns stay whole, the widest gives way."""
    measure = lambda text: 10.0 * len(text)  # noqa: E731
    tiny, huge, code = renderers._column_widths([["x"], ["y" * 2000], ["MÃ-0001"]], measure, 400)
    assert tiny >= renderers._MIN_COLUMN_PT and code >= 70 + renderers._CELL_PADDING_PT
    assert tiny + huge + code == pytest.approx(400)


@pytest.mark.parametrize("row", [
    {"a": "x", "b": "y" * 2000, "c": "z"},
    {"a": "x", "b": "y" * 400, "c": "z" * 400, "d": "1"},
    {"a": "x", "b": "y" * 300, **{f"k{i}": "1" for i in range(20)}},
], ids=["one-huge", "two-huge", "huge-and-many"])
def test_a_table_with_one_huge_value_still_renders_whole(source_pdfs, row):
    _render(pd.DataFrame([row]))
    text = _text(source_pdfs[0]).replace("\n", "")
    assert max(row.values(), key=len) in text


def test_more_columns_than_the_page_holds_fail_with_the_reason():
    with pytest.raises(OperationError, match="120 columns, the page holds"):
        _render(pd.DataFrame([{f"C{i}": 1 for i in range(120)}]))


def test_no_column_at_all_fails_with_the_reason():
    with pytest.raises(OperationError, match="at least one column"):
        _render(pd.DataFrame([{}]))


def test_a_word_too_wide_for_its_column_breaks_at_its_own_separator():
    measure = lambda text: 10.0 * len(text)  # noqa: E731
    assert renderers._soft_broken("PAY-FRT-2026", measure, 90) == "PAY-FRT-<br/>2026"
    assert renderers._soft_broken("PAY-FRT-2026", measure, 200) == "PAY-FRT-2026"
    assert renderers._soft_broken("a<b>-c&d", measure, 30) == "a&lt;b&gt;-<br/>c&amp;d"  # escaped
    # no separator: left whole for the paragraph to wrap, nothing is cut
    assert renderers._soft_broken("X" * 40, measure, 90) == "X" * 40


def test_an_empty_table_is_stated_not_a_bare_header(source_pdfs):
    artifact, _ = _render(pd.DataFrame(columns=["Mã", "Số tiền"]))
    assert artifact.row_count == 0
    assert _text(source_pdfs[0]).split("\n").count("—") == 2


def test_markup_in_the_data_is_text_not_reportlab_markup(source_pdfs):
    frame = pd.DataFrame([{"Mã <b>": "<font color='red'>x</font> & y"}])
    asyncio.run(report.execute(
        {"deliverables": [{"channel": "download", "format": "png", "filename": "e.png",
                           "title": "a <i> b & c", "source_note": "<para>"}]},
        frame, OpContext(expr=ExprEngine())))
    text = _text(source_pdfs[0]).replace("\n", " ")
    for wanted in ("a <i> b & c", "<para>", "Mã <b>", "<font color='red'>x</font> & y"):
        assert wanted in text


def test_a_wide_table_stays_on_the_page(source_pdfs):
    frame = pd.DataFrame([{f"Cột dài số {i}": "giá-trị-rất-dài-không-có-khoảng-trắng-" * 3
                           for i in range(12)}])
    _render(frame)
    with pymupdf.open(stream=source_pdfs[0], filetype="pdf") as document:
        for page in document:
            assert all(word[2] <= page.rect.width for word in page.get_text("words"))


def test_many_pages_become_one_image_with_every_page_in_it(source_pdfs):
    frame = pd.DataFrame([{"Mã": f"MOCK-{i:04d}", "Số tiền": i} for i in range(120)])
    _, delivery = _render(frame)
    with pymupdf.open(stream=source_pdfs[0], filetype="pdf") as document:
        assert document.page_count >= 2
        one_page_px = document[0].rect.height * renderers.PNG_DPI / 72
        pages = document.page_count
    assert "MOCK-0119" in _text(source_pdfs[0])
    image = pymupdf.Pixmap(delivery.content)
    assert delivery.content.startswith(PNG_SIGNATURE)
    # Each page is cropped to its printed part, the last one is partial.
    assert image.height > one_page_px * (pages - 1) * 0.7
    # Every page was really copied into the canvas, none left blank.
    band = image.height // pages
    assert all(_inked_rows(image, i * band, (i + 1) * band) > 50 for i in range(pages))


def test_too_many_pages_fail_before_rastering(monkeypatch):
    monkeypatch.setattr(renderers, "PNG_MAX_PAGES", 1)
    frame = pd.DataFrame([{"Mã": f"MOCK-{i:04d}"} for i in range(120)])
    with pytest.raises(OperationError, match="limit 1"):
        _render(frame)


def test_the_size_limit_is_5_mb_and_fails_loud(monkeypatch):
    assert renderers.PNG_MAX_BYTES == 5 * 1024 * 1024
    monkeypatch.setattr(renderers, "PNG_MAX_BYTES", 100)
    with pytest.raises(OperationError, match="over the 100-byte limit"):
        _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))


def test_columns_select_and_a_missing_column_fails_loud(source_pdfs):
    frame = pd.DataFrame([{"Mã": "MOCK-0001", "Mã giao dịch đối tác": "SECRET-TXN"}])
    artifact, _ = _render(frame, columns=["Mã"])
    assert artifact.columns == ["Mã"]
    assert "SECRET-TXN" not in _text(source_pdfs[0])
    with pytest.raises(OperationError, match="report columns absent"):
        _render(frame, columns=["Không có"])


# ── the request contract ────────────────────────────────────────────────────

def test_heading_lines_belong_to_png_only():
    for name in ("title", "source_note"):
        with pytest.raises(ValueError, match="requires a png"):
            normalize_deliverables({"deliverables": [
                {"channel": "download", "format": "pdf", "filename": "a.pdf", name: "x"}]})
    # #2360 (document-image-read R-12): a blank source line = no source line; the title stays
    # required text
    with pytest.raises(ValueError, match="non-empty"):
        normalize_deliverables({"deliverables": [
            {"channel": "download", "format": "png", "filename": "a.png", "title": " "}]})
    blank = normalize_deliverables({"deliverables": [
        {"channel": "download", "format": "png", "filename": "a.png", "title": "T",
         "source_note": " "}]})[0]
    assert (blank.title, blank.source_note, blank.show_source_line) == ("T", None, True)
    hidden = normalize_deliverables({"deliverables": [
        {"channel": "download", "format": "png", "filename": "a.png", "title": "T",
         "source_note": "", "show_source_line": False}]})[0]
    assert hidden.show_source_line is False
    with pytest.raises(ValueError, match="requires a png"):
        normalize_deliverables({"deliverables": [
            {"channel": "download", "format": "pdf", "filename": "a.pdf", "show_source_line": False}]})
    with pytest.raises(ValueError, match="true or false"):
        normalize_deliverables({"deliverables": [
            {"channel": "download", "format": "png", "filename": "a.png", "title": "T",
             "show_source_line": "no"}]})


def test_show_source_line_false_omits_source_and_fetched_at(source_pdfs):
    """When show_source_line is False, neither Nguồn nor Thời gian kiểm tra hệ thống is drawn on the PNG."""
    frame = pd.DataFrame([{"Bước": "tạo đơn", "Mã NV": "00103"}])
    params = {"deliverables": [{
        "channel": "download", "format": "png", "filename": "clean.png",
        "title": "Thao tác của user", "source_note": "Nguồn: hệ thống X", "show_source_line": False,
    }]}
    asyncio.run(report.execute(params, frame, OpContext(expr=ExprEngine())))
    text = _text(source_pdfs[0]).replace("\n", " ")
    assert "Thao tác của user" in text and "00103" in text
    assert "Nguồn:" not in text and "Thời gian kiểm tra hệ thống" not in text and "System checked at" not in text


def test_filename_extension_is_png_and_inline_is_refused():
    request = normalize_deliverables({"deliverables": [
        {"channel": "download", "format": "png", "filename": "a.pdf"}]})[0]
    assert request.filename == "a.png"
    with pytest.raises(ValueError, match="does not support channel"):
        normalize_deliverables({"deliverables": [{"channel": "inline", "format": "png"}]})


def test_png_is_not_offered_in_the_portal_output_picker():
    assert "png" not in OUTPUT_FORMATS


# ── the file a later step takes ─────────────────────────────────────────────

class _Store:
    def __init__(self):
        self.rows: list[tuple] = []

    def add_artifact(self, run_id, name, path, content_type=None, size_bytes=None):
        self.rows.append((run_id, name, path, content_type, size_bytes))
        return len(self.rows)


@pytest.fixture
def object_store(monkeypatch):
    uploads: dict[str, bytes] = {}

    def upload(content, *, key, media_type):
        uploads[key] = content
        return len(content)

    monkeypatch.setattr(materialize, "upload_rendered_content", upload)
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: "platform")
    return uploads


def _materialize(artifact, store, tenant_id="fptshop"):
    outputs = {"report": artifact}
    written = materialize_report_artifacts(
        outputs, run_id="run-1", step_id="s03", store=store, warnings_out=(warnings := []),
        tenant_id=tenant_id)
    return outputs, written, warnings


def test_a_stored_png_hands_on_a_tenant_ref_and_no_bytes(object_store):
    artifact, delivery = _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    store = _Store()
    outputs, written, warnings = _materialize(artifact, store)
    key = "tenants/fptshop/runs/run-1/s03/evidence.png"
    assert written == ["evidence.png"] and not warnings
    assert object_store == {key: delivery.content}
    assert store.rows == [("run-1", "evidence.png", key, "image/png", len(delivery.content))]

    wire = jsonsafe_outputs(outputs)["report"]
    ref = f"minio://platform/{key}"
    assert wire["ref"] == ref
    assert wire["deliverables"][0]["ref"] == ref
    assert "content" not in wire["deliverables"][0]
    # What the attachment step will read: refused for any other tenant.
    assert object_refs.require_tenant_ref(wire["ref"], "fptshop") == ("platform", key)
    with pytest.raises(object_refs.RefError):
        object_refs.require_tenant_ref(wire["ref"], "long_chau")


@pytest.mark.parametrize("tenant", [None, ""])
def test_no_tenant_fails_the_step_instead_of_a_warning(object_store, tenant):
    artifact, _ = _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    with pytest.raises(materialize.DeliveryRefError, match="tenant"):
        _materialize(artifact, _Store(), tenant_id=tenant)
    assert not object_store


def test_no_object_store_fails_the_step(monkeypatch):
    monkeypatch.setattr(materialize, "upload_rendered_content", lambda *a, **k: None)
    artifact, _ = _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    with pytest.raises(materialize.DeliveryRefError, match="not stored"):
        _materialize(artifact, _Store())


def test_a_storage_error_fails_the_step_without_leaking_its_message(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("https://user:pw@internal-host/bucket")

    monkeypatch.setattr(materialize, "upload_rendered_content", boom)
    artifact, _ = _render(pd.DataFrame([{"Mã": "MOCK-0001"}]))
    with pytest.raises(materialize.DeliveryRefError, match="ConnectionError") as caught:
        _materialize(artifact, _Store())
    assert "internal-host" not in str(caught.value)


def test_other_formats_keep_their_key_warning_and_shape(monkeypatch):
    monkeypatch.setattr(materialize, "upload_rendered_content", lambda c, **k: len(c))
    artifact = asyncio.run(report.execute(
        {"deliverables": [{"channel": "download", "format": "xlsx", "filename": "r.xlsx"}]},
        pd.DataFrame([{"a": 1}]), OpContext(expr=ExprEngine())))
    store = _Store()
    outputs, written, _ = _materialize(artifact, store, tenant_id="fptshop")
    assert written == ["r.xlsx"] and store.rows[0][2] == "runs/run-1/s03/r.xlsx"
    public = outputs["report"].public_dict()
    assert "ref" not in public and "ref" not in public["deliverables"][0]

    monkeypatch.setattr(materialize, "upload_rendered_content", lambda c, **k: None)
    _, written, warnings = _materialize(artifact, _Store())
    assert written == [] and "not stored" in warnings[0]


# ── the library skill ───────────────────────────────────────────────────────

def _entry() -> dict:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    return next(s for s in pack["skills"] if s["skill_id"] == "table_evidence_image")


def test_the_skill_passes_its_contract_case_through_the_real_binder_and_interpreter():
    entry = _entry()
    assert (entry["version"], entry["credential"], entry["delegation_level"]) == (
        "1.0.0", "none", "L0")
    assert case_trial(entry, case_for(entry))


def test_the_skill_requires_its_table_heading_and_columns():
    entry = _entry()
    inputs = {i["name"]: i for i in entry["spec"]["inputs"]}
    assert all(inputs[n]["required"] for n in ("rows", "title", "source_note", "filename",
                                               "columns"))
    assert {n: inputs[n]["source"] for n in ("title", "source_note", "filename")} == {
        "title": "user", "source_note": "user", "filename": "user"}
    assert [o["name"] for o in entry["spec"]["outputs"]] == ["report"]
    case = copy.deepcopy(case_for(entry))
    del case["inputs"]["title"]
    with pytest.raises(Exception, match="title"):
        case_trial(entry, case)


def test_the_bound_spec_is_valid_and_names_no_use_case():
    entry = _entry()
    spec = bind_usage(entry, {"columns": ["Mã"]})
    assert validate_skill_spec(spec).ok
    assert "column_map" not in spec["operations"][0]["params"]
    text = json.dumps(entry, ensure_ascii=False).casefold()
    assert not {"ams", "jira", "ispayment", "oms", "inc-08"} & set(text.replace('"', " ").split())


def test_table_evidence_image_1_3_0_passes_contract_trial_and_hides_source_line():
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    entry = next(s for s in pack["skills"] if s["skill_id"] == "table_evidence_image" and s["version"] == "1.3.0")
    assert case_trial(entry, case_for(entry))
    spec = bind_usage(entry, {"columns": ["Mã"], "show_source_line": False})
    assert validate_skill_spec(spec).ok
    assert spec["operations"][0]["params"]["deliverables"][0]["show_source_line"] is False

