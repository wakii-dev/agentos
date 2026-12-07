"""#2542 — a template report whose table is untyped-empty says "no data", not "wrong template".

A source that answered with no rows (HR-12: Inside ``totalEmployee 0``) reaches the fill step as a
table with no rows AND no columns (AD-13, ``specs/empty_passthrough.py``). Matching the template's
``{{markers}}`` against no column used to fail with "ô đánh dấu không có cột dữ liệu: …", which
told HR their template was wrong. The rule now matches ``split_by``: no file, one note
(``report.NO_DATA_NOTE``). A table WITH columns that do not match the markers still fails loud.
"""
from __future__ import annotations

import asyncio
import io

import pandas as pd
import pytest

from services.runtime.operations import report
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

TEMPLATE = {"input": "tpl", "sheet": "Mau", "mode": "marker"}


def _xlsx_template() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "Mau"
    book.active.append(["{{ma_nv}}", "{{ghi_chu}}"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _run(frame: pd.DataFrame, extra: dict):
    params = {"deliverables": [{"channel": "download", "format": "xlsx", "filename": "d02.xlsx",
                                "template": TEMPLATE}]}
    extra.setdefault("template_files", {"tpl": _xlsx_template()})
    ctx = OpContext(expr=ExprEngine(), extra=extra)
    return asyncio.run(report.execute(params, frame, ctx))


def test_an_untyped_empty_table_gives_no_file_and_says_there_is_no_data():
    extra: dict = {}
    art = _run(pd.DataFrame(), extra)
    assert art.deliveries == () and art.row_count == 0
    assert extra["warnings"] == [report.NO_DATA_NOTE]
    assert "không có cột dữ liệu" not in " ".join(extra["warnings"])


def test_a_typed_table_that_misses_a_marker_still_fails_loud():
    with pytest.raises(OperationError, match="không có cột dữ liệu: ghi_chu"):
        _run(pd.DataFrame({"ma_nv": ["NV-MOCK-1"]}), {})


def test_a_table_with_rows_is_filled_as_before():
    extra: dict = {}
    art = _run(pd.DataFrame({"ma_nv": ["NV-MOCK-1"], "ghi_chu": [""]}), extra)
    assert [d.filename for d in art.deliveries] == ["d02.xlsx"] and art.row_count == 1
    assert report.NO_DATA_NOTE not in extra.get("warnings", [])
