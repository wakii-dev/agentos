"""HTTP pin for post-upload SHEET SELECTION (spec excel-multi-sheet-selection R-1/R-2 +
spec trial-sample-grounding R-1).

Why its own module: ``test_routes_intake.py`` sits on its legacy LOC ceiling (TD-0194), so a
new route test cannot be added there without ratcheting the ceiling UP — which the code-health
rule forbids. The session/auth/flag fixtures are imported from that module so there is exactly
ONE definition of them.

Why over HTTP and not against the helpers: the defect this pins was a BOUNDARY drop. The
sampler emits five per-sheet keys; the route persisted only three, so
``_intake_column_gate._entry_for_sheet`` found no ``sheet_row_samples`` to promote and a
picked sheet came back with no ``row_sample`` — the Mode-A trial then had no real data to
verify. Every unit test stayed green because the payload helper in
``test_intake_sample_sheets.py`` spreads the DETECTOR's output, which is not what the route
stores. Only a request-level test can tell those two apart.
"""

from __future__ import annotations

import pytest

from services.tests._excel_multisheet_fixtures import DIRECTORY_HEADER, overtime_workbook

# Fixtures (+ the session helper) reused from the intake route suite — importing a fixture
# function registers it for this module, so there is no second copy to drift.
from services.tests.test_routes_intake import (  # noqa: F401 - pytest fixtures by import
    _env_setup,
    _new_session,
    auth_headers,
    client,
    flag_on,
)

# The upload route stores the sample bytes via ``put_source_sample`` and the sheet pick
# re-reads them (checksum-verified) — in-memory MinIO seam, unit lane (TD-0327).
pytestmark = pytest.mark.usefixtures("object_store")

SLOT = "intake:Tăng ca"
WORKBOOK_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _upload(client, auth_headers, session_id: str, content: bytes) -> dict:
    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns",
        files={"file": ("tang_ca.xlsx", content, WORKBOOK_MIME)},
        data={"slot_id": SLOT},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_upload_carries_every_offered_sheets_rows_into_the_session(
    client, auth_headers, flag_on
):
    """R-3: several visible sheets and none chosen ⇒ no columns are guessed — but the rows of
    each OFFERED sheet must be stored, because the upload bytes are gone by the time the user
    picks and a sample not carried here is lost for good."""
    session_id = _new_session(client, auth_headers)
    body = _upload(client, auth_headers, session_id, overtime_workbook())

    assert body["data"]["columns"] == [], "a sheet was guessed instead of asking"
    entry = body["slot"]["files"][0]
    # Exactly the sheets offered as options carry rows — no more, no fewer.
    assert set(entry["sheet_row_samples"]) == set(entry["sheet_columns"])
    assert entry["sheet_row_samples"]["Danh bạ"], "no rows stored for an offered sheet"


def test_picking_a_sheet_restores_that_sheets_row_sample_without_reupload(
    client, auth_headers, flag_on
):
    """R-2 + trial-sample-grounding R-1: the pick resolves from the session and the slot comes
    back with the CHOSEN sheet's columns AND its real rows, so Mode A verifies the user's own
    data instead of reporting "chưa có tệp mẫu"."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, overtime_workbook())

    picked = client.post(
        f"/teach/{session_id}/intake/sample-columns/sheet",
        data={"slot_id": SLOT, "sheet": "Danh bạ", "filename": "tang_ca.xlsx"},
        headers=auth_headers,
    )
    assert picked.status_code == 200, picked.text
    entry = picked.json()["slot"]["files"][0]
    assert entry["sheet_used"] == "Danh bạ"
    assert entry["columns"] == DIRECTORY_HEADER
    assert entry["row_sample"], "picking a sheet restored no row_sample"
    # Key SET, not order: the spec round-trips through a jsonb column, which normalizes object
    # key order — every consumer reads a row by column NAME, never by position.
    assert set(entry["row_sample"][0]) == set(DIRECTORY_HEADER)
    assert entry["row_sample"][0]["Mail"] == "annv"


def test_picking_an_absent_sheet_is_a_400_naming_what_exists(client, auth_headers, flag_on):
    """Never a guessed sheet, never a silent no-op (the R-3 rule at the route boundary)."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, overtime_workbook())

    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns/sheet",
        data={"slot_id": SLOT, "sheet": "Không có sheet này", "filename": "tang_ca.xlsx"},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    detail = resp.json()["detail"]
    assert detail["error"] == "SHEET_NOT_SELECTABLE"
    assert "Danh bạ" in detail["detail"], "the error must list the sheets that DO exist"


def test_picking_SEVERAL_sheets_via_repeated_field(client, auth_headers, flag_on):
    """One workbook feeding the flow from two sheets: the repeated ``sheets`` field binds both
    (the builder makes one producer per sheet) and the slot lists every column of both."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, overtime_workbook())

    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns/sheet",
        data={"slot_id": SLOT, "sheets": ["Danh bạ", "Tăng ca Tháng 8"],
              "filename": "tang_ca.xlsx"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["sheets_used"] == ["Danh bạ", "Tăng ca Tháng 8"]
    entry = resp.json()["slot"]["files"][0]
    assert entry["sheets_used"] == ["Danh bạ", "Tăng ca Tháng 8"]
    assert set(DIRECTORY_HEADER) <= set(entry["columns"])
