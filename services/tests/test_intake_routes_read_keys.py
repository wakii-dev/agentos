"""TD-0213: the sample-columns upload route forwards EVERY key the sampler emits.

``POST /teach/{id}/intake/sample-columns`` used to copy a hand-kept key list and dropped the
top-level ``column_meta`` (real-date flags, spec derive-date-format R-6) — the slot's
``column_meta`` then stayed empty until a sheet was picked. DB-free: drives the real
``detect_columns_from_bytes`` and the route's payload builder on an xlsx with a date column.
"""
from __future__ import annotations

import datetime as dt
import io

import openpyxl

from services.api._intake_routes_read import sample_upload_payload
from services.api._intake_sampling import detect_columns_from_bytes
from services.api._intake_slot_shape import slot_column_meta


def _dated_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Mã", "Ngày GD", "Số tiền"])
    for i in range(1, 6):
        ws.append([f"M{i}", dt.datetime(2026, 8, i), 1000 * i])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_payload_forwards_every_key_the_sampler_emits():
    detected = detect_columns_from_bytes("sao_ke.xlsx", _dated_xlsx())
    assert detected.get("column_meta"), "fixture must yield real-date flags"
    payload = sample_upload_payload("sao_ke.xlsx", detected)
    assert set(detected) <= set(payload)
    assert payload["column_meta"] == detected["column_meta"]
    assert payload["columns"] == ["Mã", "Ngày GD", "Số tiền"]
    assert payload["filename"] == "sao_ke.xlsx"


def test_forwarded_column_meta_reaches_the_slot_without_a_sheet_pick():
    detected = detect_columns_from_bytes("sao_ke.xlsx", _dated_xlsx())
    payload = sample_upload_payload("sao_ke.xlsx", detected)
    assert slot_column_meta([payload]) == {"Ngày GD": {"is_datetime": True}}


def test_columns_are_stringified_and_absent_optional_keys_stay_absent():
    payload = sample_upload_payload("a.csv", {"columns": [1, "B"]})
    assert payload == {"filename": "a.csv", "columns": ["1", "B"]}
