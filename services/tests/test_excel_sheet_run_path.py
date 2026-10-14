"""Run path reads the configured sheet (spec excel-multi-sheet-selection R-6/R-7/OQ-4, T-7).

DB-free: local uploads live under ``UPLOAD_DIR`` (the LFI-bounded local branch) and the
MinIO download bridge is exercised with a stubbed object read.
"""

import logging
import shutil
import uuid

import pytest

from services.api.config import UPLOAD_DIR
from services.runtime.excel_sheets import SheetNotFoundError, resolve_workbook_sheet
from services.runtime.operations.base import OperationError
from services.runtime.specs import artifact_data
from services.runtime.specs.upload_data import materialize_upload_inputs
from services.tests._excel_multisheet_fixtures import (
    DIRECTORY_HEADER,
    OVERTIME_HEADER,
    overtime_workbook,
)


@pytest.fixture()
def upload_dir():
    d = UPLOAD_DIR / f"pytest_sheet_{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True, exist_ok=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _spec(**facets):
    return {
        "agent_id": "ingest", "name": "An", "archetype": "form_upload", "mission": "m",
        "version": 1,
        "inputs": [{"name": "up", "type": "table", "source": "upload", "required": True, **facets}],
        "outputs": [{"name": "up_data", "type": "table"}],
        "operations": [{"id": "op", "kind": "merge", "input_ref": "up", "params": {"mode": "concat"}}],
    }


def test_resolve_workbook_sheet_configured_pattern_and_legacy_warning(caplog):
    content = overtime_workbook(month=9)
    assert resolve_workbook_sheet(content, sheet="Tăng ca Tháng 8", pattern="Tăng ca Tháng *") \
        == "Tăng ca Tháng 9"
    with pytest.raises(SheetNotFoundError):
        resolve_workbook_sheet(content, sheet="Tăng ca Tháng 8")
    with caplog.at_level(logging.WARNING, logger="agentops.runtime.excel_sheets"):
        assert resolve_workbook_sheet(content, label="tang_ca.xlsx") == 0
    assert "tang_ca.xlsx" in caplog.text and "Danh bạ" in caplog.text


def test_local_upload_reads_configured_sheet(upload_dir):
    path = upload_dir / "tang_ca.xlsx"
    path.write_bytes(overtime_workbook())
    out = materialize_upload_inputs(_spec(sheet="Tăng ca Tháng 8"), {"up": str(path)})
    assert list(out["up"].columns) == OVERTIME_HEADER and len(out["up"]) == 4


def test_local_upload_period_pattern_follows_renamed_sheet(upload_dir):
    path = upload_dir / "tang_ca_thang9.xlsx"
    path.write_bytes(overtime_workbook(month=9))
    out = materialize_upload_inputs(
        _spec(sheet="Tăng ca Tháng 8", sheet_pattern="Tăng ca Tháng *"), {"up": str(path)},
    )
    assert list(out["up"].columns) == OVERTIME_HEADER


def test_local_upload_missing_sheet_fails_loud_listing_sheets(upload_dir):
    path = upload_dir / "tang_ca.xlsx"
    path.write_bytes(overtime_workbook(month=9))
    with pytest.raises(OperationError) as exc:
        materialize_upload_inputs(_spec(sheet="Tăng ca Tháng 8"), {"up": str(path)})
    assert "Danh bạ" in str(exc.value) and "Tăng ca Tháng 9" in str(exc.value)


def test_local_upload_without_sheet_keeps_first_sheet(upload_dir):
    path = upload_dir / "tang_ca.xlsx"
    path.write_bytes(overtime_workbook())
    out = materialize_upload_inputs(_spec(), {"up": str(path)})
    assert list(out["up"].columns) == DIRECTORY_HEADER


def test_download_frame_reads_configured_sheet(monkeypatch):
    content = overtime_workbook()
    monkeypatch.setattr(artifact_data, "_resolve_key", lambda store, **_: ("runs/r/tang_ca.xlsx", None))
    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", lambda store, key: (content, None))
    frame = artifact_data.load_download_frame(object(), minio_key="runs/r/tang_ca.xlsx", sheet="danh ba")
    assert list(frame.columns) == DIRECTORY_HEADER


def test_download_frame_missing_sheet_is_operation_error(monkeypatch):
    content = overtime_workbook()
    monkeypatch.setattr(artifact_data, "_resolve_key", lambda store, **_: ("runs/r/tang_ca.xlsx", None))
    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", lambda store, key: (content, None))
    with pytest.raises(OperationError, match="Không có|không tồn tại"):
        artifact_data.load_download_frame(object(), minio_key="runs/r/tang_ca.xlsx", sheet="Không có")
