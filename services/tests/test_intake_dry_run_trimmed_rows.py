"""TD-0174: the footer rows the shared excel reader trims are SHOWN in the dry-run payload
(``trimmed_rows``), not only logged — a real data row wrongly read as a ``TỔNG`` footer is
then visible. REAL builder + REAL chained dry-run on an in-memory workbook. DB-free."""
from __future__ import annotations

import io

import openpyxl

from services.api._intake_dry_run import read_sample_frames, run_dry_run
from services.api._intake_dry_run_read import frame_trimmed_rows
from services.tests.test_intake_dry_run_autobind import _mode_b_definition

_HEADER = ["Ký hiệu HĐ", "Số Hóa Đơn Đỏ", "Doanh Số Thực"]


def _workbook(with_footer: bool) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(_HEADER)
    for i in range(1, 9):
        ws.append([f"C26T{i % 2}", f"{i:07d}", 1000 * i])
    if with_footer:
        ws.append(["TỔNG CỘNG: 36.000", None, None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_read_sample_frames_reports_the_trimmed_footer_per_stem():
    frames = read_sample_frames([("bi_export.xlsx", _workbook(True)),
                                 ("clean.xlsx", _workbook(False))])
    assert frame_trimmed_rows(frames) == {"bi_export": 1}


def test_dry_run_payload_surfaces_trimmed_rows_and_omits_it_when_nothing_was_cut():
    definition = _mode_b_definition()
    out = run_dry_run(definition, [("bi_export.xlsx", _workbook(True))])
    assert out["trimmed_rows"] == {"bi_export": 1}
    clean = run_dry_run(definition, [("bi_export.xlsx", _workbook(False))])
    assert "trimmed_rows" not in clean
