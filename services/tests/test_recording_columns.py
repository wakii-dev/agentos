"""Draft-scoped column sampling for real recording test-run artifacts."""
from __future__ import annotations

import contextlib
import io
import json

import pytest
from fastapi import HTTPException

from services.api._recording_columns import read_recording_columns


class _Store:
    def __init__(self, test_result):
        self.test_result = test_result
        self.params = None

    def _conn(self):
        @contextlib.contextmanager
        def _cm():
            yield None
        return _cm()

    def _fetchone(self, _conn, sql, params):
        assert "ar.team_session_id=%s" in sql
        assert "workflow_session_bindings" in sql
        self.params = params
        return None if self.test_result is ... else {"test_result": self.test_result}


def _xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["amount", "tax"])
    sheet.append([100, "=A2*0.1"])
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def test_reads_real_xlsx_columns_rows_and_formulas(monkeypatch):
    key = "tenants/t1/test-runs/rec1/token-report.xlsx"
    store = _Store(json.dumps({
        "status": "success",
        "downloads": [{"filename": "report.xlsx", "minio_key": key}],
    }))
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.resolve_artifact_bytes",
        lambda _store, actual_key: (_xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if actual_key == key else pytest.fail("wrong object key"),
    )

    files = read_recording_columns(
        store, tenant_id="t1", session_id="draft1", recording_id="rec1"
    )

    assert store.params == ("rec1", "t1", "draft1", "draft1")
    assert files == [{
        "filename": "report.xlsx",
        "columns": ["amount", "tax"],
        "row_sample": [{"amount": 100, "tax": None}],
        "column_formulas": {"tax": "=A2*0.1"},
    }]


@pytest.mark.parametrize(
    ("result", "status", "error"),
    [
        (..., 404, None),
        (None, 409, "TEST_RUN_REQUIRED"),
        ({"status": "running"}, 409, "TEST_RUN_REQUIRED"),
        ({"status": "success", "downloads": []}, 409, "TEST_RUN_HAS_NO_FILES"),
    ],
)
def test_requires_draft_recording_green_run_and_downloads(result, status, error):
    with pytest.raises(HTTPException) as caught:
        read_recording_columns(
            _Store(result), tenant_id="t1", session_id="draft1", recording_id="rec1"
        )
    assert caught.value.status_code == status
    if error:
        assert caught.value.detail["error"] == error


def test_rejects_cross_recording_object_key_before_read(monkeypatch):
    store = _Store({
        "status": "success",
        "downloads": [{
            "filename": "report.xlsx",
            "minio_key": "tenants/t1/test-runs/another/token-report.xlsx",
        }],
    })
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.resolve_artifact_bytes",
        lambda *_args, **_kwargs: pytest.fail("out-of-scope object must not be read"),
    )
    with pytest.raises(HTTPException) as caught:
        read_recording_columns(
            store, tenant_id="t1", session_id="draft1", recording_id="rec1"
        )
    assert caught.value.status_code == 409
    assert caught.value.detail["error"] == "TEST_RUN_FILE_INVALID"


def test_one_unreadable_download_fails_instead_of_returning_partial(monkeypatch):
    store = _Store({
        "status": "succeeded",
        "downloads": [
            {"filename": "good.csv", "minio_key": "tenants/t1/test-runs/rec1/a-good.csv"},
            {"filename": "bad.csv", "minio_key": "tenants/t1/test-runs/rec1/b-bad.csv"},
        ],
    })
    monkeypatch.setattr(
        "services.runtime.specs.artifact_data.resolve_artifact_bytes",
        lambda _store, key: ((b"a,b\n1,2\n", "text/csv") if "good" in key
                             else (_ for _ in ()).throw(OSError("object missing"))),
    )
    with pytest.raises(HTTPException) as caught:
        read_recording_columns(
            store, tenant_id="t1", session_id="draft1", recording_id="rec1"
        )
    assert caught.value.status_code == 422
    assert caught.value.detail["error"] == "TEST_RUN_FILE_UNREADABLE"
