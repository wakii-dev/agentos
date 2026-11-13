"""TD-0195 — ``POST /intake/infer-join`` (raw-file mode) is SHEET-AWARE and fails loud.

Before: each uploaded workbook went through ``read_frame_from_bytes`` with no sheet, so the
join key was searched on the FIRST sheet only — a key living on sheet 2 came back as "no
candidate" (silent-wrong: the user is told there is no key). Now a workbook is read from ONE
resolved sheet: ``left_sheet``/``right_sheet`` name it, and several visible sheets with no
name is a 400 ``SHEET_REQUIRED`` that lists them (never a guess).

Own module because ``test_routes_intake.py`` sits on its legacy LOC ceiling (TD-0194); the
session/auth/flag fixtures are imported from it so there is one definition.
"""

from __future__ import annotations

import io

import openpyxl

from services.tests.test_routes_intake import (  # noqa: F401 - pytest fixtures by import
    _csv_bytes,
    _env_setup,
    _new_session,
    auth_headers,
    client,
    flag_on,
)

WORKBOOK_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KEYS = [f"ORD{i:04d}" for i in range(1, 31)]


def _two_sheet_workbook() -> bytes:
    """Sheet 1 is a cover page with no key; the key column lives ONLY on sheet 2."""
    wb = openpyxl.Workbook()
    cover = wb.active
    cover.title = "Bìa"
    cover.append(["Ghi chú", "Người lập"])
    for i in range(30):
        cover.append([f"ghi chú {i}", "kế toán"])
    data = wb.create_sheet("Dữ liệu")
    data.append(["MaDon", "SoTien"])
    for key in KEYS:
        data.append([key, "100"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _post(client, headers, session_id: str, data: dict | None = None):
    right = _csv_bytes(["OrderCode", "TrangThai"], [[k, "OK"] for k in KEYS])
    return client.post(
        f"/v2/setup/teach/{session_id}/intake/infer-join",
        files={
            "left": ("don.xlsx", _two_sheet_workbook(), WORKBOOK_MIME),
            "right": ("ds.csv", right, "text/csv"),
        },
        data=data or {},
        headers=headers,
    )


def test_multi_sheet_workbook_without_sheet_fails_loud(client, auth_headers, flag_on):
    session_id = _new_session(client, auth_headers)
    resp = _post(client, auth_headers, session_id)
    assert resp.status_code == 400, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "SHEET_REQUIRED"
    assert detail["sheets"] == ["Bìa", "Dữ liệu"]
    assert detail["filename"] == "don.xlsx"


def test_named_sheet_finds_the_key_on_sheet_two(client, auth_headers, flag_on):
    """Through the v2 wrapper: proves ``left_sheet`` is forwarded AND honoured."""
    session_id = _new_session(client, auth_headers)
    resp = _post(client, auth_headers, session_id, {"left_sheet": "Dữ liệu"})
    assert resp.status_code == 200, resp.text
    cands = resp.json()["data"]["candidates"]
    assert cands and cands[0]["left_col"] == "MaDon" and cands[0]["right_col"] == "OrderCode"


def test_unknown_sheet_is_a_400_naming_the_sheets(client, auth_headers, flag_on):
    session_id = _new_session(client, auth_headers)
    resp = _post(client, auth_headers, session_id, {"left_sheet": "Không có"})
    assert resp.status_code == 400, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "SHEET_NOT_FOUND"
    assert detail["sheets"] == ["Bìa", "Dữ liệu"]


def test_sheet_with_persisted_source_mode_is_rejected(client, auth_headers, flag_on):
    """A sheet name only means something for an uploaded workbook — never silently ignored."""
    session_id = _new_session(client, auth_headers)
    resp = client.post(
        f"/teach/{session_id}/intake/infer-join",
        data={"left_source": "a", "right_source": "b", "left_sheet": "Dữ liệu"},
        headers=auth_headers,
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["error"] == "MIXED_SAMPLE_MODES"
