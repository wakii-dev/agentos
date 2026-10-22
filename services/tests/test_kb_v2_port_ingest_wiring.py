"""kb-v2-port T-7 — the v3-specific seams of the ported ingest / OCR / table layer.

The v2 tests ported beside this file pin the behaviour. This file pins only what the
port itself changed, each one red when its change is reverted:

* metric series are declared ONCE (``knowledge.metrics_extra``, T-3) and the ingest
  modules import the same objects (v2 declared them inline — a second declaration of
  the same name would raise at import, a re-spelled one would split the series);
* the table vocabulary has ONE owner, ``migrations.kb_table`` (the CHECK's writer);
* the OCR knobs are read from ``config_tunables`` (T-3's home), not ``config_flags_extra``;
* the OCR review route is mounted on the ``kb.admin`` router (R-2 reachable);
* the memory-bound KB activities share the slot helper re-exported by
  ``worker_activities``.
"""
from __future__ import annotations

import inspect

from services.runtime.knowledge import metrics_extra


def test_ocr_and_pdf_series_are_the_shared_objects():
    from services.runtime.knowledge import pdf_ocr, pdf_pages

    for name in ("OCR_PAGES", "OCR_STAGE_SECONDS", "OCR_DOCUMENT_SECONDS", "OCR_TOKENS",
                 "OCR_SANITIZED", "OCR_FAILURES"):
        assert getattr(pdf_ocr, name) is getattr(metrics_extra, name), name
    assert pdf_pages.IMAGE_PAGES_UNREAD is metrics_extra.IMAGE_PAGES_UNREAD
    assert pdf_pages.DOCS_WITH_IMAGE_PAGES_UNREAD is metrics_extra.DOCS_WITH_IMAGE_PAGES_UNREAD


def test_table_series_are_the_shared_objects():
    from services.runtime.knowledge import table_verify
    from services.runtime.tools import kb_table_tools

    assert table_verify.TABLE_QUARANTINED is metrics_extra.TABLE_QUARANTINED
    assert table_verify.TABLE_FINDINGS is metrics_extra.TABLE_FINDINGS
    assert kb_table_tools.KB_TOOL_CALLS is metrics_extra.KB_TOOL_CALLS


def test_table_vocabulary_has_one_owner():
    from services.runtime.knowledge import table_verify
    from services.runtime.migrations import kb_table

    assert table_verify.TABLE_STATUSES is kb_table.TABLE_STATUSES
    assert table_verify.QUARANTINE_REASONS is kb_table.QUARANTINE_REASONS
    # The readable aliases name members of the owned tuples, in the owned order.
    assert (table_verify.STATUS_CANDIDATE, table_verify.STATUS_PUBLISHED,
            table_verify.STATUS_QUARANTINED, table_verify.STATUS_ARCHIVED) \
        == kb_table.TABLE_STATUSES
    assert (table_verify.REASON_DUPLICATE_RUN, table_verify.REASON_NOISE_TOKEN,
            table_verify.REASON_CELL_NOT_IN_SOURCE, table_verify.REASON_MEASURE_NOT_NUMERIC) \
        == kb_table.QUARANTINE_REASONS


def test_ocr_knobs_come_from_config_tunables():
    """OCR knobs resolve through the KB settings store (R-23, T-16b) whose env seed
    is the ``config_tunables`` accessor — one parse, never ``config_flags_extra``."""
    from services.runtime import kb_settings_store as kbs
    from services.runtime.knowledge import pdf_ocr, source_parse

    assert 'effective("kb.ocr.dpi")' in inspect.getsource(pdf_ocr)
    assert 'effective("kb.ocr.enabled")' in inspect.getsource(source_parse)
    assert "config_flags_extra import kb_ocr" not in inspect.getsource(pdf_ocr)
    for key in ("kb.ocr.enabled", "kb.ocr.dpi", "kb.ocr.max_pages", "kb.ocr.jpeg_quality"):
        seed = kbs.get_setting_def(key).seed_resolver
        assert "_tun" in seed.__qualname__, f"{key} must seed from config_tunables"


def test_ocr_review_route_is_mounted_on_the_kb_admin_router():
    from services.api import routes_kb_admin

    paths = {getattr(r, "path", "") for r in routes_kb_admin.router.routes}
    assert "/kb/documents/{document_id}/ocr-review" in paths


def test_worker_activities_re_exports_the_memory_slots():
    from services.runtime import activity_slots, worker_activities

    assert worker_activities.MEMORY_BOUND_ACTIVITIES is activity_slots.MEMORY_BOUND_ACTIVITIES
    assert "fn = _memory_bounded(name, fn)" in inspect.getsource(worker_activities)


def _xlsx_bytes() -> bytes:
    import io

    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Vị trí", "Mức"])
    wb.active.append(["Bảo vệ ca đêm", "200.000"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_kb_sheets_read_through_the_one_excel_door():
    """rules §6.4: the KB renderer opens workbooks via ``csv_io.open_workbook`` (with
    the inflated-size guard), never ``load_workbook`` of its own."""
    from services.runtime.knowledge import sheet_markdown

    source = inspect.getsource(sheet_markdown)
    assert "load_workbook" not in source
    assert "from services.runtime.csv_io import XlsxPartTooLarge, open_workbook" in source
    grids = sheet_markdown.sheet_grids(_xlsx_bytes(), "a.xlsx")
    assert grids and grids[0][1][1] == ("Bảo vệ ca đêm", "200.000")


def test_an_inflating_workbook_is_refused_before_openpyxl_reads_it(monkeypatch):
    import pytest

    from services.runtime import _csv_io_xlsx
    from services.runtime.csv_io import XlsxPartTooLarge, open_workbook
    from services.runtime.knowledge import sheet_markdown

    with pytest.raises(XlsxPartTooLarge):
        open_workbook(_xlsx_bytes(), max_inflated=64)
    # The renderer maps it to the user-facing ``oversize`` code, not a half-read sheet.
    real = _csv_io_xlsx.open_workbook
    monkeypatch.setattr(_csv_io_xlsx, "open_workbook",
                        lambda content: real(content, max_inflated=64))
    monkeypatch.setattr("services.runtime.csv_io.open_workbook",
                        lambda content: real(content, max_inflated=64))
    with pytest.raises(sheet_markdown.SheetParseError) as info:
        sheet_markdown.xlsx_to_markdown(_xlsx_bytes(), "a.xlsx")
    assert info.value.code == "oversize"
