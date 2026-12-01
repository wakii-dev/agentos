"""``split_by``: one output file per group of a column (spec hr-16-work-assignment-decision G-2, T-4)."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile

import pandas as pd
import pytest

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.report_delivery.capabilities import normalize_deliverables
from services.runtime.specs.expr_engine import ExprEngine

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _run(params: dict, frame: pd.DataFrame, extra: dict | None = None):
    ctx = OpContext(expr=ExprEngine(), extra=extra if extra is not None else {})
    return asyncio.run(report.execute(params, frame, ctx))


def _params(**deliverable) -> dict:
    return {"deliverables": [{"channel": "download", "format": "csv", **deliverable}]}


def _xlsx_template() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "Mau"
    book.active.append(["{{ma_nv}}", "{{ghi_chu}}"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _docx_template() -> bytes:
    body = ("<w:p><w:r><w:t>Shop {{ten}}</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r>"
            "<w:t>{{ho_ten}}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>")
    document = f'<?xml version="1.0"?><w:document {W}><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("word/document.xml", document.encode())
    return out.getvalue()


def _text(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return " ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", archive.read("word/document.xml").decode()))


FRAME = pd.DataFrame({"shop": ["B1", "A2", "B1", "C3"], "ten": ["x", "y", "x", "z"],
                      "ho_ten": ["An", "Bình", "Chi", "Dũng"]})


def test_one_file_per_group_in_first_seen_order():
    art = _run(_params(filename="ds-{shop}.csv", split_by="shop"), FRAME)
    assert [d.filename for d in art.deliveries] == ["ds-B1.csv", "ds-A2.csv", "ds-C3.csv"]
    first = art.deliveries[0].content.decode("utf-8-sig")
    assert "An" in first and "Chi" in first and "Bình" not in first
    assert art.row_count == 4


def test_without_split_by_is_the_single_file():
    art = _run(_params(filename="ds.csv"), FRAME)
    assert [d.filename for d in art.deliveries] == ["ds.csv"]


def test_docx_template_one_file_per_group_split_column_need_not_be_a_cell():
    extra = {"template_files": {"tpl": _docx_template()}}
    params = _params(format="docx", filename="QD_{shop}.docx", split_by="shop",
                     template={"input": "tpl", "mode": "marker"})
    art = _run(params, FRAME, extra)
    assert [d.filename for d in art.deliveries] == ["QD_B1.docx", "QD_A2.docx", "QD_C3.docx"]
    assert "An" in _text(art.deliveries[0].content)
    assert "Chi" in _text(art.deliveries[0].content) and "Bình" not in _text(art.deliveries[0].content)
    assert "Bình" in _text(art.deliveries[1].content)


def test_xlsx_marker_template_split():
    frame = pd.DataFrame({"ma_nv": ["1", "2", "3"], "ghi_chu": ["a", "b", "c"]})
    params = _params(format="xlsx", filename="f-{ma_nv}.xlsx", split_by="ma_nv",
                     template={"input": "tpl", "sheet": "Mau", "mode": "marker"})
    art = _run(params, frame, {"template_files": {"tpl": _xlsx_template()}})
    assert [d.filename for d in art.deliveries] == ["f-1.xlsx", "f-2.xlsx", "f-3.xlsx"]


def test_xlsx_marker_template_split_column_need_not_be_a_cell():
    from openpyxl import load_workbook

    frame = pd.DataFrame({"form": ["F1", "F2", "F1"], "ma_nv": ["1", "2", "3"],
                          "ghi_chu": ["a", "b", "c"]})
    params = _params(format="xlsx", filename="f-{form}.xlsx", split_by="form",
                     template={"input": "tpl", "sheet": "Mau", "mode": "marker"})
    art = _run(params, frame, {"template_files": {"tpl": _xlsx_template()}})
    assert [d.filename for d in art.deliveries] == ["f-F1.xlsx", "f-F2.xlsx"]
    rows = list(load_workbook(io.BytesIO(art.deliveries[0].content))["Mau"].values)
    assert rows == [("1", "a"), ("3", "c")]


def test_xlsx_marker_template_split_still_rejects_an_unmarked_data_column():
    frame = pd.DataFrame({"form": ["F1"], "ma_nv": ["1"], "ghi_chu": ["a"], "la": ["x"]})
    params = _params(format="xlsx", filename="f-{form}.xlsx", split_by="form",
                     template={"input": "tpl", "sheet": "Mau", "mode": "marker"})
    with pytest.raises(OperationError, match="la"):
        _run(params, frame, {"template_files": {"tpl": _xlsx_template()}})


def test_missing_split_column_fails_loud_naming_it():
    with pytest.raises(OperationError, match="nope"):
        _run(_params(filename="a-{nope}.csv", split_by="nope"), FRAME)


def test_missing_placeholder_column_fails_loud_naming_it():
    with pytest.raises(OperationError, match="ghost"):
        _run(_params(filename="a-{ghost}.csv", split_by="shop"), FRAME)


def test_over_cap_fails_loud(monkeypatch):
    monkeypatch.setattr(report, "REPORT_SPLIT_MAX_FILES", 2)
    with pytest.raises(OperationError, match="over the limit 2"):
        _run(_params(filename="{shop}.csv", split_by="shop"), FRAME)


def test_cap_is_500():
    assert report.REPORT_SPLIT_MAX_FILES == 500
    frame = pd.DataFrame({"k": [str(i) for i in range(501)]})
    with pytest.raises(OperationError, match="501 files"):
        _run(_params(filename="{k}.csv", split_by="k"), frame)
    assert len(_run(_params(filename="{k}.csv", split_by="k"), frame.head(500)).deliveries) == 500


@pytest.mark.parametrize("value, name", [
    ("../../etc/passwd", "passwd"), ("a/b", "b"), ("..", None), ("", None),
    ("x..y", "x_y"), (".hidden", "hidden"), ("a b?*", "a_b_"),
])
def test_values_become_a_safe_base_name(value, name):
    frame = pd.DataFrame({"k": [value]})
    if name is None:
        with pytest.raises(OperationError, match="no file name"):
            _run(_params(filename="f-{k}.csv", split_by="k"), frame)
        return
    (delivery,) = _run(_params(filename="f-{k}.csv", split_by="k"), frame).deliveries
    assert delivery.filename == f"f-{name}.csv"
    assert "/" not in delivery.filename and ".." not in delivery.filename


def test_groups_with_the_same_safe_name_fail_loud():
    frame = pd.DataFrame({"k": ["a/b", "x/b"]})
    with pytest.raises(OperationError, match="same file name"):
        _run(_params(filename="{k}.csv", split_by="k"), frame)


def test_split_file_clashing_with_another_download_fails_loud():
    params = {"deliverables": [
        {"channel": "download", "format": "csv", "filename": "{shop}.csv", "split_by": "shop"},
        {"channel": "download", "format": "csv", "filename": "B1.csv"}]}
    with pytest.raises(OperationError, match="share a name: B1.csv"):
        _run(params, FRAME)

def test_zero_rows_gives_no_file_and_a_warning():
    extra: dict = {}
    art = _run(_params(filename="{shop}.csv", split_by="shop"), FRAME.iloc[0:0], extra)
    assert art.deliveries == ()
    assert any("shop" in w for w in extra["warnings"])


def test_an_untyped_empty_table_gives_no_file_and_a_warning_not_a_column_error():
    """AD-13: a source that answered with no rows hands the report a table with no columns at
    all; that is "nothing to split", not a missing split column (a typed table still fails)."""
    extra: dict = {}
    art = _run(_params(filename="{shop}-{day}.csv", split_by="shop"), pd.DataFrame(), extra)
    assert art.deliveries == ()
    assert any("shop" in w for w in extra["warnings"])
    with pytest.raises(OperationError, match="nope"):
        _run(_params(filename="a-{nope}.csv", split_by="nope"), FRAME.iloc[0:0])


@pytest.mark.parametrize("deliverable, message", [
    ({"channel": "inline", "format": "text", "split_by": "shop"}, "download"),
    ({"channel": "download", "format": "csv", "filename": "a.csv", "split_by": "shop"}, "placeholder"),
    ({"channel": "download", "format": "csv", "filename": "a-{shop}.csv", "split_by": ""}, "column name"),
])
def test_normalize_refuses_bad_split_by(deliverable, message):
    with pytest.raises(ValueError, match=message):
        normalize_deliverables({"deliverables": [deliverable]})


def test_normalize_keeps_split_by_and_allows_same_name_pattern_once():
    (request,) = normalize_deliverables(
        {"deliverables": [{"channel": "download", "format": "docx", "filename": "q-{shop}.docx",
                           "split_by": " shop ", "template": {"input": "t", "mode": "marker"}}]})
    assert request.split_by == "shop" and request.filename == "q-{shop}.docx"


# ── file names go through the same normalisation as every other download name (#1931) ──

def test_a_value_ending_in_a_dot_does_not_leave_a_double_dot_in_the_name():
    """``x.`` + ``.csv`` would be ``x..csv`` (a dot-dot name, and Windows drops the trailing dot)."""
    frame = pd.DataFrame({"k": ["x.", "y. "]})
    names = [d.filename for d in _run(_params(filename="f-{k}.csv", split_by="k"), frame).deliveries]
    assert names == ["f-x.csv", "f-y.csv"]


def test_the_extension_always_comes_from_the_deliverable_format():
    frame = pd.DataFrame({"k": ["x.pdf"]})
    (delivery,) = _run(_params(filename="f-{k}", split_by="k"), frame).deliveries
    assert delivery.filename.endswith(".csv") and delivery.filename.count(".csv") == 1


def test_names_that_differ_only_by_case_are_a_clash():
    frame = pd.DataFrame({"k": ["Ab", "aB"]})
    with pytest.raises(OperationError, match="same file name"):
        _run(_params(filename="{k}.csv", split_by="k"), frame)


def test_a_split_file_clashing_by_case_with_another_download_fails_loud():
    params = {"deliverables": [
        {"channel": "download", "format": "csv", "filename": "{shop}.csv", "split_by": "shop"},
        {"channel": "download", "format": "csv", "filename": "b1.csv"}]}
    with pytest.raises(OperationError, match="share a name"):
        _run(params, FRAME)


def test_a_too_long_file_name_fails_loud():
    frame = pd.DataFrame({"k": ["a" * 300]})
    with pytest.raises(OperationError, match="too long"):
        _run(_params(filename="{k}.csv", split_by="k"), frame)
